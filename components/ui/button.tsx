import * as React from "react";
import { cn } from "@/lib/utils";

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "default" | "outline" | "ghost" | "danger";
  size?: "sm" | "md" | "lg";
}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant = "default", size = "md", ...props }, ref) => {
    return (
      <button
        ref={ref}
        className={cn(
          "inline-flex items-center justify-center gap-2 rounded-lg font-medium transition-all duration-150 disabled:opacity-40 disabled:cursor-not-allowed",
          {
            "bg-brand-green text-[#08111f] hover:brightness-110 active:scale-95": variant === "default",
            "border border-[rgba(145,191,255,0.25)] text-[#eff6ff] hover:bg-white/5 active:scale-95": variant === "outline",
            "text-[#eff6ff] hover:bg-white/5 active:scale-95": variant === "ghost",
            "bg-brand-red text-white hover:brightness-110 active:scale-95": variant === "danger",
          },
          {
            "px-3 py-1.5 text-xs": size === "sm",
            "px-4 py-2 text-sm": size === "md",
            "px-5 py-2.5 text-base": size === "lg",
          },
          className
        )}
        {...props}
      />
    );
  }
);
Button.displayName = "Button";
