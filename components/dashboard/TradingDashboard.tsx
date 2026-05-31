"use client";

import dynamic from "next/dynamic";
import { useTradingBot } from "@/hooks/useTradingBot";
import { HeroPanel } from "./HeroPanel";
import { ControlsPanel } from "./ControlsPanel";
import { MarketSnapshot } from "./MarketSnapshot";
import { PortfolioPanel } from "./PortfolioPanel";
import { PerformancePanel } from "./PerformancePanel";
import { TradeLogPanel } from "./TradeLogPanel";

const ChartPanel = dynamic(
  () => import("./ChartPanel").then((m) => ({ default: m.ChartPanel })),
  { ssr: false, loading: () => <div className="glass-panel col-span-full h-[460px] flex items-center justify-center text-brand-muted text-sm">Loading chart…</div> }
);

export function TradingDashboard() {
  const { config, setConfig, metrics, candles, indicators, subplot, setSubplot, togglePause, restart } = useTradingBot();

  return (
    <div className="min-h-screen p-4 md:p-6 flex flex-col gap-4">
      <HeroPanel metrics={metrics} config={config} />

      <ControlsPanel
        config={config}
        metrics={metrics}
        onConfigChange={setConfig}
        onTogglePause={togglePause}
        onRestart={restart}
      />

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <ChartPanel
          candles={candles}
          indicators={indicators}
          trades={metrics.trades}
          subplot={subplot}
          onSubplotChange={setSubplot}
        />
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        <MarketSnapshot metrics={metrics} />
        <PortfolioPanel metrics={metrics} config={config} />
        <PerformancePanel metrics={metrics} />
      </div>

      <TradeLogPanel metrics={metrics} />
    </div>
  );
}
