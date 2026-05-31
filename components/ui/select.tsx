import * as React from "react";
import { cn } from "@/lib/utils";

interface SelectProps extends React.SelectHTMLAttributes<HTMLSelectElement> {
  label?: string;
}

export function Select({ className, label, id, children, ...props }: SelectProps) {
  return (
    <div className="flex flex-col gap-1">
      {label && (
        <label htmlFor={id} className="text-[10px] uppercase tracking-widest text-brand-muted">
          {label}
        </label>
      )}
      <select
        id={id}
        className={cn(
          "bg-[rgba(9,20,35,0.9)] border border-[rgba(145,191,255,0.18)] rounded-lg px-3 py-1.5 text-sm text-[#eff6ff] appearance-none cursor-pointer",
          "focus:outline-none focus:border-brand-blue/50 transition-colors",
          className
        )}
        {...props}
      >
        {children}
      </select>
    </div>
  );
}
