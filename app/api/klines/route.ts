import { NextRequest, NextResponse } from "next/server";
import { INTERVALS, KLINES_LIMIT, SYMBOLS } from "@/lib/constants";
import { parseKlineRest } from "@/lib/binance";
import { fapi } from "@/lib/binanceFutures";

export async function GET(req: NextRequest) {
  const { searchParams } = req.nextUrl;
  const symbol = searchParams.get("symbol")?.toLowerCase() ?? "";
  const interval = searchParams.get("interval") ?? "";
  const rawLimit = parseInt(searchParams.get("limit") ?? String(KLINES_LIMIT), 10);
  const limit = Math.max(1, Math.min(1000, isNaN(rawLimit) ? KLINES_LIMIT : rawLimit));

  if (!SYMBOLS.includes(symbol as never)) {
    return NextResponse.json({ error: "Invalid symbol" }, { status: 400 });
  }
  if (!INTERVALS.includes(interval as never)) {
    return NextResponse.json({ error: "Invalid interval" }, { status: 400 });
  }

  try {
    const raw = await fapi.klines(symbol.toUpperCase(), interval, limit);
    const candles = raw.map(parseKlineRest);
    return NextResponse.json(candles, {
      headers: { "Cache-Control": "s-maxage=5, stale-while-revalidate=30" },
    });
  } catch (e) {
    return NextResponse.json(
      { error: e instanceof Error ? e.message : "Failed to fetch klines" },
      { status: 502 }
    );
  }
}
