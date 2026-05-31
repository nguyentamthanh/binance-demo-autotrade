"""Precision-mining: find entry conditions with highest historical win rate.

For every candle where a signal would fire (score crosses threshold), simulate
the outcome (TP hit first vs SL hit first vs time-stop) over the next N candles
given a fixed ATR SL/TP. Then bucket features and surface rules with the
highest precision (win_rate) at acceptable sample size.

Usage:
    python -m analysis.precision_miner --symbol ETHUSDT --ltf 1h --htf 4h
"""
from __future__ import annotations

import argparse
import itertools
from pathlib import Path

import numpy as np
import pandas as pd

from analysis.engine import compute_features, compute_htf_bias, align_htf_to_ltf

DATA_DIR = Path(__file__).parent / "data"
OUT_DIR = Path(__file__).parent / "output"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# Parameters fixed by backtest winners
DEFAULT_THRESHOLD = 30
DEFAULT_SL_ATR = 2.5
DEFAULT_TP_ATR = 5.0
MAX_HOLD_CANDLES = 100   # time exit if neither SL nor TP hit


# ---- Outcome labeling -------------------------------------------------------

def label_entries(feat: pd.DataFrame, threshold: int, sl_mult: float, tp_mult: float,
                  htf_bias: np.ndarray | None = None) -> pd.DataFrame:
    """Walk forward from each signal and decide win/loss based on which level hits first."""
    df = feat.reset_index(drop=True)
    n = len(df)
    rows: list[dict] = []
    close = df["close"].values
    high = df["high"].values
    low = df["low"].values
    score = df["score"].values
    atr = df["atr14"].values
    rsi = df["rsi14"].values
    macd = df["macd_hist"].values
    bb_u = df["bb_upper"].values
    bb_l = df["bb_lower"].values
    ema55 = df["ema55"].values
    times = df["open_time"].values

    for i in range(60, n):
        if np.isnan(atr[i]) or atr[i] <= 0:
            continue
        s = int(score[i])
        if s >= threshold:
            direction = 1
        elif s <= -threshold:
            direction = -1
        else:
            continue
        # HTF gate: skip entries against HTF bias
        if htf_bias is not None:
            b = int(htf_bias[i])
            if direction == 1 and b < 0:
                continue
            if direction == -1 and b > 0:
                continue

        entry = close[i]
        if direction == 1:
            sl = entry - atr[i] * sl_mult
            tp = entry + atr[i] * tp_mult
        else:
            sl = entry + atr[i] * sl_mult
            tp = entry - atr[i] * tp_mult

        outcome = "time"
        exit_price = entry
        hold = MAX_HOLD_CANDLES
        for j in range(i + 1, min(i + 1 + MAX_HOLD_CANDLES, n)):
            sl_hit = (direction == 1 and low[j] <= sl) or (direction == -1 and high[j] >= sl)
            tp_hit = (direction == 1 and high[j] >= tp) or (direction == -1 and low[j] <= tp)
            if sl_hit and tp_hit:
                outcome = "loss"  # worst case
                exit_price = sl
                hold = j - i
                break
            if sl_hit:
                outcome = "loss"; exit_price = sl; hold = j - i; break
            if tp_hit:
                outcome = "win"; exit_price = tp; hold = j - i; break
        if outcome == "time":
            final = close[min(i + MAX_HOLD_CANDLES, n - 1)]
            pnl_sign = (final - entry) * direction
            outcome = "win" if pnl_sign > 0 else "loss"
            exit_price = final

        ret = (exit_price - entry) / entry * direction
        feat_row = {
            "time": pd.to_datetime(times[i], utc=True),
            "direction": "long" if direction == 1 else "short",
            "score": s,
            "rsi": rsi[i],
            "macd_hist": macd[i],
            "atr_pct": atr[i] / entry,
            "bb_pos": (entry - bb_l[i]) / (bb_u[i] - bb_l[i]) if bb_u[i] != bb_l[i] else 0.5,
            "ema55_dist": entry / ema55[i] - 1 if ema55[i] else 0.0,
            "htf_bias": int(htf_bias[i]) if htf_bias is not None else 0,
            "hour": pd.to_datetime(times[i], utc=True).hour,
            "outcome": outcome,
            "win": int(outcome == "win"),
            "ret": ret,
            "hold": hold,
        }
        rows.append(feat_row)
    return pd.DataFrame(rows)


