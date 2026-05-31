import type { BotConfig, Interval, TradingSymbol } from "./types";

export const SYMBOLS: TradingSymbol[] = ["btcusdt", "ethusdt"];

export const SYMBOL_LABELS: Record<TradingSymbol, string> = {
  btcusdt: "BTCUSDT",
  ethusdt: "ETHUSDT",
};

export const INTERVALS: Interval[] = ["1m", "5m", "15m", "1h"];

export const INTERVAL_LABELS: Record<Interval, string> = {
  "1m": "1 min",
  "5m": "5 min",
  "15m": "15 min",
  "1h": "1 hour",
};

export const DEFAULT_CONFIG: BotConfig = {
  symbol: "btcusdt",
  interval: "5m",
  mode: "futures",
  leverage: 35,
  tradeSizeUsdt: 200,
  startingCash: 10_000,
};

// Continuous-scalp profile: 35x, 5-15m candles, net target ~15-20% on margin after fees.
// With 35x and taker fee 0.04% × 2 legs = 2.8% drag on margin, so a ~0.55% gross move
// nets ~16-18% ROE. ATR(14) on 5m BTC ≈ 0.15-0.35% → TP×2.5 ≈ 0.45-0.9% (15-30% ROE),
// SL×1.0 ≈ 0.15-0.35% (5-12% ROE risk) → R:R ≥ 2.5.
export const SCORE_THRESHOLD = 50;
export const MIN_CANDLES = 60;
export const MAX_CANDLES = 500;
export const ATR_SL_MULT = 1.0;
export const ATR_TP_MULT = 2.5;
export const RECONNECT_DELAY_MS = 1500;
export const KLINES_LIMIT = 100;

// Binance fee schedule (taker)
export const FEE_RATE_SPOT = 0.001;     // 0.10%
export const FEE_RATE_FUTURES = 0.0004; // 0.04%

// Adverse fill model (only used if we ever simulate again)
export const SLIPPAGE_RATE = 0.0002;
export const STOP_SLIPPAGE_RATE = 0.0005;

// Binance Futures Testnet endpoints
export const BINANCE_FAPI_BASE = "https://testnet.binancefuture.com";
export const BINANCE_FSTREAM_BASE = "wss://stream.binancefuture.com";

// Account sync polling
export const ACCOUNT_POLL_MS = 3000;
