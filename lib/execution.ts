import type { BotConfig, BotMetrics, IndicatorSeries, Stats, Trade } from "./types";
import { atrRiskLevels } from "./strategy";
import {
  FEE_RATE_FUTURES,
  FEE_RATE_SPOT,
  SLIPPAGE_RATE,
  STOP_SLIPPAGE_RATE,
} from "./constants";

function feeRateFor(mode: BotConfig["mode"]): number {
  return mode === "spot" ? FEE_RATE_SPOT : FEE_RATE_FUTURES;
}

/** Adverse-fill price for a market action. `side` is the direction of the trade leg. */
function applySlippage(price: number, side: "buy" | "sell", slipRate: number): number {
  return side === "buy" ? price * (1 + slipRate) : price * (1 - slipRate);
}

export const INITIAL_STATS: Stats = {
  totalTrades: 0, wins: 0, losses: 0,
  grossProfit: 0, grossLoss: 0,
  maxDrawdown: 0, winRate: 0,
  profitFactor: 0, avgWin: 0, avgLoss: 0, totalReturn: 0,
};

export function getEquity(metrics: Pick<BotMetrics, "cash" | "unrealizedPnl">, _leverage: number): number {
  // Futures testnet: walletBalance + unrealizedPnL (margin already inside cash on Binance)
  void _leverage;
  return metrics.cash + (metrics.unrealizedPnl ?? 0);
}

export function calcFuturesPnL(
  metrics: Pick<BotMetrics, "direction" | "entryPrice" | "marginUsed" | "lastPrice">,
  leverage: number
): number {
  const { direction, entryPrice, marginUsed, lastPrice } = metrics;
  if (direction === "none" || !entryPrice || !lastPrice) return 0;
  const pct = (lastPrice - entryPrice) / entryPrice;
  return (direction === "long" ? pct : -pct) * leverage * marginUsed;
}

export function calcLiquidationPrice(entryPrice: number | null, direction: string, leverage: number): number | null {
  if (!entryPrice || direction === "none") return null;
  if (direction === "long") return entryPrice * (1 - 1 / leverage);
  if (direction === "short") return entryPrice * (1 + 1 / leverage);
  return null;
}

export function applyOpen(
  metrics: BotMetrics,
  price: number,
  config: BotConfig,
  direction: "long" | "short",
  reason: string,
  ind: IndicatorSeries,
  nextId: number
): { metrics: BotMetrics; nextId: number } {
  const size = Math.min(config.tradeSizeUsdt, metrics.cash);
  if (size <= 0) return { metrics, nextId };

  // Refuse to open until ATR is warm — fallback would create wildly wide SL/TP.
  const atrNow = ind.atr14[ind.atr14.length - 1];
  if (atrNow == null) return { metrics, nextId };

  // Adverse fill: long pays the offer, short sells into the bid.
  const fillPrice = applySlippage(price, direction === "long" ? "buy" : "sell", SLIPPAGE_RATE);

  // SL/TP anchored to the actual fill, not the theoretical mid.
  const { stopLoss, takeProfit } = atrRiskLevels(fillPrice, atrNow, direction);

  const feeRate = feeRateFor(config.mode);

  let newCash = metrics.cash;
  let marginUsed = 0;
  let qty: number;
  let openFee: number;

  if (config.mode === "spot") {
    qty = size / fillPrice;
    openFee = qty * fillPrice * feeRate; // == size * feeRate
    if (metrics.cash < size + openFee) return { metrics, nextId };
    newCash -= size + openFee;
  } else {
    const margin = size / config.leverage;
    qty = size / fillPrice;
    openFee = qty * fillPrice * feeRate; // notional * feeRate (paid on full notional)
    if (metrics.cash < margin + openFee) return { metrics, nextId };
    marginUsed = margin;
    newCash -= margin + openFee;
  }

  const trade: Trade = {
    id: nextId,
    side: direction === "long" ? "LONG" : "SHORT",
    price: fillPrice,
    qty,
    pnl: null,
    reason,
    time: new Date().toLocaleTimeString(),
    candleTime: Math.floor(Date.now() / 1000),
  };

  return {
    metrics: {
      ...metrics,
      cash: newCash,
      assetQty: direction === "long" ? qty : -qty,
      direction,
      entryPrice: fillPrice,
      marginUsed,
      stopLoss,
      takeProfit,
      trades: [...metrics.trades, trade],
    },
    nextId: nextId + 1,
  };
}

