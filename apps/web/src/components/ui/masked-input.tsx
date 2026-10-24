import * as React from "react";
import { cn } from "@/lib/utils";

export type InputMaskType =
  | "date"
  | "datetime"
  | "cpf_cnpj"
  | "phone"
  | "cep"
  | "currency"
  | "lpu";

export function applyInputMask(raw: string, mask: InputMaskType): string {
  if (!raw) return "";

  if (mask === "lpu") {
    return raw
      .replace(/[^0-9.]/g, "")
      .replace(/\.{2,}/g, ".")
      .slice(0, 10);
  }

  const digits = raw.replace(/\D/g, "");
  if (!digits) return "";

  switch (mask) {
    case "date": {
      const d = digits.slice(0, 8);
      if (d.length <= 2) return d;
      if (d.length <= 4) return `${d.slice(0, 2)}/${d.slice(2)}`;
      return `${d.slice(0, 2)}/${d.slice(2, 4)}/${d.slice(4, 8)}`;
    }
    case "datetime": {
      const d = digits.slice(0, 12);
      if (d.length <= 2) return d;
      if (d.length <= 4) return `${d.slice(0, 2)}/${d.slice(2)}`;
      if (d.length <= 8) return `${d.slice(0, 2)}/${d.slice(2, 4)}/${d.slice(4)}`;
      if (d.length <= 10) return `${d.slice(0, 2)}/${d.slice(2, 4)}/${d.slice(4, 8)} ${d.slice(8)}`;
      return `${d.slice(0, 2)}/${d.slice(2, 4)}/${d.slice(4, 8)} ${d.slice(8, 10)}:${d.slice(10, 12)}`;
    }
    case "cpf_cnpj": {
      const d = digits.slice(0, 14);
      if (d.length <= 11) {
        if (d.length <= 3) return d;
        if (d.length <= 6) return `${d.slice(0, 3)}.${d.slice(3)}`;
        if (d.length <= 9) return `${d.slice(0, 3)}.${d.slice(3, 6)}.${d.slice(6)}`;
        return `${d.slice(0, 3)}.${d.slice(3, 6)}.${d.slice(6, 9)}-${d.slice(9, 11)}`;
      }
      if (d.length <= 12) {
        return `${d.slice(0, 2)}.${d.slice(2, 5)}.${d.slice(5, 8)}/${d.slice(8)}`;
      }
      return `${d.slice(0, 2)}.${d.slice(2, 5)}.${d.slice(5, 8)}/${d.slice(8, 12)}-${d.slice(12, 14)}`;
    }
    case "phone": {
      const d = digits.slice(0, 11);
      if (d.length <= 2) return `(${d}`;
      if (d.length <= 6) return `(${d.slice(0, 2)}) ${d.slice(2)}`;
      if (d.length <= 10) return `(${d.slice(0, 2)}) ${d.slice(2, 6)}-${d.slice(6)}`;
      return `(${d.slice(0, 2)}) ${d.slice(2, 7)}-${d.slice(7, 11)}`;
    }
    case "cep": {
      const d = digits.slice(0, 8);
      if (d.length <= 5) return d;
      return `${d.slice(0, 5)}-${d.slice(5, 8)}`;
    }
    case "currency": {
      const cents = parseInt(digits.slice(0, 13), 10);
      if (isNaN(cents)) return "";
      const formatted = (cents / 100).toLocaleString("pt-BR", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      });
      return `R$ ${formatted}`;
    }
    default:
      return raw;
  }
}

const DEFAULT_PLACEHOLDERS: Record<InputMaskType, string> = {
  date: "DD/MM/AAAA",
  datetime: "DD/MM/AAAA HH:mm",
  cpf_cnpj: "000.000.000-00 ou CNPJ",
  phone: "(00) 00000-0000",
  cep: "00000-000",
  currency: "R$ 0,00",
  lpu: "Ex: 3.13",
};

const DEFAULT_MAX_LENGTH: Record<InputMaskType, number> = {
  date: 10,
  datetime: 16,
  cpf_cnpj: 18,
  phone: 15,
  cep: 9,
  currency: 20,
  lpu: 10,
};

export interface MaskedInputProps
  extends Omit<React.InputHTMLAttributes<HTMLInputElement>, "onChange" | "type"> {
  mask: InputMaskType;
  value?: string;
  onValueChange?: (maskedValue: string, rawDigits: string) => void;
  onChange?: (e: React.ChangeEvent<HTMLInputElement>) => void;
}

export const MaskedInput = React.forwardRef<HTMLInputElement, MaskedInputProps>(
  ({ mask, value, defaultValue, onValueChange, onChange, placeholder, maxLength, className, ...props }, ref) => {
    const isControlled = value !== undefined;
    const [internalVal, setInternalVal] = React.useState<string>(() =>
      defaultValue ? applyInputMask(String(defaultValue), mask) : ""
    );

    const displayValue = isControlled ? applyInputMask(String(value ?? ""), mask) : internalVal;

    const handleChange = (e: React.ChangeEvent<HTMLInputElement>) => {
      const nextMasked = applyInputMask(e.target.value, mask);
      if (!isControlled) {
        setInternalVal(nextMasked);
      }
      e.target.value = nextMasked;
      onChange?.(e);
      onValueChange?.(nextMasked, nextMasked.replace(/\D/g, ""));
    };

    const isRightAligned = mask === "currency" || mask === "lpu";

    return (
      <input
        ref={ref}
        type="text"
        inputMode="numeric"
        value={displayValue}
        onChange={handleChange}
        placeholder={placeholder ?? DEFAULT_PLACEHOLDERS[mask]}
        maxLength={maxLength ?? DEFAULT_MAX_LENGTH[mask]}
        className={cn(
          "flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-xs font-mono shadow-2xs transition-colors placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring disabled:cursor-not-allowed disabled:opacity-50",
          isRightAligned && "text-right font-semibold",
          className
        )}
        {...props}
      />
    );
  }
);
MaskedInput.displayName = "MaskedInput";
