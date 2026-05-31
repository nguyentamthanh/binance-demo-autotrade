import { NextRequest, NextResponse } from "next/server";
import { SYMBOLS } from "@/lib/constants";
import { fapi, hasCredentials } from "@/lib/binanceFutures";

export async function GET(req: NextRequest) {
  if (!hasCredentials()) {
    return NextResponse.json({ error: "Server missing BINANCE_TESTNET_KEY/SECRET" }, { status: 500 });
  }

  const symbol = req.nextUrl.searchParams.get("symbol")?.toLowerCase() ?? "";
  if (!SYMBOLS.includes(symbol as never)) {
    return NextResponse.json({ error: "Invalid symbol" }, { status: 400 });
  }

  try {
    const [balances, positions] = await Promise.all([
      fapi.balance(),
      fapi.positionRisk(symbol.toUpperCase()),
    ]);

    const usdt = balances.find((b) => b.asset === "USDT");
    const position = positions.find((p) => p.symbol === symbol.toUpperCase());

    return NextResponse.json({
      balance: usdt ? Number(usdt.balance) : 0,
      availableBalance: usdt ? Number(usdt.availableBalance) : 0,
      position: position
        ? {
            symbol: position.symbol,
            positionAmt: Number(position.positionAmt),
            entryPrice: Number(position.entryPrice),
            markPrice: Number(position.markPrice),
            unrealizedPnl: Number(position.unRealizedProfit),
            liquidationPrice: Number(position.liquidationPrice),
            leverage: Number(position.leverage),
          }
        : null,
    });
  } catch (e) {
    return NextResponse.json(
      { error: e instanceof Error ? e.message : "Failed" },
      { status: 502 }
    );
  }
}
