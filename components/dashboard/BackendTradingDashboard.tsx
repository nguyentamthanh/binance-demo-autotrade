"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ColorType,
  CrosshairMode,
  CandlestickSeries,
  LineSeries,
  LineStyle,
  createChart,
  createSeriesMarkers,
  type IChartApi,
  type ISeriesApi,
  type ISeriesMarkersPluginApi,
  type Time,
  type UTCTimestamp,
} from "lightweight-charts";

const API_BASE = process.env.NEXT_PUBLIC_BOT_API_BASE || "http://127.0.0.1:8000";
const TIMEFRAMES = ["5m", "15m", "1h", "4h", "1d"];

interface BotStatus {
  status: string;
  symbol: string;
  interval: string;
  leverage: number;
  trade_size_usdt: number;
  last_price: number | null;
  last_score: number;
  rsi: number | null;
  macd_hist: number | null;
  atr: number | null;
  direction: "none" | "long" | "short";
  position_amt: number;
  entry_price: number | null;
  unrealized_pnl: number;
  wallet: number;
  available: number;
  stop_loss: number | null;
  take_profit: number | null;
  liquidation: number | null;
  htf_bias: number;
  htf_interval: string;
  htf_method: string;
  precision_mode: boolean;
  precision_rule: string;
  error: string | null;
  events: Array<{ time: string; msg: string }>;
  trades: Array<{
    id: number;
    side: "LONG" | "SHORT";
    qty: number;
    entry_price: number;
    exit_price?: number;
    margin: number;
    total_fees?: number;
    net_pnl?: number;
    roe_pct?: number;
    opened_at: string;
    closed_at?: string;
    close_reason?: string;
  }>;
  aggregate: {
    count: number;
    wins: number;
    losses: number;
    gross_profit: number;
    gross_loss: number;
    net_pnl: number;
    total_fees: number;
    win_rate: number;
    profit_factor: number;
    last_n_count: number;
    last_n_wins: number;
    last_n_net: number;
    best_trade: number;
    worst_trade: number;
  };
}

