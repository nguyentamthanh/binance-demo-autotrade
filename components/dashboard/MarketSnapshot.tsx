"use client";

import { Card, CardHeader, CardTitle, CardContent } from "@/components/ui/card";
import { MetricTile } from "@/components/ui/metric-tile";
import type { BotMetrics } from "@/lib/types";
import { formatMoney, formatNumber, formatPercent } from "@/lib/format";

interface MarketSnapshotProps {
  metrics: BotMetrics;
}

function scoreColor(score: number) {
  if (score >= 50) return "text-brand-green";
  if (score <= -50) return "text-brand-red";
  if (score > 0) return "text-brand-gold";
  if (score < 0) return "text-brand-orange";
  return "text-brand-muted";
}

function scoreLabel(score: number) {
  if (score >= 75) return "Strong Long";
  if (score >= 50) return "Long";
  if (score <= -75) return "Strong Short";
  if (score <= -50) return "Short";
  if (score > 0) return "Weak Long";
  if (score < 0) return "Weak Short";
  return "Neutral";
}

export function MarketSnapshot({ metrics }: MarketSnapshotProps) {
  const { rsi, macdHist, atr, lastScore } = metrics;

  return (
    <Card>
      <CardHeader>
        <CardTitle>Market Snapshot</CardTitle>
        <span className={`text-xs font-semibold ${scoreColor(lastScore)}`}>
          {scoreLabel(lastScore)} ({lastScore > 0 ? "+" : ""}{lastScore})
        </span>
      </CardHeader>
      <CardContent>
        <div className="grid grid-cols-2 gap-2">
          <MetricTile
            label="RSI 14"
            value={rsi != null ? formatNumber(rsi, 1) : "—"}
            valueClassName={
              rsi == null ? "text-brand-muted" :
              rsi > 70 ? "text-brand-red" :
              rsi < 30 ? "text-brand-green" : "text-[#eff6ff]"
            }
            sub={rsi == null ? undefined : rsi > 70 ? "Overbought" : rsi < 30 ? "Oversold" : "Neutral"}
          />
          <MetricTile
            label="MACD Hist"
            value={macdHist != null ? formatNumber(macdHist, 2) : "—"}
            valueClassName={
              macdHist == null ? "text-brand-muted" :
              macdHist > 0 ? "positive" : "negative"
            }
          />
          <MetricTile
            label="ATR 14"
            value={atr != null ? formatMoney(atr) : "—"}
            sub={atr && metrics.lastPrice ? `${formatPercent((atr / metrics.lastPrice) * 100)} of price` : undefined}
          />
          <MetricTile
            label="Signal Score"
            value={`${lastScore > 0 ? "+" : ""}${lastScore}`}
            valueClassName={scoreColor(lastScore)}
          />
        </div>
      </CardContent>
    </Card>
  );
}
