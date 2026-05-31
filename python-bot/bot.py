"""Trading bot: WS klines -> indicators -> strategy -> testnet orders."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any

import websockets

from binance_client import BinanceTestnet, ws_kline_url
from indicators import Candle, compute_indicators
import strategy
from trend_regime import evaluate_market_regime
from strategy import (
    MIN_CANDLES,
    PRECISION_MODE,
    PRECISION_RULES,
    atr_risk_levels,
    composite_score,
    compute_htf_bias,
    decide_action,
    passes_precision_gate,
)

MAX_CANDLES = 500
FEE_RATE = 0.0004

logger = logging.getLogger("bot")


class TradingBot:
    """Single-symbol bot. Re-instantiate to switch symbol."""

    def __init__(
        self,
        symbol: str = "btcusdt",
        interval: str = "1m",
        leverage: int = 5,
        trade_size_usdt: float = 200.0,
        preset: str | None = None,
    ) -> None:
        self.symbol = symbol.lower()
        self.interval = interval
        self.leverage = leverage
        self.trade_size_usdt = trade_size_usdt
        self.preset = preset
        # If a preset is supplied, override interval/leverage/size + strategy params.
        if preset and preset in strategy.PRESETS:
            p = strategy.apply_preset(preset)
            self.interval = p["interval"]
            self.leverage = p["leverage"]
            self.trade_size_usdt = p["trade_size_usdt"]

        self.client = BinanceTestnet()
        self.candles: deque[Candle] = deque(maxlen=MAX_CANDLES)
        self.state: dict[str, Any] = {
            "status": "starting",
            "symbol": self.symbol.upper(),
            "interval": self.interval,
            "leverage": self.leverage,
            "trade_size_usdt": self.trade_size_usdt,
            "preset": self.preset,
            "preset_label": (strategy.PRESETS.get(self.preset, {}) or {}).get("label", "Custom (.env)"),
            "last_price": None,
            "last_score": 0,
            "rsi": None,
            "macd_hist": None,
            "atr": None,
            "direction": "none",
            "position_amt": 0.0,
            "entry_price": None,
            "unrealized_pnl": 0.0,
            "wallet": 0.0,
            "available": 0.0,
            "stop_loss": None,
            "take_profit": None,
            "liquidation": None,
            "cooldown": 0,
            "htf_interval": strategy.HTF_INTERVAL,
            "htf_method": strategy.HTF_METHOD,
            "htf_bias": 0,            # +1 / -1 / 0
            "precision_mode": PRECISION_MODE,
            "precision_rule": (
                strategy._precision_rule(self.symbol, self.interval) or {}
            ).get("_label", "—"),
            "regime_filter": None,
            "entry_formula": strategy.entry_formula(self.symbol, self.interval),
            "error": None,
            "events": deque(maxlen=50),  # recent action log
        }
        self._in_flight = False
        self._prev_dir = "none"
        self._prev_entry: float | None = None
        self._prev_qty = 0.0
        self._stop = False
        self._protecting = False    # re-entry guard for auto-protect
        self._ws = None
        self._reload_ws = False
        # --- isolated per-trade ledger ------------------------------------
        self.trades: list[dict[str, Any]] = []   # closed trades (each = one isolated bet)
        self.open_trade: dict[str, Any] | None = None
        self._trade_seq = 0

    # --- helpers ---
    def _log_event(self, msg: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self.state["events"].appendleft({"time": ts, "msg": msg})
        logger.info(msg)

    def snapshot(self) -> dict[str, Any]:
        s = {k: v for k, v in self.state.items() if k != "events"}
        s["events"] = list(self.state["events"])
        s["open_trade"] = self.open_trade
        s["trades"] = self.trades[-50:]
        s["aggregate"] = self.aggregate_stats()
        return s

    # --- isolated trade ledger ----------------------------------------
    def _record_open(self, direction: str, qty: float, entry: float, reason: str) -> None:
        self._trade_seq += 1
        margin = (entry * qty) / max(self.leverage, 1)
        entry_fee = entry * qty * FEE_RATE
        self.open_trade = {
            "id": self._trade_seq,
            "side": "LONG" if direction == "long" else "SHORT",
            "qty": qty,
            "entry_price": entry,
            "margin": margin,
            "notional": entry * qty,
            "entry_fee": entry_fee,
            "opened_at": datetime.now().strftime("%H:%M:%S"),
            "open_reason": reason,
        }

    def _record_close(self, exit_price: float, reason: str) -> dict[str, Any] | None:
        t = self.open_trade
        if not t:
            return None
        qty = t["qty"]
        sign = 1 if t["side"] == "LONG" else -1
        gross_pnl = (exit_price - t["entry_price"]) * qty * sign
        exit_fee = exit_price * qty * FEE_RATE
        total_fees = t["entry_fee"] + exit_fee
        net_pnl = gross_pnl - total_fees
        roe_pct = (net_pnl / t["margin"] * 100.0) if t["margin"] else 0.0
        closed = {
            **t,
            "exit_price": exit_price,
            "exit_fee": exit_fee,
            "total_fees": total_fees,
            "gross_pnl": gross_pnl,
            "net_pnl": net_pnl,
            "roe_pct": roe_pct,
            "close_reason": reason,
            "closed_at": datetime.now().strftime("%H:%M:%S"),
            "outcome": "WIN" if net_pnl > 0 else "LOSS",
        }
        self.trades.append(closed)
        self.open_trade = None
        return closed

    def aggregate_stats(self) -> dict[str, Any]:
        """Cumulative + last-10 PnL/winrate across all closed trades."""
        ts = self.trades
        if not ts:
            return {
                "count": 0, "wins": 0, "losses": 0,
                "gross_profit": 0.0, "gross_loss": 0.0, "net_pnl": 0.0,
                "total_fees": 0.0, "win_rate": 0.0, "avg_win": 0.0, "avg_loss": 0.0,
                "profit_factor": 0.0,
                "last_n_count": 0, "last_n_net": 0.0, "last_n_wins": 0,
                "best_trade": 0.0, "worst_trade": 0.0,
            }
        wins = [t for t in ts if t["net_pnl"] > 0]
        losses = [t for t in ts if t["net_pnl"] <= 0]
        gp = sum(t["net_pnl"] for t in wins)
        gl = sum(abs(t["net_pnl"]) for t in losses)
        net = sum(t["net_pnl"] for t in ts)
        fees = sum(t["total_fees"] for t in ts)
        last10 = ts[-10:]
        last10_wins = sum(1 for t in last10 if t["net_pnl"] > 0)
        return {
            "count": len(ts),
            "wins": len(wins),
            "losses": len(losses),
            "gross_profit": gp,
            "gross_loss": gl,
            "net_pnl": net,
            "total_fees": fees,
            "win_rate": (len(wins) / len(ts) * 100.0),
            "avg_win": (gp / len(wins)) if wins else 0.0,
            "avg_loss": (gl / len(losses)) if losses else 0.0,
            "profit_factor": (gp / gl) if gl > 0 else (999.0 if gp > 0 else 0.0),
            "last_n_count": len(last10),
            "last_n_net": sum(t["net_pnl"] for t in last10),
            "last_n_wins": last10_wins,
            "best_trade": max(t["net_pnl"] for t in ts),
            "worst_trade": min(t["net_pnl"] for t in ts),
        }

    def reset_trades(self) -> None:
        self.trades = []
        self._trade_seq = 0
        self.open_trade = None
        self._log_event("Trade ledger reset (aggregate stats cleared)")

    # --- HTF bias ---
    async def _refresh_htf_bias(self) -> None:
        try:
            htf_iv = strategy.HTF_INTERVAL
            htf_m = strategy.HTF_METHOD
            self.state["htf_interval"] = htf_iv
            self.state["htf_method"] = htf_m
            raw = await self.client.klines(self.symbol, htf_iv, limit=250)
            closes = [float(k[4]) for k in raw]
            bias = compute_htf_bias(closes, htf_m)
            prev = self.state["htf_bias"]
            self.state["htf_bias"] = bias
            if bias != prev:
                lbl = {1: "BULL", -1: "BEAR", 0: "NEUTRAL"}[bias]
                self._log_event(f"HTF bias → {lbl} ({htf_iv}/{htf_m})")
        except Exception as e:
            logger.warning("HTF refresh failed: %s", e)

    async def _htf_loop(self) -> None:
        while not self._stop:
            await self._refresh_htf_bias()
            await asyncio.sleep(60)

    # --- bootstrap ---
    async def warmup(self) -> None:
        # set margin type ISOLATED so each trade has its own margin bucket (best-effort)
        try:
            await self.client.set_margin_type(self.symbol, "ISOLATED")
        except Exception as e:
            # -4046 = "No need to change margin type" (already ISOLATED) → safe to ignore
            if "-4046" not in str(e):
                logger.warning("Set margin type failed: %s", e)
        # set leverage best-effort
        try:
            await self.client.set_leverage(self.symbol, self.leverage)
        except Exception as e:
            logger.warning("Set leverage failed: %s", e)
        # load history
        raw = await self.client.klines(self.symbol, self.interval, limit=100)
        for k in raw:
            self.candles.append(
                Candle(
                    time=int(k[0]) // 1000,
                    open=float(k[1]),
                    high=float(k[2]),
                    low=float(k[3]),
                    close=float(k[4]),
                    volume=float(k[5]),
                )
            )
        await self._sync_account()
        await self._refresh_htf_bias()
        self.state["status"] = "live"
        plabel = (strategy.PRESETS.get(self.preset, {}) or {}).get("label") if self.preset else None
        self._log_event(
            f"Bot started · {self.symbol.upper()} {self.interval} {self.leverage}x · "
            f"HTF {strategy.HTF_INTERVAL}/{strategy.HTF_METHOD}"
            + (f" · preset={self.preset}" if plabel else "")
        )

    # --- account sync ---
    async def _sync_account(self) -> None:
        try:
            balances = await self.client.balance()
            positions = await self.client.position_risk(self.symbol)
            usdt = next((b for b in balances if b["asset"] == "USDT"), None)
            pos = next((p for p in positions if p["symbol"] == self.symbol.upper()), None)
            self.state["wallet"] = float(usdt["balance"]) if usdt else 0.0
            self.state["available"] = float(usdt["availableBalance"]) if usdt else 0.0
            amt = float(pos["positionAmt"]) if pos else 0.0
            self.state["position_amt"] = amt
            direction = "long" if amt > 0 else "short" if amt < 0 else "none"
            self.state["direction"] = direction
            self.state["entry_price"] = float(pos["entryPrice"]) if pos and amt != 0 else None
            self.state["unrealized_pnl"] = float(pos["unRealizedProfit"]) if pos else 0.0
            liq = float(pos["liquidationPrice"]) if pos else 0.0
            self.state["liquidation"] = liq if liq > 0 else None

            # detect Binance-side stop-out
            if self._prev_dir != "none" and direction == "none" and self._prev_entry is not None:
                last = self.state["last_price"] or self._prev_entry
                closed = self._record_close(last, "SL/TP fill on Binance") if self.open_trade else None
                if closed:
                    self._log_event(
                        f"CLOSE #{closed['id']} {closed['side']} @ {last:.2f} · "
                        f"net={closed['net_pnl']:+.2f} USDT · ROE={closed['roe_pct']:+.2f}% · "
                        f"SL/TP fill on Binance"
                    )
                else:
                    sign = 1 if self._prev_dir == "long" else -1
                    gross = (last - self._prev_entry) * self._prev_qty * sign
                    fees = last * self._prev_qty * FEE_RATE * 2
                    pnl = gross - fees
                    self._log_event(
                        f"Position closed on Binance · est. PnL {pnl:+.2f} USDT (SL/TP fill)"
                    )
                self.state["stop_loss"] = None
                self.state["take_profit"] = None
                self.state["cooldown"] = 1

            self._prev_dir = direction
            self._prev_entry = self.state["entry_price"]
            self._prev_qty = abs(amt)

            # Auto-protect: ensure every open position has tracked SL/TP
            if direction != "none" and self.state["entry_price"]:
                asyncio.create_task(
                    self._protect_orphan_position(amt, self.state["entry_price"], direction)
                )

            # Local stop monitor: check mark price against tracked SL/TP
            mark = float(pos["markPrice"]) if pos and float(pos.get("markPrice", 0)) > 0 else 0.0
            if direction != "none" and mark > 0 and not self._in_flight:
                breach = self._local_stop_breached(direction, mark)
                if breach:
                    self._log_event(
                        f"LOCAL {breach} hit · mark={mark} crossed level → closing"
                    )
                    asyncio.create_task(self._close(f"Local {breach} fill"))
        except Exception as e:
            self.state["error"] = f"account sync: {e}"

    async def _protect_orphan_position(self, amt: float, entry: float, direction: str) -> None:
        """If position exists but no local SL/TP tracked, set them from current ATR.
        Local-stop only: testnet rejects STOP_MARKET (-4120) so we monitor mark price
        in _sync_account and close via MARKET reduceOnly when level is crossed.
        """
        if self._protecting or self._in_flight or amt == 0:
            return
        if self.state["stop_loss"] is not None and self.state["take_profit"] is not None:
            return  # already tracked
        self._protecting = True
        try:
            atr_now = self.state["atr"]
            if not atr_now or atr_now <= 0:
                return  # ATR not warm yet; will retry next poll
            sl, tp = atr_risk_levels(entry, atr_now, direction, self.symbol, self.interval)  # type: ignore[arg-type]
            _, sl_str = await self.client.quantize_price(self.symbol, sl)
            _, tp_str = await self.client.quantize_price(self.symbol, tp)
            self.state["stop_loss"] = float(sl_str)
            self.state["take_profit"] = float(tp_str)
            self._log_event(
                f"AUTO-PROTECT (local) {direction.upper()} @ {entry} → SL={sl_str} TP={tp_str}"
            )
        except Exception as e:
            logger.warning("Auto-protect error: %s", e)
        finally:
            self._protecting = False

    def _local_stop_breached(self, direction: str, mark: float) -> str | None:
        """Return 'SL'/'TP' if mark crossed the tracked level for this position."""
        sl = self.state["stop_loss"]
        tp = self.state["take_profit"]
        if direction == "long":
            if sl is not None and mark <= sl:
                return "SL"
            if tp is not None and mark >= tp:
                return "TP"
        elif direction == "short":
            if sl is not None and mark >= sl:
                return "SL"
            if tp is not None and mark <= tp:
                return "TP"
        return None

    async def _account_loop(self) -> None:
        while not self._stop:
            await self._sync_account()
            await asyncio.sleep(3)

    # --- trading actions ---
    async def _open(self, direction: str, reason: str, atr_now: float, ref_price: float) -> None:
        if self._in_flight:
            return
        self._in_flight = True
        try:
            sl, tp = atr_risk_levels(ref_price, atr_now, direction, self.symbol, self.interval)  # type: ignore[arg-type]
            # position size
            positions = await self.client.position_risk(self.symbol)
            mark = float(positions[0]["markPrice"])
            raw_qty = self.trade_size_usdt / mark
            qty, qty_str = await self.client.quantize_qty(self.symbol, raw_qty)
            if qty <= 0:
                self.state["error"] = "Quantity rounds to zero"
                return

            try:
                await self.client.cancel_all(self.symbol)
            except Exception:
                pass

            side = "BUY" if direction == "long" else "SELL"
            exit_side = "SELL" if side == "BUY" else "BUY"
            entry = await self.client.new_order(
                symbol=self.symbol, side=side, type="MARKET", quantity=qty_str
            )
            _, sl_str = await self.client.quantize_price(self.symbol, sl)
            _, tp_str = await self.client.quantize_price(self.symbol, tp)
            # Testnet currently rejects STOP_MARKET / TAKE_PROFIT_MARKET (code -4120).
            # Track SL/TP locally; the account-sync loop enforces them by sending
            # a MARKET reduceOnly close as soon as mark price breaches the level.
            self.state["stop_loss"] = float(sl_str)
            self.state["take_profit"] = float(tp_str)
            self.state["error"] = None
            # Record isolated trade entry (using mark as proxy for fill)
            self._record_open(direction, qty, mark, reason)
            self._log_event(
                f"OPEN #{self._trade_seq} {direction.upper()} qty={qty_str} @ {mark:.2f} · "
                f"margin={self.open_trade['margin']:.2f} · {reason} · "
                f"SL={sl_str} TP={tp_str} · orderId={entry.get('orderId')}"
            )
            await self._sync_account()
        except Exception as e:
            self.state["error"] = f"open: {e}"
            self._log_event(f"OPEN failed: {e}")
        finally:
            self._in_flight = False

    async def _close(self, reason: str) -> None:
        if self._in_flight:
            return
        self._in_flight = True
        try:
            positions = await self.client.position_risk(self.symbol)
            pos = next((p for p in positions if p["symbol"] == self.symbol.upper()), None)
            amt = float(pos["positionAmt"]) if pos else 0.0
            mark_now = float(pos["markPrice"]) if pos and float(pos.get("markPrice", 0)) > 0 else (self.state["last_price"] or 0.0)
            try:
                await self.client.cancel_all(self.symbol)
            except Exception:
                pass
            if amt == 0:
                return
            side = "SELL" if amt > 0 else "BUY"
            qty, qty_str = await self.client.quantize_qty(self.symbol, abs(amt))
            order = await self.client.new_order(
                symbol=self.symbol,
                side=side,
                type="MARKET",
                quantity=qty_str,
                reduceOnly="true",
            )
            self.state["stop_loss"] = None
            self.state["take_profit"] = None
            self.state["cooldown"] = 1
            # Finalize isolated trade ledger entry
            closed = self._record_close(mark_now, reason) if mark_now > 0 else None
            if closed:
                self._log_event(
                    f"CLOSE #{closed['id']} {closed['side']} @ {mark_now:.2f} · "
                    f"net={closed['net_pnl']:+.2f} USDT · ROE={closed['roe_pct']:+.2f}% · "
                    f"fees={closed['total_fees']:.3f} · {reason}"
                )
            else:
                self._log_event(
                    f"CLOSE qty={qty_str} · {reason} · orderId={order.get('orderId')}"
                )
            await self._sync_account()
        except Exception as e:
            self.state["error"] = f"close: {e}"
            self._log_event(f"CLOSE failed: {e}")
        finally:
            self._in_flight = False

    # --- preset switching ---
    async def switch_preset(self, name: str) -> dict:
        """Close any open position, then apply new preset (interval/leverage/SL/TP/HTF)
        and force the WS kline stream to reconnect on the new interval.
        """
        if name not in strategy.PRESETS:
            raise ValueError(f"unknown preset: {name}")
        if self.preset == name:
            return {"ok": True, "preset": name, "noop": True}

        # 1. Close current position (if any) cleanly.
        if self.state["direction"] != "none":
            await self._close(f"switch preset → {name}")

        # 2. Mutate strategy params + bot config.
        p = strategy.apply_preset(name)
        self.preset = name
        self.interval = p["interval"]
        self.leverage = p["leverage"]
        self.trade_size_usdt = p["trade_size_usdt"]
        self.state["preset"] = name
        self.state["preset_label"] = p["label"]
        self.state["interval"] = self.interval
        self.state["leverage"] = self.leverage
        self.state["trade_size_usdt"] = self.trade_size_usdt
        self.state["htf_interval"] = strategy.HTF_INTERVAL
        self.state["htf_method"] = strategy.HTF_METHOD
        self.state["precision_rule"] = (
            strategy._precision_rule(self.symbol, self.interval) or {}
        ).get("_label", "—")
        self.state["entry_formula"] = strategy.entry_formula(self.symbol, self.interval)

        # 3. Push new leverage to Binance (best-effort).
        try:
            await self.client.set_leverage(self.symbol, self.leverage)
        except Exception as e:
            logger.warning("Set leverage failed: %s", e)

        # 4. Reset candle history (different interval) and reload HTF bias.
        self.candles.clear()
        try:
            raw = await self.client.klines(self.symbol, self.interval, limit=100)
            for k in raw:
                self.candles.append(
                    Candle(
                        time=int(k[0]) // 1000,
                        open=float(k[1]),
                        high=float(k[2]),
                        low=float(k[3]),
                        close=float(k[4]),
                        volume=float(k[5]),
                    )
                )
        except Exception as e:
            logger.warning("History reload failed: %s", e)
        await self._refresh_htf_bias()

        # 5. Force WS reconnect on new interval.
        self._reload_ws = True
        if self._ws is not None:
            try:
                await self._ws.close()
            except Exception:
                pass

        self._log_event(
            f"PRESET → {name} · {self.interval}/{self.leverage}x · "
            f"SL×{strategy.ATR_SL_MULT} TP×{strategy.ATR_TP_MULT} · thr={strategy.SCORE_THRESHOLD}"
        )
        return {"ok": True, "preset": name, "label": p["label"]}

    @staticmethod
    def list_presets() -> list[dict]:
        return [
            {"key": k, **{kk: vv for kk, vv in v.items()}}
            for k, v in strategy.PRESETS.items()
        ]

    # --- WS loop ---
    async def _ws_loop(self) -> None:
        backoff = 1.5
        while not self._stop:
            url = ws_kline_url(self.symbol, self.interval)  # re-read each connect (preset switch)
            try:
                async with websockets.connect(url, ping_interval=20, ping_timeout=20) as ws:
                    self._ws = ws
                    backoff = 1.5
                    async for raw in ws:
                        if self._stop or self._reload_ws:
                            break
                        await self._handle_kline(json.loads(raw))
                self._ws = None
                if self._reload_ws:
                    self._reload_ws = False
                    self._log_event(f"WS reconnect → {self.symbol.upper()} {self.interval}")
                    continue
            except Exception as e:
                logger.warning("WS reconnect: %s", e)
                self.state["status"] = "reconnecting"
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 30)
        self.state["status"] = "stopped"

    async def _handle_kline(self, msg: dict[str, Any]) -> None:
        k = msg.get("k")
        if not k:
            return
        candle = Candle(
            time=int(k["t"]) // 1000,
            open=float(k["o"]),
            high=float(k["h"]),
            low=float(k["l"]),
            close=float(k["c"]),
            volume=float(k["v"]),
        )
        closed = bool(k["x"])
        if self.candles and self.candles[-1].time == candle.time:
            self.candles[-1] = candle
        else:
            self.candles.append(candle)

        candles_list = list(self.candles)
        ind = compute_indicators(candles_list)
        n = len(candles_list) - 1
        self.state["last_price"] = candle.close
        self.state["rsi"] = ind.rsi14[n] if n < len(ind.rsi14) else None
        self.state["macd_hist"] = ind.macd_hist[n] if n < len(ind.macd_hist) else None
        self.state["atr"] = ind.atr14[n] if n < len(ind.atr14) else None
        self.state["status"] = "live"

        if len(candles_list) >= MIN_CANDLES:
            self.state["last_score"] = composite_score(candles_list, ind)
        else:
            self.state["last_score"] = 0

        if not closed or self._in_flight:
            return
        if self.state["cooldown"] > 0:
            self.state["cooldown"] -= 1
            return

        action = decide_action(
            self.state["last_score"],
            self.state["direction"],
            0,
            htf_bias=self.state["htf_bias"],
        )
        atr_now = self.state["atr"]
        if action["type"] == "open" and atr_now:
            # Precision gate (optional, env-controlled). Veto entry if conditions don't match
            # the 90%+-win-rate setup mined from 6 months of history.
            if PRECISION_MODE:
                n_last = len(candles_list) - 1
                bb_u = ind.bb_upper[n_last]
                bb_l = ind.bb_lower[n_last]
                ema55_v = ind.ema55[n_last]
                price = candle.close
                bb_pos = ((price - bb_l) / (bb_u - bb_l)) if (bb_u is not None and bb_l is not None and bb_u != bb_l) else 0.5
                ema55_dist = (price / ema55_v - 1) if ema55_v else 0.0
                allow, reason = passes_precision_gate(
                    symbol=self.symbol,
                    direction=action["direction"],
                    htf_bias=self.state["htf_bias"],
                    atr_pct=atr_now / price if price else 0.0,
                    bb_pos=bb_pos,
                    macd_hist=self.state["macd_hist"] or 0.0,
                    ema55_dist=ema55_dist,
                    interval=self.interval,
                    utc_hour=datetime.fromtimestamp(candle.time, tz=timezone.utc).hour,
                )
                if not allow:
                    self._log_event(f"PRECISION vetoed {action['direction']} · {reason}")
                    return
            regime = evaluate_market_regime(
                candles_list,
                action["direction"],
                htf_bias=self.state["htf_bias"],
            )
            self.state["regime_filter"] = regime
            if not regime["allow"]:
                self._log_event(f"REGIME vetoed {action['direction']} · {regime['reason']}")
                return
            fib = regime.get("fib") or {}
            fib_note = ""
            if fib.get("ok") and fib.get("retrace") is not None:
                fib_label = "golden" if fib.get("golden") else "reclaim" if fib.get("reclaim") else "zone"
                fib_note = f" · fib={fib_label} {float(fib['retrace']) * 100:.1f}%"
            asyncio.create_task(
                self._open(
                    action["direction"],
                    f"{action['reason']} · regime={regime.get('trend')}/{regime.get('structure')}{fib_note}",
                    atr_now,
                    candle.close,
                )
            )
        elif action["type"] == "close" and self.state["direction"] != "none":
            asyncio.create_task(self._close(action["reason"]))

    # --- lifecycle ---
    async def run(self) -> None:
        await self.warmup()
        await asyncio.gather(self._ws_loop(), self._account_loop(), self._htf_loop())

    def stop(self) -> None:
        self._stop = True
