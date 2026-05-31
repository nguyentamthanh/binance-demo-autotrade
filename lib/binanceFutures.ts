import crypto from "crypto";
import { BINANCE_FAPI_BASE } from "./constants";

const KEY = process.env.BINANCE_TESTNET_KEY ?? "";
const SECRET = process.env.BINANCE_TESTNET_SECRET ?? "";

export function hasCredentials(): boolean {
  return KEY.length > 0 && SECRET.length > 0;
}

function sign(query: string): string {
  return crypto.createHmac("sha256", SECRET).update(query).digest("hex");
}

function toQuery(params: Record<string, string | number | boolean>): string {
  const usp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null) continue;
    usp.append(k, String(v));
  }
  return usp.toString();
}

export interface BinanceError {
  code: number;
  msg: string;
}

// Local-to-server clock offset (ms). Binance rejects if local > serverTime + 1s.
let serverOffsetMs = 0;
let lastOffsetSync = 0;
const OFFSET_TTL_MS = 60_000;

async function syncServerTime(): Promise<void> {
  try {
    const res = await fetch(`${BINANCE_FAPI_BASE}/fapi/v1/time`, { cache: "no-store" });
    const data = (await res.json()) as { serverTime: number };
    serverOffsetMs = data.serverTime - Date.now();
    lastOffsetSync = Date.now();
  } catch {
    /* keep last offset */
  }
}

async function request<T>(
  method: "GET" | "POST" | "DELETE",
  path: string,
  params: Record<string, string | number | boolean>,
  signed: boolean
): Promise<T> {
  if (signed && !hasCredentials()) {
    throw new Error("Binance testnet credentials missing");
  }
  if (signed && Date.now() - lastOffsetSync > OFFSET_TTL_MS) {
    await syncServerTime();
  }
  const ts = Date.now() + serverOffsetMs - 500; // small safety margin
  const fullParams = signed ? { ...params, timestamp: ts, recvWindow: 5000 } : params;
  let query = toQuery(fullParams);
  if (signed) query += `&signature=${sign(query)}`;

  const url = `${BINANCE_FAPI_BASE}${path}${query ? `?${query}` : ""}`;
  const res = await fetch(url, {
    method,
    headers: signed ? { "X-MBX-APIKEY": KEY } : {},
    cache: "no-store",
  });

  const text = await res.text();
  let body: unknown;
  try {
    body = text ? JSON.parse(text) : {};
  } catch {
    body = { raw: text };
  }
  if (!res.ok) {
    const err = body as BinanceError;
    throw new Error(`Binance ${res.status}: ${err?.msg ?? text}`);
  }
  return body as T;
}

export const fapi = {
  klines: (symbol: string, interval: string, limit: number) =>
    request<unknown[][]>("GET", "/fapi/v1/klines", { symbol, interval, limit }, false),

  exchangeInfo: () =>
    request<ExchangeInfo>("GET", "/fapi/v1/exchangeInfo", {}, false),

  setLeverage: (symbol: string, leverage: number) =>
    request<{ leverage: number; maxNotionalValue: string; symbol: string }>(
      "POST",
      "/fapi/v1/leverage",
      { symbol, leverage },
      true
    ),

  setMarginType: (symbol: string, marginType: "ISOLATED" | "CROSSED") =>
    request<{ code: number; msg: string }>(
      "POST",
      "/fapi/v1/marginType",
      { symbol, marginType },
      true
    ),

  balance: () => request<BalanceItem[]>("GET", "/fapi/v2/balance", {}, true),

  positionRisk: (symbol?: string) =>
    request<PositionRisk[]>(
      "GET",
      "/fapi/v2/positionRisk",
      symbol ? { symbol } : {},
      true
    ),

  newOrder: (params: NewOrderParams) =>
    request<OrderResponse>("POST", "/fapi/v1/order", params as unknown as Record<string, string | number | boolean>, true),

  cancelAllOpenOrders: (symbol: string) =>
    request<{ code: number; msg: string }>(
      "DELETE",
      "/fapi/v1/allOpenOrders",
      { symbol },
      true
    ),
};

export interface ExchangeInfo {
  symbols: SymbolInfo[];
}

export interface SymbolInfo {
  symbol: string;
  pricePrecision: number;
  quantityPrecision: number;
  filters: Array<{
    filterType: string;
    tickSize?: string;
    stepSize?: string;
    minQty?: string;
    notional?: string;
    minNotional?: string;
  }>;
}

export interface BalanceItem {
  asset: string;
  balance: string;
  availableBalance: string;
}

export interface PositionRisk {
  symbol: string;
  positionAmt: string;
  entryPrice: string;
  markPrice: string;
  unRealizedProfit: string;
  liquidationPrice: string;
  leverage: string;
  positionSide: string;
}

export interface NewOrderParams {
  symbol: string;
  side: "BUY" | "SELL";
  type: "MARKET" | "STOP_MARKET" | "TAKE_PROFIT_MARKET" | "LIMIT";
  quantity?: number;
  price?: number;
  stopPrice?: number;
  closePosition?: "true" | "false";
  reduceOnly?: "true" | "false";
  workingType?: "MARK_PRICE" | "CONTRACT_PRICE";
  timeInForce?: "GTC" | "IOC" | "FOK";
  newClientOrderId?: string;
}

export interface OrderResponse {
  orderId: number;
  symbol: string;
  status: string;
  side: string;
  type: string;
  origQty: string;
  executedQty: string;
  avgPrice: string;
  cumQuote: string;
  updateTime: number;
}

// ---- Symbol filter cache --------------------------------------------------

let cachedInfo: ExchangeInfo | null = null;
let cachedAt = 0;
const INFO_TTL_MS = 60 * 60 * 1000;

async function getInfo(): Promise<ExchangeInfo> {
  if (cachedInfo && Date.now() - cachedAt < INFO_TTL_MS) return cachedInfo;
  cachedInfo = await fapi.exchangeInfo();
  cachedAt = Date.now();
  return cachedInfo;
}

export async function getSymbolInfo(symbol: string): Promise<SymbolInfo> {
  const info = await getInfo();
  const s = info.symbols.find((x) => x.symbol === symbol.toUpperCase());
  if (!s) throw new Error(`Symbol ${symbol} not found on testnet`);
  return s;
}

function stepFloor(value: number, step: number): number {
  if (step <= 0) return value;
  return Math.floor(value / step) * step;
}

function decimalsFromStep(step: number): number {
  if (step >= 1) return 0;
  const s = step.toFixed(12).replace(/0+$/, "");
  const idx = s.indexOf(".");
  return idx === -1 ? 0 : s.length - idx - 1;
}

export async function quantizeQty(symbol: string, qty: number): Promise<{ qty: number; qtyStr: string }> {
  const info = await getSymbolInfo(symbol);
  const lot = info.filters.find((f) => f.filterType === "LOT_SIZE");
  const step = lot?.stepSize ? Number(lot.stepSize) : 1 / 10 ** info.quantityPrecision;
  const q = stepFloor(qty, step);
  const d = decimalsFromStep(step);
  return { qty: q, qtyStr: q.toFixed(d) };
}

export async function quantizePrice(symbol: string, price: number): Promise<{ price: number; priceStr: string }> {
  const info = await getSymbolInfo(symbol);
  const pf = info.filters.find((f) => f.filterType === "PRICE_FILTER");
  const tick = pf?.tickSize ? Number(pf.tickSize) : 1 / 10 ** info.pricePrecision;
  const p = stepFloor(price, tick);
  const d = decimalsFromStep(tick);
  return { price: p, priceStr: p.toFixed(d) };
}
