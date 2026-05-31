"""Grid search over (symbol, interval, threshold, sl_mult, tp_mult).
Writes CSV ranked by Sharpe and equity-curve PNG of top 3.

Usage:
    python -m analysis.optimize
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

from analysis.engine import BacktestParams, compute_features, run_backtest

DATA_DIR = Path(__file__).parent / "data"
OUT_DIR = Path(__file__).parent / "output"
OUT_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_SYMBOLS = ["BTCUSDT", "ETHUSDT"]
DEFAULT_INTERVALS = ["1m", "5m", "15m", "1h"]
THRESHOLDS = [30, 40, 50, 60, 70]
SL_MULTS = [1.0, 1.5, 2.0, 2.5]
TP_MULTS = [2.0, 3.0, 4.0, 5.0]


def load_features(symbol: str, interval: str) -> pd.DataFrame | None:
    path = DATA_DIR / f"{symbol}_{interval}.csv"
    if not path.exists():
        print(f"!! missing {path.name} — run fetch_history first")
        return None
    df = pd.read_csv(path, parse_dates=["open_time"])
    return compute_features(df)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", nargs="+", default=DEFAULT_SYMBOLS)
    ap.add_argument("--intervals", nargs="+", default=DEFAULT_INTERVALS)
    ap.add_argument("--top", type=int, default=20)
    args = ap.parse_args()

    rows: list[dict] = []
    # Cache features + best result objects to plot later
    best_results: list[tuple[str, str, BacktestParams, pd.Series, dict]] = []

    for symbol in args.symbols:
        for interval in args.intervals:
            feats = load_features(symbol, interval)
            if feats is None or feats.empty:
                continue
            print(f"\n== {symbol} {interval}  ({len(feats):,} candles) ==")
            t0 = time.time()
            combos = list(itertools.product(THRESHOLDS, SL_MULTS, TP_MULTS))
            local_rows: list[dict] = []
            for thr, sl, tp in combos:
                params = BacktestParams(
                    score_threshold=thr,
                    atr_sl_mult=sl,
                    atr_tp_mult=tp,
                )
                res = run_backtest(feats, params)
                if not res.metrics:
                    continue
                row = {
                    "symbol": symbol,
                    "interval": interval,
                    "threshold": thr,
                    "sl_mult": sl,
                    "tp_mult": tp,
                    **res.metrics,
                }
                local_rows.append(row)
                rows.append(row)
            took = time.time() - t0
            # find best for this (symbol, interval) — rank by sharpe then return
            if local_rows:
                ldf = pd.DataFrame(local_rows).sort_values(
                    ["sharpe", "total_return_pct"], ascending=False
                )
                best = ldf.iloc[0]
                print(f"   {len(combos)} combos in {took:.1f}s · best: "
                      f"thr={int(best.threshold)} sl={best.sl_mult} tp={best.tp_mult} "
                      f"→ ret={best.total_return_pct:.2f}% dd={best.max_drawdown_pct:.2f}% "
                      f"sharpe={best.sharpe:.2f} trades={int(best.n_trades)}")
                # rerun to get equity curve for plotting
                best_params = BacktestParams(
                    score_threshold=int(best.threshold),
                    atr_sl_mult=float(best.sl_mult),
                    atr_tp_mult=float(best.tp_mult),
                )
                best_res = run_backtest(feats, best_params)
                best_results.append((symbol, interval, best_params, best_res.equity_curve, best_res.metrics))

    if not rows:
        print("No results — fetch data first")
        return

    df = pd.DataFrame(rows)
    df = df.sort_values(["sharpe", "total_return_pct"], ascending=False).reset_index(drop=True)
    out_csv = OUT_DIR / "results.csv"
    df.to_csv(out_csv, index=False)
    print(f"\nFull results → {out_csv}  ({len(df)} rows)")

    print(f"\n=== TOP {args.top} (across all symbol×interval) ===")
    top = df.head(args.top)
    print(top.to_string(index=False))

    # Plot equity curve of top-3 OVERALL
    top3 = df.head(3)
    fig, axes = plt.subplots(len(top3), 1, figsize=(11, 3.2 * len(top3)), sharex=False)
    if len(top3) == 1:
        axes = [axes]
    for ax, (_, r) in zip(axes, top3.iterrows()):
        feats = load_features(r["symbol"], r["interval"])
        if feats is None:
            continue
        params = BacktestParams(
            score_threshold=int(r["threshold"]),
            atr_sl_mult=float(r["sl_mult"]),
            atr_tp_mult=float(r["tp_mult"]),
        )
        res = run_backtest(feats, params)
        ax.plot(res.equity_curve.index, res.equity_curve.values, lw=1.2, color="#34d399")
        ax.axhline(10_000, color="#666", lw=0.6, ls="--")
        ax.set_title(
            f"{r['symbol']} {r['interval']} · thr={int(r['threshold'])} SL×{r['sl_mult']} TP×{r['tp_mult']} "
            f"· ret={r['total_return_pct']:.1f}% dd={r['max_drawdown_pct']:.1f}% "
            f"sharpe={r['sharpe']:.2f} trades={int(r['n_trades'])}",
            fontsize=10,
        )
        ax.grid(True, alpha=0.3)
        ax.set_ylabel("Equity (USDT)")
    plt.tight_layout()
    png = OUT_DIR / "top3_equity.png"
    plt.savefig(png, dpi=120)
    print(f"Equity plot → {png}")

    # Best per (symbol, interval) summary
    print("\n=== Best per (symbol, interval) ===")
    best_per = df.loc[df.groupby(["symbol", "interval"])["sharpe"].idxmax()].sort_values(
        "sharpe", ascending=False
    )
    print(best_per[
        ["symbol", "interval", "threshold", "sl_mult", "tp_mult",
         "total_return_pct", "max_drawdown_pct", "sharpe", "n_trades", "win_rate_pct", "profit_factor"]
    ].to_string(index=False))
    best_per.to_csv(OUT_DIR / "best_per_pair.csv", index=False)


if __name__ == "__main__":
    main()
