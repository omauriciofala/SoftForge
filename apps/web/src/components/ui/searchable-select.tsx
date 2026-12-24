import * as React from "react";
import { IconCheck, IconSearch, IconX } from "@tabler/icons-react";
import { normalizeSearchText } from "@/lib/text";
import { cn } from "@/lib/utils";

export interface SearchableOption {
  value: string;
  label: string;
  subtitle?: string;
}

export interface SearchableSelectProps {
  options: SearchableOption[];
  value?: string;
  onChange?: (value: string) => void;
  onSearchChange?: (query: string) => void;
  loading?: boolean;
  selectedLabel?: string;
  placeholder?: string;
  searchPlaceholder?: string;
  emptyMessage?: string;
  clearable?: boolean;
  disabled?: boolean;
  className?: string;
  triggerClassName?: string;
  [key: `data-sf-${string}`]: string | undefined;
}

export const SearchableSelect: React.FC<SearchableSelectProps> = ({
  options,
  value = "",
  onChange,
  onSearchChange,
  loading = false,
  selectedLabel,
  placeholder = "Pesquisar e selecionar...",
  searchPlaceholder = "Digite para filtrar...",
  emptyMessage = "Nenhum resultado encontrado.",
  clearable = true,
  disabled = false,
  className,
  triggerClassName,
  ...rest
}) => {
  const sfAttrs: Record<string, string | undefined> = {};
  for (const [k, v] of Object.entries(rest)) {
    if (k.startsWith("data-sf-")) {
      sfAttrs[k] = v;
    }
  }
  const [open, setOpen] = React.useState(false);
  const [query, setQuery] = React.useState("");
  const containerRef = React.useRef<HTMLDivElement | null>(null);
  const searchInputRef = React.useRef<HTMLInputElement | null>(null);
  const onSearchChangeRef = React.useRef(onSearchChange);
  onSearchChangeRef.current = onSearchChange;

  const selectedOption = React.useMemo(
    () => options.find((opt) => opt.value === value),
    [options, value]
  );

  const displaySelectedLabel = selectedOption?.label ?? (value ? selectedLabel : undefined);

  const filteredOptions = React.useMemo(() => {
    if (onSearchChange) {
      return options;
    }
    const q = normalizeSearchText(query);
    if (!q) return options;
    return options.filter(
      (opt) =>
        normalizeSearchText(opt.label).includes(q) ||
        normalizeSearchText(opt.value).includes(q) ||
        (opt.subtitle ? normalizeSearchText(opt.subtitle).includes(q) : false)
    );
  }, [options, query, onSearchChange]);

  React.useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  React.useEffect(() => {
    if (open) {
      setTimeout(() => searchInputRef.current?.focus(), 20);
    } else {
      setQuery((prev) => {
        if (prev) {
          onSearchChangeRef.current?.("");
        }
        return "";
      });
    }
  }, [open]);

  return (
    <div ref={containerRef} {...sfAttrs} className={cn("relative w-full", className)}>
      <div
        role="combobox"
        data-sf-filter-control="searchable-select"
        aria-expanded={open}
        tabIndex={disabled ? -1 : 0}
        onClick={() => !disabled && setOpen((prev) => !prev)}
        onKeyDown={(e) => {
          if (disabled) return;
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            setOpen((prev) => !prev);
          } else if (e.key === "Escape") {
            setOpen(false);
          }
        }}
        className={cn(
          "flex h-9 w-full cursor-pointer items-center justify-between rounded-md border border-input bg-background px-3 py-1 text-xs shadow-2xs transition-colors focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring",
          disabled && "cursor-not-allowed opacity-50",
          open && "ring-1 ring-ring border-primary",
          triggerClassName
        )}
      >
        <div className="flex items-center gap-2 truncate pr-2">
          <IconSearch size={14} className="shrink-0 text-muted-foreground" />
          {displaySelectedLabel ? (
            <span className="font-medium text-foreground truncate">{displaySelectedLabel}</span>
          ) : (
            <span className="text-muted-foreground truncate">{placeholder}</span>
          )}
        </div>

        <div className="flex items-center gap-1 shrink-0">
          {clearable && Boolean(displaySelectedLabel) && !disabled && (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                onChange?.("");
              }}
              title="Limpar seleção"
              aria-label="Limpar seleção"
              className="flex h-5 w-5 items-center justify-center rounded-sm text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              <IconX size={13} stroke={2} />
            </button>
          )}
        </div>
      </div>

      {open && (
        <div className="absolute left-0 top-[calc(100%+4px)] z-50 w-full rounded-md border border-border bg-card shadow-lg animate-in fade-in duration-100">
          <div className="border-b border-border p-2">
            <div className="relative flex items-center">
              <IconSearch size={13} className="absolute left-2.5 text-muted-foreground" />
              <input
                ref={searchInputRef}
                type="text"
                value={query}
                onChange={(e) => {
                  const next = e.target.value;
                  setQuery(next);
                  onSearchChange?.(next);
                }}
                placeholder={searchPlaceholder}
                className="h-8 w-full rounded border border-input bg-background pl-7 pr-7 text-xs focus:outline-none focus:ring-1 focus:ring-primary"
              />
              {query && (
                <button
                  type="button"
                  onClick={() => {
                    setQuery("");
                    onSearchChange?.("");
                    searchInputRef.current?.focus();
                  }}
                  className="absolute right-2 text-muted-foreground hover:text-foreground"
                >
                  <IconX size={12} />
                </button>
              )}
            </div>
          </div>

          <div className="max-h-56 overflow-y-auto p-1">
            {loading && filteredOptions.length === 0 ? (
              <div className="py-4 text-center text-xs text-muted-foreground">Buscando...</div>
            ) : filteredOptions.length === 0 ? (
              <div className="py-4 text-center text-xs text-muted-foreground">{emptyMessage}</div>
            ) : (
              filteredOptions.map((opt) => {
                const isSelected = opt.value === value;
                return (
                  <button
                    key={opt.value}
                    type="button"
                    onClick={() => {
                      onChange?.(opt.value);
                      setOpen(false);
                    }}
                    className={cn(
                      "flex w-full items-center justify-between rounded px-2.5 py-2 text-left text-xs transition-colors",
                      isSelected
                        ? "bg-primary/10 font-semibold text-primary"
                        : "text-foreground hover:bg-muted"
                    )}
                  >
                    <div className="flex flex-col truncate pr-2">
                      <span className="truncate">{opt.label}</span>
                      {opt.subtitle && (
                        <span className="text-[10px] text-muted-foreground truncate">
                          {opt.subtitle}
                        </span>
                      )}
                    </div>
                    <div className="flex items-center gap-1.5 shrink-0">
                      {isSelected && <IconCheck size={14} className="text-primary" stroke={2.5} />}
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </div>
      )}
    </div>
  );
};
