import type { Candle, Interval, TradingSymbol } from "./types";
import { BINANCE_FSTREAM_BASE } from "./constants";

export function parseKlineRest(k: unknown[]): Candle {
  return {
    time: Math.floor((k[0] as number) / 1000),
    open: Number(k[1]),
    high: Number(k[2]),
    low: Number(k[3]),
    close: Number(k[4]),
    volume: Number(k[5]),
  };
}

interface BinanceKlineMsg {
  k: {
    t: number;
    o: string;
    h: string;
    l: string;
    c: string;
    v: string;
    x: boolean;
  };
}

export function parseKlineWs(data: unknown): { candle: Candle; closed: boolean } {
  const msg = data as BinanceKlineMsg;
  const k = msg.k;
  return {
    candle: {
      time: Math.floor(k.t / 1000),
      open: Number(k.o),
      high: Number(k.h),
      low: Number(k.l),
      close: Number(k.c),
      volume: Number(k.v),
    },
    closed: k.x,
  };
}

export function wsUrl(symbol: TradingSymbol, interval: Interval): string {
  return `${BINANCE_FSTREAM_BASE}/ws/${symbol}@kline_${interval}`;
}
