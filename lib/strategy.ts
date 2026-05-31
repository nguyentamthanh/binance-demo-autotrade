import type { Candle, Direction, IndicatorSeries, Mode } from "./types";
import { ATR_SL_MULT, ATR_TP_MULT, SCORE_THRESHOLD } from "./constants";

export function calcCompositeScore(candles: Candle[], ind: IndicatorSeries): number {
  const n = candles.length - 1;
  if (n < 55) return 0;

  const e9 = ind.ema9[n];
  const e21 = ind.ema21[n];
  const e55 = ind.ema55[n];
  const rsi = ind.rsi14[n];
  const hist = ind.macdHist[n];
  const histPrev = ind.macdHist[n - 1];
  const price = candles[n].close;
  const bbU = ind.bbUpper[n];
  const bbL = ind.bbLower[n];

  if (e9 == null || e21 == null || e55 == null || rsi == null || hist == null || bbU == null || bbL == null) {
    return 0;
  }

  let score = 0;

  // EMA trend (+/-25)
  if (e9 > e21 && e21 > e55) score += 25;
  else if (e9 < e21 && e21 < e55) score -= 25;

  // RSI (+/-25): bullish in momentum zone, bearish when extreme
  if (rsi > 40 && rsi < 65) score += 25;
  else if (rsi > 75 || rsi < 25) score -= 25;

  // MACD histogram direction (+/-25)
  if (hist > 0 && histPrev != null && hist > histPrev) score += 25;
  else if (hist < 0 && histPrev != null && hist < histPrev) score -= 25;

  // Bollinger Bands position (+/-25)
  const bbRange = bbU - bbL;
  if (bbRange > 0) {
    const pos = (price - bbL) / bbRange;
    if (pos < 0.35) score += 25;
    else if (pos > 0.75) score -= 25;
  }

  return score;
}

export type TradeAction =
  | { type: "open"; direction: "long" | "short"; reason: string }
  | { type: "close"; reason: string }
  | { type: "hold" };

export interface FibonacciContext {
  ok: boolean;
  reason: string;
  direction?: "long" | "short";
  swingLow?: number;
  swingHigh?: number;
  retrace?: number;
  fib382?: number;
  fib500?: number;
  fib618?: number;
  fib786?: number;
  inZone?: boolean;
  golden?: boolean;
  reclaim?: boolean;
}

export function calcFibonacciContext(
  candles: Candle[],
  direction: "long" | "short",
  lookback = 120
): FibonacciContext {
  if (candles.length < 40) return { ok: false, reason: "not enough candles" };

  const window = candles.slice(Math.max(0, candles.length - lookback));
  const price = candles[candles.length - 1].close;
  const prevClose = candles.length >= 2 ? candles[candles.length - 2].close : price;

  if (direction === "long") {
    let highOffset = 0;
    for (let i = 1; i < window.length; i++) {
      if (window[i].high > window[highOffset].high) highOffset = i;
    }
    if (highOffset <= 5) return { ok: false, reason: "swing high too early" };

    let lowOffset = 0;
    for (let i = 1; i <= highOffset; i++) {
      if (window[i].low < window[lowOffset].low) lowOffset = i;
    }

    const low = window[lowOffset].low;
    const high = window[highOffset].high;
    const range = high - low;
    if (range <= 0) return { ok: false, reason: "invalid fib range" };

    const retrace = (high - price) / range;
    const fib382 = high - range * 0.382;
    const fib500 = high - range * 0.5;
    const fib618 = high - range * 0.618;
    const fib786 = high - range * 0.786;
    const inZone = retrace >= 0.382 && retrace <= 0.786;
    const golden = retrace >= 0.5 && retrace <= 0.618;
    const reclaim = price > fib618 && prevClose <= fib618;
    const ok = inZone || reclaim;
    return {
      ok,
      direction,
      swingLow: low,
      swingHigh: high,
      retrace,
      fib382,
      fib500,
      fib618,
      fib786,
      inZone,
      golden,
      reclaim,
      reason: ok ? "OK" : `retrace ${retrace.toFixed(3)} outside 0.382-0.786`,
    };
  }

  let lowOffset = 0;
  for (let i = 1; i < window.length; i++) {
    if (window[i].low < window[lowOffset].low) lowOffset = i;
  }
  if (lowOffset <= 5) return { ok: false, reason: "swing low too early" };

  let highOffset = 0;
  for (let i = 1; i <= lowOffset; i++) {
    if (window[i].high > window[highOffset].high) highOffset = i;
  }

  const high = window[highOffset].high;
  const low = window[lowOffset].low;
  const range = high - low;
  if (range <= 0) return { ok: false, reason: "invalid fib range" };

  const retrace = (price - low) / range;
  const fib382 = low + range * 0.382;
  const fib500 = low + range * 0.5;
  const fib618 = low + range * 0.618;
  const fib786 = low + range * 0.786;
  const inZone = retrace >= 0.382 && retrace <= 0.786;
  const golden = retrace >= 0.5 && retrace <= 0.618;
  const reclaim = price < fib618 && prevClose >= fib618;
  const ok = inZone || reclaim;
  return {
    ok,
    direction,
    swingLow: low,
    swingHigh: high,
    retrace,
    fib382,
    fib500,
    fib618,
    fib786,
    inZone,
    golden,
    reclaim,
    reason: ok ? "OK" : `retrace ${retrace.toFixed(3)} outside 0.382-0.786`,
  };
}

export function decideAction(
  score: number,
  direction: Direction,
  mode: Mode,
  cooldown: number
): TradeAction {
  if (cooldown > 0) return { type: "hold" };

  // Exit existing position if score flips
  if (direction === "long" && score < 0) {
    return { type: "close", reason: `Score flipped (${score})` };
  }
  if (direction === "short" && score > 0) {
    return { type: "close", reason: `Score flipped (${score})` };
  }

  // Entry
  if (direction === "none") {
    if (score >= SCORE_THRESHOLD) {
      return { type: "open", direction: "long", reason: `Composite score +${score}` };
    }
    if (score <= -SCORE_THRESHOLD && mode === "futures") {
      return { type: "open", direction: "short", reason: `Composite score ${score}` };
    }
  }

  return { type: "hold" };
}

export function atrRiskLevels(
  entryPrice: number,
  atr: number,
  direction: "long" | "short"
): { stopLoss: number; takeProfit: number } {
  if (direction === "long") {
    return {
      stopLoss: entryPrice - atr * ATR_SL_MULT,
      takeProfit: entryPrice + atr * ATR_TP_MULT,
    };
  }
  return {
    stopLoss: entryPrice + atr * ATR_SL_MULT,
    takeProfit: entryPrice - atr * ATR_TP_MULT,
  };
}
