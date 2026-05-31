import { neon, type NeonQueryFunction } from "@neondatabase/serverless";

const url = process.env.DATABASE_URL;

// `sql` is null when DATABASE_URL is unset → API routes degrade to no-op
// so the demo still runs without a database (ephemeral session in browser only).
export const sql: NeonQueryFunction<false, false> | null = url ? neon(url) : null;

export function dbEnabled(): boolean {
  return sql !== null;
}

let schemaReady = false;

/**
 * Lazily create the schema on first DB use. Idempotent — safe to call repeatedly.
 * Runs inside Neon's HTTP driver (no persistent connection), so a few extra
 * round-trips on cold start are acceptable for a demo.
 */
export async function ensureSchema(): Promise<void> {
  if (!sql || schemaReady) return;
  await sql`
    CREATE TABLE IF NOT EXISTS trade_sessions (
      id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      started_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
      symbol          TEXT        NOT NULL,
      interval        TEXT        NOT NULL,
      mode            TEXT        NOT NULL,
      leverage        INT         NOT NULL,
      trade_size_usdt NUMERIC     NOT NULL,
      starting_cash   NUMERIC     NOT NULL
    )
  `;
  await sql`
    CREATE TABLE IF NOT EXISTS trades (
      id          BIGSERIAL PRIMARY KEY,
      session_id  UUID        NOT NULL REFERENCES trade_sessions(id) ON DELETE CASCADE,
      trade_id    INT         NOT NULL,
      side        TEXT        NOT NULL,
      price       NUMERIC     NOT NULL,
      qty         NUMERIC     NOT NULL,
      pnl         NUMERIC,
      reason      TEXT        NOT NULL,
      candle_time BIGINT      NOT NULL,
      created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
    )
  `;
  await sql`
    CREATE INDEX IF NOT EXISTS idx_trades_session
      ON trades (session_id, trade_id)
  `;
  schemaReady = true;
}
