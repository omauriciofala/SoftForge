import * as React from "react";
import { cn } from "@/lib/utils";

export interface SwitchProps {
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
  label?: string;
  description?: string;
  disabled?: boolean;
  size?: "sm" | "md";
  className?: string;
  "aria-label"?: string;
}

export const Switch: React.FC<SwitchProps> = ({
  checked,
  onCheckedChange,
  label,
  description,
  disabled = false,
  size = "md",
  className,
  "aria-label": ariaLabel,
}) => {
  const isSm = size === "sm";

  return (
    <label
      className={cn(
        "inline-flex items-start gap-2.5 select-none",
        disabled ? "cursor-not-allowed opacity-50" : "cursor-pointer",
        className
      )}
    >
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={ariaLabel || label}
        disabled={disabled}
        onClick={() => !disabled && onCheckedChange(!checked)}
        className={cn(
          "relative inline-flex shrink-0 items-center rounded-full border-2 border-transparent transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1 mt-0.5",
          isSm ? "h-4 w-7" : "h-5 w-9",
          checked ? "bg-primary" : "bg-muted-foreground/30"
        )}
      >
        <span
          className={cn(
            "pointer-events-none block rounded-full bg-white shadow-sm ring-0 transition-transform",
            isSm ? "h-3 w-3" : "h-4 w-4",
            checked ? (isSm ? "translate-x-3" : "translate-x-4") : "translate-x-0"
          )}
        />
      </button>

      {(label || description) && (
        <div className="flex flex-col leading-tight">
          {label && <span className="text-xs font-normal text-foreground">{label}</span>}
          {description && (
            <span className="text-[11px] text-muted-foreground mt-0.5">{description}</span>
          )}
        </div>
      )}
    </label>
  );
};
