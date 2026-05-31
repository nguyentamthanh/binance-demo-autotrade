import * as React from "react";
import { cn } from "@/lib/utils";

interface MetricTileProps {
  label: string;
  value: React.ReactNode;
  sub?: React.ReactNode;
  className?: string;
  valueClassName?: string;
}

export function MetricTile({ label, value, sub, className, valueClassName }: MetricTileProps) {
  return (
    <div className={cn("metric-tile", className)}>
      <p className="text-[10px] uppercase tracking-widest text-brand-muted mb-1">{label}</p>
      <p className={cn("text-base font-medium leading-tight", valueClassName)}>{value}</p>
      {sub && <p className="text-xs text-brand-muted mt-0.5">{sub}</p>}
    </div>
  );
}
