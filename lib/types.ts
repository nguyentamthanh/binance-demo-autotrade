export type TradingSymbol = "btcusdt" | "ethusdt";
export type Interval = "1m" | "5m" | "15m" | "1h";
export type Mode = "spot" | "futures";
export type Direction = "none" | "long" | "short";
export type ConnectionStatus = "idle" | "loading" | "live" | "error";
export type Subplot = "rsi" | "macd";

export interface Candle {
  time: number; // unix seconds
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

export interface Trade {
  id: number;
  side: "LONG" | "SHORT" | "SELL" | "COVER";
  price: number;
  qty: number;
  pnl: number | null;
  reason: string;
  time: string;
  candleTime: number;
}

export interface Stats {
  totalTrades: number;
  wins: number;
  losses: number;
  grossProfit: number;
  grossLoss: number;
  maxDrawdown: number;
  winRate: number;
  profitFactor: number;
  avgWin: number;
  avgLoss: number;
  totalReturn: number;
}

export interface IndicatorSeries {
  ema9: (number | null)[];
  ema21: (number | null)[];
  ema55: (number | null)[];
  rsi14: (number | null)[];
  macdLine: (number | null)[];
  macdSignal: (number | null)[];
  macdHist: (number | null)[];
  bbUpper: (number | null)[];
  bbMiddle: (number | null)[];
  bbLower: (number | null)[];
  atr14: (number | null)[];
}

export interface BotConfig {
  symbol: TradingSymbol;
  interval: Interval;
  mode: Mode;
  leverage: number;
  tradeSizeUsdt: number;
  startingCash: number;
}

export interface BotMetrics {
  connectionStatus: ConnectionStatus;
  cooldown: number; // closed-candle countdown before next entry allowed
  lastPrice: number | null;
  lastScore: number;
  isPaused: boolean;
  direction: Direction;
  cash: number;              // wallet balance from testnet
  availableBalance: number;  // free margin
  unrealizedPnl: number;     // from positionRisk
  liquidationPrice: number | null;
  assetQty: number;
  entryPrice: number | null;
  marginUsed: number;
  stopLoss: number | null;
  takeProfit: number | null;
  peakEquity: number;
  trades: Trade[];
  stats: Stats;
  rsi: number | null;
  macdHist: number | null;
  atr: number | null;
  errorMessage: string | null;
}
