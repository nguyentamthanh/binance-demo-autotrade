# Plan: Migrate Binance Demo Autotrade to Next.js 15 + Bun + Tailwind v4

**Owner:** planner agent
**Target stack:** Next.js 15 (App Router) · Bun · TypeScript · Tailwind CSS v4 · shadcn/ui · Lucide · lightweight-charts v4 · Vercel
**Source:** vanilla JS/CSS SPA served by `server.py` (no build step)
**Mode:** Full rebuild — preserve every feature of the current `app.js` (~833 lines) inside a modern Next.js codebase

---

## 1. Context

The current app is a single-page browser demo with three hand-written files (`index.html`, `styles.css`, `app.js`) served by a tiny Python static server. It already implements a complete paper-trading bot:

- **Indicators:** EMA(9/21/55), RSI(14), MACD(12,26,9), Bollinger Bands(20,2), ATR(14).
- **Composite scoring:** four +/-25 buckets summed into a -100..+100 score; long if score >= +50, short (futures only) if <= -50.
- **Execution:** spot (long-only) vs futures (long/short, leverage 1-20x, margin + liquidation price).
- **Risk:** ATR-based stop loss (1.5x) and take profit (3.0x), 1-bar cooldown after exit.
- **Data:** REST seed of 100 klines + WebSocket `@kline_<interval>` stream for live updates, with auto-reconnect.
- **Charts:** lightweight-charts main candle pane with EMA overlays + bottom subplot toggling RSI / MACD; trade markers placed on the candle pane.
- **Analytics:** win rate, profit factor, max drawdown, total return, avg win/loss.
- **Aesthetic:** dark glassmorphism (`rgba(9,20,35,0.82)` panel, `backdrop-filter: blur(14px)`, radial accent glows, Space Grotesk).

The migration must preserve **all** of the above while moving to a typed, componentized Next.js architecture deployable to Vercel with zero functional regression.

---

## 2. Work Objectives

1. Reproduce every feature in a strict TypeScript codebase with deterministic pure-function indicators (testable in isolation).
2. Replace the direct browser-to-Binance REST call with a server route `/api/klines` (CORS-free, cacheable, key-free) while keeping the WebSocket client-side (Vercel does not host long-lived sockets).
3. Centralize all bot state in a single `useTradingBot()` React hook that owns timers, the socket, indicators, and trade actions.
4. Rebuild the UI with shadcn/ui + Lucide on a Tailwind v4 dark glassmorphism theme that matches (or improves) the existing palette.
5. Ship a clean Vercel deployment using Bun as package manager and Next.js's native runtime (Node) for routes.

---

## 3. Guardrails

### Must Have
- Next.js 15 App Router, React 19, TypeScript `strict: true`.
- Tailwind v4 with `@import "tailwindcss";` CSS-first config (no `tailwind.config.ts` required).
- Bun lockfile (`bun.lock`) committed; scripts driven by `bun run`.
- Pure-function indicators in `lib/indicators.ts` with no DOM/window references — must compile under both Node (route handler) and browser.
- `/api/klines` proxies `https://api.binance.com/api/v3/klines` with input validation (whitelist symbol + interval) and `revalidate: 5` (or `Cache-Control: s-maxage=5, stale-while-revalidate=30`).
- WebSocket stays in the browser; reconnect-with-backoff behavior preserved.
- Feature parity: spot vs futures mode, leverage 1-20x, ATR SL/TP, composite score thresholds (+/-50), cooldown, liquidation price, all 6 portfolio metrics, all 6 performance metrics, trade log with markers on chart.
- All 4 pairs (BTC/ETH/BNB/SOL USDT) and 4 intervals (1m/5m/15m/1h).
- Dark glassmorphism aesthetic preserved or improved (gradient bg, blur, radial accents, gold eyebrow).
- Responsive: 2-col hero/grid -> 1-col under 960px, chart shrinks under 640px.
- ESLint + TypeScript both pass with zero errors.
- `bun run build` succeeds locally before any deploy claim.