# ---- Rule mining ------------------------------------------------------------

def _qbins(s: pd.Series, q: int = 4) -> pd.Series:
    """Quantile bins as labels q1..qN (handles duplicate edges)."""
    try:
        return pd.qcut(s, q=q, labels=[f"q{i+1}" for i in range(q)], duplicates="drop")
    except ValueError:
        return pd.cut(s, bins=q, labels=False, duplicates="drop").astype(str)


def mine_rules(labeled: pd.DataFrame, min_support: int = 15) -> pd.DataFrame:
    """Brute force across 1-, 2-, and 3-feature combinations of bucketed features."""
    if labeled.empty:
        return pd.DataFrame()
    df = labeled.copy()
    df["rsi_b"] = _qbins(df["rsi"].fillna(50), 4)
    df["atr_b"] = _qbins(df["atr_pct"].fillna(0), 4)
    df["bb_b"] = _qbins(df["bb_pos"].fillna(0.5), 4)
    df["macd_b"] = _qbins(df["macd_hist"].fillna(0), 4)
    df["ema_b"] = _qbins(df["ema55_dist"].fillna(0), 4)
    df["hour_b"] = pd.cut(df["hour"], bins=[-1, 5, 11, 17, 23],
                          labels=["00-05", "06-11", "12-17", "18-23"])
    df["htf_b"] = df["htf_bias"].map({1: "bull", -1: "bear", 0: "flat"}).fillna("flat")

    feats = ["direction", "htf_b", "rsi_b", "atr_b", "bb_b", "macd_b", "ema_b", "hour_b"]
    rules: list[dict] = []

    # Single features (baseline)
    for f in feats:
        for v, sub in df.groupby(f, observed=False):
            if len(sub) < min_support:
                continue
            wr = sub["win"].mean() * 100
            rules.append({
                "rule": f"{f}={v}",
                "size": 1,
                "n_trades": len(sub),
                "win_rate_pct": round(wr, 1),
                "avg_ret_pct": round(sub["ret"].mean() * 100, 3),
                "expectancy_pct": round(sub["ret"].mean() * 100, 3),
            })

    # 2-feature combos
    for f1, f2 in itertools.combinations(feats, 2):
        for (v1, v2), sub in df.groupby([f1, f2], observed=False):
            if len(sub) < min_support:
                continue
            wr = sub["win"].mean() * 100
            rules.append({
                "rule": f"{f1}={v1} AND {f2}={v2}",
                "size": 2,
                "n_trades": len(sub),
                "win_rate_pct": round(wr, 1),
                "avg_ret_pct": round(sub["ret"].mean() * 100, 3),
                "expectancy_pct": round(sub["ret"].mean() * 100, 3),
            })

    # 3-feature combos (more selective — increase min_support to avoid noise)
    for f1, f2, f3 in itertools.combinations(feats, 3):
        for (v1, v2, v3), sub in df.groupby([f1, f2, f3], observed=False):
            if len(sub) < max(min_support, 10):
                continue
            wr = sub["win"].mean() * 100
            rules.append({
                "rule": f"{f1}={v1} AND {f2}={v2} AND {f3}={v3}",
                "size": 3,
                "n_trades": len(sub),
                "win_rate_pct": round(wr, 1),
                "avg_ret_pct": round(sub["ret"].mean() * 100, 3),
                "expectancy_pct": round(sub["ret"].mean() * 100, 3),
            })

    out = pd.DataFrame(rules)
    if out.empty:
        return out
    # Composite quality: precision × log support
    out["score"] = out["win_rate_pct"] * np.log(out["n_trades"] + 1)
    return out.sort_values(["win_rate_pct", "n_trades"], ascending=[False, False]).reset_index(drop=True)


# ---- Bucket edges for actionable formula ------------------------------------

def describe_bins(labeled: pd.DataFrame) -> dict[str, list[tuple[str, float, float]]]:
    """Return concrete numeric ranges for each feature bin so users can implement the rule."""
    edges: dict[str, list[tuple[str, float, float]]] = {}
    for col, label in [
        ("rsi", "rsi"),
        ("atr_pct", "atr_pct"),
        ("bb_pos", "bb_pos"),
        ("macd_hist", "macd_hist"),
        ("ema55_dist", "ema55_dist"),
    ]:
        try:
            q = pd.qcut(labeled[col].dropna(), q=4, retbins=True, duplicates="drop")
            bins = q[1]
            edges[label] = [
                (f"q{i+1}", round(float(bins[i]), 6), round(float(bins[i + 1]), 6))
                for i in range(len(bins) - 1)
            ]
        except Exception:
            edges[label] = []
    return edges


