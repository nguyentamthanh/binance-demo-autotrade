import type { Candle, IndicatorSeries } from "./types";

export function calcEMA(closes: number[], period: number): (number | null)[] {
  if (closes.length < period) return Array(closes.length).fill(null);
  const k = 2 / (period + 1);
  const out: number[] = [];
  let ema = closes.slice(0, period).reduce((a, b) => a + b, 0) / period;
  out.push(ema);
  for (let i = period; i < closes.length; i++) {
    ema = closes[i] * k + ema * (1 - k);
    out.push(ema);
  }
  const pad = closes.length - out.length;
  return [...Array<null>(pad).fill(null), ...out];
}

export function calcRSI(closes: number[], period = 14): (number | null)[] {
  if (closes.length < period + 1) return Array(closes.length).fill(null);
  const out: (number | null)[] = Array<null>(period).fill(null);
  let gains = 0,
    losses = 0;
  for (let i = 1; i <= period; i++) {
    const diff = closes[i] - closes[i - 1];
    if (diff > 0) gains += diff;
    else losses -= diff;
  }
  let avgGain = gains / period;
  let avgLoss = losses / period;
  out.push(avgLoss === 0 ? 100 : 100 - 100 / (1 + avgGain / avgLoss));
  for (let i = period + 1; i < closes.length; i++) {
    const diff = closes[i] - closes[i - 1];
    avgGain = (avgGain * (period - 1) + Math.max(diff, 0)) / period;
    avgLoss = (avgLoss * (period - 1) + Math.max(-diff, 0)) / period;
    out.push(avgLoss === 0 ? 100 : 100 - 100 / (1 + avgGain / avgLoss));
  }
  return out;
}

export function calcMACD(
  closes: number[],
  fast = 12,
  slow = 26,
  signal = 9
): { macdLine: (number | null)[]; signalLine: (number | null)[]; histogram: (number | null)[] } {
  const emaFast = calcEMA(closes, fast);
  const emaSlow = calcEMA(closes, slow);
  const macdLine: (number | null)[] = closes.map((_, i) =>
    emaFast[i] != null && emaSlow[i] != null
      ? (emaFast[i] as number) - (emaSlow[i] as number)
      : null
  );
  const macdValues = macdLine.filter((v): v is number => v !== null);
  const signalRaw = calcEMA(macdValues, signal);
  const nullCount = macdLine.filter((v) => v === null).length;
  const extraNulls = macdValues.length - signalRaw.filter((v) => v !== null).length;
  const signalPad: (number | null)[] = [
    ...Array<null>(nullCount + extraNulls).fill(null),
    ...signalRaw.filter((v): v is number => v !== null),
  ];
  const histogram: (number | null)[] = macdLine.map((v, i) =>
    v != null && signalPad[i] != null ? v - (signalPad[i] as number) : null
  );
  return { macdLine, signalLine: signalPad, histogram };
}

export function calcBB(
  closes: number[],
  period = 20,
  mult = 2
): { upper: (number | null)[]; middle: (number | null)[]; lower: (number | null)[] } {
  const upper: (number | null)[] = [];
  const middle: (number | null)[] = [];
  const lower: (number | null)[] = [];
  for (let i = 0; i < closes.length; i++) {
    if (i < period - 1) {
      upper.push(null);
      middle.push(null);
      lower.push(null);
      continue;
    }
    const slice = closes.slice(i - period + 1, i + 1);
    const mean = slice.reduce((a, b) => a + b, 0) / period;
    const std = Math.sqrt(slice.reduce((a, b) => a + (b - mean) ** 2, 0) / period);
    middle.push(mean);
    upper.push(mean + mult * std);
    lower.push(mean - mult * std);
  }
  return { upper, middle, lower };
}

export function calcATR(candles: Candle[], period = 14): (number | null)[] {
  if (candles.length < 2) return Array(candles.length).fill(null);
  const trs: (number | null)[] = [null];
  for (let i = 1; i < candles.length; i++) {
    const { high: h, low: l } = candles[i];
    const pc = candles[i - 1].close;
    trs.push(Math.max(h - l, Math.abs(h - pc), Math.abs(l - pc)));
  }
  const out: (number | null)[] = Array<null>(period).fill(null);
  const firstTRs = trs.slice(1, period + 1) as number[];
  let atr = firstTRs.reduce((a, b) => a + b, 0) / period;
  out.push(atr);
  for (let i = period + 1; i < trs.length; i++) {
    atr = (atr * (period - 1) + (trs[i] as number)) / period;
    out.push(atr);
  }
  return out;
}

export function computeIndicators(candles: Candle[]): IndicatorSeries {
  const closes = candles.map((c) => c.close);
  const ema9 = calcEMA(closes, 9);
  const ema21 = calcEMA(closes, 21);
  const ema55 = calcEMA(closes, 55);
  const rsi14 = calcRSI(closes, 14);
  const { macdLine, signalLine, histogram } = calcMACD(closes, 12, 26, 9);
  const { upper: bbUpper, middle: bbMiddle, lower: bbLower } = calcBB(closes, 20, 2);
  const atr14 = calcATR(candles, 14);
  return {
    ema9, ema21, ema55, rsi14,
    macdLine, macdSignal: signalLine, macdHist: histogram,
    bbUpper, bbMiddle, bbLower, atr14,
  };
}

export const EMPTY_INDICATORS: IndicatorSeries = {
  ema9: [], ema21: [], ema55: [], rsi14: [],
  macdLine: [], macdSignal: [], macdHist: [],
  bbUpper: [], bbMiddle: [], bbLower: [], atr14: [],
};
