import { NextRequest, NextResponse } from "next/server";
import { SYMBOLS } from "@/lib/constants";
import { fapi, hasCredentials } from "@/lib/binanceFutures";

export async function POST(req: NextRequest) {
  if (!hasCredentials()) {
    return NextResponse.json({ error: "Server missing BINANCE_TESTNET_KEY/SECRET" }, { status: 500 });
  }
  const body = (await req.json().catch(() => null)) as { symbol?: string; leverage?: number } | null;
  const symbol = body?.symbol?.toLowerCase() ?? "";
  const leverage = Number(body?.leverage);

  if (!SYMBOLS.includes(symbol as never)) {
    return NextResponse.json({ error: "Invalid symbol" }, { status: 400 });
  }
  if (!Number.isFinite(leverage) || leverage < 1 || leverage > 125) {
    return NextResponse.json({ error: "Invalid leverage" }, { status: 400 });
  }

  try {
    const out = await fapi.setLeverage(symbol.toUpperCase(), Math.floor(leverage));
    return NextResponse.json(out);
  } catch (e) {
    return NextResponse.json(
      { error: e instanceof Error ? e.message : "Failed" },
      { status: 502 }
    );
  }
}
