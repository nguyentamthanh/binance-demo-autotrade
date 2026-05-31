import { NextRequest, NextResponse } from "next/server";
import { SYMBOLS } from "@/lib/constants";
import { fapi, hasCredentials, quantizeQty } from "@/lib/binanceFutures";

export async function POST(req: NextRequest) {
  if (!hasCredentials()) {
    return NextResponse.json({ error: "Server missing BINANCE_TESTNET_KEY/SECRET" }, { status: 500 });
  }
  const body = (await req.json().catch(() => null)) as { symbol?: string } | null;
  const symbolLc = body?.symbol?.toLowerCase() ?? "";
  if (!SYMBOLS.includes(symbolLc as never)) {
    return NextResponse.json({ error: "Invalid symbol" }, { status: 400 });
  }
  const SYMBOL = symbolLc.toUpperCase();

  try {
    const positions = await fapi.positionRisk(SYMBOL);
    const pos = positions.find((p) => p.symbol === SYMBOL);
    const amt = Number(pos?.positionAmt ?? 0);

    // Always cancel pending SL/TP to free margin even if no position
    try {
      await fapi.cancelAllOpenOrders(SYMBOL);
    } catch {
      // ignore
    }

    if (amt === 0) {
      return NextResponse.json({ closed: false, reason: "No open position" });
    }

    const side: "BUY" | "SELL" = amt > 0 ? "SELL" : "BUY";
    const { qtyStr } = await quantizeQty(SYMBOL, Math.abs(amt));

    const order = await fapi.newOrder({
      symbol: SYMBOL,
      side,
      type: "MARKET",
      quantity: Number(qtyStr),
      reduceOnly: "true",
    });

    return NextResponse.json({
      closed: true,
      orderId: order.orderId,
      fillPrice: Number(order.avgPrice) || null,
      qty: Number(order.executedQty) || Math.abs(amt),
    });
  } catch (e) {
    return NextResponse.json(
      { error: e instanceof Error ? e.message : "Close failed" },
      { status: 502 }
    );
  }
}
