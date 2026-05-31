"""Chart analysis helpers for dashboard-only signal visualization."""
from __future__ import annotations

from dataclasses import asdict
from typing import Any

from indicators import Candle, compute_indicators, ema
from trend_regime import evaluate_market_regime, fibonacci_context


def _sma(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if len(values) < period:
        return out
    running = 0.0
    for i, value in enumerate(values):
        running += value
        if i >= period:
            running -= values[i - period]
        if i >= period - 1:
            out[i] = running / period
    return out


def _vwap(candles: list[Candle]) -> list[float | None]:
    out: list[float | None] = []
    pv_sum = 0.0
    vol_sum = 0.0
    for c in candles:
        typical = (c.high + c.low + c.close) / 3
        pv_sum += typical * c.volume
        vol_sum += c.volume
        out.append(pv_sum / vol_sum if vol_sum > 0 else None)
    return out


def _stochastic(candles: list[Candle], k_period: int = 14, d_period: int = 3) -> tuple[list[float | None], list[float | None]]:
    k_vals: list[float | None] = [None] * len(candles)
    for i in range(k_period - 1, len(candles)):
        window = candles[i - k_period + 1 : i + 1]
        highest = max(c.high for c in window)
        lowest = min(c.low for c in window)
        rng = highest - lowest
        k_vals[i] = ((candles[i].close - lowest) / rng * 100) if rng > 0 else 50
    d_vals: list[float | None] = [None] * len(candles)
    for i in range(len(candles)):
        window = [v for v in k_vals[max(0, i - d_period + 1) : i + 1] if v is not None]
        if len(window) == d_period:
            d_vals[i] = sum(window) / d_period
    return k_vals, d_vals


def _adx(candles: list[Candle], period: int = 14) -> list[float | None]:
    out: list[float | None] = [None] * len(candles)
    if len(candles) <= period * 2:
        return out
    tr_list: list[float] = []
    plus_dm: list[float] = []
    minus_dm: list[float] = []
    for i in range(1, len(candles)):
        cur = candles[i]
        prev = candles[i - 1]
        up_move = cur.high - prev.high
        down_move = prev.low - cur.low
        plus_dm.append(up_move if up_move > down_move and up_move > 0 else 0.0)
        minus_dm.append(down_move if down_move > up_move and down_move > 0 else 0.0)
        tr_list.append(max(cur.high - cur.low, abs(cur.high - prev.close), abs(cur.low - prev.close)))

    tr_smooth = sum(tr_list[:period])
    plus_smooth = sum(plus_dm[:period])
    minus_smooth = sum(minus_dm[:period])
    dx_values: list[float | None] = [None] * len(candles)
    for i in range(period, len(tr_list)):
        if i > period:
            tr_smooth = tr_smooth - (tr_smooth / period) + tr_list[i]
            plus_smooth = plus_smooth - (plus_smooth / period) + plus_dm[i]
            minus_smooth = minus_smooth - (minus_smooth / period) + minus_dm[i]
        plus_di = 100 * plus_smooth / tr_smooth if tr_smooth else 0.0
        minus_di = 100 * minus_smooth / tr_smooth if tr_smooth else 0.0
        denom = plus_di + minus_di
        dx_values[i + 1] = 100 * abs(plus_di - minus_di) / denom if denom else 0.0

    valid_dx = [v for v in dx_values if v is not None]
    if len(valid_dx) < period:
        return out
    adx_seed = sum(valid_dx[:period]) / period
    first_idx = next(i for i, v in enumerate(dx_values) if v is not None) + period - 1
    out[first_idx] = adx_seed
    prev_adx = adx_seed
    for i in range(first_idx + 1, len(candles)):
        dx = dx_values[i]
        if dx is None:
            continue
        prev_adx = ((prev_adx * (period - 1)) + dx) / period
        out[i] = prev_adx
    return out


def _confidence_label(score: int) -> str:
    if score >= 85:
        return "BUY tối ưu"
    if score >= 70:
        return "BUY tốt"
    return "Theo dõi"


def _fib_overlay(candles: list[Candle], fib: dict[str, Any] | None) -> dict[str, Any] | None:
    if not candles or not fib or fib.get("fib382") is None:
        return None
    start_time = int(min(
        fib.get("swing_low_time", candles[0].time),
        fib.get("swing_high_time", candles[0].time),
    ))
    end_time = int(candles[-1].time)
    levels = []
    for key, label in (
        ("fib382", "0.382"),
        ("fib500", "0.500"),
        ("fib618", "0.618"),
        ("fib786", "0.786"),
    ):
        price = fib.get(key)
        if price is not None:
            levels.append({
                "key": key,
                "label": label,
                "price": price,
                "startTime": start_time,
                "endTime": end_time,
            })
    return {
        "direction": fib.get("direction"),
        "ok": bool(fib.get("ok")),
        "reason": fib.get("reason"),
        "retrace": fib.get("retrace"),
        "inZone": bool(fib.get("in_zone")),
        "golden": bool(fib.get("golden")),
        "reclaim": bool(fib.get("reclaim")),
        "levels": levels,
        "swing": [
            {
                "time": fib.get("swing_low_time"),
                "value": fib.get("swing_low"),
            },
            {
                "time": fib.get("swing_high_time"),
                "value": fib.get("swing_high"),
            },
        ],
    }


def build_chart_analysis(candles: list[Candle], marker_limit: int | None = 80) -> dict[str, Any]:
    ind = compute_indicators(candles)
    closes = [c.close for c in candles]
    volumes = [c.volume for c in candles]
    ema200 = ema(closes, min(200, max(60, len(closes) // 2))) if candles else []
    vwap = _vwap(candles)
    stoch_k, stoch_d = _stochastic(candles)
    adx14 = _adx(candles)
    vol_sma20 = _sma(volumes, 20)

    markers: list[dict[str, Any]] = []
    latest_checks: list[dict[str, Any]] = []

    for i, c in enumerate(candles):
        if i < 60:
            continue
        rsi = ind.rsi14[i]
        macd = ind.macd_hist[i]
        macd_prev = ind.macd_hist[i - 1] if i > 0 else None
        atr = ind.atr14[i]
        bb_u = ind.bb_upper[i]
        bb_l = ind.bb_lower[i]
        e21 = ind.ema21[i]
        e55 = ind.ema55[i]
        e200 = ema200[i] if i < len(ema200) else None
        k = stoch_k[i]
        d = stoch_d[i]
        adx = adx14[i]
        vol_avg = vol_sma20[i]
        vw = vwap[i]
        if None in (rsi, macd, macd_prev, atr, bb_u, bb_l, e21, e55, e200, k, d, adx, vw):
            continue
        assert rsi is not None and macd is not None and macd_prev is not None
        assert atr is not None and bb_u is not None and bb_l is not None
        assert e21 is not None and e55 is not None and e200 is not None
        assert k is not None and d is not None and adx is not None and vw is not None

        bb_pos = (c.close - bb_l) / (bb_u - bb_l) if bb_u != bb_l else 0.5
        atr_pct = atr / c.close if c.close else 0.0
        fib = fibonacci_context(candles[: i + 1], "long")
        fib_ok = bool(fib.get("ok"))
        confidence = 0
        checks = [
            ("Trend", c.close > e200 and e21 > e55, 18),
            ("Pullback", 0.08 <= bb_pos <= 0.38, 18),
            ("Fib 0.382-0.786/reclaim", fib_ok, 12),
            ("RSI", 42 <= rsi <= 58, 14),
            ("MACD cải thiện", macd > macd_prev, 14),
            ("Stoch hồi", k > d and 15 <= k <= 70, 12),
            ("ATR vừa", 0.00035 <= atr_pct <= 0.0048, 10),
            ("ADX đủ lực", adx >= 14, 8),
            ("Trên VWAP", c.close >= vw, 4),
            ("Volume", vol_avg is not None and c.volume >= vol_avg * 0.85, 2),
        ]
        for _, ok, weight in checks:
            if ok:
                confidence += weight

        if confidence >= 70 and fib_ok:
            markers.append({
                "time": c.time,
                "position": "belowBar",
                "color": "#34d399" if confidence >= 85 else "#fbbf24",
                "shape": "arrowUp",
                "text": f"{_confidence_label(confidence)} {confidence}",
                "confidence": confidence,
                "price": c.close,
                "kind": "buy",
            })

        exit_score = 0
        if rsi >= 70:
            exit_score += 25
        if bb_pos >= 0.82:
            exit_score += 25
        if macd < macd_prev:
            exit_score += 25
        if k < d and k >= 70:
            exit_score += 25
        if exit_score >= 75:
            markers.append({
                "time": c.time,
                "position": "aboveBar",
                "color": "#f87171",
                "shape": "arrowDown",
                "text": f"EXIT {exit_score}",
                "confidence": exit_score,
                "price": c.close,
                "kind": "exit",
            })

        if i == len(candles) - 1:
            latest_checks = [
                {"name": name, "ok": bool(ok), "weight": weight}
                for name, ok, weight in checks
            ]

    candles_out = [asdict(c) for c in candles]
    overlays = {
        "ema21": ind.ema21,
        "ema55": ind.ema55,
        "ema200": ema200,
        "vwap": vwap,
        "bbUpper": ind.bb_upper,
        "bbLower": ind.bb_lower,
    }
    latest_marker = next((m for m in reversed(markers) if m["kind"] == "buy"), None)
    latest_regime = evaluate_market_regime(candles[-500:], "long", htf_bias=0) if len(candles) >= 90 else None
    fib = latest_regime.get("fib") if latest_regime else None
    if not fib or fib.get("fib382") is None:
        fib = fibonacci_context(candles[-500:], "long") if len(candles) >= 40 else None
    if latest_regime is not None and fib:
        latest_regime = {**latest_regime, "fib": fib}
    return {
        "candles": candles_out,
        "overlays": {**overlays, "fibonacci": _fib_overlay(candles, fib)},
        "markers": markers[-marker_limit:] if marker_limit else markers,
        "latestBuy": latest_marker,
        "latestChecks": latest_checks,
        "latestRegime": latest_regime,
        "indicatorSummary": {
            "ema200": ema200[-1] if ema200 else None,
            "vwap": vwap[-1] if vwap else None,
            "stochK": stoch_k[-1] if stoch_k else None,
            "stochD": stoch_d[-1] if stoch_d else None,
            "adx14": adx14[-1] if adx14 else None,
            "rsi14": ind.rsi14[-1] if ind.rsi14 else None,
            "macdHist": ind.macd_hist[-1] if ind.macd_hist else None,
            "atr14": ind.atr14[-1] if ind.atr14 else None,
        },
    }


def backtest_chart_signals(
    candles: list[Candle],
    symbol: str,
    interval: str,
    min_confidence: int = 70,
    max_hold_candles: int = 100,
    fee_rate: float = 0.0004,
    trade_size_usdt: float = 200.0,
    use_regime_filter: bool = True,
) -> dict[str, Any]:
    """Apply the current dashboard BUY formula to older candles.

    This is intentionally tied to the visualization formula above, not the live
    bot precision gate. A BUY marker becomes a long entry on the next candle
    open; TP/SL is then tested against future high/low.
    """
    if len(candles) < 80:
        return {"error": "not enough candles", "trades": [], "summary": {}}

    analysis = build_chart_analysis(candles, marker_limit=None)
    buy_markers = [m for m in analysis["markers"] if m.get("kind") == "buy" and m.get("confidence", 0) >= min_confidence]
    index_by_time = {c.time: i for i, c in enumerate(candles)}

    # Match the current optimized 5m risk profile when possible.
    sl_mult = 2.5
    tp_mult = 3.0 if symbol.lower() == "btcusdt" and interval == "5m" else 5.0

    ind = compute_indicators(candles)
    trades: list[dict[str, Any]] = []
    in_trade_until = -1

    for marker in buy_markers:
        signal_idx = index_by_time.get(int(marker["time"]))
        if signal_idx is None or signal_idx + 1 >= len(candles):
            continue
        if signal_idx <= in_trade_until:
            continue
        atr = ind.atr14[signal_idx]
        if atr is None or atr <= 0:
            continue
        regime_window = candles[max(0, signal_idx - 499) : signal_idx + 1]
        regime = evaluate_market_regime(regime_window, "long", htf_bias=0)
        if use_regime_filter and not regime["allow"]:
            continue

        entry_idx = signal_idx + 1
        entry = candles[entry_idx].open
        qty = trade_size_usdt / entry
        sl = entry - atr * sl_mult
        tp = entry + atr * tp_mult
        exit_price = candles[min(entry_idx + max_hold_candles, len(candles) - 1)].close
        exit_idx = min(entry_idx + max_hold_candles, len(candles) - 1)
        reason = "TIME"

        for i in range(entry_idx, min(entry_idx + max_hold_candles + 1, len(candles))):
            sl_hit = candles[i].low <= sl
            tp_hit = candles[i].high >= tp
            if sl_hit and tp_hit:
                # Conservative: if both touched in the same candle, count SL first.
                exit_price = sl
                exit_idx = i
                reason = "SL"
                break
            if sl_hit:
                exit_price = sl
                exit_idx = i
                reason = "SL"
                break
            if tp_hit:
                exit_price = tp
                exit_idx = i
                reason = "TP"
                break

        gross = (exit_price - entry) * qty
        fees = (entry * qty + exit_price * qty) * fee_rate
        net = gross - fees
        trades.append({
            "signalTime": candles[signal_idx].time,
            "entryTime": candles[entry_idx].time,
            "exitTime": candles[exit_idx].time,
            "entry": entry,
            "exit": exit_price,
            "stopLoss": sl,
            "takeProfit": tp,
            "confidence": marker.get("confidence", 0),
            "regime": f"{regime.get('trend', '-')}/{regime.get('structure', '-')}",
            "reason": reason,
            "netPnl": net,
            "returnPct": (exit_price / entry - 1) * 100,
            "holdCandles": exit_idx - entry_idx,
            "outcome": "WIN" if net > 0 else "LOSS",
        })
        in_trade_until = exit_idx

    wins = [t for t in trades if t["netPnl"] > 0]
    losses = [t for t in trades if t["netPnl"] <= 0]
    gross_profit = sum(t["netPnl"] for t in wins)
    gross_loss = abs(sum(t["netPnl"] for t in losses))
    net_pnl = sum(t["netPnl"] for t in trades)
    summary = {
        "symbol": symbol.upper(),
        "interval": interval,
        "candles": len(candles),
        "signals": len(buy_markers),
        "trades": len(trades),
        "wins": len(wins),
        "losses": len(losses),
        "winRate": (len(wins) / len(trades) * 100) if trades else 0.0,
        "netPnl": net_pnl,
        "grossProfit": gross_profit,
        "grossLoss": gross_loss,
        "profitFactor": (gross_profit / gross_loss) if gross_loss > 0 else (999.0 if gross_profit > 0 else 0.0),
        "avgPnl": (net_pnl / len(trades)) if trades else 0.0,
        "tpMult": tp_mult,
        "slMult": sl_mult,
        "minConfidence": min_confidence,
        "maxHoldCandles": max_hold_candles,
        "useRegimeFilter": use_regime_filter,
    }
    return {"summary": summary, "trades": trades[-100:]}
