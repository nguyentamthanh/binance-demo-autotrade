import { NextRequest, NextResponse } from "next/server";
import { SYMBOLS } from "@/lib/constants";
import {
  fapi,
  getSymbolInfo,
  hasCredentials,
  quantizePrice,
  quantizeQty,
} from "@/lib/binanceFutures";

interface OpenBody {
  symbol: string;
  side: "BUY" | "SELL";
  tradeSizeUsdt: number;
  leverage: number;
  stopLoss: number;
  takeProfit: number;
}

export async function POST(req: NextRequest) {
  if (!hasCredentials()) {
    return NextResponse.json({ error: "Server missing BINANCE_TESTNET_KEY/SECRET" }, { status: 500 });
  }
  const body = (await req.json().catch(() => null)) as OpenBody | null;
  if (!body) return NextResponse.json({ error: "Invalid body" }, { status: 400 });

  const symbolLc = body.symbol?.toLowerCase();
  if (!SYMBOLS.includes(symbolLc as never)) {
    return NextResponse.json({ error: "Invalid symbol" }, { status: 400 });
  }
  if (body.side !== "BUY" && body.side !== "SELL") {
    return NextResponse.json({ error: "Invalid side" }, { status: 400 });
  }
  if (!Number.isFinite(body.tradeSizeUsdt) || body.tradeSizeUsdt < 10) {
    return NextResponse.json({ error: "tradeSizeUsdt too small" }, { status: 400 });
  }
  if (!Number.isFinite(body.leverage) || body.leverage < 1) {
    return NextResponse.json({ error: "Invalid leverage" }, { status: 400 });
  }
  if (!Number.isFinite(body.stopLoss) || !Number.isFinite(body.takeProfit)) {
    return NextResponse.json({ error: "Invalid SL/TP" }, { status: 400 });
  }

  const SYMBOL = symbolLc!.toUpperCase();
  const lev = Math.max(1, Math.floor(body.leverage));

  try {
    // 1) Ensure leverage
    try {
      await fapi.setLeverage(SYMBOL, lev);
    } catch {
      // tolerate "no need to change leverage" type errors
    }

    // 2) Compute qty from mark price
    const positions = await fapi.positionRisk(SYMBOL);
    const markPrice = Number(positions[0]?.markPrice ?? 0);
    if (!markPrice) {
      return NextResponse.json({ error: "No mark price" }, { status: 502 });
    }

    const rawQty = body.tradeSizeUsdt / markPrice;
    const { qty, qtyStr } = await quantizeQty(SYMBOL, rawQty);
    if (qty <= 0) {
      return NextResponse.json({ error: "Quantity rounded to zero — increase tradeSizeUsdt" }, { status: 400 });
    }

    // Notional must clear MIN_NOTIONAL filter
    const info = await getSymbolInfo(SYMBOL);
    const minNotionalFilter = info.filters.find((f) => f.filterType === "MIN_NOTIONAL");
    const minNotional = Number(minNotionalFilter?.notional ?? minNotionalFilter?.minNotional ?? 0);
    if (minNotional > 0 && qty * markPrice < minNotional) {
      return NextResponse.json(
        { error: `Notional ${(qty * markPrice).toFixed(2)} below min ${minNotional}` },
        { status: 400 }
      );
    }

    // 3) Cancel any stale stops before opening fresh
    try {
      await fapi.cancelAllOpenOrders(SYMBOL);
    } catch {
      // ignore
    }

    // 4) Place MARKET entry
    const entry = await fapi.newOrder({
      symbol: SYMBOL,
      side: body.side,
      type: "MARKET",
      quantity: Number(qtyStr),
    });

    // 5) Place SL + TP (close-position) — opposite side
    const exitSide: "BUY" | "SELL" = body.side === "BUY" ? "SELL" : "BUY";
    const { priceStr: slStr } = await quantizePrice(SYMBOL, body.stopLoss);
    const { priceStr: tpStr } = await quantizePrice(SYMBOL, body.takeProfit);

    let slOrder = null;
    let tpOrder = null;
    try {
      slOrder = await fapi.newOrder({
        symbol: SYMBOL,
        side: exitSide,
        type: "STOP_MARKET",
        stopPrice: Number(slStr),
        closePosition: "true",
        workingType: "MARK_PRICE",
      });
    } catch (e) {
      console.error("SL order failed:", e);
    }
    try {
      tpOrder = await fapi.newOrder({
        symbol: SYMBOL,
        side: exitSide,
        type: "TAKE_PROFIT_MARKET",
        stopPrice: Number(tpStr),
        closePosition: "true",
        workingType: "MARK_PRICE",
      });
    } catch (e) {
      console.error("TP order failed:", e);
    }

    // 6) Re-read fill from positionRisk for accurate entryPrice
    const after = await fapi.positionRisk(SYMBOL);
    const pos = after.find((p) => p.symbol === SYMBOL);
    const fillPrice = Number(pos?.entryPrice ?? entry.avgPrice ?? markPrice);
    const filledQty = Math.abs(Number(pos?.positionAmt ?? entry.executedQty ?? qtyStr));

    return NextResponse.json({
      orderId: entry.orderId,
      fillPrice,
      qty: filledQty,
      stopLoss: Number(slStr),
      takeProfit: Number(tpStr),
      slOrderId: slOrder?.orderId ?? null,
      tpOrderId: tpOrder?.orderId ?? null,
    });
  } catch (e) {
    return NextResponse.json(
      { error: e instanceof Error ? e.message : "Order failed" },
      { status: 502 }
    );
  }
}