# ---- Main -------------------------------------------------------------------

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="ETHUSDT")
    ap.add_argument("--ltf", default="1h")
    ap.add_argument("--htf", default="4h")
    ap.add_argument("--htf-method", default="ema_cross_50_200",
                    choices=["ema_cross_50_200", "ema200_close", "composite", "none"])
    ap.add_argument("--threshold", type=int, default=DEFAULT_THRESHOLD)
    ap.add_argument("--sl-mult", type=float, default=DEFAULT_SL_ATR)
    ap.add_argument("--tp-mult", type=float, default=DEFAULT_TP_ATR)
    ap.add_argument("--min-support", type=int, default=15)
    ap.add_argument("--top", type=int, default=25)
    args = ap.parse_args()

    ltf_path = DATA_DIR / f"{args.symbol}_{args.ltf}.csv"
    htf_path = DATA_DIR / f"{args.symbol}_{args.htf}.csv"
    if not ltf_path.exists() or not htf_path.exists():
        raise SystemExit(f"Missing data: {ltf_path.name} / {htf_path.name}")

    ltf = compute_features(pd.read_csv(ltf_path, parse_dates=["open_time"]))
    htf = compute_features(pd.read_csv(htf_path, parse_dates=["open_time"]))

    if args.htf_method != "none":
        bias = compute_htf_bias(htf, args.htf_method)
        aligned = align_htf_to_ltf(ltf["open_time"], bias)
    else:
        aligned = None

    print(f"Mining {args.symbol} {args.ltf} (HTF={args.htf}/{args.htf_method}) "
          f"thr={args.threshold} SL×{args.sl_mult} TP×{args.tp_mult}")

    labeled = label_entries(ltf, args.threshold, args.sl_mult, args.tp_mult, aligned)
    if labeled.empty:
        print("No signals found. Try lowering --threshold.")
        return

    base_wr = labeled["win"].mean() * 100
    print(f"\nBaseline: {len(labeled)} entries, win rate = {base_wr:.1f}%")
    print(f"  long:  {(labeled.direction == 'long').sum()} "
          f"({labeled[labeled.direction=='long'].win.mean()*100:.1f}% win)")
    print(f"  short: {(labeled.direction == 'short').sum()} "
          f"({labeled[labeled.direction=='short'].win.mean()*100:.1f}% win)")

    rules = mine_rules(labeled, min_support=args.min_support)
    csv_out = OUT_DIR / f"precision_{args.symbol}_{args.ltf}.csv"
    rules.to_csv(csv_out, index=False)
    print(f"\nAll rules → {csv_out}")

    # Top by win-rate at acceptable support
    top = rules[rules["n_trades"] >= args.min_support].head(args.top)
    print(f"\n=== TOP {args.top} rules (win rate ↓, n ≥ {args.min_support}) ===")
    print(top.to_string(index=False))

    # Distribution of win rates
    print(f"\nWin-rate distribution among rules with n≥{args.min_support}:")
    for q in [50, 75, 90, 95, 99]:
        v = rules[rules["n_trades"] >= args.min_support]["win_rate_pct"].quantile(q / 100)
        print(f"  {q}th pct: {v:.1f}%")

    # Concrete numeric edges for the bins so user can implement the rule
    edges = describe_bins(labeled)
    print("\n=== Bin edges (use these to translate rule labels → Python conditions) ===")
    for k, v in edges.items():
        if v:
            print(f"  {k:14s} " + "  ".join(f"{b}:[{lo}, {hi}]" for b, lo, hi in v))

    # Best single rule — print actionable formula
    if not top.empty:
        best = top.iloc[0]
        print("\n=== Best historical setup ===")
        print(f"  Rule: {best['rule']}")
        print(f"  Win rate: {best['win_rate_pct']}%  ({best['n_trades']} trades)")
        print(f"  Avg return per trade: {best['avg_ret_pct']}%")
        print("  → translate the bin labels into numeric conditions using the table above,")
        print("    then add the gate to strategy.decide_action().")


if __name__ == "__main__":
    main()
