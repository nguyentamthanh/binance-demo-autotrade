"use client";

import { Card, CardHeader, CardTitle, CardContent } from "@/components/ui/card";
import { MetricTile } from "@/components/ui/metric-tile";
import type { BotConfig, BotMetrics } from "@/lib/types";
import { formatMoney } from "@/lib/format";
import { getEquity } from "@/lib/execution";

interface PortfolioPanelProps {
  metrics: BotMetrics;
  config: BotConfig;
}

export function PortfolioPanel({ metrics, config }: PortfolioPanelProps) {
  const equity = getEquity(metrics, config.leverage);
  const isInPosition = metrics.direction !== "none";
  const pnl = metrics.unrealizedPnl;
  const positionValue = metrics.lastPrice
    ? Math.abs(metrics.assetQty) * metrics.lastPrice
    : 0;
  const sessionPositive = metrics.stats.totalReturn >= 0;

  return (
    <Card>
      <CardHeader>
        <CardTitle>Portfolio</CardTitle>
        <span className={`text-xs font-semibold px-2 py-0.5 rounded-full ${
          metrics.direction === "long"
            ? "bg-brand-green/15 text-brand-green"
            : metrics.direction === "short"
              ? "bg-brand-red/15 text-brand-red"
              : "bg-white/5 text-brand-muted"
        }`}>
          {metrics.direction === "none" ? "Flat" : metrics.direction.toUpperCase()}
        </span>
      </CardHeader>
      <CardContent>
        <div className="grid grid-cols-2 gap-2">
          <MetricTile
            label="Wallet"
            value={formatMoney(metrics.cash)}
            sub={`Avail: ${formatMoney(metrics.availableBalance)}`}
          />
          <MetricTile
            label="Equity"
            value={formatMoney(equity)}
            valueClassName={sessionPositive ? "positive" : "negative"}
          />

          {isInPosition ? (
            <>
              <MetricTile
                label="Entry Price"
                value={metrics.entryPrice ? formatMoney(metrics.entryPrice) : "—"}
              />
              <MetricTile
                label="Unrealized PnL"
                value={`${pnl >= 0 ? "+" : ""}${formatMoney(pnl)}`}
                valueClassName={pnl >= 0 ? "positive" : "negative"}
              />
              <MetricTile
                label="Position Size"
                value={formatMoney(positionValue)}
                sub={`Margin: ${formatMoney(metrics.marginUsed)}`}
              />
              {metrics.liquidationPrice && (
                <MetricTile
                  label="Liq. Price"
                  value={formatMoney(metrics.liquidationPrice)}
                  valueClassName="text-brand-red"
                  sub={`${config.leverage}× leverage`}
                />
              )}
              {metrics.stopLoss && (
                <MetricTile
                  label="Stop Loss"
                  value={formatMoney(metrics.stopLoss)}
                  valueClassName="text-brand-red"
                />
              )}
              {metrics.takeProfit && (
                <MetricTile
                  label="Take Profit"
                  value={formatMoney(metrics.takeProfit)}
                  valueClassName="text-brand-green"
                />
              )}
            </>
          ) : (
            <MetricTile
              label="Position"
              value="No open position"
              valueClassName="text-brand-muted text-sm"
            />
          )}
        </div>
      </CardContent>
    </Card>
  );
}