### Must NOT Have
- No real Binance API keys. No authenticated endpoints. No order placement code paths anywhere.
- No server-side WebSocket relay (incompatible with Vercel serverless; client connects directly to `wss://stream.binance.com:9443`).
- No global mutable singletons in client code outside React state / refs.
- No `any` types in indicator or strategy modules.
- No `useEffect` indicator recomputation that re-runs on every render — derive once per candle update inside the hook.
- No retention of the legacy files (`app.js`, `index.html`, `styles.css`, `server.py`, `__pycache__/`) — they get deleted in step 5.
- No leftover `tailwind.config.js` (v4 is CSS-first).
- No `pages/` directory.

---

## 4. Target Directory Structure

```
binance-demo-autotrade/
├── .omc/                          (existing)
├── app/
│   ├── api/
│   │   └── klines/
│   │       └── route.ts            # GET proxy to Binance REST klines
│   ├── globals.css                 # Tailwind v4 import + theme tokens + glass utilities
│   ├── layout.tsx                  # Root layout: fonts, metadata, body bg
│   └── page.tsx                    # Single-page dashboard (server component shell)
├── components/
│   ├── dashboard/
│   │   ├── TradingDashboard.tsx    # Client root, wires useTradingBot to all panels
│   │   ├── HeroPanel.tsx           # Title + status card (stream / symbol / mode / strategy)
│   │   ├── ControlsPanel.tsx       # Symbol/interval/mode/leverage/size/cash + restart/pause
│   │   ├── ChartPanel.tsx          # lightweight-charts main + subplot, RSI/MACD toggle
│   │   ├── MarketSnapshot.tsx      # 6-tile market metrics
│   │   ├── PortfolioPanel.tsx      # 6-tile portfolio metrics
│   │   ├── PerformancePanel.tsx    # 6-tile performance metrics
│   │   └── TradeLogPanel.tsx       # Trades table + running/paused mini-status
│   └── ui/                         # shadcn/ui generated primitives
│       ├── button.tsx
│       ├── card.tsx
│       ├── badge.tsx
│       ├── select.tsx
│       ├── input.tsx
│       ├── label.tsx
│       └── table.tsx
├── hooks/
│   └── useTradingBot.ts            # All state, socket, indicators, trade actions
├── lib/
│   ├── indicators.ts               # calcEMA, calcRSI, calcMACD, calcBB, calcATR (pure)
│   ├── strategy.ts                 # calcCompositeScore, decideAction, ATR risk helpers
│   ├── execution.ts                # openPosition, closePosition, checkRiskExits, stats
│   ├── binance.ts                  # parseKlineRest, parseKlineWs, WS URL builders
│   ├── format.ts                   # formatMoney, formatNumber, formatPercent
│   ├── types.ts                    # Candle, Trade, BotState, Mode, Direction, Interval...
│   ├── constants.ts                # SYMBOLS, INTERVALS, default config, score thresholds
│   └── utils.ts                    # cn() helper from shadcn
├── public/
│   └── favicon.ico
├── .gitignore
├── .eslintrc.json                  # next/core-web-vitals + typescript
├── bun.lock
├── next.config.ts
├── package.json
├── postcss.config.mjs              # { plugins: { "@tailwindcss/postcss": {} } }
├── tsconfig.json
├── vercel.json                     # framework hint + optional region
├── components.json                 # shadcn/ui config
└── README.md                       # Updated for Next.js workflow
```

**Files to delete:** `app.js`, `index.html`, `styles.css`, `server.py`, `__pycache__/`. Keep `.omc/`, replace `README.md`.

---

## 5. Dependencies (package.json)

