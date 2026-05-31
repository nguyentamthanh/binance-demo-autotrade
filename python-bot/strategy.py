"""Composite multi-indicator scoring + decision logic + HTF trend filter.
Mirror of analysis/engine.py semantics for live trading.
"""
from __future__ import annotations

import os
from typing import Literal

from indicators import Candle, Indicators, ema

# ---- Tunable parameters (loaded from .env, can be mutated at runtime by preset) ----
SCORE_THRESHOLD = int(os.environ.get("SCORE_THRESHOLD", "30"))
ATR_SL_MULT = float(os.environ.get("ATR_SL_MULT", "2.5"))
ATR_TP_MULT = float(os.environ.get("ATR_TP_MULT", "5.0"))
MIN_CANDLES = 60

HTF_INTERVAL = os.environ.get("HTF_INTERVAL", "4h")
HTF_METHOD = os.environ.get("HTF_METHOD", "ema200_close")  # ema200_close | ema_cross_50_200 | composite | none

# ---- Investment-style presets ----------------------------------------------
# Each preset bundles LTF interval, leverage, trade size, score threshold,
# ATR SL/TP multipliers, and HTF gate. Switching presets at runtime mutates
# the module constants above + restarts the WS kline stream in the bot.
PRESETS: dict[str, dict] = {
    "scalp_5m": {
        "label": "Scalp 5m precision / 15x — ít lệnh hơn, ưu tiên setup xác suất cao",
        "interval": "5m",
        "leverage": 15,
        "trade_size_usdt": 200.0,
        "score_threshold": 60,
        "atr_sl_mult": 2.5,
        "atr_tp_mult": 5.0,
        "htf_interval": "1h",
        "htf_method": "ema200_close",
    },
    "short_15m": {
        "label": "Ngắn hạn 15m / 20x — ít lệnh hơn, winrate cao hơn",
        "interval": "15m",
        "leverage": 20,
        "trade_size_usdt": 200.0,
        "score_threshold": 35,
        "atr_sl_mult": 1.2,
        "atr_tp_mult": 3.0,
        "htf_interval": "4h",
        "htf_method": "ema200_close",
    },
    "swing_1h": {
        "label": "Trung hạn 1h / 5x — swing 4-12h, cấu hình backtest winner",
        "interval": "1h",
        "leverage": 5,
        "trade_size_usdt": 200.0,
        "score_threshold": 30,
        "atr_sl_mult": 2.5,
        "atr_tp_mult": 5.0,
        "htf_interval": "4h",
        "htf_method": "ema200_close",
    },
}


def apply_preset(name: str) -> dict:
    """Mutate module-level params from a preset and return the bundle."""
    global SCORE_THRESHOLD, ATR_SL_MULT, ATR_TP_MULT, HTF_INTERVAL, HTF_METHOD
    if name not in PRESETS:
        raise KeyError(f"unknown preset: {name}")
    p = PRESETS[name]
    SCORE_THRESHOLD = p["score_threshold"]
    ATR_SL_MULT = p["atr_sl_mult"]
    ATR_TP_MULT = p["atr_tp_mult"]
    HTF_INTERVAL = p["htf_interval"]
    HTF_METHOD = p["htf_method"]
    return p

# Precision mode: only enter when historical conditions matched high win-rate
# setups. Enabled by default because the raw 5m composite strategy over-trades.
PRECISION_MODE = os.environ.get("PRECISION_MODE", "1") == "1"

