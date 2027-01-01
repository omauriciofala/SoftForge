import * as React from "react";
import { normalizeUppercaseText, toUppercaseInputValue } from "@/lib/text";
import { cn } from "@/lib/utils";
import { sanitizeNumericText } from "./clearable-input";

export interface InputProps
  extends React.InputHTMLAttributes<HTMLInputElement> {
  uppercase?: boolean;
}

const Input = React.forwardRef<HTMLInputElement, InputProps>(
  (
    {
      className,
      type,
      inputMode,
      uppercase = false,
      min,
      max: _max,
      step: _step,
      onChange,
      onBlur,
      onCompositionStart,
      onCompositionEnd,
      onKeyDown,
      onWheel,
      ...props
    },
    ref
  ) => {
    const isNumeric =
      type === "number" || inputMode === "decimal" || inputMode === "numeric";
    const allowNegative = min === undefined || Number(min) < 0;
    const isComposingRef = React.useRef(false);

    const restoreSelection = (
      target: HTMLInputElement,
      selStart: number | null,
      selEnd: number | null
    ) => {
      if (selStart === null || selEnd === null) return;
      const apply = () => {
        try {
          if (document.activeElement === target) {
            target.setSelectionRange(selStart, selEnd);
          }
        } catch {
          // Alguns tipos de input não suportam setSelectionRange
        }
      };
      apply();
      if (typeof window !== "undefined" && typeof window.requestAnimationFrame === "function") {
        // Se outra tecla chegou antes do quadro, a posição guardada já não vale:
        // reaplicá-la tiraria o espaço do lugar ("ANA LIMA" viraria "ANALIMA ").
        const texto = target.value;
        window.requestAnimationFrame(() => {
          if (target.value === texto) apply();
        });
      }
    };

    const handleChange = (e: React.ChangeEvent<HTMLInputElement>) => {
      if (isNumeric) {
        const cleaned = sanitizeNumericText(e.target.value, allowNegative);
        if (e.target.value !== cleaned) {
          e.target.value = cleaned;
        }
      } else if (uppercase && !isComposingRef.current) {
        const selStart = e.target.selectionStart;
        const selEnd = e.target.selectionEnd;
        const upper = toUppercaseInputValue(e.target.value);
        if (e.target.value !== upper) {
          e.target.value = upper;
          restoreSelection(e.target, selStart, selEnd);
        }
      }
      onChange?.(e);
    };

    const handleCompositionStart = (e: React.CompositionEvent<HTMLInputElement>) => {
      isComposingRef.current = true;
      onCompositionStart?.(e);
    };

    const handleCompositionEnd = (e: React.CompositionEvent<HTMLInputElement>) => {
      isComposingRef.current = false;
      if (uppercase && !isNumeric) {
        const target = e.currentTarget;
        const selStart = target.selectionStart;
        const selEnd = target.selectionEnd;
        const upper = toUppercaseInputValue(target.value);
        if (target.value !== upper) {
          target.value = upper;
          restoreSelection(target, selStart, selEnd);
          onChange?.(e as unknown as React.ChangeEvent<HTMLInputElement>);
        }
      }
      onCompositionEnd?.(e);
    };

    const handleBlur = (e: React.FocusEvent<HTMLInputElement>) => {
      if (uppercase && !isNumeric) {
        const normalized = normalizeUppercaseText(e.target.value);
        if (e.target.value !== normalized) {
          e.target.value = normalized;
          onChange?.(e as unknown as React.ChangeEvent<HTMLInputElement>);
        }
      }
      onBlur?.(e);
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
        onBlur={handleBlur}
        onCompositionStart={handleCompositionStart}
        onCompositionEnd={handleCompositionEnd}
        onKeyDown={handleKeyDown}
        onWheel={handleWheel}
        className={cn(
          "flex h-9 w-full rounded-md border border-input bg-transparent px-3 py-1 text-sm shadow-sm transition-colors file:border-0 file:bg-transparent file:text-sm file:font-medium placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring disabled:cursor-not-allowed disabled:opacity-50",
          uppercase && !isNumeric && "uppercase placeholder:normal-case",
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
