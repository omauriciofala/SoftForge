import * as React from "react";
import { cn } from "@/lib/utils";
import { sanitizeNumericText } from "./clearable-input";

export interface InputProps
  extends React.InputHTMLAttributes<HTMLInputElement> {}

const Input = React.forwardRef<HTMLInputElement, InputProps>(
  (
    {
      className,
      type,
      inputMode,
      min,
      max: _max,
      step: _step,
      onChange,
      onKeyDown,
      onWheel,
      ...props
    },
    ref
  ) => {
    const isNumeric =
      type === "number" || inputMode === "decimal" || inputMode === "numeric";
    const allowNegative = min === undefined || Number(min) < 0;

    const handleChange = (e: React.ChangeEvent<HTMLInputElement>) => {
      if (isNumeric) {
        const cleaned = sanitizeNumericText(e.target.value, allowNegative);
        if (e.target.value !== cleaned) {
          e.target.value = cleaned;
        }
      }
      onChange?.(e);
    };

    const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
      if (isNumeric && (e.key === "ArrowUp" || e.key === "ArrowDown")) {
        e.preventDefault();
      }
      onKeyDown?.(e);
    };

    const handleWheel = (e: React.WheelEvent<HTMLInputElement>) => {
      if (isNumeric && document.activeElement === e.currentTarget) {
        e.currentTarget.blur();
      }
      onWheel?.(e);
    };

    return (
      <input
        type={type === "number" ? "text" : type}
        inputMode={type === "number" ? inputMode ?? "decimal" : inputMode}
        onChange={handleChange}
        onKeyDown={handleKeyDown}
        onWheel={handleWheel}
        className={cn(
          "flex h-9 w-full rounded-md border border-input bg-transparent px-3 py-1 text-sm shadow-sm transition-colors file:border-0 file:bg-transparent file:text-sm file:font-medium placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring disabled:cursor-not-allowed disabled:opacity-50",
          className
        )}
        ref={ref}
        {...props}
      />
    );
  }
);
Input.displayName = "Input";

export { Input };
