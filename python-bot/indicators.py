"""Hand-rolled indicators (no pandas dependency).
Mirror of lib/indicators.ts so JS & Python produce identical scores."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Candle:
    time: int
    open: float
    high: float
    low: float
    close: float
    volume: float


@dataclass
class Indicators:
    ema9: list[float | None] = field(default_factory=list)
    ema21: list[float | None] = field(default_factory=list)
    ema55: list[float | None] = field(default_factory=list)
    rsi14: list[float | None] = field(default_factory=list)
    macd_line: list[float | None] = field(default_factory=list)
    macd_signal: list[float | None] = field(default_factory=list)
    macd_hist: list[float | None] = field(default_factory=list)
    bb_upper: list[float | None] = field(default_factory=list)
    bb_middle: list[float | None] = field(default_factory=list)
    bb_lower: list[float | None] = field(default_factory=list)
    atr14: list[float | None] = field(default_factory=list)


def ema(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if len(values) < period:
        return out
    k = 2 / (period + 1)
    # Seed with SMA over first `period` values
    seed = sum(values[:period]) / period
    out[period - 1] = seed
    for i in range(period, len(values)):
        prev = out[i - 1]
        assert prev is not None
        out[i] = values[i] * k + prev * (1 - k)
    return out


def rsi(closes: list[float], period: int = 14) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    if len(closes) <= period:
        return out
    gains = 0.0
    losses = 0.0
    for i in range(1, period + 1):
        d = closes[i] - closes[i - 1]
        gains += max(d, 0)
        losses += max(-d, 0)
    avg_gain = gains / period
    avg_loss = losses / period
    rs = avg_gain / avg_loss if avg_loss > 0 else 0
    out[period] = 100 - 100 / (1 + rs) if avg_loss > 0 else 100
    for i in range(period + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        g = max(d, 0)
        l = max(-d, 0)
        avg_gain = (avg_gain * (period - 1) + g) / period
        avg_loss = (avg_loss * (period - 1) + l) / period
        rs = avg_gain / avg_loss if avg_loss > 0 else 0
        out[i] = 100 - 100 / (1 + rs) if avg_loss > 0 else 100
    return out


def macd(closes: list[float]) -> tuple[list[float | None], list[float | None], list[float | None]]:
    e12 = ema(closes, 12)
    e26 = ema(closes, 26)
    line: list[float | None] = [
        (a - b) if a is not None and b is not None else None for a, b in zip(e12, e26)
    ]
    # signal = EMA9 of macd line where defined
    valid = [v for v in line if v is not None]
    sig_vals = ema(valid, 9) if len(valid) >= 9 else []
    signal: list[float | None] = [None] * len(closes)
    j = 0
    for i, v in enumerate(line):
        if v is None:
            continue
        if j < len(sig_vals):
            signal[i] = sig_vals[j]
            j += 1
    hist: list[float | None] = [
        (a - b) if a is not None and b is not None else None for a, b in zip(line, signal)
    ]
    return line, signal, hist


def bollinger(closes: list[float], period: int = 20, k: float = 2.0):
    upper: list[float | None] = [None] * len(closes)
    middle: list[float | None] = [None] * len(closes)
    lower: list[float | None] = [None] * len(closes)
    for i in range(period - 1, len(closes)):
        window = closes[i - period + 1 : i + 1]
        m = sum(window) / period
        var = sum((x - m) ** 2 for x in window) / period
        sd = var ** 0.5
        middle[i] = m
        upper[i] = m + k * sd
        lower[i] = m - k * sd
    return upper, middle, lower


def atr(candles: list[Candle], period: int = 14) -> list[float | None]:
    out: list[float | None] = [None] * len(candles)
    if len(candles) <= period:
        return out
    trs: list[float] = []
    for i in range(1, len(candles)):
        h = candles[i].high
        l = candles[i].low
        pc = candles[i - 1].close
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    # Wilder smoothing: first ATR = simple mean of first `period` TRs (i.e. up to candle index `period`)
    first = sum(trs[:period]) / period
    out[period] = first
    prev = first
    for i in range(period + 1, len(candles)):
        tr_i = trs[i - 1]
        prev = (prev * (period - 1) + tr_i) / period
        out[i] = prev
    return out


def compute_indicators(candles: list[Candle]) -> Indicators:
    closes = [c.close for c in candles]
    e9 = ema(closes, 9)
    e21 = ema(closes, 21)
    e55 = ema(closes, 55)
    rsi14 = rsi(closes, 14)
    line, signal, hist = macd(closes)
    bu, bm, bl = bollinger(closes, 20, 2.0)
    atr14 = atr(candles, 14)
    return Indicators(
        ema9=e9,
        ema21=e21,
        ema55=e55,
        rsi14=rsi14,
        macd_line=line,
        macd_signal=signal,
        macd_hist=hist,
        bb_upper=bu,
        bb_middle=bm,
        bb_lower=bl,
        atr14=atr14,
    )
