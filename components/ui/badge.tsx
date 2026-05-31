import * as React from "react";
import { cn } from "@/lib/utils";

interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  variant?: "live" | "idle" | "error" | "loading" | "default";
}

export function Badge({ className, variant = "default", ...props }: BadgeProps) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium",
        {
          "bg-brand-green/15 text-brand-green": variant === "live",
          "bg-brand-gold/15 text-brand-gold": variant === "idle",
          "bg-brand-red/15 text-brand-red": variant === "error",
          "bg-brand-blue/15 text-brand-blue": variant === "loading",
          "bg-white/8 text-brand-muted": variant === "default",
        },
        className
      )}
      {...props}
    />
  );
}
