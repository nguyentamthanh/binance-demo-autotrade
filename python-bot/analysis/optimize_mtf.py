"""MTF grid search: HTF trend filter (4h/1d) + LTF entries (5m/15m).

Usage:
    python -m analysis.optimize_mtf
"""
from __future__ import annotations

import argparse
import itertools
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from analysis.engine import (
    BacktestParams,
    align_htf_to_ltf,
    compute_features,
    compute_htf_bias,
    run_backtest,
)

DATA_DIR = Path(__file__).parent / "data"
OUT_DIR = Path(__file__).parent / "output"
OUT_DIR.mkdir(parents=True, exist_ok=True)

SYMBOLS = ["BTCUSDT", "ETHUSDT"]
LTF_INTERVALS = ["5m", "15m"]
HTF_INTERVALS = ["4h", "1d"]
HTF_METHODS = ["ema_cross_50_200", "ema200_close", "composite"]
THRESHOLDS = [30, 40, 50, 60]
SL_MULTS = [1.5, 2.0, 2.5]
TP_MULTS = [2.0, 3.0, 4.0, 5.0]


def load_features(symbol: str, interval: str) -> pd.DataFrame | None:
    path = DATA_DIR / f"{symbol}_{interval}.csv"
    if not path.exists():
        print(f"!! missing {path.name}")
        return None
    df = pd.read_csv(path, parse_dates=["open_time"])
    return compute_features(df)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", nargs="+", default=SYMBOLS)
    ap.add_argument("--ltf", nargs="+", default=LTF_INTERVALS)
    ap.add_argument("--htf", nargs="+", default=HTF_INTERVALS)
    ap.add_argument("--methods", nargs="+", default=HTF_METHODS)
    ap.add_argument("--top", type=int, default=20)
    args = ap.parse_args()

    rows: list[dict] = []
    feat_cache: dict[tuple[str, str], pd.DataFrame] = {}

    def feats(symbol: str, interval: str):
        key = (symbol, interval)
        if key not in feat_cache:
            feat_cache[key] = load_features(symbol, interval)
        return feat_cache[key]

    total_combos = (
        len(args.symbols) * len(args.ltf) * len(args.htf) * len(args.methods)
        * len(THRESHOLDS) * len(SL_MULTS) * len(TP_MULTS)
    )
    print(f"Grid: {total_combos} combos")
    t_all = time.time()

    for symbol in args.symbols:
        for ltf in args.ltf:
            ltf_feat = feats(symbol, ltf)
            if ltf_feat is None or ltf_feat.empty:
                continue
            for htf in args.htf:
                htf_feat = feats(symbol, htf)
                if htf_feat is None or htf_feat.empty:
                    continue
                for method in args.methods:
                    bias = compute_htf_bias(htf_feat, method)
                    aligned = align_htf_to_ltf(ltf_feat["open_time"], bias)
                    print(f"== {symbol} LTF={ltf} HTF={htf}/{method}", flush=True)
                    t0 = time.time()
                    for thr, sl, tp in itertools.product(THRESHOLDS, SL_MULTS, TP_MULTS):
                        params = BacktestParams(
                            score_threshold=thr, atr_sl_mult=sl, atr_tp_mult=tp
                        )
                        res = run_backtest(ltf_feat, params, htf_bias_aligned=aligned)
                        if not res.metrics:
                            continue
                        rows.append({
                            "symbol": symbol,
                            "ltf": ltf,
                            "htf": htf,
                            "method": method,
                            "threshold": thr,
                            "sl_mult": sl,
                            "tp_mult": tp,
                            **res.metrics,
                        })
                    print(f"   {len(THRESHOLDS) * len(SL_MULTS) * len(TP_MULTS)} combos in {time.time()-t0:.1f}s")

    print(f"\nTotal {len(rows)} backtests in {time.time()-t_all:.1f}s")

    df = pd.DataFrame(rows).sort_values(
        ["sharpe", "total_return_pct"], ascending=False
    ).reset_index(drop=True)
    out_csv = OUT_DIR / "results_mtf.csv"
    df.to_csv(out_csv, index=False)
    print(f"Full → {out_csv}")

    # Filter: require ≥30 trades for statistical significance
    sig = df[df["n_trades"] >= 30].copy()
    if sig.empty:
        print("\nNo combos with ≥30 trades; falling back to full set")
        sig = df

    print(f"\n=== TOP {args.top} (n_trades ≥ 30) ===")
    cols = ["symbol", "ltf", "htf", "method", "threshold", "sl_mult", "tp_mult",
            "total_return_pct", "max_drawdown_pct", "sharpe", "n_trades",
            "win_rate_pct", "profit_factor"]
    print(sig[cols].head(args.top).to_string(index=False))

    # best per (symbol, ltf)
    print("\n=== Best per (symbol, LTF) — Sharpe rank ===")
    grp = sig.loc[sig.groupby(["symbol", "ltf"])["sharpe"].idxmax()]
    print(grp[cols].sort_values("sharpe", ascending=False).to_string(index=False))
    grp.to_csv(OUT_DIR / "best_per_ltf.csv", index=False)

    # Plot equity of top 3
    top3 = sig.head(3)
    if not top3.empty:
        fig, axes = plt.subplots(len(top3), 1, figsize=(11, 3.2 * len(top3)))
        if len(top3) == 1:
            axes = [axes]
        for ax, (_, r) in zip(axes, top3.iterrows()):
            ltf_feat = feats(r["symbol"], r["ltf"])
            htf_feat = feats(r["symbol"], r["htf"])
            bias = compute_htf_bias(htf_feat, r["method"])
            aligned = align_htf_to_ltf(ltf_feat["open_time"], bias)
            params = BacktestParams(
                score_threshold=int(r["threshold"]),
                atr_sl_mult=float(r["sl_mult"]),
                atr_tp_mult=float(r["tp_mult"]),
            )
            res = run_backtest(ltf_feat, params, htf_bias_aligned=aligned)
            ax.plot(res.equity_curve.index, res.equity_curve.values, lw=1.2, color="#34d399")
            ax.axhline(10_000, color="#666", lw=0.6, ls="--")
            ax.set_title(
                f"{r['symbol']} LTF={r['ltf']} HTF={r['htf']}/{r['method']} · "
                f"thr={int(r['threshold'])} SL×{r['sl_mult']} TP×{r['tp_mult']} · "
                f"ret={r['total_return_pct']:.2f}% dd={r['max_drawdown_pct']:.2f}% "
                f"sharpe={r['sharpe']:.2f} trades={int(r['n_trades'])}",
                fontsize=9,
            )
            ax.grid(True, alpha=0.3)
            ax.set_ylabel("Equity (USDT)")
        plt.tight_layout()
        png = OUT_DIR / "top3_mtf_equity.png"
        plt.savefig(png, dpi=120)
        print(f"\nEquity plot → {png}")


if __name__ == "__main__":
    main()
