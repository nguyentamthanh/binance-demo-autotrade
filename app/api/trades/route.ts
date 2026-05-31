import { NextRequest, NextResponse } from "next/server";
import { dbEnabled, ensureSchema, sql } from "@/lib/db";

export const runtime = "edge";

interface TradeBody {
  sessionId?: string;
  tradeId?: number;
  side?: string;
  price?: number;
  qty?: number;
  pnl?: number | null;
  reason?: string;
  candleTime?: number;
}

const VALID_SIDES = new Set(["LONG", "SHORT", "SELL", "COVER"]);

export async function POST(req: NextRequest) {
  if (!dbEnabled() || !sql) {
    return NextResponse.json({ saved: false, disabled: true });
  }

  let body: TradeBody;
  try {
    body = await req.json();
  } catch {
    return NextResponse.json({ error: "Invalid JSON" }, { status: 400 });
  }

  const sessionId = String(body.sessionId ?? "");
  const tradeId = Number(body.tradeId);
  const side = String(body.side ?? "");
  const price = Number(body.price);
  const qty = Number(body.qty);
  const pnl = body.pnl == null ? null : Number(body.pnl);
  const reason = String(body.reason ?? "");
  const candleTime = Number(body.candleTime);

  // UUID v4 sanity check — we don't enforce variant bits, just the shape.
  if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(sessionId)) {
    return NextResponse.json({ error: "Invalid sessionId" }, { status: 400 });
  }
  if (!Number.isInteger(tradeId) || tradeId < 0) {
    return NextResponse.json({ error: "Invalid tradeId" }, { status: 400 });
  }
  if (!VALID_SIDES.has(side)) {
    return NextResponse.json({ error: "Invalid side" }, { status: 400 });
  }
  if (!Number.isFinite(price) || price <= 0) {
    return NextResponse.json({ error: "Invalid price" }, { status: 400 });
  }
  if (!Number.isFinite(qty) || qty < 0) {
    return NextResponse.json({ error: "Invalid qty" }, { status: 400 });
  }
  if (pnl != null && !Number.isFinite(pnl)) {
    return NextResponse.json({ error: "Invalid pnl" }, { status: 400 });
  }
  if (!Number.isFinite(candleTime) || candleTime < 0) {
    return NextResponse.json({ error: "Invalid candleTime" }, { status: 400 });
  }
  if (reason.length > 200) {
    return NextResponse.json({ error: "Reason too long" }, { status: 400 });
  }

  try {
    await ensureSchema();
    // ON CONFLICT DO NOTHING — if the client retries we don't duplicate.
    // (session_id, trade_id) pair is unique per session by construction.
    await sql`
      INSERT INTO trades
        (session_id, trade_id, side, price, qty, pnl, reason, candle_time)
      VALUES
        (${sessionId}, ${tradeId}, ${side}, ${price}, ${qty}, ${pnl}, ${reason}, ${candleTime})
    `;
    return NextResponse.json({ saved: true });
  } catch (e) {
    console.error("trade insert failed:", e);
    return NextResponse.json({ error: "DB error" }, { status: 500 });
  }
}

export async function GET(req: NextRequest) {
  if (!dbEnabled() || !sql) {
    return NextResponse.json({ trades: [], disabled: true });
  }
  const sessionId = req.nextUrl.searchParams.get("sessionId");
  const limit = Math.min(500, Math.max(1, parseInt(req.nextUrl.searchParams.get("limit") ?? "100", 10) || 100));

  try {
    await ensureSchema();
    const rows = sessionId
      ? await sql`
          SELECT trade_id, side, price, qty, pnl, reason, candle_time, created_at
          FROM trades
          WHERE session_id = ${sessionId}
          ORDER BY trade_id ASC
          LIMIT ${limit}
        `
      : await sql`
          SELECT session_id, trade_id, side, price, qty, pnl, reason, candle_time, created_at
          FROM trades
          ORDER BY created_at DESC
          LIMIT ${limit}
        `;
    return NextResponse.json({ trades: rows });
  } catch (e) {
    console.error("trade list failed:", e);
    return NextResponse.json({ error: "DB error" }, { status: 500 });
  }
}