export function applyClose(
  metrics: BotMetrics,
  triggerPrice: number,
  config: BotConfig,
  reason: string,
  nextId: number,
  opts: { isStopFill?: boolean } = {}
): { metrics: BotMetrics; nextId: number } {
  if (metrics.direction === "none") return { metrics, nextId };

  const slipRate = opts.isStopFill ? STOP_SLIPPAGE_RATE : SLIPPAGE_RATE;
  // Long exit = sell into bid; short exit = buy back at ask.
  const exitSide: "buy" | "sell" = metrics.direction === "long" ? "sell" : "buy";
  const fillPrice = applySlippage(triggerPrice, exitSide, slipRate);

  const feeRate = feeRateFor(config.mode);
  const qty = Math.abs(metrics.assetQty);
  const closeFee = qty * fillPrice * feeRate;

  let pnl: number;
  let newCash: number;

  if (config.mode === "spot") {
    const proceeds = qty * fillPrice;
    // Open fee already debited from cash at applyOpen → only deduct close fee here.
    pnl = proceeds - metrics.entryPrice! * qty - closeFee;
    newCash = metrics.cash + proceeds - closeFee;
  } else {
    const grossPnL = calcFuturesPnL({ ...metrics, lastPrice: fillPrice }, config.leverage);
    pnl = grossPnL - closeFee;
    newCash = metrics.cash + metrics.marginUsed + pnl;
  }

  const side = metrics.direction === "long" ? "SELL" : "COVER";
  const trade: Trade = {
    id: nextId,
    side,
    price: fillPrice,
    qty,
    pnl,
    reason,
    time: new Date().toLocaleTimeString(),
    candleTime: Math.floor(Date.now() / 1000),
  };

  const equity = newCash;
  const newPeak = Math.max(metrics.peakEquity, equity);
  const dd = (newPeak - equity) / newPeak * 100;
  const newStats = updateStats(metrics.stats, pnl, dd, equity, config.startingCash);

  return {
    metrics: {
      ...metrics,
      cash: newCash,
      assetQty: 0,
      direction: "none",
      entryPrice: null,
      marginUsed: 0,
      stopLoss: null,
      takeProfit: null,
      peakEquity: newPeak,
      trades: [...metrics.trades, trade],
      stats: newStats,
      cooldown: 1,
    },
    nextId: nextId + 1,
  };
}

function updateStats(stats: Stats, pnl: number, drawdown: number, equity: number, startingCash: number): Stats {
  const wins = stats.wins + (pnl > 0 ? 1 : 0);
  const losses = stats.losses + (pnl <= 0 ? 1 : 0);
  const totalTrades = stats.totalTrades + 1;
  const grossProfit = stats.grossProfit + (pnl > 0 ? pnl : 0);
  const grossLoss = stats.grossLoss + (pnl <= 0 ? Math.abs(pnl) : 0);
  const maxDrawdown = Math.max(stats.maxDrawdown, drawdown);
  return {
    totalTrades,
    wins,
    losses,
    grossProfit,
    grossLoss,
    maxDrawdown,
    winRate: totalTrades > 0 ? (wins / totalTrades) * 100 : 0,
    profitFactor: grossLoss > 0 ? grossProfit / grossLoss : grossProfit > 0 ? 999 : 0,
    avgWin: wins > 0 ? grossProfit / wins : 0,
    avgLoss: losses > 0 ? grossLoss / losses : 0,
    totalReturn: ((equity - startingCash) / startingCash) * 100,
  };
}
