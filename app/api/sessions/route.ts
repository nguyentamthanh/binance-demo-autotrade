import { NextRequest, NextResponse } from "next/server";
import { dbEnabled, ensureSchema, sql } from "@/lib/db";
import { INTERVALS, SYMBOLS } from "@/lib/constants";

export const runtime = "edge";

interface SessionBody {
  symbol?: string;
  interval?: string;
  mode?: "spot" | "futures";
  leverage?: number;
  tradeSizeUsdt?: number;
  startingCash?: number;
}

export async function POST(req: NextRequest) {
  if (!dbEnabled() || !sql) {
    // Allow client to keep functioning without a DB.
    return NextResponse.json({ id: null, disabled: true });
  }

  let body: SessionBody;
  try {
    body = await req.json();
  } catch {
    return NextResponse.json({ error: "Invalid JSON" }, { status: 400 });
  }

  const symbol = String(body.symbol ?? "").toLowerCase();
  const interval = String(body.interval ?? "");
  const mode = body.mode === "futures" ? "futures" : "spot";
  const leverage = Number(body.leverage);
  const tradeSizeUsdt = Number(body.tradeSizeUsdt);
  const startingCash = Number(body.startingCash);

  if (!SYMBOLS.includes(symbol as never)) {
    return NextResponse.json({ error: "Invalid symbol" }, { status: 400 });
  }
  if (!INTERVALS.includes(interval as never)) {
    return NextResponse.json({ error: "Invalid interval" }, { status: 400 });
  }
  if (!Number.isFinite(leverage) || leverage < 1 || leverage > 125) {
    return NextResponse.json({ error: "Invalid leverage" }, { status: 400 });
  }
  if (!Number.isFinite(tradeSizeUsdt) || tradeSizeUsdt <= 0) {
    return NextResponse.json({ error: "Invalid tradeSizeUsdt" }, { status: 400 });
  }
  if (!Number.isFinite(startingCash) || startingCash <= 0) {
    return NextResponse.json({ error: "Invalid startingCash" }, { status: 400 });
  }

  try {
    await ensureSchema();
    const rows = await sql`
      INSERT INTO trade_sessions
        (symbol, interval, mode, leverage, trade_size_usdt, starting_cash)
      VALUES
        (${symbol}, ${interval}, ${mode}, ${leverage}, ${tradeSizeUsdt}, ${startingCash})
      RETURNING id, started_at
    `;
    const row = rows[0] as { id: string; started_at: string };
    return NextResponse.json({ id: row.id, startedAt: row.started_at });
  } catch (e) {
    console.error("session insert failed:", e);
    return NextResponse.json({ error: "DB error" }, { status: 500 });
  }
}

export async function GET() {
  if (!dbEnabled() || !sql) {
    return NextResponse.json({ sessions: [], disabled: true });
  }
  try {
    await ensureSchema();
    const rows = await sql`
      SELECT id, started_at, symbol, interval, mode, leverage,
             trade_size_usdt, starting_cash
      FROM trade_sessions
      ORDER BY started_at DESC
      LIMIT 50
    `;
    return NextResponse.json({ sessions: rows });
  } catch (e) {
    console.error("session list failed:", e);
    return NextResponse.json({ error: "DB error" }, { status: 500 });
  }
}
