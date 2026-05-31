"""Trend-regime and liquidity-trap filters for live entries.

The goal is not to predict every candle. This module blocks trades when the
market is structurally unclear, too noisy, or showing common liquidity-sweep
patterns that often invalidate breakout/pullback entries.
"""
from __future__ import annotations

from typing import Literal

from indicators import Candle, ema

Direction = Literal["long", "short"]


def _sma(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    running = 0.0
    for i, value in enumerate(values):
        running += value
        if i >= period:
            running -= values[i - period]
        if i >= period - 1:
            out[i] = running / period
    return out


def _vwap(candles: list[Candle], lookback: int = 96) -> list[float | None]:
    out: list[float | None] = [None] * len(candles)
    for i in range(len(candles)):
        start = max(0, i - lookback + 1)
        pv = 0.0
        vol = 0.0
        for c in candles[start : i + 1]:
            typical = (c.high + c.low + c.close) / 3
            pv += typical * c.volume
            vol += c.volume
        out[i] = pv / vol if vol > 0 else None
    return out


def _adx_di(candles: list[Candle], period: int = 14) -> tuple[list[float | None], list[float | None], list[float | None]]:
    adx: list[float | None] = [None] * len(candles)
    plus_di_out: list[float | None] = [None] * len(candles)
    minus_di_out: list[float | None] = [None] * len(candles)
    if len(candles) <= period * 2:
        return adx, plus_di_out, minus_di_out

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
        idx = i + 1
        plus_di_out[idx] = plus_di
        minus_di_out[idx] = minus_di
        denom = plus_di + minus_di
        dx_values[idx] = 100 * abs(plus_di - minus_di) / denom if denom else 0.0

    valid_dx = [v for v in dx_values if v is not None]
    if len(valid_dx) < period:
        return adx, plus_di_out, minus_di_out
    first_idx = next(i for i, v in enumerate(dx_values) if v is not None) + period - 1
    prev_adx = sum(valid_dx[:period]) / period
    adx[first_idx] = prev_adx
    for i in range(first_idx + 1, len(candles)):
        dx = dx_values[i]
        if dx is None:
            continue
        prev_adx = ((prev_adx * (period - 1)) + dx) / period
        adx[i] = prev_adx
    return adx, plus_di_out, minus_di_out


def _swings(candles: list[Candle], left_right: int = 3, lookback: int = 90) -> tuple[list[tuple[int, float]], list[tuple[int, float]]]:
    highs: list[tuple[int, float]] = []
    lows: list[tuple[int, float]] = []
    start = max(left_right, len(candles) - lookback)
    end = len(candles) - left_right
    for i in range(start, end):
        window = candles[i - left_right : i + left_right + 1]
        if candles[i].high == max(c.high for c in window):
            highs.append((i, candles[i].high))
        if candles[i].low == min(c.low for c in window):
            lows.append((i, candles[i].low))
    return highs, lows


def _fib_context(candles: list[Candle], direction: Direction, lookback: int = 120) -> dict:
    """Return current price position inside the latest swing leg.

    For long entries, we look for a recent impulse from swing low -> swing high
    and prefer price pulling back into 38.2%-78.6%, strongest near 50%-61.8%.
    For shorts the calculation mirrors high -> low.
    """
    if len(candles) < 40:
        return {"ok": False, "reason": "not enough candles"}
    window_start = max(0, len(candles) - lookback)
    window = candles[window_start:]
    price = candles[-1].close

    if direction == "long":
        high_offset, high_candle = max(enumerate(window), key=lambda item: item[1].high)
        if high_offset <= 5:
            return {"ok": False, "reason": "swing high too early"}
        prior = window[: high_offset + 1]
        low_offset, low_candle = min(enumerate(prior), key=lambda item: item[1].low)
        low = low_candle.low
        high = high_candle.high
        rng = high - low
        if rng <= 0:
            return {"ok": False, "reason": "invalid fib range"}
        retrace = (high - price) / rng
        fib382 = high - rng * 0.382
        fib500 = high - rng * 0.500
        fib618 = high - rng * 0.618
        fib786 = high - rng * 0.786
        in_zone = 0.382 <= retrace <= 0.786
        golden = 0.500 <= retrace <= 0.618
        reclaim = price > fib618 and candles[-2].close <= fib618 if len(candles) >= 2 else False
        return {
            "ok": bool(in_zone or reclaim),
            "direction": direction,
            "swing_low": low,
            "swing_high": high,
            "swing_low_time": low_candle.time,
            "swing_high_time": high_candle.time,
            "retrace": retrace,
            "fib382": fib382,
            "fib500": fib500,
            "fib618": fib618,
            "fib786": fib786,
            "in_zone": in_zone,
            "golden": golden,
            "reclaim": reclaim,
            "reason": "OK" if (in_zone or reclaim) else f"retrace {retrace:.3f} outside 0.382-0.786",
        }

    low_offset, low_candle = min(enumerate(window), key=lambda item: item[1].low)
    if low_offset <= 5:
        return {"ok": False, "reason": "swing low too early"}
    prior = window[: low_offset + 1]
    high_offset, high_candle = max(enumerate(prior), key=lambda item: item[1].high)
    high = high_candle.high
    low = low_candle.low
    rng = high - low
    if rng <= 0:
        return {"ok": False, "reason": "invalid fib range"}
    retrace = (price - low) / rng
    fib382 = low + rng * 0.382
    fib500 = low + rng * 0.500
    fib618 = low + rng * 0.618
    fib786 = low + rng * 0.786
    in_zone = 0.382 <= retrace <= 0.786
    golden = 0.500 <= retrace <= 0.618
    reclaim = price < fib618 and candles[-2].close >= fib618 if len(candles) >= 2 else False
    return {
        "ok": bool(in_zone or reclaim),
        "direction": direction,
        "swing_low": low,
        "swing_high": high,
        "swing_low_time": low_candle.time,
        "swing_high_time": high_candle.time,
        "retrace": retrace,
        "fib382": fib382,
        "fib500": fib500,
        "fib618": fib618,
        "fib786": fib786,
        "in_zone": in_zone,
        "golden": golden,
        "reclaim": reclaim,
        "reason": "OK" if (in_zone or reclaim) else f"retrace {retrace:.3f} outside 0.382-0.786",
    }


def _swing_fib_context(candles: list[Candle], direction: Direction, lookback: int = 180) -> dict:
    """Less strict Fibonacci context for drawing chart overlays.

    This uses the most recent confirmed swing pair so higher timeframes can
    still show useful Fib segments even when the absolute high/low is old.
    """
    if len(candles) < 40:
        return {"ok": False, "reason": "not enough candles"}
    highs, lows = _swings(candles, left_right=3, lookback=lookback)
    window_start = max(0, len(candles) - lookback)
    window = candles[window_start:]
    price = candles[-1].close

    if direction == "long":
        high_idx, high = highs[-1] if highs else max(
            ((window_start + i, c.high) for i, c in enumerate(window)),
            key=lambda item: item[1],
        )
        prior_lows = [(i, v) for i, v in lows if i < high_idx]
        if not prior_lows:
            prior_window = candles[window_start : high_idx + 1]
            if not prior_window:
                return {"ok": False, "reason": "no prior swing low"}
            low_rel, low_candle = min(enumerate(prior_window), key=lambda item: item[1].low)
            low_idx = window_start + low_rel
            low = low_candle.low
        else:
            low_idx, low = prior_lows[-1]
        rng = high - low
        if rng <= 0:
            return {"ok": False, "reason": "invalid fib range"}
        retrace = (high - price) / rng
        fib382 = high - rng * 0.382
        fib500 = high - rng * 0.500
        fib618 = high - rng * 0.618
        fib786 = high - rng * 0.786
        in_zone = 0.382 <= retrace <= 0.786
        golden = 0.500 <= retrace <= 0.618
        reclaim = price > fib618 and candles[-2].close <= fib618 if len(candles) >= 2 else False
        return {
            "ok": bool(in_zone or reclaim),
            "direction": direction,
            "swing_low": low,
            "swing_high": high,
            "swing_low_time": candles[low_idx].time,
            "swing_high_time": candles[high_idx].time,
            "retrace": retrace,
            "fib382": fib382,
            "fib500": fib500,
            "fib618": fib618,
            "fib786": fib786,
            "in_zone": in_zone,
            "golden": golden,
            "reclaim": reclaim,
            "reason": "OK" if (in_zone or reclaim) else f"retrace {retrace:.3f} outside 0.382-0.786",
        }

    low_idx, low = lows[-1] if lows else min(
        ((window_start + i, c.low) for i, c in enumerate(window)),
        key=lambda item: item[1],
    )
    prior_highs = [(i, v) for i, v in highs if i < low_idx]
    if not prior_highs:
        prior_window = candles[window_start : low_idx + 1]
        if not prior_window:
            return {"ok": False, "reason": "no prior swing high"}
        high_rel, high_candle = max(enumerate(prior_window), key=lambda item: item[1].high)
        high_idx = window_start + high_rel
        high = high_candle.high
    else:
        high_idx, high = prior_highs[-1]
    rng = high - low
    if rng <= 0:
        return {"ok": False, "reason": "invalid fib range"}
    retrace = (price - low) / rng
    fib382 = low + rng * 0.382
    fib500 = low + rng * 0.500
    fib618 = low + rng * 0.618
    fib786 = low + rng * 0.786
    in_zone = 0.382 <= retrace <= 0.786
    golden = 0.500 <= retrace <= 0.618
    reclaim = price < fib618 and candles[-2].close >= fib618 if len(candles) >= 2 else False
    return {
        "ok": bool(in_zone or reclaim),
        "direction": direction,
        "swing_low": low,
        "swing_high": high,
        "swing_low_time": candles[low_idx].time,
        "swing_high_time": candles[high_idx].time,
        "retrace": retrace,
        "fib382": fib382,
        "fib500": fib500,
        "fib618": fib618,
        "fib786": fib786,
        "in_zone": in_zone,
        "golden": golden,
        "reclaim": reclaim,
        "reason": "OK" if (in_zone or reclaim) else f"retrace {retrace:.3f} outside 0.382-0.786",
    }


def fibonacci_context(candles: list[Candle], direction: Direction, lookback: int = 120) -> dict:
    """Public Fibonacci context for entry scoring and UI diagnostics."""
    fib = _fib_context(candles, direction, lookback)
    if fib.get("fib382") is not None:
        return fib
    return _swing_fib_context(candles, direction, max(lookback, 180))


def _recent_sweep(candles: list[Candle], direction: Direction, lookback: int = 24) -> str | None:
    if len(candles) <= lookback + 1:
        return None
    c = candles[-1]
    prior = candles[-lookback - 1 : -1]
    recent_high = max(x.high for x in prior)
    recent_low = min(x.low for x in prior)
    body = abs(c.close - c.open)
    rng = max(c.high - c.low, 1e-9)
    upper_wick = c.high - max(c.open, c.close)
    lower_wick = min(c.open, c.close) - c.low

    if direction == "long":
        if c.high > recent_high and c.close < recent_high:
            return "sweep_high_rejection"
        if upper_wick / rng >= 0.45 and upper_wick > body * 1.8:
            return "large_upper_wick"
    else:
        if c.low < recent_low and c.close > recent_low:
            return "sweep_low_rejection"
        if lower_wick / rng >= 0.45 and lower_wick > body * 1.8:
            return "large_lower_wick"
    return None


def evaluate_market_regime(
    candles: list[Candle],
    direction: Direction,
    htf_bias: int = 0,
) -> dict:
    if len(candles) < 90:
        return {"allow": False, "reason": "not enough candles for regime filter", "checks": []}

    closes = [c.close for c in candles]
    volumes = [c.volume for c in candles]
    idx = len(candles) - 1
    c = candles[-1]
    ema21 = ema(closes, 21)
    ema55 = ema(closes, 55)
    ema200 = ema(closes, min(200, max(80, len(closes) // 2)))
    adx14, plus_di, minus_di = _adx_di(candles)
    vwap96 = _vwap(candles, 96)
    vol_sma20 = _sma(volumes, 20)
    highs, lows = _swings(candles)
    atr_proxy = sum(x.high - x.low for x in candles[-14:]) / 14
    atr_pct = atr_proxy / c.close if c.close else 0.0

    if any(v[idx] is None for v in (ema21, ema55, ema200, adx14, plus_di, minus_di, vwap96, vol_sma20)):
        return {"allow": False, "reason": "regime indicators not warm", "checks": []}

    assert ema21[idx] is not None and ema55[idx] is not None and ema200[idx] is not None
    assert adx14[idx] is not None and plus_di[idx] is not None and minus_di[idx] is not None
    assert vwap96[idx] is not None and vol_sma20[idx] is not None

    structure = "range"
    if len(highs) >= 2 and len(lows) >= 2:
        higher_high = highs[-1][1] > highs[-2][1]
        higher_low = lows[-1][1] > lows[-2][1]
        lower_high = highs[-1][1] < highs[-2][1]
        lower_low = lows[-1][1] < lows[-2][1]
        if higher_high and higher_low:
            structure = "bull"
        elif lower_high and lower_low:
            structure = "bear"

    ema_bull = c.close > ema200[idx] and ema21[idx] > ema55[idx]
    ema_bear = c.close < ema200[idx] and ema21[idx] < ema55[idx]
    trend = "bull" if ema_bull and structure != "bear" else "bear" if ema_bear and structure != "bull" else "range"
    trap = _recent_sweep(candles, direction)
    fib = _fib_context(candles, direction)

    if direction == "long":
        checks = [
            ("HTF không chống lệnh", htf_bias >= 0),
            ("EMA không bear", c.close > ema200[idx] or ema21[idx] > ema55[idx]),
            ("Structure không bear", structure != "bear"),
            ("ADX có lực", adx14[idx] >= 12),
            ("DI không lệch mạnh bear", plus_di[idx] >= minus_di[idx] * 0.65),
            ("Giá không quá xa VWAP", 0.990 <= c.close / vwap96[idx] <= 1.022),
            ("Volume đủ", c.volume >= vol_sma20[idx] * 0.55),
            ("ATR không cực đoan", 0.00030 <= atr_pct <= 0.0060),
            ("Không có sweep/wick chống long", trap is None),
            ("Fib pullback/reclaim", bool(fib.get("ok"))),
        ]
        hard_names = {"HTF không chống lệnh", "EMA không bear", "ADX có lực", "ATR không cực đoan", "Không có sweep/wick chống long", "Fib pullback/reclaim"}
    else:
        checks = [
            ("HTF không chống lệnh", htf_bias <= 0),
            ("EMA không bull", c.close < ema200[idx] or ema21[idx] < ema55[idx]),
            ("Structure không bull", structure != "bull"),
            ("ADX có lực", adx14[idx] >= 12),
            ("DI không lệch mạnh bull", minus_di[idx] >= plus_di[idx] * 0.65),
            ("Giá không quá xa VWAP", 0.978 <= c.close / vwap96[idx] <= 1.010),
            ("Volume đủ", c.volume >= vol_sma20[idx] * 0.55),
            ("ATR không cực đoan", 0.00030 <= atr_pct <= 0.0060),
            ("Không có sweep/wick chống short", trap is None),
            ("Fib pullback/reclaim", bool(fib.get("ok"))),
        ]
        hard_names = {"HTF không chống lệnh", "EMA không bull", "ADX có lực", "ATR không cực đoan", "Không có sweep/wick chống short", "Fib pullback/reclaim"}

    failed = [name for name, ok in checks if not ok]
    hard_failed = [name for name, ok in checks if name in hard_names and not ok]
    soft_ok = sum(1 for name, ok in checks if name not in hard_names and ok)
    allow = not hard_failed and soft_ok >= 1
    reason_parts = hard_failed or failed
    if fib.get("reason"):
        reason_parts = [
            f"Fib {fib['reason']}" if name == "Fib pullback/reclaim" else name
            for name in reason_parts
        ]
    return {
        "allow": allow,
        "reason": "OK" if allow else "; ".join(reason_parts[:3]),
        "trend": trend,
        "structure": structure,
        "trap": trap or "none",
        "adx": adx14[idx],
        "plus_di": plus_di[idx],
        "minus_di": minus_di[idx],
        "vwap": vwap96[idx],
        "atr_pct": atr_pct,
        "fib": fib,
        "soft_ok": soft_ok,
        "checks": [{"name": name, "ok": bool(ok)} for name, ok in checks],
    }
