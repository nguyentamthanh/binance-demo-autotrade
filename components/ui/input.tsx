import * as React from "react";
import { cn } from "@/lib/utils";

interface InputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  label?: string;
}

export function Input({ className, label, id, ...props }: InputProps) {
  return (
    <div className="flex flex-col gap-1">
      {label && (
        <label htmlFor={id} className="text-[10px] uppercase tracking-widest text-brand-muted">
          {label}
        </label>
      )}
      <input
        id={id}
        className={cn(
          "bg-[rgba(9,20,35,0.9)] border border-[rgba(145,191,255,0.18)] rounded-lg px-3 py-1.5 text-sm text-[#eff6ff] w-full",
          "focus:outline-none focus:border-brand-blue/50 transition-colors placeholder:text-brand-muted/50",
          className
        )}
        {...props}
      />
    </div>
  );
}