```jsonc
{
  "name": "binance-demo-autotrade",
  "private": true,
  "version": "1.0.0",
  "scripts": {
    "dev": "next dev",
    "build": "next build",
    "start": "next start",
    "lint": "next lint",
    "typecheck": "tsc --noEmit"
  },
  "dependencies": {
    "next": "15.1.6",
    "react": "19.0.0",
    "react-dom": "19.0.0",
    "lightweight-charts": "4.2.2",
    "lucide-react": "0.469.0",
    "class-variance-authority": "0.7.1",
    "clsx": "2.1.1",
    "tailwind-merge": "2.6.0",
    "@radix-ui/react-slot": "1.1.1",
    "@radix-ui/react-select": "2.1.4",
    "@radix-ui/react-label": "2.1.1"
  },
  "devDependencies": {
    "typescript": "5.7.3",
    "@types/node": "22.10.5",
    "@types/react": "19.0.7",
    "@types/react-dom": "19.0.3",
    "tailwindcss": "4.0.0",
    "@tailwindcss/postcss": "4.0.0",
    "postcss": "8.5.1",
    "eslint": "9.18.0",
    "eslint-config-next": "15.1.6"
  }
}
```

Pin to caret-free exact versions to keep CI / Vercel deterministic. Adjust to latest stable at execution time if any of the above has shipped a newer patch — the agent should verify with `bun outdated` after install and bump within the same minor.

---

## 6. Implementation Steps

### Step 1 — Scaffold the Next.js + Bun project

**Goal:** clean baseline that builds and serves "hello" before any feature work.

Actions:
1. `bun create next-app@latest .` answering: TypeScript yes, ESLint yes, Tailwind no (we install v4 manually), App Router yes, `src/` no, import alias `@/*`, Turbopack yes. If the scaffolder refuses to write into a non-empty directory, scaffold into `tmp-next/` then move files up and remove the temp folder.
2. Manually install Tailwind v4 + PostCSS:
   - `bun add -d tailwindcss@4 @tailwindcss/postcss@4 postcss@8`
   - Create `postcss.config.mjs`: `export default { plugins: { "@tailwindcss/postcss": {} } };`
3. Replace `app/globals.css` with `@import "tailwindcss";` plus `@theme` tokens (colors, fonts) and custom `.glass-panel` utility (`@layer components`).
4. Install runtime deps: `bun add next@15 react@19 react-dom@19 lightweight-charts@4 lucide-react class-variance-authority clsx tailwind-merge`.
5. Initialize shadcn/ui: `bunx shadcn@latest init` (style: new-york, base: zinc, css var: yes), then `bunx shadcn@latest add button card badge select input label table`.
6. Delete legacy files: `app.js`, `index.html`, `styles.css`, `server.py`, `__pycache__/`.

**Acceptance criteria:**
- `bun run dev` serves a working page at `localhost:3000`.
- `bun run build && bun run start` works.
- `bunx tsc --noEmit` is clean.
- `components/ui/{button,card,badge,select,input,label,table}.tsx` exist.
- Legacy files are gone.

---

### Step 2 — Port indicators, strategy, execution, and types (pure TS)

**Goal:** the full bot brain compiles and is unit-testable without React or DOM.

Actions:
1. `lib/types.ts`: define `Symbol = "btcusdt" | "ethusdt" | "bnbusdt" | "solusdt"`, `Interval = "1m" | "5m" | "15m" | "1h"`, `Mode = "spot" | "futures"`, `Direction = "none" | "long" | "short"`, `Candle`, `Trade`, `Stats`, `Position`, `BotConfig`, `IndicatorSeries`.
2. `lib/indicators.ts`: port `calcEMA`, `calcRSI`, `calcMACD`, `calcBB`, `calcATR` 1:1 from `app.js` lines 113-197, signatures returning `(number | null)[]` to preserve front-padding alignment. Add `computeIndicators(candles): IndicatorSeries` that returns all series in one object (no mutation).
3. `lib/strategy.ts`: port `calcCompositeScore` (lines 222-262) as a pure function taking `(candles, indicators)`. Export `THRESHOLD = 50`. Add `decideAction(score, direction, mode, cooldown)` returning a discriminated union: `{ type: "open"; direction: "long" | "short"; reason: string }` / `{ type: "close"; reason: string }` / `{ type: "hold" }`. Add `atrRiskLevels(price, atr, direction)` returning `{ stopLoss, takeProfit }` using 1.5x / 3.0x.
4. `lib/execution.ts`: pure helpers `calcFuturesPnL`, `calcLiquidationPrice`, `getEquity`, `applyOpen`, `applyClose`, `applyStats(pnl, stats, peakEquity, equity, startingCash)`. All return new state objects (no mutation) so they can be used inside React state updates.
5. `lib/binance.ts`: `parseKlineRest(raw: unknown[]): Candle`, `parseKlineWs(msg: BinanceKlineMsg): { candle: Candle; closed: boolean }`, `wsUrl(symbol, interval)`. Tight type guards for inputs.
6. `lib/constants.ts`: `SYMBOLS`, `INTERVALS`, `DEFAULT_CONFIG = { startingCash: 10000, tradeSizeUsdt: 250, leverage: 10, symbol: "btcusdt", interval: "1m", mode: "spot" }`, `SCORE_THRESHOLD = 50`, `MIN_CANDLES = 60`, `MAX_CANDLES = 500`.
7. `lib/format.ts`: port `formatMoney`, `formatNumber`, `formatPercent` exactly.