PRECISION_RULES = {
    "btcusdt": [
        # BTCUSDT 5m, HTF=1h/ema200_close, threshold=60, SL=2.5 ATR, TP=3.0 ATR.
        # bb=q1 + macd=q1 + UTC 00-05: 90.0% win over 20 labeled entries.
        {
            "_label": "BTC 5m precision: long only, BB pos 0.071-0.308, MACD hist -143.71 to -23.83, UTC 00-05",
            "interval": "5m",
            "directions": ["long"],
            "hour_range": (0, 5),
            "bb_pos_range": (0.07097, 0.307523),
            "macd_hist_range": (-143.710191, -23.834552),
            "require_htf_aligned": False,
        },
        # BTCUSDT 1h legacy precision profile.
        {
            "_label": "BTC 1h precision: ATR<0.50%, MACD [-39,+26], EMA55 dist 0.60-1.04%",
            "interval": "1h",
            "directions": ["long", "short"],
            "atr_pct_max": 0.00497,
            "macd_hist_range": (-39.23, 25.69),
            "ema55_dist_range": (0.0060, 0.0104),
            "require_htf_aligned": True,
        },
    ],
    "ethusdt": [
        # ETHUSDT 5m, HTF=1h/ema200_close, threshold=60, SL=2.5 ATR, TP=5.0 ATR.
        # macd=q1 + ema=q4 + UTC 00-05: 82.1% win over 28 labeled entries.
        {
            "_label": "ETH 5m precision: long only, MACD hist -6.54 to -1.30, EMA55 dist 0.438-1.857%, UTC 00-05",
            "interval": "5m",
            "directions": ["long"],
            "hour_range": (0, 5),
            "macd_hist_range": (-6.540699, -1.297997),
            "ema55_dist_range": (0.004375, 0.018569),
            "require_htf_aligned": False,
        },
        # ETHUSDT 1h legacy precision profile.
        {
            "_label": "ETH 1h precision: HTF bull, ATR<0.645%, BB pos 0.526-0.696",
            "interval": "1h",
            "directions": ["long", "short"],
            "atr_pct_max": 0.00645,
            "bb_pos_range": (0.526, 0.696),
            "require_htf_aligned": True,
        },
    ],
}

PRECISION_RISK_OVERRIDES: dict[tuple[str, str], tuple[float, float]] = {
    # Match the mined 5m precision profiles.
    ("btcusdt", "5m"): (2.5, 3.0),
    ("ethusdt", "5m"): (2.5, 5.0),
}


def _precision_rule(symbol: str, interval: str | None = None) -> dict | None:
    rules = PRECISION_RULES.get(symbol.lower())
    if not rules:
        return None
    if interval:
        for rule in rules:
            if rule.get("interval") == interval:
                return rule
    return rules[0]


def precision_diagnostic(
    symbol: str,
    direction: Literal["long", "short"],
    htf_bias: int,
    atr_pct: float,
    bb_pos: float,
    macd_hist: float,
    ema55_dist: float,
    interval: str | None = None,
    utc_hour: int | None = None,
) -> list[dict]:
    """Return a list of {check, value, range, pass} entries for UI display."""
    rule = _precision_rule(symbol, interval)
    out: list[dict] = []
    if not rule:
        out.append({"check": "rule", "value": "(none for symbol)", "range": "—", "pass": True})
        return out
    if (dirs := rule.get("directions")) is not None:
        out.append({"check": "direction", "value": direction.upper(),
                    "range": "/".join(d.upper() for d in dirs), "pass": direction in dirs})
    if rule.get("require_htf_aligned"):
        ok = (direction == "long" and htf_bias > 0) or (direction == "short" and htf_bias < 0)
        label = {1: "BULL", -1: "BEAR", 0: "FLAT"}[htf_bias]
        need = "BULL" if direction == "long" else "BEAR"
        out.append({"check": "HTF aligned", "value": label, "range": need, "pass": ok})
    if (rng := rule.get("hour_range")) is not None:
        h = -1 if utc_hour is None else utc_hour
        out.append({"check": "UTC hour", "value": str(h) if h >= 0 else "—",
                    "range": f"{rng[0]:02d}-{rng[1]:02d}", "pass": h >= rng[0] and h <= rng[1]})
    if (m := rule.get("atr_pct_max")) is not None:
        out.append({"check": "ATR%", "value": f"{atr_pct*100:.3f}%",
                    "range": f"≤ {m*100:.2f}%", "pass": atr_pct <= m})
    if (rng := rule.get("atr_pct_range")) is not None:
        out.append({"check": "ATR%", "value": f"{atr_pct*100:.3f}%",
                    "range": f"[{rng[0]*100:.3f}%, {rng[1]*100:.3f}%]",
                    "pass": rng[0] <= atr_pct <= rng[1]})
    if (rng := rule.get("macd_hist_range")) is not None:
        out.append({"check": "MACD hist", "value": f"{macd_hist:.2f}",
                    "range": f"[{rng[0]}, {rng[1]}]",
                    "pass": rng[0] <= macd_hist <= rng[1]})
    if (rng := rule.get("ema55_dist_range")) is not None:
        out.append({"check": "EMA55 dist", "value": f"{ema55_dist*100:.3f}%",
                    "range": f"[{rng[0]*100:.2f}%, {rng[1]*100:.2f}%]",
                    "pass": rng[0] <= ema55_dist <= rng[1]})
    if (rng := rule.get("bb_pos_range")) is not None:
        out.append({"check": "BB pos", "value": f"{bb_pos:.3f}",
                    "range": f"[{rng[0]}, {rng[1]}]",
                    "pass": rng[0] <= bb_pos <= rng[1]})
    return out


