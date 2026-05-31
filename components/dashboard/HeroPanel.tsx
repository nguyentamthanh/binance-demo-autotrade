"use client";

import { Badge } from "@/components/ui/badge";
import type { BotConfig, BotMetrics } from "@/lib/types";
import { formatMoney, formatPercent } from "@/lib/format";
import { getEquity } from "@/lib/execution";

interface HeroPanelProps {
  metrics: BotMetrics;
  config: BotConfig;
}

function statusVariant(s: BotMetrics["connectionStatus"]) {
  if (s === "live") return "live";
  if (s === "error") return "error";
  if (s === "loading") return "loading";
  return "idle";
}

function statusLabel(s: BotMetrics["connectionStatus"]) {
  if (s === "live") return "Live";
  if (s === "error") return "Error";
  if (s === "loading") return "Loading…";
  return "Idle";
}

export function HeroPanel({ metrics, config }: HeroPanelProps) {
  const equity = getEquity(metrics, config.leverage);
  const totalReturn = metrics.stats.totalReturn;
  const isPositive = totalReturn >= 0;

  return (
    <div className="glass-panel flex flex-wrap items-center justify-between gap-4">
      <div className="flex items-center gap-4">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <span className="text-xl font-bold tracking-tight text-[#eff6ff]">
              Binance AutoTrade
            </span>
            <Badge variant={statusVariant(metrics.connectionStatus)}>
              <span className={`w-1.5 h-1.5 rounded-full ${metrics.connectionStatus === "live" ? "bg-brand-green animate-pulse" : "bg-current"}`} />
              {statusLabel(metrics.connectionStatus)}
            </Badge>
            <Badge variant="idle">FUTURES TESTNET</Badge>
          </div>
          <p className="text-xs text-brand-muted">
            Composite Multi-Indicator · {config.symbol.toUpperCase()} · {config.interval} · {config.leverage}x
          </p>
        </div>
      </div>

      <div className="flex items-center gap-6">
        <div className="text-right">
          <p className="text-[10px] uppercase tracking-widest text-brand-muted">Equity (USDT)</p>
          <p className="text-2xl font-bold text-[#eff6ff]">{formatMoney(equity)}</p>
        </div>
        <div className="text-right">
          <p className="text-[10px] uppercase tracking-widest text-brand-muted">Session Return</p>
          <p className={`text-2xl font-bold ${isPositive ? "positive" : "negative"}`}>
            {isPositive ? "+" : ""}{formatPercent(totalReturn)}
          </p>
        </div>
        {metrics.lastPrice && (
          <div className="text-right">
            <p className="text-[10px] uppercase tracking-widest text-brand-muted">Price</p>
            <p className="text-2xl font-bold text-brand-gold">{formatMoney(metrics.lastPrice)}</p>
          </div>
        )}
      </div>
    </div>
  );
}
