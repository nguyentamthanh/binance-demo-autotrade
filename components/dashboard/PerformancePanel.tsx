"use client";

import { Card, CardHeader, CardTitle, CardContent } from "@/components/ui/card";
import { MetricTile } from "@/components/ui/metric-tile";
import type { BotMetrics } from "@/lib/types";
import { formatMoney, formatPercent, formatNumber } from "@/lib/format";

interface PerformancePanelProps {
  metrics: BotMetrics;
}

export function PerformancePanel({ metrics }: PerformancePanelProps) {
  const { stats } = metrics;

  return (
    <Card>
      <CardHeader>
        <CardTitle>Performance</CardTitle>
        <span className="text-xs text-brand-muted">{stats.totalTrades} trades</span>
      </CardHeader>
      <CardContent>
        <div className="grid grid-cols-2 gap-2">
          <MetricTile
            label="Win Rate"
            value={stats.totalTrades > 0 ? formatPercent(stats.winRate) : "—"}
            sub={stats.totalTrades > 0 ? `${stats.wins}W / ${stats.losses}L` : undefined}
            valueClassName={stats.winRate >= 50 ? "positive" : stats.totalTrades > 0 ? "negative" : "text-brand-muted"}
          />
          <MetricTile
            label="Profit Factor"
            value={stats.totalTrades > 0 ? formatNumber(stats.profitFactor, 2) : "—"}
            valueClassName={stats.profitFactor >= 1 ? "positive" : stats.totalTrades > 0 ? "negative" : "text-brand-muted"}
          />
          <MetricTile
            label="Max Drawdown"
            value={stats.totalTrades > 0 ? formatPercent(stats.maxDrawdown) : "—"}
            valueClassName={stats.maxDrawdown > 20 ? "negative" : stats.totalTrades > 0 ? "text-brand-gold" : "text-brand-muted"}
          />
          <MetricTile
            label="Total Return"
            value={stats.totalTrades > 0 ? `${stats.totalReturn >= 0 ? "+" : ""}${formatPercent(stats.totalReturn)}` : "—"}
            valueClassName={stats.totalReturn >= 0 ? "positive" : "negative"}
          />
          <MetricTile
            label="Avg Win"
            value={stats.wins > 0 ? formatMoney(stats.avgWin) : "—"}
            valueClassName="positive"
          />
          <MetricTile
            label="Avg Loss"
            value={stats.losses > 0 ? formatMoney(stats.avgLoss) : "—"}
            valueClassName="negative"
          />
        </div>
      </CardContent>
    </Card>
  );
}