**Acceptance criteria:**
- `bunx tsc --noEmit` passes.
- No file in `lib/` imports `react`, `next`, or anything DOM-specific.
- Running indicators against a known fixture (paste 30 mock candles into a one-off script) returns the same series as the legacy `app.js` would have on the same input (manual sanity diff is sufficient for paper-trading demo).
- `decideAction` matches legacy behavior: score >= +50 + flat -> long; score <= -50 + flat + futures -> short; long + score < 0 -> close; short + score > 0 -> close; cooldown decrements and blocks.

---

### Step 3 — Implement `/api/klines` route and `useTradingBot` hook

**Goal:** server proxy live, single hook owns runtime state, ready to wire into UI.

Actions:
1. `app/api/klines/route.ts`:
   - Export `GET(req)`.
   - Parse `symbol`, `interval`, `limit` from `req.nextUrl.searchParams`.
   - Validate against `SYMBOLS` / `INTERVALS` allowlists; clamp `limit` to `[1, 1000]` (default 100).
   - `fetch("https://api.binance.com/api/v3/klines?...", { next: { revalidate: 5 } })`.
   - On 4xx/5xx, return `NextResponse.json({ error }, { status: 502 })`.
   - On success, map raw rows via `parseKlineRest` and return `NextResponse.json(candles, { headers: { "Cache-Control": "s-maxage=5, stale-while-revalidate=30" } })`.
2. `hooks/useTradingBot.ts` (client hook):
   - State shape mirrors legacy `state` but split into `config`, `position`, `series`, `trades`, `stats`, `runtime` (cooldown, isPaused, connectionStatus, lastScore).
   - Refs: `socketRef`, `reconnectTimerRef`.
   - `restart(newConfig?)`: resets state, calls `loadHistory()`, then `connect()`.
   - `loadHistory()`: `fetch("/api/klines?symbol=...&interval=...&limit=100")`, set candles, recompute indicators.
   - `connect()`: open `wss://stream.binance.com:9443/ws/${symbol}@kline_${interval}`, on message: update last candle (or push new), recompute indicators, recompute score, run risk check, on `k.x === true` run strategy. On close: reconnect with 1.5s backoff (preserve legacy behavior). On error: set `connectionStatus = "error"`.
   - `togglePause()`, `setSubplot("rsi" | "macd")`.
   - Cleanup on unmount: close socket, clear timer.
   - Return: `{ config, setConfig, position, series, trades, stats, runtime, restart, togglePause, lastScore, subplot, setSubplot }`.
3. Wire `setConfig` changes (symbol/interval/mode/leverage/tradeSize/startingCash) to auto-call `restart` to match the legacy behavior on lines 800-806.

**Acceptance criteria:**
- `curl "http://localhost:3000/api/klines?symbol=btcusdt&interval=1m&limit=5"` returns 5 candle objects.
- Invalid symbol returns 400.
- Hook compiles, no eslint warnings, no `any`.
- Manual mount inside a throwaway test page logs `connectionStatus` transitions: `idle -> live` within 3s.

---

### Step 4 — Build the UI: layout, panels, chart, theme

**Goal:** dashboard renders, looks like the original (or better), and consumes the hook.

