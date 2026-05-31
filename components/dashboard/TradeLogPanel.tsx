"use client";

import { Card, CardHeader, CardTitle, CardContent } from "@/components/ui/card";
import type { BotMetrics } from "@/lib/types";
import { formatMoney, formatNumber } from "@/lib/format";

interface TradeLogPanelProps {
  metrics: BotMetrics;
}

const SIDE_STYLES: Record<string, string> = {
  LONG:  "text-brand-green bg-brand-green/10",
  SHORT: "text-brand-red bg-brand-red/10",
  SELL:  "text-brand-gold bg-brand-gold/10",
  COVER: "text-brand-orange bg-brand-orange/10",
};

export function TradeLogPanel({ metrics }: TradeLogPanelProps) {
  const trades = [...metrics.trades].reverse().slice(0, 50);

  return (
    <Card className="col-span-full">
      <CardHeader>
        <CardTitle>Trade Log</CardTitle>
        <span className="text-xs text-brand-muted">{metrics.trades.length} total</span>
      </CardHeader>
      <CardContent>
        {trades.length === 0 ? (
          <p className="text-center text-brand-muted text-sm py-6">No trades yet — waiting for signal…</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="text-brand-muted uppercase tracking-wider border-b border-white/5">
                  <th className="text-left py-2 pr-4">Time</th>
                  <th className="text-left py-2 pr-4">Side</th>
                  <th className="text-right py-2 pr-4">Price</th>
                  <th className="text-right py-2 pr-4">Qty</th>
                  <th className="text-right py-2 pr-4">PnL</th>
                  <th className="text-left py-2">Reason</th>
                </tr>
              </thead>
              <tbody>
                {trades.map((t) => (
                  <tr key={t.id} className="border-b border-white/5 hover:bg-white/3 transition-colors">
                    <td className="py-2 pr-4 text-brand-muted">{t.time}</td>
                    <td className="py-2 pr-4">
                      <span className={`px-2 py-0.5 rounded text-[10px] font-semibold ${SIDE_STYLES[t.side] ?? "text-brand-muted"}`}>
                        {t.side}
                      </span>
                    </td>
                    <td className="py-2 pr-4 text-right font-mono">{formatMoney(t.price)}</td>
                    <td className="py-2 pr-4 text-right font-mono">{formatNumber(t.qty, 6)}</td>
                    <td className={`py-2 pr-4 text-right font-mono ${
                      t.pnl == null ? "text-brand-muted" :
                      t.pnl >= 0 ? "positive" : "negative"
                    }`}>
                      {t.pnl == null ? "—" : `${t.pnl >= 0 ? "+" : ""}${formatMoney(t.pnl)}`}
                    </td>
                    <td className="py-2 text-brand-muted capitalize">{t.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