def passes_precision_gate(
    symbol: str,
    direction: Literal["long", "short"],
    htf_bias: int,
    atr_pct: float,
    bb_pos: float,
    macd_hist: float,
    ema55_dist: float,
    interval: str | None = None,
    utc_hour: int | None = None,
) -> tuple[bool, str]:
    """Hard gate after composite score has fired. Returns (allow, reason)."""
    rule = _precision_rule(symbol, interval)
    if not rule:
        return True, "no precision rule"
    if (dirs := rule.get("directions")) is not None and direction not in dirs:
        return False, f"direction {direction} not in precision profile"
    if rule.get("require_htf_aligned"):
        if direction == "long" and htf_bias <= 0:
            return False, "HTF not bullish"
        if direction == "short" and htf_bias >= 0:
            return False, "HTF not bearish"
    if (rng := rule.get("hour_range")) is not None:
        if utc_hour is None or not (rng[0] <= utc_hour <= rng[1]):
            return False, f"UTC hour {utc_hour} not in [{rng[0]}, {rng[1]}]"
    if (m := rule.get("atr_pct_max")) is not None and atr_pct > m:
        return False, f"ATR%={atr_pct:.4%} > {m:.2%}"
    if (rng := rule.get("atr_pct_range")) is not None and not (rng[0] <= atr_pct <= rng[1]):
        return False, f"ATR%={atr_pct:.4%} ∉ [{rng[0]:.4%}, {rng[1]:.4%}]"
    if (rng := rule.get("macd_hist_range")) is not None and not (rng[0] <= macd_hist <= rng[1]):
        return False, f"MACD hist {macd_hist:.2f} ∉ [{rng[0]}, {rng[1]}]"
    if (rng := rule.get("ema55_dist_range")) is not None and not (rng[0] <= ema55_dist <= rng[1]):
        return False, f"EMA55 dist {ema55_dist:.4f} ∉ [{rng[0]}, {rng[1]}]"
    if (rng := rule.get("bb_pos_range")) is not None and not (rng[0] <= bb_pos <= rng[1]):
        return False, f"BB pos {bb_pos:.3f} ∉ [{rng[0]}, {rng[1]}]"
    return True, "OK"


Direction = Literal["none", "long", "short"]


def composite_score_breakdown(candles: list[Candle], ind: Indicators) -> dict:
    """Return per-component contribution so the UI can show the formula."""
    n = len(candles) - 1
    if n < 55:
        return {"ema": 0, "rsi": 0, "macd": 0, "bb": 0, "total": 0}
    e9 = ind.ema9[n]; e21 = ind.ema21[n]; e55 = ind.ema55[n]
    r = ind.rsi14[n]
    hist = ind.macd_hist[n]
    hist_prev = ind.macd_hist[n - 1] if n > 0 else None
    bu = ind.bb_upper[n]; bl = ind.bb_lower[n]
    price = candles[n].close

    ema_p = rsi_p = macd_p = bb_p = 0
    if None not in (e9, e21, e55):
        if e9 > e21 > e55:   # type: ignore[operator]
            ema_p = 25
        elif e9 < e21 < e55: # type: ignore[operator]
            ema_p = -25
    if r is not None:
        if 40 < r < 65:
            rsi_p = 25
        elif r > 75 or r < 25:
            rsi_p = -25
    if hist is not None and hist_prev is not None:
        if hist > 0 and hist > hist_prev:
            macd_p = 25
        elif hist < 0 and hist < hist_prev:
            macd_p = -25
    if bu is not None and bl is not None and bu != bl:
        pos = (price - bl) / (bu - bl)
        if pos < 0.35:
            bb_p = 25
        elif pos > 0.75:
            bb_p = -25
    return {"ema": ema_p, "rsi": rsi_p, "macd": macd_p, "bb": bb_p,
            "total": ema_p + rsi_p + macd_p + bb_p}


