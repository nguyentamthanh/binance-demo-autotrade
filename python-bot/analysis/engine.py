"""Vectorized indicators + backtest engine.

Strategy identical to live bot:
- Composite score: EMA trend(25) + RSI zone(25) + MACD hist momentum(25) + BB position(25)
- Open if |score| >= threshold; flip → close; ATR SL/TP; 1-candle cooldown
- Fees 0.04% taker per fill; slippage 2 bps on market, 5 bps on stop fills
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


# ----- Indicators (vectorized, match lib/indicators.ts) ---------------------

def _ema(s: pd.Series, period: int) -> pd.Series:
    # SMA-seeded EMA to match hand-rolled implementation
    sma = s.rolling(period).mean()
    seed_idx = period - 1
    out = pd.Series(np.nan, index=s.index, dtype="float64")
    if len(s) < period:
        return out
    out.iloc[seed_idx] = sma.iloc[seed_idx]
    k = 2 / (period + 1)
    vals = np.asarray(s.values, dtype="float64")
    out_vals = np.asarray(out.values, dtype="float64").copy()
    for i in range(period, len(s)):
        out_vals[i] = vals[i] * k + out_vals[i - 1] * (1 - k)
    return pd.Series(out_vals, index=s.index)


def _rsi(close: pd.Series, period: int = 14) -> pd.Series:
    diff = close.diff()
    gain = diff.clip(lower=0)
    loss = (-diff).clip(lower=0)
    # Wilder smoothing
    avg_gain = gain.ewm(alpha=1 / period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi = 100 - 100 / (1 + rs)
    # First `period` rows aren't reliable
    rsi.iloc[:period] = np.nan
    return rsi


def _macd(close: pd.Series):
    e12 = _ema(close, 12)
    e26 = _ema(close, 26)
    line = e12 - e26
    signal = _ema(line.dropna(), 9).reindex(close.index)
    hist = line - signal
    return line, signal, hist


def _bollinger(close: pd.Series, period: int = 20, k: float = 2.0):
    m = close.rolling(period).mean()
    sd = close.rolling(period).std(ddof=0)
    return m + k * sd, m, m - k * sd


def _atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    h, l, c = df["high"], df["low"], df["close"]
    tr = pd.concat(
        [h - l, (h - c.shift()).abs(), (l - c.shift()).abs()],
        axis=1,
    ).max(axis=1)
    # Wilder
    atr = tr.ewm(alpha=1 / period, adjust=False).mean()
    atr.iloc[:period] = np.nan
    return atr


def compute_features(df: pd.DataFrame) -> pd.DataFrame:
    """Return df with all indicators + composite-score components attached."""
    out = df.copy()
    c = out["close"]
    out["ema9"] = _ema(c, 9)
    out["ema21"] = _ema(c, 21)
    out["ema55"] = _ema(c, 55)
    out["rsi14"] = _rsi(c, 14)
    line, sig, hist = _macd(c)
    out["macd_line"] = line
    out["macd_signal"] = sig
    out["macd_hist"] = hist
    bu, bm, bl = _bollinger(c, 20, 2.0)
    out["bb_upper"] = bu
    out["bb_middle"] = bm
    out["bb_lower"] = bl
    out["atr14"] = _atr(out, 14)

    # Pre-compute score components (vectorized)
    ema_score = np.where(
        (out["ema9"] > out["ema21"]) & (out["ema21"] > out["ema55"]), 25,
        np.where((out["ema9"] < out["ema21"]) & (out["ema21"] < out["ema55"]), -25, 0),
    )
    rsi_score = np.where(
        (out["rsi14"] > 40) & (out["rsi14"] < 65), 25,
        np.where((out["rsi14"] > 75) | (out["rsi14"] < 25), -25, 0),
    )
    hist_prev = out["macd_hist"].shift(1)
    macd_score = np.where(
        (out["macd_hist"] > 0) & (out["macd_hist"] > hist_prev), 25,
        np.where((out["macd_hist"] < 0) & (out["macd_hist"] < hist_prev), -25, 0),
    )
    rng = out["bb_upper"] - out["bb_lower"]
    bb_pos = (out["close"] - out["bb_lower"]) / rng.replace(0, np.nan)
    bb_score = np.where(bb_pos < 0.35, 25, np.where(bb_pos > 0.75, -25, 0))

    out["score"] = ema_score + rsi_score + macd_score + bb_score
    # Invalid until all indicators warm
    out.loc[out["ema55"].isna() | out["rsi14"].isna() | out["macd_hist"].isna() | out["bb_upper"].isna(), "score"] = 0
    return out


# ----- Backtest --------------------------------------------------------------

@dataclass
class BacktestParams:
    score_threshold: int = 50
    atr_sl_mult: float = 1.5
    atr_tp_mult: float = 3.0
    fee_rate: float = 0.0004
    slippage_rate: float = 0.0002
    stop_slippage_rate: float = 0.0005
    cooldown_candles: int = 1
    starting_cash: float = 10_000.0
    trade_size_usdt: float = 200.0
    leverage: int = 5
    allow_short: bool = True


@dataclass
class BacktestResult:
    params: BacktestParams
    equity_curve: pd.Series
    trades: pd.DataFrame
    metrics: dict


def compute_htf_bias(htf_features: pd.DataFrame, method: str) -> pd.Series:
    """Return a series indexed by HTF open_time giving long-term directional bias.

    +1 = bullish (only longs allowed), -1 = bearish (only shorts), 0 = neutral.
    """
    if method == "none":
        return pd.Series(1, index=htf_features["open_time"])  # always allow both — we use sign elsewhere
    if method == "ema_cross_50_200":
        c = htf_features["close"]
        ema50 = _ema(c, 50)
        ema200 = _ema(c, 200)
        bias = np.where(ema50 > ema200, 1, np.where(ema50 < ema200, -1, 0))
        return pd.Series(bias, index=htf_features["open_time"], dtype="int8")
    if method == "composite":
        s = htf_features["score"]
        bias = np.where(s > 25, 1, np.where(s < -25, -1, 0))
        return pd.Series(bias, index=htf_features["open_time"], dtype="int8")
    if method == "ema200_close":
        c = htf_features["close"]
        ema200 = _ema(c, 200)
        bias = np.where(c > ema200, 1, np.where(c < ema200, -1, 0))
        return pd.Series(bias, index=htf_features["open_time"], dtype="int8")
    raise ValueError(f"Unknown HTF method: {method}")


def align_htf_to_ltf(ltf_times: pd.Series, htf_bias: pd.Series) -> np.ndarray:
    """For each LTF time, return the bias from the most-recent CLOSED HTF candle.
    Uses merge_asof for vectorized speed and avoids look-ahead bias by
    shifting HTF bias by one bar (bias for HTF bar t is known only after t closes)."""
    htf_df = pd.DataFrame({
        "htf_time": htf_bias.index,
        "bias": htf_bias.shift(1).values,  # avoid look-ahead
    }).dropna().reset_index(drop=True)
    ltf_df = pd.DataFrame({"ltf_time": pd.to_datetime(ltf_times.values, utc=True)})
    merged = pd.merge_asof(
        ltf_df.sort_values("ltf_time"),
        htf_df.sort_values("htf_time"),
        left_on="ltf_time",
        right_on="htf_time",
        direction="backward",
    )
    return merged["bias"].fillna(0).astype("int8").to_numpy()


def run_backtest(features: pd.DataFrame, p: BacktestParams, htf_bias_aligned: np.ndarray | None = None) -> BacktestResult:
    """Loop over closed candles. Identical semantics to the live bot.

    `htf_bias_aligned`: optional array same length as features. +1 → only longs,
    -1 → only shorts, 0 → no entries. Exits still happen on flip/SL/TP regardless.
    """
    df = features.reset_index(drop=True)
    n = len(df)
    if n < 60:
        return BacktestResult(p, pd.Series(dtype=float), pd.DataFrame(), {})

    cash = p.starting_cash
    direction = 0  # +1 long, -1 short, 0 flat
    qty = 0.0
    entry_price = 0.0
    margin_used = 0.0
    sl = tp = 0.0
    cooldown = 0
    peak_equity = cash

    equity_list = np.full(n, cash, dtype="float64")
    trades: list[dict] = []
    entry_idx: int | None = None

    close = df["close"].values
    high = df["high"].values
    low = df["low"].values
    score = df["score"].values
    atr = df["atr14"].values
    times = df["open_time"].values

    for i in range(n):
        c = close[i]
        # 1) Risk check FIRST using intracandle high/low (mimic stop-market fills)
        if direction != 0:
            sl_hit = (direction == 1 and low[i] <= sl) or (direction == -1 and high[i] >= sl)
            tp_hit = (direction == 1 and high[i] >= tp) or (direction == -1 and low[i] <= tp)
            if sl_hit or tp_hit:
                is_stop = sl_hit  # worst-case if both
                trigger = sl if is_stop else tp
                slip = p.stop_slippage_rate
                exit_side = -direction  # selling if long, buying if short
                fill = trigger * (1 - slip) if exit_side == -1 else trigger * (1 + slip)
                pnl = (fill - entry_price) * qty * direction - fill * qty * p.fee_rate
                cash += margin_used + pnl
                trades.append({
                    "entry_time": times[entry_idx] if entry_idx is not None else times[i],
                    "exit_time": times[i],
                    "direction": "long" if direction == 1 else "short",
                    "entry": entry_price, "exit": fill, "qty": qty,
                    "reason": "SL" if is_stop else "TP",
                    "pnl": pnl, "hold_candles": i - (entry_idx or i),
                })
                direction = 0; qty = 0.0; margin_used = 0.0
                cooldown = p.cooldown_candles

        # 2) Strategy decisions
        if cooldown > 0:
            cooldown -= 1
        else:
            s = int(score[i])
            if direction == 1 and s < 0:
                # close long
                slip = p.slippage_rate
                fill = c * (1 - slip)
                pnl = (fill - entry_price) * qty * direction - fill * qty * p.fee_rate
                cash += margin_used + pnl
                trades.append({
                    "entry_time": times[entry_idx] if entry_idx is not None else times[i],
                    "exit_time": times[i], "direction": "long",
                    "entry": entry_price, "exit": fill, "qty": qty,
                    "reason": f"Flip ({s})", "pnl": pnl,
                    "hold_candles": i - (entry_idx or i),
                })
                direction = 0; qty = 0.0; margin_used = 0.0; cooldown = p.cooldown_candles
            elif direction == -1 and s > 0:
                slip = p.slippage_rate
                fill = c * (1 + slip)
                pnl = (fill - entry_price) * qty * direction - fill * qty * p.fee_rate
                cash += margin_used + pnl
                trades.append({
                    "entry_time": times[entry_idx] if entry_idx is not None else times[i],
                    "exit_time": times[i], "direction": "short",
                    "entry": entry_price, "exit": fill, "qty": qty,
                    "reason": f"Flip ({s})", "pnl": pnl,
                    "hold_candles": i - (entry_idx or i),
                })
                direction = 0; qty = 0.0; margin_used = 0.0; cooldown = p.cooldown_candles
            elif direction == 0 and not np.isnan(atr[i]) and atr[i] > 0:
                # HTF gate
                htf_b = int(htf_bias_aligned[i]) if htf_bias_aligned is not None else 0
                allow_long = (htf_bias_aligned is None) or htf_b > 0
                allow_short = p.allow_short and ((htf_bias_aligned is None) or htf_b < 0)
                if s >= p.score_threshold and allow_long:
                    slip = p.slippage_rate
                    fill = c * (1 + slip)
                    q = p.trade_size_usdt / fill
                    fee = q * fill * p.fee_rate
                    margin = p.trade_size_usdt / p.leverage
                    if cash >= margin + fee:
                        cash -= margin + fee
                        direction = 1; qty = q; entry_price = fill; margin_used = margin
                        sl = fill - atr[i] * p.atr_sl_mult
                        tp = fill + atr[i] * p.atr_tp_mult
                        entry_idx = i
                elif s <= -p.score_threshold and allow_short:
                    slip = p.slippage_rate
                    fill = c * (1 - slip)
                    q = p.trade_size_usdt / fill
                    fee = q * fill * p.fee_rate
                    margin = p.trade_size_usdt / p.leverage
                    if cash >= margin + fee:
                        cash -= margin + fee
                        direction = -1; qty = q; entry_price = fill; margin_used = margin
                        sl = fill + atr[i] * p.atr_sl_mult
                        tp = fill - atr[i] * p.atr_tp_mult
                        entry_idx = i

        # 3) Mark-to-market equity
        if direction == 0:
            equity = cash
        else:
            pnl_open = (c - entry_price) * qty * direction
            equity = cash + margin_used + pnl_open
        peak_equity = max(peak_equity, equity)
        equity_list[i] = equity

    equity = pd.Series(equity_list, index=df["open_time"])
    trades_df = pd.DataFrame(trades)
    metrics = compute_metrics(equity, trades_df, p.starting_cash)
    return BacktestResult(p, equity, trades_df, metrics)


def compute_metrics(equity: pd.Series, trades: pd.DataFrame, starting_cash: float) -> dict:
    if len(equity) == 0:
        return {}
    rets = equity.pct_change().fillna(0)
    final = float(equity.iloc[-1])
    total_return = (final / starting_cash - 1) * 100
    running_max = equity.cummax()
    drawdown = (running_max - equity) / running_max
    max_dd = float(drawdown.max()) * 100 if len(drawdown) else 0.0
    # Annualize using observed candle spacing
    if len(equity) > 1:
        dt = (equity.index[-1] - equity.index[0]).total_seconds() / max(len(equity) - 1, 1)
        bars_per_year = (365 * 24 * 3600) / max(dt, 1)
    else:
        bars_per_year = 1
    std = rets.std()
    sharpe = (rets.mean() / std * np.sqrt(bars_per_year)) if std > 0 else 0.0
    n_trades = len(trades)
    wins = int((trades["pnl"] > 0).sum()) if n_trades else 0
    losses = int((trades["pnl"] <= 0).sum()) if n_trades else 0
    win_rate = (wins / n_trades * 100) if n_trades else 0.0
    gross_p = float(trades.loc[trades["pnl"] > 0, "pnl"].sum()) if n_trades else 0.0
    gross_l = float(-trades.loc[trades["pnl"] <= 0, "pnl"].sum()) if n_trades else 0.0
    pf = (gross_p / gross_l) if gross_l > 0 else (999.0 if gross_p > 0 else 0.0)
    avg_hold = float(trades["hold_candles"].mean()) if n_trades else 0.0
    return {
        "total_return_pct": round(total_return, 2),
        "max_drawdown_pct": round(max_dd, 2),
        "sharpe": round(sharpe, 3),
        "n_trades": n_trades,
        "win_rate_pct": round(win_rate, 1),
        "profit_factor": round(pf, 2),
        "avg_hold_candles": round(avg_hold, 1),
        "final_equity": round(final, 2),
        "wins": wins,
        "losses": losses,
    }
