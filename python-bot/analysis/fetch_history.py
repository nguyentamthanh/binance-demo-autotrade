"""Download Binance Futures public klines (mainnet, no auth) and cache CSV.

Usage:
    python -m analysis.fetch_history --months 6
"""
from __future__ import annotations

import argparse
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pandas as pd

BASE = "https://fapi.binance.com"   # mainnet has long history; public, no auth
DATA_DIR = Path(__file__).parent / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

INTERVALS = ["1m", "5m", "15m", "1h", "4h", "1d"]
SYMBOLS = ["BTCUSDT", "ETHUSDT"]

INTERVAL_MS = {
    "1m": 60_000,
    "5m": 300_000,
    "15m": 900_000,
    "1h": 3_600_000,
    "4h": 14_400_000,
    "1d": 86_400_000,
}


def fetch_window(client: httpx.Client, symbol: str, interval: str, start_ms: int, end_ms: int) -> list[list]:
    out: list[list] = []
    cursor = start_ms
    step_ms = INTERVAL_MS[interval] * 1500  # max 1500 candles per call
    while cursor < end_ms:
        params = {
            "symbol": symbol,
            "interval": interval,
            "startTime": cursor,
            "endTime": min(cursor + step_ms, end_ms),
            "limit": 1500,
        }
        r = client.get("/fapi/v1/klines", params=params, timeout=30.0)
        r.raise_for_status()
        batch = r.json()
        if not batch:
            cursor += step_ms
            continue
        out.extend(batch)
        last_open = int(batch[-1][0])
        cursor = last_open + INTERVAL_MS[interval]
        # gentle rate limit
        time.sleep(0.12)
    return out


def klines_to_df(raw: list[list]) -> pd.DataFrame:
    cols = [
        "open_time", "open", "high", "low", "close", "volume",
        "close_time", "qav", "trades", "tbv", "tqv", "ignore",
    ]
    df = pd.DataFrame(raw, columns=cols)
    for c in ["open", "high", "low", "close", "volume"]:
        df[c] = df[c].astype(float)
    df["open_time"] = pd.to_datetime(df["open_time"].astype("int64"), unit="ms", utc=True)
    df = df[["open_time", "open", "high", "low", "close", "volume"]]
    # de-dup just in case (paging overlap)
    df = df.drop_duplicates(subset="open_time").sort_values("open_time").reset_index(drop=True)
    return df


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--months", type=int, default=6)
    p.add_argument("--symbols", nargs="+", default=SYMBOLS)
    p.add_argument("--intervals", nargs="+", default=INTERVALS)
    p.add_argument("--force", action="store_true", help="Re-download even if cached")
    args = p.parse_args()

    end = datetime.now(tz=timezone.utc)
    start = end - timedelta(days=30 * args.months)
    start_ms = int(start.timestamp() * 1000)
    end_ms = int(end.timestamp() * 1000)

    print(f"Window: {start.isoformat()} → {end.isoformat()}")

    with httpx.Client(base_url=BASE) as client:
        for symbol in args.symbols:
            for interval in args.intervals:
                path = DATA_DIR / f"{symbol}_{interval}.csv"
                if path.exists() and not args.force:
                    print(f"SKIP {symbol} {interval} (cached: {path.name})")
                    continue
                print(f"FETCH {symbol} {interval} ...", end=" ", flush=True)
                t0 = time.time()
                raw = fetch_window(client, symbol, interval, start_ms, end_ms)
                df = klines_to_df(raw)
                df.to_csv(path, index=False)
                print(f"{len(df):,} rows in {time.time()-t0:.1f}s -> {path.name}")


if __name__ == "__main__":
    main()
