"""FastAPI server: API-only backend for the Next.js dashboard."""
from __future__ import annotations

import asyncio
import csv
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s :: %(message)s",
    datefmt="%H:%M:%S",
)

from bot import TradingBot  # noqa: E402
from indicators import Candle  # noqa: E402
from chart_signals import backtest_chart_signals, build_chart_analysis  # noqa: E402


SYMBOL = os.environ.get("SYMBOL", "btcusdt").lower()
INTERVAL = os.environ.get("INTERVAL", "1m")
LEVERAGE = int(os.environ.get("LEVERAGE", "5"))
TRADE_SIZE = float(os.environ.get("TRADE_SIZE_USDT", "200"))
PRESET = os.environ.get("PRESET") or None  # e.g. "scalp_5m" | "short_15m" | "swing_1h"
CHART_INTERVALS = {"5m", "15m", "1h", "4h", "1d"}

_bot: TradingBot | None = None
_task: asyncio.Task | None = None
HERE = Path(__file__).parent


def _open_browser() -> None:
    import threading, time, webbrowser
    def _go():
        time.sleep(1.2)
        url = os.environ.get("FRONTEND_URL", "http://127.0.0.1:3000")
        print(f"\n  >>>  Opening UI: {url}  <<<\n", flush=True)
        try:
            webbrowser.open(url)
        except Exception:
            pass
    threading.Thread(target=_go, daemon=True).start()


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _bot, _task
    _bot = TradingBot(SYMBOL, INTERVAL, LEVERAGE, TRADE_SIZE, preset=PRESET)
    _task = asyncio.create_task(_bot.run())
    if os.environ.get("OPEN_BROWSER", "0") == "1":
        _open_browser()
    try:
        yield
    finally:
        if _bot:
            _bot.stop()
        if _task:
            _task.cancel()
            try:
                await _task
            except (asyncio.CancelledError, Exception):
                pass
        if _bot:
            await _bot.client.close()


app = FastAPI(lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:3000",
        "http://localhost:3000",
        "http://127.0.0.1:3001",
        "http://localhost:3001",
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


@app.get("/")
async def index():
    return {
        "ok": True,
        "service": "binance-demo-autotrade-bot",
        "mode": "api-only",
        "frontend": os.environ.get("FRONTEND_URL", "http://127.0.0.1:3000"),
        "endpoints": ["/health", "/api/status", "/api/chart-analysis", "/api/signal-backtest"],
    }


@app.get("/health")
async def health():
    return {"ok": True, "service": "binance-demo-autotrade-bot"}


@app.get("/api/status")
async def status():
    if not _bot:
        return JSONResponse({"error": "bot not ready"}, status_code=503)
    return _bot.snapshot()


@app.get("/api/chart-analysis")
async def chart_analysis(interval: str | None = None):
    if not _bot:
        return JSONResponse({"error": "bot not ready"}, status_code=503)
    try:
        chart_interval = interval or _bot.interval
        if chart_interval not in CHART_INTERVALS:
            return JSONResponse({"error": f"invalid interval: {chart_interval}"}, status_code=400)
        if chart_interval == _bot.interval:
            candles = list(_bot.candles)
        else:
            raw = await _bot.client.klines(_bot.symbol, chart_interval, limit=500)
            candles = [
                Candle(
                    time=int(k[0]) // 1000,
                    open=float(k[1]),
                    high=float(k[2]),
                    low=float(k[3]),
                    close=float(k[4]),
                    volume=float(k[5]),
                )
                for k in raw
            ]
        out = await asyncio.to_thread(build_chart_analysis, candles)
        out["symbol"] = _bot.symbol.upper()
        out["interval"] = chart_interval
        return out
    except Exception as e:
        return JSONResponse({"error": f"chart analysis failed: {e}"}, status_code=500)


@app.get("/api/signal-backtest")
async def signal_backtest():
    if not _bot:
        return JSONResponse({"error": "bot not ready"}, status_code=503)
    symbol = _bot.symbol.upper()
    interval = _bot.interval
    data_path = HERE / "analysis" / "data" / f"{symbol}_{interval}.csv"
    try:
        candles: list[Candle] = []
        if data_path.exists():
            with data_path.open("r", newline="", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    candles.append(Candle(
                        time=int(datetime.fromisoformat(row["open_time"].replace("Z", "+00:00")).timestamp()),
                        open=float(row["open"]),
                        high=float(row["high"]),
                        low=float(row["low"]),
                        close=float(row["close"]),
                        volume=float(row["volume"]),
                    ))
        else:
            candles = list(_bot.candles)
        return await asyncio.to_thread(backtest_chart_signals, candles, symbol, interval)
    except Exception as e:
        return JSONResponse({"error": f"signal backtest failed: {e}"}, status_code=500)


@app.get("/api/presets")
async def presets():
    if not _bot:
        return JSONResponse({"error": "bot not ready"}, status_code=503)
    return {"current": _bot.preset, "presets": _bot.list_presets()}


@app.post("/api/reset-stats")
async def reset_stats():
    if not _bot:
        return JSONResponse({"error": "bot not ready"}, status_code=503)
    _bot.reset_trades()
    return {"ok": True}


@app.post("/api/preset")
async def set_preset(req: Request):
    if not _bot:
        return JSONResponse({"error": "bot not ready"}, status_code=503)
    try:
        body = await req.json()
    except Exception:
        body = {}
    name = (body or {}).get("preset")
    if not name:
        return JSONResponse({"error": "missing 'preset'"}, status_code=400)
    try:
        result = await _bot.switch_preset(name)
        return result
    except (KeyError, ValueError) as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except Exception as e:
        return JSONResponse({"error": f"switch failed: {e}"}, status_code=500)
