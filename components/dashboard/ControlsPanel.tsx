"use client";

import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/select";
import { Input } from "@/components/ui/input";
import type { BotConfig, BotMetrics } from "@/lib/types";
import { SYMBOLS, INTERVALS } from "@/lib/constants";

interface ControlsPanelProps {
  config: BotConfig;
  metrics: BotMetrics;
  onConfigChange: (updates: Partial<BotConfig>) => void;
  onTogglePause: () => void;
  onRestart: () => void;
}

export function ControlsPanel({
  config,
  metrics,
  onConfigChange,
  onTogglePause,
  onRestart,
}: ControlsPanelProps) {
  return (
    <div className="glass-panel">
      <div className="flex flex-wrap items-end gap-3">
        <Select
          label="Pair"
          value={config.symbol}
          onChange={(e) => onConfigChange({ symbol: e.target.value as BotConfig["symbol"] })}
        >
          {SYMBOLS.map((s) => (
            <option key={s} value={s}>{s.toUpperCase()}</option>
          ))}
        </Select>

        <Select
          label="Interval"
          value={config.interval}
          onChange={(e) => onConfigChange({ interval: e.target.value as BotConfig["interval"] })}
        >
          {INTERVALS.map((i) => (
            <option key={i} value={i}>{i}</option>
          ))}
        </Select>

        <Input
          label="Leverage"
          type="number"
          min={1}
          max={20}
          value={config.leverage}
          onChange={(e) => onConfigChange({ leverage: Math.max(1, Math.min(20, Number(e.target.value))) })}
          className="w-20"
        />

        <Input
          label="Trade Size (USDT)"
          type="number"
          min={10}
          value={config.tradeSizeUsdt}
          onChange={(e) => onConfigChange({ tradeSizeUsdt: Math.max(10, Number(e.target.value)) })}
          className="w-28"
        />

        <div className="flex gap-2 ml-auto">
          <Button variant="outline" onClick={onTogglePause}>
            {metrics.isPaused ? "▶ Resume" : "⏸ Pause"}
          </Button>
          <Button onClick={onRestart}>
            ↺ Restart
          </Button>
        </div>
      </div>
      {metrics.errorMessage && (
        <div className="mt-3 text-xs text-red-400 font-mono break-all">
          ⚠ {metrics.errorMessage}
        </div>
      )}
    </div>
  );
}