interface Candle {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

interface ChartAnalysis {
  symbol: string;
  interval: string;
  candles: Candle[];
  overlays: Record<string, Array<number | null>> & {
    fibonacci?: {
      levels: Array<{
        key: "fib382" | "fib500" | "fib618" | "fib786";
        label: string;
        price: number;
        startTime: number;
        endTime: number;
      }>;
      swing: Array<{ time?: number; value?: number }>;
    } | null;
  };
  markers: Array<{
    time: number;
    position: "aboveBar" | "belowBar";
    color: string;
    shape: "arrowDown" | "arrowUp";
    text: string;
  }>;
  latestBuy: { text: string; confidence: number; price: number } | null;
  latestChecks: Array<{ name: string; ok: boolean; weight: number }>;
  latestRegime: {
    allow: boolean;
    reason: string;
    trend: string;
    structure: string;
    trap: string;
    adx: number;
    fib?: {
      ok: boolean;
      retrace?: number;
      fib382?: number;
      fib618?: number;
      fib786?: number;
    };
  } | null;
  indicatorSummary: {
    ema200: number | null;
    vwap: number | null;
    stochK: number | null;
    stochD: number | null;
    adx14: number | null;
    rsi14: number | null;
    macdHist: number | null;
    atr14: number | null;
  };
}

interface Preset {
  key: string;
  label: string;
}

interface SignalBacktest {
  summary: {
    candles: number;
    signals: number;
    trades: number;
    wins: number;
    losses: number;
    winRate: number;
    netPnl: number;
    profitFactor: number;
    slMult: number;
    tpMult: number;
  };
}

function fmt(value: number | null | undefined, digits = 2) {
  if (value == null || Number.isNaN(value)) return "-";
  return value.toLocaleString(undefined, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

function signed(value: number | null | undefined, suffix = "") {
  const n = value ?? 0;
  return `${n >= 0 ? "+" : ""}${fmt(n)}${suffix}`;
}

function lineData(candles: Candle[], values?: Array<number | null>) {
  if (!values) return [];
  return candles.flatMap((c, i) => {
    const value = values[i];
    return value == null ? [] : [{ time: c.time as UTCTimestamp, value }];
  });
}

function segmentData(startTime: number, endTime: number, value: number) {
  return [
    { time: startTime as UTCTimestamp, value },
    { time: endTime as UTCTimestamp, value },
  ];
}

function swingData(points?: Array<{ time?: number; value?: number }>) {
  return (points || []).flatMap((point) =>
    point.time == null || point.value == null
      ? []
      : [{ time: point.time as UTCTimestamp, value: point.value }]
  );
}

function Panel({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return (
    <div className={`rounded-[10px] border border-[#1f2a44] bg-[#121a2b] p-[14px] ${className}`}>
      {children}
    </div>
  );
}

function Label({ children }: { children: React.ReactNode }) {
  return <div className="text-[11px] uppercase tracking-[1px] text-[#8696b7]">{children}</div>;
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-2 py-1 text-[13px]">
      <span className="text-[#8696b7]">{label}</span>
      <span>{children}</span>
    </div>
  );
}

function Metric({
  label,
  value,
  tone = "neutral",
}: {
  label: string;
  value: string;
  tone?: "neutral" | "pos" | "neg" | "warn" | "muted";
}) {
  const toneClass = {
    neutral: "text-[#eaf0ff]",
    pos: "text-[#34d399]",
    neg: "text-[#f87171]",
    warn: "text-[#fbbf24]",
    muted: "text-[#8696b7]",
  }[tone];
  return (
    <Panel>
      <Label>{label}</Label>
      <div className={`mt-1 text-xl font-bold ${toneClass}`}>{value}</div>
    </Panel>
  );
}

export function BackendTradingDashboard() {
  const chartEl = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candleRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const markerRef = useRef<ISeriesMarkersPluginApi<Time> | null>(null);
  const lineRefs = useRef<Record<string, ISeriesApi<"Line">>>({});

  const [status, setStatus] = useState<BotStatus | null>(null);
  const [analysis, setAnalysis] = useState<ChartAnalysis | null>(null);
  const [backtest, setBacktest] = useState<SignalBacktest | null>(null);
  const [presets, setPresets] = useState<Preset[]>([]);
  const [selectedPreset, setSelectedPreset] = useState("");
  const [presetMsg, setPresetMsg] = useState("-");
  const [chartInterval, setChartInterval] = useState("5m");
  const [error, setError] = useState<string | null>(null);

  const fetchStatus = useCallback(async () => {
    const res = await fetch(`${API_BASE}/api/status`, { cache: "no-store" });
    if (!res.ok) throw new Error(`BE status ${res.status}`);
    setStatus((await res.json()) as BotStatus);
  }, []);

  const fetchAnalysis = useCallback(async () => {
    const res = await fetch(`${API_BASE}/api/chart-analysis?interval=${chartInterval}`, { cache: "no-store" });
    if (!res.ok) throw new Error(`BE chart ${res.status}`);
    setAnalysis((await res.json()) as ChartAnalysis);
  }, [chartInterval]);

  const fetchBacktest = useCallback(async () => {
    const res = await fetch(`${API_BASE}/api/signal-backtest`, { cache: "no-store" });
    if (!res.ok) throw new Error(`BE backtest ${res.status}`);
    setBacktest((await res.json()) as SignalBacktest);
  }, []);

  const fetchPresets = useCallback(async () => {
    const res = await fetch(`${API_BASE}/api/presets`, { cache: "no-store" });
    if (!res.ok) return;
    const data = (await res.json()) as { current: string | null; presets: Preset[] };
    setPresets(data.presets || []);
    setSelectedPreset(data.current || "");
  }, []);

  useEffect(() => {
    let cancelled = false;
    async function tick() {
      try {
        await Promise.all([fetchStatus(), fetchAnalysis()]);
        if (!cancelled) setError(null);
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : "Không kết nối được BE");
      }
    }
    tick();
    fetchPresets();
    const timer = window.setInterval(tick, 8000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [fetchAnalysis, fetchPresets, fetchStatus]);

  useEffect(() => {
    if (!chartEl.current || chartRef.current) return;
    const chart = createChart(chartEl.current, {
      height: 520,
      layout: { background: { type: ColorType.Solid, color: "#121a2b" }, textColor: "#8696b7" },
      grid: { vertLines: { color: "#1f2a44" }, horzLines: { color: "#1f2a44" } },
      crosshair: { mode: CrosshairMode.Normal },
      rightPriceScale: { borderColor: "#1f2a44" },
      timeScale: { borderColor: "#1f2a44", timeVisible: true },
    });
    chartRef.current = chart;
    candleRef.current = chart.addSeries(CandlestickSeries, {
      upColor: "#34d399",
      downColor: "#f87171",
      borderUpColor: "#34d399",
      borderDownColor: "#f87171",
      wickUpColor: "#34d399",
      wickDownColor: "#f87171",
    });
    markerRef.current = createSeriesMarkers(candleRef.current, []);
    lineRefs.current.ema21 = chart.addSeries(LineSeries, { color: "#34d399", lineWidth: 1, priceLineVisible: false });
    lineRefs.current.ema55 = chart.addSeries(LineSeries, { color: "#60a5fa", lineWidth: 1, priceLineVisible: false });
    lineRefs.current.ema200 = chart.addSeries(LineSeries, { color: "#fbbf24", lineWidth: 2, priceLineVisible: false });
    lineRefs.current.vwap = chart.addSeries(LineSeries, { color: "#a78bfa", lineWidth: 1, priceLineVisible: false });
    lineRefs.current.bbUpper = chart.addSeries(LineSeries, { color: "#64748b", lineWidth: 1, lineStyle: LineStyle.Dashed, priceLineVisible: false });
    lineRefs.current.bbLower = chart.addSeries(LineSeries, { color: "#64748b", lineWidth: 1, lineStyle: LineStyle.Dashed, priceLineVisible: false });
    lineRefs.current.fib382 = chart.addSeries(LineSeries, { color: "#38bdf8", lineWidth: 1, lineStyle: LineStyle.Dashed, priceLineVisible: false });
    lineRefs.current.fib500 = chart.addSeries(LineSeries, { color: "#fbbf24", lineWidth: 1, lineStyle: LineStyle.Dashed, priceLineVisible: false });
    lineRefs.current.fib618 = chart.addSeries(LineSeries, { color: "#f59e0b", lineWidth: 2, lineStyle: LineStyle.Dashed, priceLineVisible: false });
    lineRefs.current.fib786 = chart.addSeries(LineSeries, { color: "#fb7185", lineWidth: 1, lineStyle: LineStyle.Dashed, priceLineVisible: false });
    lineRefs.current.fibSwing = chart.addSeries(LineSeries, { color: "#eaf0ff", lineWidth: 1, lineStyle: LineStyle.SparseDotted, priceLineVisible: false });

    const resize = () => chart.applyOptions({ width: chartEl.current?.clientWidth || 900, height: 520 });
    resize();
    window.addEventListener("resize", resize);
    return () => {
      window.removeEventListener("resize", resize);
      chart.remove();
      chartRef.current = null;
    };
  }, []);

  useEffect(() => {
    if (!analysis || !candleRef.current) return;
    const candles = analysis.candles;
    candleRef.current.setData(candles.map((c) => ({
      time: c.time as UTCTimestamp,
      open: c.open,
      high: c.high,
      low: c.low,
      close: c.close,
    })));
    lineRefs.current.ema21?.setData(lineData(candles, analysis.overlays.ema21));
    lineRefs.current.ema55?.setData(lineData(candles, analysis.overlays.ema55));
    lineRefs.current.ema200?.setData(lineData(candles, analysis.overlays.ema200));
    lineRefs.current.vwap?.setData(lineData(candles, analysis.overlays.vwap));
    lineRefs.current.bbUpper?.setData(lineData(candles, analysis.overlays.bbUpper));
    lineRefs.current.bbLower?.setData(lineData(candles, analysis.overlays.bbLower));

    ["fib382", "fib500", "fib618", "fib786"].forEach((key) => lineRefs.current[key]?.setData([]));
    analysis.overlays.fibonacci?.levels.forEach((level) => {
      lineRefs.current[level.key]?.setData(segmentData(level.startTime, level.endTime, level.price));
    });
    lineRefs.current.fibSwing?.setData(swingData(analysis.overlays.fibonacci?.swing));
    markerRef.current?.setMarkers(analysis.markers.map((m) => ({ ...m, time: m.time as UTCTimestamp })));
    chartRef.current?.timeScale().fitContent();
  }, [analysis]);

  const htfText = useMemo(() => {
    if (!status) return "-";
    if (status.htf_bias > 0) return "BULL ▲";
    if (status.htf_bias < 0) return "BEAR ▼";
    return "NEUTRAL -";
  }, [status]);

  async function applyPreset() {
    if (!selectedPreset) {
      setPresetMsg("Chọn 1 preset trước");
      return;
    }
    setPresetMsg("Đang áp dụng...");
    const res = await fetch(`${API_BASE}/api/preset`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ preset: selectedPreset }),
    });
    const data = await res.json();
    if (!res.ok) {
      setPresetMsg(`Lỗi: ${data.error || res.status}`);
      return;
    }
    setPresetMsg(data.noop ? "Đã ở preset này." : `Áp dụng: ${data.label || selectedPreset}`);
    await Promise.all([fetchStatus(), fetchAnalysis(), fetchPresets()]);
  }

  async function resetStats() {
    await fetch(`${API_BASE}/api/reset-stats`, { method: "POST" });
    await fetchStatus();
  }

  const score = status?.last_score || 0;
  const scoreWidth = `${Math.min(50, Math.abs(score) / 2)}%`;
  const net = status?.aggregate.net_pnl || 0;

  return (
    <main className="min-h-screen bg-[#0b1220] p-5 font-mono text-[#eaf0ff]">
      <div className="mx-auto max-w-[1700px]">
        <header className="mb-4 flex flex-wrap items-center gap-3">
          <h1 className="m-0 text-lg font-bold">Binance Testnet Bot</h1>
          <span className={`rounded-full px-2 py-0.5 text-[11px] font-bold ${status?.status === "live" ? "bg-[#34d39926] text-[#34d399]" : "bg-[#fbbf2426] text-[#fbbf24]"}`}>
            {status?.status || "starting"}
          </span>
          <span className="text-xs text-[#8696b7]">FE duy nhất: Next.js :3000 · BE API: {API_BASE}</span>
          <div className="ml-auto flex gap-2">
            <button className="rounded-md border border-[#1f2a44] px-3 py-1.5 text-xs text-[#eaf0ff]" onClick={() => Promise.all([fetchStatus(), fetchAnalysis()])}>Refresh</button>
            <button className="rounded-md border border-[#1f2a44] px-3 py-1.5 text-xs text-[#eaf0ff]" onClick={fetchBacktest}>Backtest</button>
          </div>
        </header>

        {error && <Panel className="mb-3 border-[#f8717166] text-[#f87171]">{error}</Panel>}

        <section className="grid gap-3 [grid-template-columns:repeat(auto-fit,minmax(220px,1fr))]">
          <Panel>
            <Label>Symbol · Interval · Leverage</Label>
            <div className="mt-1 text-xl font-bold">{status ? `${status.symbol} · ${status.interval} · ${status.leverage}x` : "-"}</div>
            <div className="mt-3">
              <Label>Loại đầu tư (preset)</Label>
              <select
                className="mt-1 w-full rounded-md border border-[#1f2a44] bg-[#0b1220] px-2 py-1.5 text-xs text-[#eaf0ff]"
                value={selectedPreset}
                onChange={(e) => setSelectedPreset(e.target.value)}
              >
                <option value="">(custom · .env)</option>
                {presets.map((preset) => (
                  <option key={preset.key} value={preset.key}>{preset.key} - {preset.label}</option>
                ))}
              </select>
              <button className="mt-1.5 w-full rounded-md bg-[#60a5fa] px-2 py-1.5 text-xs font-bold text-[#07111f]" onClick={applyPreset}>
                Áp dụng preset
              </button>
              <div className="mt-1.5 text-[11px] text-[#8696b7]">{presetMsg}</div>
            </div>
          </Panel>

          <Metric label="Mark price" value={fmt(status?.last_price)} />
          <Panel>
            <Label>Wallet (USDT)</Label>
            <div className="mt-1 text-xl font-bold">{fmt(status?.wallet)}</div>
            <Row label="Available">{fmt(status?.available)}</Row>
          </Panel>
          <Panel>
            <Label>HTF bias (long-term direction)</Label>
            <div className={`mt-1 text-xl font-bold ${status && status.htf_bias < 0 ? "text-[#f87171]" : status && status.htf_bias > 0 ? "text-[#34d399]" : "text-[#8696b7]"}`}>{htfText}</div>
            <Row label="Source">{status ? `${status.htf_interval} · ${status.htf_method}` : "-"}</Row>
            <Row label="Precision mode"><span className={status?.precision_mode ? "text-[#34d399]" : "text-[#8696b7]"}>{status?.precision_mode ? "ON" : "OFF"}</span></Row>
            <div className="mt-1 text-[11px] text-[#8696b7]">{status?.precision_rule || "-"}</div>
          </Panel>
          <Panel>
            <Label>Composite Score (LTF)</Label>
            <div className="mt-1 text-xl font-bold">{score}</div>
            <div className="relative mt-2 h-2 overflow-hidden rounded bg-[#1f2a44]">
              <div
                className={`absolute inset-y-0 ${score >= 0 ? "left-1/2 bg-[#34d399]" : "right-1/2 bg-[#f87171]"}`}
                style={{ width: scoreWidth }}
              />
            </div>
            <Row label="RSI14">{fmt(status?.rsi, 2)}</Row>
            <Row label="MACD hist">{fmt(status?.macd_hist, 4)}</Row>
            <Row label="ATR14">{fmt(status?.atr, 2)}</Row>
          </Panel>
          <Panel>
            <Label>Position</Label>
            <div className={`mt-1 text-xl font-bold ${status?.direction === "long" ? "text-[#34d399]" : status?.direction === "short" ? "text-[#f87171]" : "text-[#8696b7]"}`}>
              {status?.direction === "none" ? "FLAT" : status?.direction.toUpperCase() || "FLAT"}
            </div>
            <Row label="Size">{fmt(Math.abs(status?.position_amt || 0), 4)}</Row>
            <Row label="Entry">{fmt(status?.entry_price)}</Row>
            <Row label="uPnL"><span className={(status?.unrealized_pnl || 0) >= 0 ? "text-[#34d399]" : "text-[#f87171]"}>{signed(status?.unrealized_pnl)}</span></Row>
            <Row label="SL">{fmt(status?.stop_loss)}</Row>
            <Row label="TP">{fmt(status?.take_profit)}</Row>
            <Row label="Liq.">{fmt(status?.liquidation)}</Row>
          </Panel>
        </section>

        <section className="mt-3 grid gap-3 xl:grid-cols-[minmax(0,1fr)_340px]">
          <Panel className="p-0">
            <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#1f2a44] p-[14px]">
              <div>
                <Label>Đồ thị giá + điểm mua tối ưu</Label>
                <div className="mt-2 flex flex-wrap gap-3 text-[11px] text-[#8696b7]">
                  <span className="text-[#34d399]">EMA21</span>
                  <span className="text-[#60a5fa]">EMA55</span>
                  <span className="text-[#fbbf24]">EMA200</span>
                  <span className="text-[#a78bfa]">VWAP</span>
                  <span>Bollinger</span>
                  <span className="text-[#38bdf8]">Fib 0.382</span>
                  <span className="text-[#f59e0b]">Fib 0.500/0.618</span>
                  <span className="text-[#fb7185]">Fib 0.786</span>
                </div>
              </div>
              <div className="flex flex-col items-end gap-2">
                <div className="flex gap-1 rounded-lg border border-[#1f2a44] bg-[#0b1220] p-1">
                  {TIMEFRAMES.map((interval) => (
                    <button
                      key={interval}
                      className={`rounded-md px-2 py-1 text-[11px] font-bold ${chartInterval === interval ? "bg-[#60a5fa] text-[#07111f]" : "text-[#8696b7] hover:bg-white/10"}`}
                      onClick={() => setChartInterval(interval)}
                    >
                      {interval.toUpperCase()}
                    </button>
                  ))}
                </div>
                <span className="text-xs text-[#8696b7]">{analysis ? `${analysis.symbol} ${analysis.interval}` : "-"}</span>
              </div>
            </div>
            <div ref={chartEl} className="h-[520px] w-full" />
          </Panel>

          <Panel>
            <Label>BUY gần nhất</Label>
            <div className="mt-2 rounded-lg border border-[#1f2a44] bg-white/[0.02] p-3">
              <div className="text-lg font-bold text-[#34d399]">{analysis?.latestBuy?.text || "Chưa có"}</div>
              <div className="mt-1 text-xs text-[#8696b7]">{analysis?.latestBuy ? `${fmt(analysis.latestBuy.price)} USDT` : "BE chưa đánh dấu điểm mua trong chart hiện tại"}</div>
            </div>
            <div className={`mt-3 rounded-lg border p-3 text-sm ${analysis?.latestRegime?.allow ? "border-[#34d39955] bg-[#34d39912] text-[#34d399]" : "border-[#f8717155] bg-[#f8717112] text-[#f87171]"}`}>
              Regime: {analysis?.latestRegime ? `${analysis.latestRegime.trend}/${analysis.latestRegime.structure}` : "-"} · trap {analysis?.latestRegime?.trap || "-"} · ADX {fmt(analysis?.latestRegime?.adx, 1)}
              <div className="mt-1 text-xs opacity-80">{analysis?.latestRegime?.reason || "-"}</div>
              {analysis?.latestRegime?.fib && (
                <div className="mt-2 rounded-md bg-black/20 p-2 text-xs text-[#eaf0ff]">
                  Fib {analysis.latestRegime.fib.ok ? "OK" : "chưa OK"} · retrace {fmt((analysis.latestRegime.fib.retrace ?? 0) * 100, 1)}%
                  <br />
                  0.382 {fmt(analysis.latestRegime.fib.fib382)} · 0.618 {fmt(analysis.latestRegime.fib.fib618)} · 0.786 {fmt(analysis.latestRegime.fib.fib786)}
                </div>
              )}
            </div>
            <div className="mt-3 grid gap-1.5">
              {(analysis?.latestChecks || []).map((check) => (
                <div key={check.name} className={`flex justify-between rounded-lg border px-3 py-2 text-xs ${check.ok ? "border-[#34d39955] bg-[#34d39912] text-[#34d399]" : "border-[#1f2a44] bg-white/[0.02] text-[#8696b7]"}`}>
                  <span>{check.ok ? "✓" : "·"} {check.name}</span>
                  <span>{check.weight}</span>
                </div>
              ))}
            </div>
            <div className="mt-3 rounded-lg border border-[#1f2a44] bg-white/[0.02] p-3 text-xs leading-6 text-[#8696b7]">
              <Label>Indicator thêm</Label>
              EMA200: {fmt(analysis?.indicatorSummary.ema200)} · VWAP: {fmt(analysis?.indicatorSummary.vwap)}
              <br />
              RSI14: {fmt(analysis?.indicatorSummary.rsi14, 2)} · MACD: {fmt(analysis?.indicatorSummary.macdHist, 4)} · ATR14: {fmt(analysis?.indicatorSummary.atr14, 2)}
              <br />
              Stoch K/D: {fmt(analysis?.indicatorSummary.stochK, 1)} / {fmt(analysis?.indicatorSummary.stochD, 1)} · ADX14: {fmt(analysis?.indicatorSummary.adx14, 1)}
            </div>
          </Panel>
        </section>

        <section className="mt-3 grid gap-3 lg:grid-cols-3">
          <Panel>
            <div className="flex items-center justify-between">
              <Label>Tổng kết các lệnh</Label>
              <button className="rounded-md border border-[#1f2a44] px-2 py-1 text-[11px] text-[#8696b7]" onClick={resetStats}>Reset stats</button>
            </div>
            <Row label="Tổng lệnh">{status?.aggregate.count || 0}</Row>
            <Row label="Thắng/Thua"><span><span className="text-[#34d399]">{status?.aggregate.wins || 0}</span> / <span className="text-[#f87171]">{status?.aggregate.losses || 0}</span></span></Row>
            <Row label="Win rate">{status?.aggregate.count ? `${fmt(status.aggregate.win_rate, 1)}%` : "-"}</Row>
            <Row label="Net PnL"><span className={net >= 0 ? "text-[#34d399]" : "text-[#f87171]"}>{signed(net, " USDT")}</span></Row>
            <Row label="Profit factor">{status?.aggregate.profit_factor ? fmt(status.aggregate.profit_factor, 2) : "-"}</Row>
            <Row label="10 lệnh gần">{status ? `${status.aggregate.last_n_count} lệnh · ${signed(status.aggregate.last_n_net)} · ${status.aggregate.last_n_wins}W` : "-"}</Row>
          </Panel>

          <Panel>
            <Label>Backtest công thức hiện tại</Label>
            <Row label="Dữ liệu">{backtest?.summary.candles || 0} nến</Row>
            <Row label="BUY signals">{backtest?.summary.signals || 0}</Row>
            <Row label="Lệnh test">{backtest?.summary.trades || 0}</Row>
            <Row label="Win/Loss">{backtest?.summary.wins || 0}/{backtest?.summary.losses || 0}</Row>
            <Row label="Win rate">{fmt(backtest?.summary.winRate, 1)}%</Row>
            <Row label="Net PnL">{fmt(backtest?.summary.netPnl)} USDT</Row>
            <Row label="PF / ATR">{fmt(backtest?.summary.profitFactor, 2)} · SLx{backtest?.summary.slMult ?? "-"} TPx{backtest?.summary.tpMult ?? "-"}</Row>
          </Panel>

          <Panel>
            <Label>Event log</Label>
            <div className="mt-2 max-h-48 overflow-auto text-xs leading-6 text-[#8696b7]">
              {(status?.events || []).map((event, index) => (
                <div key={`${event.time}-${index}`} className="border-b border-dashed border-[#1f2a44] py-1">
                  <span className="mr-2 text-[#eaf0ff]">{event.time}</span>{event.msg}
                </div>
              ))}
            </div>
            {status?.error && <div className="mt-2 text-xs text-[#f87171]">⚠ {status.error}</div>}
          </Panel>
        </section>

        <Panel className="mt-3 overflow-auto">
          <Label>Lệnh đã đóng</Label>
          <table className="mt-3 w-full min-w-[980px] border-collapse text-left text-xs">
            <thead className="text-[#8696b7]">
              <tr className="border-b border-[#1f2a44]">
                <th className="px-2 py-1">#</th>
                <th>Side</th>
                <th>Entry</th>
                <th>Exit</th>
                <th>Qty</th>
                <th>Margin</th>
                <th>Fees</th>
                <th>Net PnL</th>
                <th>ROE</th>
                <th>Open→Close</th>
                <th>Reason</th>
              </tr>
            </thead>
            <tbody>
              {(status?.trades || []).length === 0 ? (
                <tr><td colSpan={11} className="py-3 text-center text-[#8696b7]">Chưa có lệnh nào đóng. Đang chờ tín hiệu...</td></tr>
              ) : (
                status!.trades.slice().reverse().map((trade) => (
                  <tr key={trade.id} className="border-b border-[#1f2a44]">
                    <td className="px-2 py-1">{trade.id}</td>
                    <td className={trade.side === "LONG" ? "text-[#34d399]" : "text-[#f87171]"}>{trade.side}</td>
                    <td>{fmt(trade.entry_price)}</td>
                    <td>{fmt(trade.exit_price)}</td>
                    <td>{fmt(trade.qty, 4)}</td>
                    <td>{fmt(trade.margin)}</td>
                    <td className="text-[#8696b7]">{fmt(trade.total_fees, 3)}</td>
                    <td className={(trade.net_pnl || 0) >= 0 ? "text-[#34d399]" : "text-[#f87171]"}>{signed(trade.net_pnl)}</td>
                    <td className={(trade.roe_pct || 0) >= 0 ? "text-[#34d399]" : "text-[#f87171]"}>{signed(trade.roe_pct, "%")}</td>
                    <td className="text-[#8696b7]">{trade.opened_at} → {trade.closed_at || "-"}</td>
                    <td className="text-[#8696b7]">{trade.close_reason || ""}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </Panel>
      </div>
    </main>
  );
}