Actions:
1. `app/globals.css`: Tailwind v4 import; `@theme` block defining the legacy palette as CSS custom properties (`--color-green: oklch(...)` etc.) for the green/red/gold/blue/orange + bg/panel/border/text/muted. Add body background using the three radial gradients + linear gradient from legacy. Import Space Grotesk from Google fonts via `next/font/google` in the layout, expose as `--font-sans`. Define `.glass-panel { @apply rounded-3xl border border-white/10 bg-[rgb(9_20_35/0.82)] backdrop-blur-xl shadow-[0_24px_50px_rgba(0,0,0,0.28)]; }`.
2. `app/layout.tsx`: server component, sets metadata (`title`, `description`), loads Space Grotesk font, wraps `{children}` in a `<body>` with the gradient background classes.
3. `app/page.tsx`: server component returning `<TradingDashboard />`.
4. `components/dashboard/TradingDashboard.tsx`: `"use client"`, calls `useTradingBot()`, lays out the page in a centered `max-w-[1240px]` container, renders HeroPanel + ControlsPanel + ChartPanel + (MarketSnapshot, PortfolioPanel) grid + (PerformancePanel, TradeLogPanel) grid. Responsive: `grid md:grid-cols-2` etc.
5. `HeroPanel`: title + lead + status `<Card>` with 4 rows; uses `<Badge>` for status pill (variants: live=green, idle=gold, error=red) and Lucide `Activity` icon.
6. `ControlsPanel`: shadcn `<Select>` for symbol/interval/mode, `<Input type="number">` for leverage (only when mode=futures)/tradeSize/startingCash, two `<Button>`s (primary gradient `from-emerald-400 to-sky-500` for Restart, ghost for Pause). Use `<Label>`.
7. `ChartPanel`: client component owning two `useRef<HTMLDivElement>` and a `useEffect` that creates `LightweightCharts.createChart` on mount and destroys on unmount. Receives `candles`, `series` (indicators), `trades`, `subplot`, `setSubplot` from props. Sync visible logical range from main to sub via `subscribeVisibleLogicalRangeChange`. Render EMA legend dots with the three colors. Trade markers via `candleSeries.setMarkers(...)` recomputed when `trades` change. RSI/MACD toggle buttons styled as pill `<Button variant="ghost" size="sm">` with `data-active` class.
8. `MarketSnapshot`: 6-tile grid using `<Card>` -> internal `grid grid-cols-2 lg:grid-cols-3 gap-3` with metric tiles. Color RSI green/red based on overbought/oversold, MACD by sign, score by threshold.
9. `PortfolioPanel`: 6 tiles (cash, position, equity, pnl, margin, liquidation). Margin/liq hidden or shown "-" in spot mode.
10. `PerformancePanel`: 6 tiles (winRate, profitFactor, maxDrawdown, totalReturn, avgWin, avgLoss).
11. `TradeLogPanel`: shadcn `<Table>` with last 50 trades reversed; LONG/BUY rows tinted green, SELL/COVER rows red, P&L colored. Mini-status `<Badge>` "Running" / "Paused".
12. Lucide icons: `Activity` (status), `Play`/`Pause` (button), `RotateCcw` (restart), `TrendingUp`/`TrendingDown` (metric tiles), `LineChart` (chart header), `Wallet`, `BarChart3`, `History`.

**Acceptance criteria:**
- Visual review: glassmorphism panels, gradient bg, Space Grotesk, gold eyebrow accent all present.
- All controls work, switching mode toggles leverage visibility, changing any input restarts the bot.
- Chart renders candles, EMA overlays, and a subplot; toggle swaps RSI <-> MACD; main and sub timescale stay in sync.
- Trade markers appear on the candle chart when paper trades fire.
- Responsive: stacks to one column under 960px, chart shrinks under 640px.
- Lighthouse desktop accessibility >= 90 (semantic headings, labels on inputs).

---

### Step 5 — Verify, configure Vercel, clean up, deploy

**Goal:** production-ready and demonstrably working.

Actions:
1. `vercel.json`:
   ```json
   { "framework": "nextjs", "buildCommand": "bun run build", "installCommand": "bun install" }
   ```
