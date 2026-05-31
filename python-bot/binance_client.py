"""Binance Futures Testnet REST client (signed) + symbol filter helpers."""
from __future__ import annotations

import hashlib
import hmac
import math
import os
import time
from decimal import Decimal
from typing import Any
from urllib.parse import urlencode

import httpx

FAPI_BASE = "https://testnet.binancefuture.com"
FSTREAM_BASE = "wss://stream.binancefuture.com"


class BinanceTestnet:
    def __init__(self) -> None:
        self.key = os.environ.get("BINANCE_TESTNET_KEY", "")
        self.secret = os.environ.get("BINANCE_TESTNET_SECRET", "")
        if not self.key or not self.secret:
            raise RuntimeError("Missing BINANCE_TESTNET_KEY / BINANCE_TESTNET_SECRET")
        self._client = httpx.AsyncClient(base_url=FAPI_BASE, timeout=15.0)
        self._time_offset_ms: int = 0
        self._last_sync: float = 0.0
        self._info_cache: dict[str, Any] | None = None
        self._info_cached_at: float = 0.0

    async def close(self) -> None:
        await self._client.aclose()

    # ---- time sync ----
    async def _sync_time(self) -> None:
        r = await self._client.get("/fapi/v1/time")
        r.raise_for_status()
        server_ms = int(r.json()["serverTime"])
        self._time_offset_ms = server_ms - int(time.time() * 1000)
        self._last_sync = time.time()

    async def _ensure_time(self) -> None:
        if time.time() - self._last_sync > 60:
            await self._sync_time()

    def _sign(self, params: dict[str, Any]) -> str:
        qs = urlencode(params)
        sig = hmac.new(self.secret.encode(), qs.encode(), hashlib.sha256).hexdigest()
        return f"{qs}&signature={sig}"

    async def _request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        signed: bool = False,
    ) -> Any:
        params = dict(params or {})
        headers = {}
        if signed:
            await self._ensure_time()
            params["timestamp"] = int(time.time() * 1000) + self._time_offset_ms - 500
            params["recvWindow"] = 5000
            qs = self._sign(params)
            headers["X-MBX-APIKEY"] = self.key
            url = f"{path}?{qs}"
            r = await self._client.request(method, url, headers=headers)
        else:
            r = await self._client.request(method, path, params=params)
        if r.status_code >= 400:
            raise RuntimeError(f"Binance {r.status_code}: {r.text}")
        return r.json()

    # ---- public ----
    async def klines(self, symbol: str, interval: str, limit: int = 100) -> list[list[Any]]:
        return await self._request(
            "GET", "/fapi/v1/klines", {"symbol": symbol.upper(), "interval": interval, "limit": limit}
        )

    async def exchange_info(self) -> dict[str, Any]:
        if self._info_cache and time.time() - self._info_cached_at < 3600:
            return self._info_cache
        self._info_cache = await self._request("GET", "/fapi/v1/exchangeInfo")
        self._info_cached_at = time.time()
        return self._info_cache

    async def symbol_info(self, symbol: str) -> dict[str, Any]:
        info = await self.exchange_info()
        s = next((x for x in info["symbols"] if x["symbol"] == symbol.upper()), None)
        if not s:
            raise RuntimeError(f"Symbol {symbol} not found")
        return s

    # ---- signed ----
    async def balance(self) -> list[dict[str, Any]]:
        return await self._request("GET", "/fapi/v2/balance", signed=True)

    async def position_risk(self, symbol: str) -> list[dict[str, Any]]:
        return await self._request(
            "GET", "/fapi/v2/positionRisk", {"symbol": symbol.upper()}, signed=True
        )

    async def set_leverage(self, symbol: str, leverage: int) -> dict[str, Any]:
        return await self._request(
            "POST", "/fapi/v1/leverage", {"symbol": symbol.upper(), "leverage": leverage}, signed=True
        )

    async def set_margin_type(self, symbol: str, margin_type: str = "ISOLATED") -> dict[str, Any]:
        """Switch symbol to ISOLATED / CROSSED. Binance returns code -4046 if already set."""
        return await self._request(
            "POST", "/fapi/v1/marginType",
            {"symbol": symbol.upper(), "marginType": margin_type}, signed=True,
        )

    async def new_order(self, **params: Any) -> dict[str, Any]:
        params["symbol"] = params["symbol"].upper()
        return await self._request("POST", "/fapi/v1/order", params, signed=True)

    async def cancel_all(self, symbol: str) -> dict[str, Any]:
        return await self._request(
            "DELETE", "/fapi/v1/allOpenOrders", {"symbol": symbol.upper()}, signed=True
        )

    async def open_orders(self, symbol: str) -> list[dict[str, Any]]:
        return await self._request(
            "GET", "/fapi/v1/openOrders", {"symbol": symbol.upper()}, signed=True
        )

    # ---- quantization ----
    @staticmethod
    def _decimals(step: float) -> int:
        s = f"{step:.12f}".rstrip("0")
        if "." not in s:
            return 0
        return len(s) - s.index(".") - 1

    @staticmethod
    def _floor_step(value: float, step: float) -> float:
        if step <= 0:
            return value
        # Use Decimal to avoid float drift
        v = Decimal(str(value))
        s = Decimal(str(step))
        return float((v // s) * s)

    async def quantize_qty(self, symbol: str, qty: float) -> tuple[float, str]:
        info = await self.symbol_info(symbol)
        lot = next((f for f in info["filters"] if f["filterType"] == "LOT_SIZE"), None)
        step = float(lot["stepSize"]) if lot else 10 ** (-int(info["quantityPrecision"]))
        q = self._floor_step(qty, step)
        d = self._decimals(step)
        return q, f"{q:.{d}f}"

    async def quantize_price(self, symbol: str, price: float) -> tuple[float, str]:
        info = await self.symbol_info(symbol)
        pf = next((f for f in info["filters"] if f["filterType"] == "PRICE_FILTER"), None)
        tick = float(pf["tickSize"]) if pf else 10 ** (-int(info["pricePrecision"]))
        p = self._floor_step(price, tick)
        d = self._decimals(tick)
        return p, f"{p:.{d}f}"


def ws_kline_url(symbol: str, interval: str) -> str:
    return f"{FSTREAM_BASE}/ws/{symbol.lower()}@kline_{interval}"