def composite_score(candles: list[Candle], ind: Indicators) -> int:
    n = len(candles) - 1
    if n < 55:
        return 0
    e9 = ind.ema9[n]
    e21 = ind.ema21[n]
    e55 = ind.ema55[n]
    r = ind.rsi14[n]
    hist = ind.macd_hist[n]
    hist_prev = ind.macd_hist[n - 1] if n > 0 else None
    bu = ind.bb_upper[n]
    bl = ind.bb_lower[n]
    price = candles[n].close
    if None in (e9, e21, e55, r, hist, bu, bl):
        return 0

    score = 0
    if e9 > e21 > e55:           # type: ignore[operator]
        score += 25
    elif e9 < e21 < e55:         # type: ignore[operator]
        score -= 25
    assert r is not None
    if 40 < r < 65:
        score += 25
    elif r > 75 or r < 25:
        score -= 25
    if hist is not None and hist_prev is not None:
        if hist > 0 and hist > hist_prev:
            score += 25
        elif hist < 0 and hist < hist_prev:
            score -= 25
    assert bu is not None and bl is not None
    rng = bu - bl
    if rng > 0:
        pos = (price - bl) / rng
        if pos < 0.35:
            score += 25
        elif pos > 0.75:
            score -= 25
    return score


def compute_htf_bias(htf_closes: list[float], method: str = HTF_METHOD) -> int:
    """Returns +1 bull / -1 bear / 0 neutral. Uses the last fully-closed HTF candle."""
    if method == "none" or len(htf_closes) < 5:
        return 0
    # Use the second-to-last (i.e. last *closed* bar) to avoid look-ahead within the bar
    closes = htf_closes[:-1] if len(htf_closes) > 1 else htf_closes
    if method == "ema200_close":
        e = ema(closes, min(200, max(50, len(closes) // 2)))
        last_close = closes[-1]
        last_ema = e[-1]
        if last_ema is None:
            return 0
        return 1 if last_close > last_ema else (-1 if last_close < last_ema else 0)
    if method == "ema_cross_50_200":
        period_long = min(200, max(50, len(closes) // 2))
        period_short = min(50, max(20, period_long // 4))
        e_s = ema(closes, period_short)
        e_l = ema(closes, period_long)
        if e_s[-1] is None or e_l[-1] is None:
            return 0
        return 1 if e_s[-1] > e_l[-1] else (-1 if e_s[-1] < e_l[-1] else 0)
    if method == "composite":
        # Cheap composite: EMA trend on HTF alone (avoid recomputing all 4 indicators)
        e21 = ema(closes, 21)
        e55 = ema(closes, 55)
        if e21[-1] is None or e55[-1] is None:
            return 0
        if e21[-1] > e55[-1]:
            return 1
        if e21[-1] < e55[-1]:
            return -1
        return 0
    return 0


def decide_action(
    score: int,
    direction: Direction,
    cooldown: int,
    htf_bias: int = 0,
) -> dict:
    """HTF gate: only allow entries that match HTF bias. Exits unaffected."""
    if cooldown > 0:
        return {"type": "hold"}
    if direction == "long" and score < 0:
        return {"type": "close", "reason": f"Score flipped ({score})"}
    if direction == "short" and score > 0:
        return {"type": "close", "reason": f"Score flipped ({score})"}
    if direction == "none":
        if score >= SCORE_THRESHOLD and htf_bias >= 0:
            return {"type": "open", "direction": "long", "reason": f"+{score} (HTF {htf_bias:+d})"}
        if score <= -SCORE_THRESHOLD and htf_bias <= 0:
            return {"type": "open", "direction": "short", "reason": f"{score} (HTF {htf_bias:+d})"}
    return {"type": "hold"}


def atr_risk_levels(
    entry: float,
    atr_val: float,
    direction: Literal["long", "short"],
    symbol: str | None = None,
    interval: str | None = None,
) -> tuple[float, float]:
    sl_mult, tp_mult = ATR_SL_MULT, ATR_TP_MULT
    if PRECISION_MODE and symbol and interval:
        sl_mult, tp_mult = PRECISION_RISK_OVERRIDES.get(
            (symbol.lower(), interval),
            (sl_mult, tp_mult),
        )
    if direction == "long":
        return entry - atr_val * sl_mult, entry + atr_val * tp_mult
    return entry + atr_val * sl_mult, entry - atr_val * tp_mult


def entry_formula(symbol: str, interval: str) -> dict:
    sl_mult, tp_mult = PRECISION_RISK_OVERRIDES.get(
        (symbol.lower(), interval),
        (ATR_SL_MULT, ATR_TP_MULT),
    )
    rule = _precision_rule(symbol, interval) or {}
    precision_checks: list[str] = []
    if dirs := rule.get("directions"):
        precision_checks.append("Direction in " + "/".join(str(d).upper() for d in dirs))
    if rng := rule.get("hour_range"):
        precision_checks.append(f"UTC hour {rng[0]:02d}-{rng[1]:02d}")
    if rng := rule.get("bb_pos_range"):
        precision_checks.append(f"BB position {rng[0]:.3f}-{rng[1]:.3f}")
    if rng := rule.get("macd_hist_range"):
        precision_checks.append(f"MACD histogram {rng[0]:.2f} to {rng[1]:.2f}")
    if rng := rule.get("ema55_dist_range"):
        precision_checks.append(f"EMA55 distance {rng[0] * 100:.3f}% to {rng[1] * 100:.3f}%")
    if rng := rule.get("atr_pct_range"):
        precision_checks.append(f"ATR% {rng[0] * 100:.3f}% to {rng[1] * 100:.3f}%")
    if m := rule.get("atr_pct_max"):
        precision_checks.append(f"ATR% <= {m * 100:.3f}%")
    if rule.get("require_htf_aligned"):
        precision_checks.append("HTF aligned with entry direction")

    return {
        "title": "Live entry formula",
        "core": [
            f"Composite score >= +{SCORE_THRESHOLD} for LONG or <= -{SCORE_THRESHOLD} for SHORT",
            "No open position and cooldown is 0",
            "HTF gate must not oppose direction",
            "Precision gate must pass",
            "Regime anti-fakeout gate must pass",
        ],
        "precision_label": rule.get("_label", "No precision rule"),
        "precision_checks": precision_checks,
        "regime_checks": [
            "HTF does not oppose the trade",
            "EMA trend is not against the trade",
            "ADX has enough force",
            "ATR is not extremely low/high",
            "No recent liquidity sweep or wick rejection against direction",
            "Price is in Fibonacci pullback zone 0.382-0.786 or reclaiming 0.618",
            "At least one soft confirmation from structure, DI, VWAP, or volume",
        ],
        "fibonacci": {
            "retracement_zone": "0.382 - 0.786",
            "golden_zone": "0.500 - 0.618",
            "rule": "Long: wait for pullback from swing high into fib zone, or close/reclaim above 0.618. Short mirrors the rule.",
        },
        "risk": {
            "stop_loss": f"Entry - ATR14 x {sl_mult}" if interval else f"ATR14 x {sl_mult}",
            "take_profit": f"Entry + ATR14 x {tp_mult}" if interval else f"ATR14 x {tp_mult}",
            "sl_mult": sl_mult,
            "tp_mult": tp_mult,
        },
    }
