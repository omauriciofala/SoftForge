import * as React from "react";
import { IconX } from "@tabler/icons-react";
import { normalizeUppercaseText, toUppercaseInputValue } from "@/lib/text";
import { cn } from "@/lib/utils";

export interface ClearableInputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  leftIcon?: React.ReactNode;
  onClear?: () => void;
  containerClassName?: string;
  uppercase?: boolean;
}

export function sanitizeNumericText(raw: string, allowNegative: boolean): string {
  const normalized = raw.replace(/,/g, ".");
  let out = "";
  let hasDot = false;
  for (let i = 0; i < normalized.length; i++) {
    const ch = normalized[i];
    if (ch >= "0" && ch <= "9") {
      out += ch;
    } else if (ch === "." && !hasDot) {
      out += ".";
      hasDot = true;
    } else if (ch === "-" && allowNegative && out.length === 0) {
      out += "-";
    }
  }
  return out;
}

export const ClearableInput = React.forwardRef<HTMLInputElement, ClearableInputProps>(
  (
    {
      className,
      containerClassName,
      leftIcon,
      type,
      inputMode,
      uppercase = false,
      min,
      max: _max,
      step: _step,
      value,
      defaultValue,
      onChange,
      onClear,
      onFocus,
      onBlur,
      onCompositionStart,
      onCompositionEnd,
      onKeyDown,
      onWheel,
      disabled,
      ...props
    },
    ref
  ) => {
    const innerRef = React.useRef<HTMLInputElement | null>(null);
    const isComposingRef = React.useRef(false);
    const isControlled = value !== undefined;
    const isNumeric = type === "number" || inputMode === "decimal" || inputMode === "numeric";
    const allowNegative = min === undefined || Number(min) < 0;

    const [internalValue, setInternalValue] = React.useState<string>(
      defaultValue !== undefined ? String(defaultValue) : ""
    );
    const [isFocused, setIsFocused] = React.useState(false);
    const [focusedText, setFocusedText] = React.useState<string>("");

    const propStr = isControlled ? String(value ?? "") : internalValue;

    React.useEffect(() => {
      if (!isNumeric) return;
      if (!isFocused) {
        setFocusedText(propStr);
        return;
      }
      const focusedNum =
        focusedText === "" || focusedText === "-" || focusedText === "."
          ? 0
          : Number(focusedText);
      const propNum = propStr === "" ? 0 : Number(propStr);
      if (!Number.isNaN(propNum) && focusedNum !== propNum) {
        setFocusedText(propStr);
      }
    }, [propStr, isNumeric, isFocused, focusedText]);

    const currentValue = isNumeric && isFocused ? focusedText : propStr;
    const hasValue = currentValue.length > 0;

    const setRefs = (node: HTMLInputElement | null) => {
      innerRef.current = node;
      if (typeof ref === "function") {
        ref(node);
      } else if (ref) {
        ref.current = node;
      }
    };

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
        setFocusedText(cleaned);
        if (!isControlled) {
          setInternalValue(cleaned);
        }
        if (e.target.value !== cleaned) {
          e.target.value = cleaned;
        }
        onChange?.(e);
        return;
      }
      if (uppercase && !isComposingRef.current) {
        const selStart = e.target.selectionStart;
        const selEnd = e.target.selectionEnd;
        const upper = toUppercaseInputValue(e.target.value);
        if (e.target.value !== upper) {
          e.target.value = upper;
          restoreSelection(e.target, selStart, selEnd);
        }
      }
      if (!isControlled) {
        setInternalValue(e.target.value);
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
          if (!isControlled) {
            setInternalValue(upper);
          }
          onChange?.(e as unknown as React.ChangeEvent<HTMLInputElement>);
        }
      }
      onCompositionEnd?.(e);
    };

    const handleFocus = (e: React.FocusEvent<HTMLInputElement>) => {
      if (isNumeric) {
        setIsFocused(true);
        setFocusedText(propStr);
      }
      onFocus?.(e);
    };

    const handleBlur = (e: React.FocusEvent<HTMLInputElement>) => {
      if (isNumeric) {
        setIsFocused(false);
        setFocusedText(propStr);
      } else if (uppercase) {
        const normalized = normalizeUppercaseText(e.target.value);
        if (e.target.value !== normalized) {
          e.target.value = normalized;
          if (!isControlled) {
            setInternalValue(normalized);
          }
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

    const handleClear = () => {
      if (!isControlled) {
        setInternalValue("");
      }
      if (isNumeric) {
        setFocusedText("");
      }
      if (onClear) {
        onClear();
      } else if (onChange && innerRef.current) {
        const nativeInputValueSetter = Object.getOwnPropertyDescriptor(
          window.HTMLInputElement.prototype,
          "value"
        )?.set;
        nativeInputValueSetter?.call(innerRef.current, "");
        const event = new Event("input", { bubbles: true });
        innerRef.current.dispatchEvent(event);
      }
      innerRef.current?.focus();
    };

    return (
      <div className={cn("relative flex items-center w-full", containerClassName)}>
        {leftIcon && (
          <span className="pointer-events-none absolute left-2.5 flex items-center text-muted-foreground">
            {leftIcon}
          </span>
        )}
        <input
          ref={setRefs}
          type={type === "number" ? "text" : type}
          inputMode={type === "number" ? inputMode ?? "decimal" : inputMode}
          value={currentValue}
          onChange={handleChange}
          onFocus={handleFocus}
          onBlur={handleBlur}
          onCompositionStart={handleCompositionStart}
          onCompositionEnd={handleCompositionEnd}
          onKeyDown={handleKeyDown}
          onWheel={handleWheel}
          disabled={disabled}
          className={cn(
            "flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-xs shadow-2xs transition-colors placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring disabled:cursor-not-allowed disabled:opacity-50",
            uppercase && !isNumeric && "uppercase placeholder:normal-case",
            leftIcon && "pl-8",
            hasValue && !disabled && "pr-8",
            className
          )}
          {...props}
        />
        {hasValue && !disabled && (
          <button
            type="button"
            onClick={handleClear}
            title="Limpar campo"
            aria-label="Limpar campo"
            className="absolute right-2 flex h-5 w-5 items-center justify-center rounded-sm text-muted-foreground hover:bg-muted hover:text-foreground transition-colors"
          >
            <IconX size={13} stroke={2} />
          </button>
        )}
      </div>
    );
  }
);
ClearableInput.displayName = "ClearableInput";