2. `next.config.ts`: keep minimal — `export default { reactStrictMode: true } satisfies NextConfig;`. No `images.domains` needed (no remote images).
3. `.gitignore`: add `node_modules`, `.next`, `out`, `.vercel`, `*.local`, `__pycache__`.
4. README rewrite: install (`bun install`), dev (`bun run dev`), build (`bun run build`), deploy (`vercel`), feature list, disclaimer that no real orders are placed.
5. Manual verification checklist (run locally):
   - `bun install` succeeds with no peer-dep errors.
   - `bun run lint` clean.
   - `bunx tsc --noEmit` clean.
   - `bun run build` produces `.next/` with no warnings about missing deps or Edge incompatibility.
   - `bun run start`, open `localhost:3000`, exercise: switch symbol, switch interval, toggle mode, change leverage, change trade size, restart, pause/resume, toggle RSI/MACD. Confirm WebSocket goes live within 3 seconds and candles update.
   - Force a paper trade by temporarily lowering threshold to 10 in dev only, confirm marker appears and trade log row renders with correct color; revert threshold to 50.
   - Stop the laptop wifi briefly to confirm reconnect logic; restore and confirm status returns to `live`.
6. Deploy: `vercel --prod` (or push to a branch + Vercel Git integration). Confirm `/api/klines?symbol=btcusdt&interval=1m&limit=5` returns 200 from the deployed URL.

**Acceptance criteria:**
- Production URL loads in under 3s on cold cache.
- All controls work in production.
- `/api/klines` returns 200 with `Cache-Control: s-maxage=5, stale-while-revalidate=30`.
- No console errors.
- Legacy files (`app.js`, `index.html`, `styles.css`, `server.py`, `__pycache__/`) are absent from repo.

---

## 7. Task Flow Summary

```
Step 1: Scaffold (Next 15 + Bun + Tailwind v4 + shadcn) -> hello-world boot
   |
Step 2: Pure TS port (types, indicators, strategy, execution, binance, format)
   |
Step 3: API route + useTradingBot hook -> end-to-end data flow verified
   |
Step 4: UI components (layout, panels, chart, theme) -> visual feature parity
   |
Step 5: Vercel config + verification + deploy -> production URL
```

---

## 8. Verification Checklist (Final)

- [ ] `bun install` runs clean
- [ ] `bun run lint` zero errors
- [ ] `bunx tsc --noEmit` zero errors
- [ ] `bun run build` succeeds
- [ ] `/api/klines` proxy returns valid candles, rejects bad input
- [ ] WebSocket connects to Binance and updates last candle live
- [ ] All 5 indicators compute and chart correctly (EMA overlays, RSI/MACD subplot)
- [ ] Composite scoring opens/closes paper trades exactly as legacy at thresholds +/-50
- [ ] Spot mode disables short entries; futures mode allows both
- [ ] Leverage 1-20x changes margin used and liquidation price
- [ ] ATR-based SL (1.5x) and TP (3.0x) trigger correctly
- [ ] Performance metrics (win rate / profit factor / max DD / total return / avg win / avg loss) update after each closed trade
- [ ] Trade log shows last trades with correct color + P&L
- [ ] Trade markers render on candle chart
- [ ] Pause/Resume and Restart buttons behave correctly
- [ ] Reconnect after socket drop works (1.5s backoff)
- [ ] Responsive layout works at 1440 / 1024 / 768 / 375
- [ ] Dark glassmorphism aesthetic preserved
- [ ] Deployed to Vercel, production URL functional
- [ ] Legacy files deleted, README updated

---

## 9. Open Questions

None blocking. Default assumptions used (and worth confirming with the user post-handoff):
- Bun is installed locally and on Vercel's Bun builder is acceptable (Vercel auto-detects via `bun.lock`).
- No persistence layer required — page refresh resets the paper portfolio (matches legacy).
- No authentication / multi-user (single demo dashboard).
- Threshold values, ATR multipliers, and cooldown match legacy exactly; no parameter tuning UI requested.

---

## 10. Handoff

When ready: `/oh-my-claudecode:start-work nextjs-migration`
