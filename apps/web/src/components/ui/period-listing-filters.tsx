import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  IconChevronDown,
  IconChevronLeft,
  IconChevronRight,
  IconHelpCircle,
  IconSearch,
  IconTrash,
  IconX,
} from "@tabler/icons-react";
import { ColumnSelector } from "@/components/ui/column-selector";
import { cn } from "@/lib/utils";

export const MONTH_NAMES_PT = [
  "Janeiro",
  "Fevereiro",
  "Março",
  "Abril",
  "Maio",
  "Junho",
  "Julho",
  "Agosto",
  "Setembro",
  "Outubro",
  "Novembro",
  "Dezembro",
];

export interface PeriodFilterChip {
  key: string;
  label: string;
  onClear: () => void;
}

export interface PeriodListingTotalItem {
  key: string;
  label: string;
  value: React.ReactNode;
  valueClassName?: string;
  tooltip?: string;
  highlight?: boolean;
}

export interface PeriodListingFiltersProps {
  period: string;
  onPeriodChange: (nextPeriod: string) => void;
  periodLabel?: string;
  searchLabel?: string;
  searchValue: string;
  onSearchChange: (value: string) => void;
  onSearchSubmit?: () => void;
  onSearchClear?: () => void;
  searchPlaceholder?: string;
  primaryFilterSlot?: React.ReactNode;
  moreFiltersTitle?: string;
  moreFiltersLabel?: string;
  moreFiltersContent?: React.ReactNode;
  hasMoreFiltersActive?: boolean;
  onClearAllFilters?: () => void;
  chips?: PeriodFilterChip[];
  chipsHeading?: string;
  totals?: PeriodListingTotalItem[];
  showColumnSelector?: boolean;
  tableKey?: string;
  className?: string;
}

export function formatPeriodDisplayLabel(period: string): string {
  if (period === "all") return "Todo o período";
  if (/^\d{4}$/.test(period)) return `Ano de ${period}`;
  if (/^\d{4}-\d{2}$/.test(period)) {
    const [y, m] = period.split("-").map(Number);
    return `${MONTH_NAMES_PT[(m || 1) - 1] || ""} de ${y}`;
  }
  return period;
}

export function stepPeriodValue(period: string, delta: number): string {
  if (/^\d{4}$/.test(period)) {
    return String(Number(period) + delta);
  }
  const base = /^\d{4}-\d{2}$/.test(period)
    ? period
    : new Date().toISOString().slice(0, 7);
  const [y, m] = base.split("-").map(Number);
  const d = new Date(y, (m || 1) - 1 + delta, 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

export function matchesIsoDatePeriod(
  isoDate: string | null | undefined,
  period: string
): boolean {
  if (!period || period === "all") return true;
  if (!isoDate) return false;
  const isoDay = String(isoDate).trim().slice(0, 10);
  if (/^\d{4}$/.test(period)) {
    return isoDay.slice(0, 4) === period;
  }
  if (/^\d{4}-\d{2}$/.test(period)) {
    return isoDay.slice(0, 7) === period;
  }
  return true;
}

export function formatDateBrShort(isoDate: string | null | undefined): string {
  if (!isoDate) return "--";
  const parts = String(isoDate).trim().slice(0, 10).split("-");
  if (parts.length !== 3 || parts.some((p) => !/^\d+$/.test(p))) {
    return String(isoDate);
  }
  return `${parts[2]}/${parts[1]}/${parts[0]}`;
}

const TOTALS_GRID_COLS: Record<number, string> = {
  1: "lg:grid-cols-1",
  2: "lg:grid-cols-2",
  3: "lg:grid-cols-3",
  4: "lg:grid-cols-4",
  5: "lg:grid-cols-5",
  6: "lg:grid-cols-6",
};

export const PeriodListingFilters: React.FC<PeriodListingFiltersProps> = ({
  period,
  onPeriodChange,
  periodLabel = "Período",
  searchLabel = "Pesquisar no período selecionado",
  searchValue,
  onSearchChange,
  onSearchSubmit,
  onSearchClear,
  searchPlaceholder = "Pesquisar",
  primaryFilterSlot,
  moreFiltersTitle = "Filtros Avançados",
  moreFiltersLabel = "Mais filtros",
  moreFiltersContent,
  hasMoreFiltersActive = false,
  onClearAllFilters,
  chips = [],
  chipsHeading = "Mais filtros selecionados",
  totals = [],
  showColumnSelector = true,
  tableKey,
  className,
}) => {
  const [showPeriodDropdown, setShowPeriodDropdown] = useState(false);
  const [showMoreFilters, setShowMoreFilters] = useState(false);
  const [pickerYear, setPickerYear] = useState<number>(() => {
    const parsed = parseInt(String(period).slice(0, 4), 10);
    return !Number.isNaN(parsed) ? parsed : new Date().getFullYear();
  });

  const periodDropdownRef = useRef<HTMLDivElement>(null);
  const moreFiltersRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (/^\d{4}/.test(period)) {
      const parsed = Number(period.slice(0, 4));
      if (!Number.isNaN(parsed)) {
        setPickerYear(parsed);
      }
    }
  }, [period]);

  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (
        periodDropdownRef.current &&
        !periodDropdownRef.current.contains(e.target as Node)
      ) {
        setShowPeriodDropdown(false);
      }
      if (
        moreFiltersRef.current &&
        !moreFiltersRef.current.contains(e.target as Node)
      ) {
        setShowMoreFilters(false);
      }
    };
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  const periodDisplayLabel = useMemo(
    () => formatPeriodDisplayLabel(period),
    [period]
  );

  const nowDate = new Date();
  const currentMonthIso = `${nowDate.getFullYear()}-${String(
    nowDate.getMonth() + 1
  ).padStart(2, "0")}`;
  const prevMonthDate = new Date(
    nowDate.getFullYear(),
    nowDate.getMonth() - 1,
    1
  );
  const prevMonthIso = `${prevMonthDate.getFullYear()}-${String(
    prevMonthDate.getMonth() + 1
  ).padStart(2, "0")}`;
  const nextMonthDate = new Date(
    nowDate.getFullYear(),
    nowDate.getMonth() + 1,
    1
  );
  const nextMonthIso = `${nextMonthDate.getFullYear()}-${String(
    nextMonthDate.getMonth() + 1
  ).padStart(2, "0")}`;
  const currentYearIso = String(nowDate.getFullYear());

  const handleStep = (delta: number) => {
    onPeriodChange(stepPeriodValue(period, delta));
  };

  const handleSelectShortcut = (targetPeriod: string) => {
    onPeriodChange(targetPeriod);
    if (/^\d{4}/.test(targetPeriod)) {
      setPickerYear(Number(targetPeriod.slice(0, 4)));
    }
    setShowPeriodDropdown(false);
  };

  const totalsGridClass =
    TOTALS_GRID_COLS[totals.length] || "lg:grid-cols-5";

  return (
    <div
      data-testid="period-listing-filters"
      className={cn(
        "sf-period-listing-filters bg-card border border-border rounded-xl shadow-xs p-4 space-y-4",
        className
      )}
    >
      {/* Linha 1: Período | Pesquisa | Filtro primário | Mais filtros ▾ | ColumnSelector */}
      <div className="flex flex-col lg:flex-row lg:items-end gap-3">
        {/* 1. Período */}
        <div ref={periodDropdownRef} className="relative flex flex-col gap-1">
          <label className="text-xs font-normal text-muted-foreground">
            {periodLabel}
          </label>
          <div className="inline-flex items-center h-9 rounded-lg border border-input bg-muted/20">
            <button
              type="button"
              onClick={() => handleStep(-1)}
              title="Período anterior"
              aria-label="Período anterior"
              className="px-2.5 h-full border-r border-border hover:bg-muted text-foreground rounded-l-lg transition-colors cursor-pointer"
            >
              <IconChevronLeft size={15} />
            </button>

            <button
              type="button"
              onClick={() => setShowPeriodDropdown((prev) => !prev)}
              data-testid="period-selector-trigger"
              className="px-4 h-full min-w-[165px] text-xs font-semibold text-foreground hover:text-primary flex items-center justify-center gap-1.5 transition-colors cursor-pointer"
            >
              <span>{periodDisplayLabel}</span>
              <IconChevronDown
                size={14}
                className={`transition-transform ${
                  showPeriodDropdown
                    ? "rotate-180 text-primary"
                    : "text-muted-foreground"
                }`}
              />
            </button>

            <button
              type="button"
              onClick={() => handleStep(1)}
              title="Próximo período"
              aria-label="Próximo período"
              className="px-2.5 h-full border-l border-border hover:bg-muted text-foreground rounded-r-lg transition-colors cursor-pointer"
            >
              <IconChevronRight size={15} />
            </button>
          </div>

          {showPeriodDropdown && (
            <div className="absolute left-0 top-full mt-1.5 z-40 w-72 rounded-xl border border-border bg-card shadow-xl p-3 space-y-3">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                Atalhos de Período
              </div>
              <div className="grid grid-cols-2 gap-1.5">
                {[
                  { label: "Este mês", val: currentMonthIso },
                  { label: "Mês passado", val: prevMonthIso },
                  { label: "Próximo mês", val: nextMonthIso },
                  { label: `Este ano (${currentYearIso})`, val: currentYearIso },
                  { label: "Todo o período", val: "all" },
                ].map((item) => (
                  <button
                    key={item.val}
                    type="button"
                    onClick={() => handleSelectShortcut(item.val)}
                    className={`px-2.5 py-1.5 rounded-lg text-xs font-semibold text-left border transition-colors cursor-pointer ${
                      period === item.val
                        ? "border-primary bg-primary/10 text-primary"
                        : "border-border hover:bg-muted/60 text-foreground"
                    }`}
                  >
                    {item.label}
                  </button>
                ))}
              </div>

              <div className="border-t border-border pt-2.5 space-y-2">
                <div className="flex items-center justify-between">
                  <button
                    type="button"
                    onClick={() => setPickerYear((y) => y - 1)}
                    className="p-1 rounded hover:bg-muted text-muted-foreground hover:text-foreground cursor-pointer"
                    aria-label="Ano anterior"
                  >
                    <IconChevronLeft size={14} />
                  </button>
                  <span className="text-xs font-bold text-foreground font-mono">
                    {pickerYear}
                  </span>
                  <button
                    type="button"
                    onClick={() => setPickerYear((y) => y + 1)}
                    className="p-1 rounded hover:bg-muted text-muted-foreground hover:text-foreground cursor-pointer"
                    aria-label="Próximo ano"
                  >
                    <IconChevronRight size={14} />
                  </button>
                </div>

                <div className="grid grid-cols-3 gap-1">
                  {MONTH_NAMES_PT.map((mName, idx) => {
                    const mIso = `${pickerYear}-${String(idx + 1).padStart(
                      2,
                      "0"
                    )}`;
                    const isSel = period === mIso;
                    return (
                      <button
                        key={mIso}
                        type="button"
                        onClick={() => handleSelectShortcut(mIso)}
                        className={`py-1.5 rounded-md text-[11px] font-semibold transition-colors cursor-pointer ${
                          isSel
                            ? "bg-primary text-primary-foreground"
                            : "hover:bg-muted text-foreground"
                        }`}
                      >
                        {mName.slice(0, 3)}
                      </button>
                    );
                  })}
                </div>
              </div>
            </div>
          )}
        </div>

        {/* 2. Pesquisa */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            onSearchSubmit?.();
          }}
          className="flex flex-col gap-1 flex-1 max-w-xs"
        >
          <label className="text-xs font-normal text-muted-foreground">
            {searchLabel}
          </label>
          <div className="flex items-center h-9 rounded-lg border border-input bg-background overflow-hidden focus-within:border-primary focus-within:ring-1 focus-within:ring-primary/30">
            <input
              type="text"
              value={searchValue}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder={searchPlaceholder}
              className="w-full h-full px-3 text-xs bg-transparent text-foreground placeholder:text-muted-foreground focus:outline-none"
            />
            {searchValue && (
              <button
                type="button"
                onClick={() => {
                  onSearchChange("");
                  onSearchClear?.();
                }}
                title="Limpar pesquisa"
                aria-label="Limpar pesquisa"
                className="px-1.5 text-muted-foreground hover:text-foreground cursor-pointer"
              >
                <IconX size={13} />
              </button>
            )}
            <button
              type="submit"
              title="Pesquisar"
              aria-label="Pesquisar"
              className="px-3 h-full border-l border-border bg-muted/40 hover:bg-primary/10 text-foreground hover:text-primary transition-colors cursor-pointer flex items-center justify-center"
            >
              <IconSearch size={15} />
            </button>
          </div>
        </form>

        {/* 3. Filtro Primário opcional */}
        {primaryFilterSlot}

        {/* 4. Mais filtros ▾ opcional */}
        {moreFiltersContent && (
          <div
            ref={moreFiltersRef}
            className="relative flex items-center gap-2 lg:self-end"
          >
            <button
              type="button"
              onClick={() => setShowMoreFilters((prev) => !prev)}
              className={`h-9 px-3.5 rounded-lg border text-xs font-semibold inline-flex items-center gap-1.5 transition-colors cursor-pointer ${
                showMoreFilters || hasMoreFiltersActive
                  ? "border-primary bg-primary/10 text-primary"
                  : "border-input bg-muted/20 hover:bg-muted text-foreground"
              }`}
            >
              <span>{moreFiltersLabel}</span>
              <IconChevronDown
                size={14}
                className={`transition-transform ${
                  showMoreFilters ? "rotate-180" : ""
                }`}
              />
            </button>

            {showMoreFilters && (
              <div className="absolute left-0 lg:left-auto lg:right-0 top-full mt-1.5 z-40 w-80 sm:w-96 rounded-xl border border-border bg-card shadow-xl p-4 space-y-3.5">
                <div className="flex items-center justify-between border-b border-border pb-2">
                  <span className="text-xs font-bold uppercase tracking-wider text-foreground">
                    {moreFiltersTitle}
                  </span>
                  <button
                    type="button"
                    onClick={() => setShowMoreFilters(false)}
                    className="text-muted-foreground hover:text-foreground cursor-pointer"
                    aria-label="Fechar filtros avançados"
                  >
                    <IconX size={15} />
                  </button>
                </div>

                <div className="space-y-3">{moreFiltersContent}</div>

                <div className="flex items-center justify-between pt-2 border-t border-border">
                  {onClearAllFilters ? (
                    <button
                      type="button"
                      onClick={onClearAllFilters}
                      className="text-xs font-semibold text-destructive hover:underline cursor-pointer"
                    >
                      Limpar filtros
                    </button>
                  ) : (
                    <span />
                  )}
                  <button
                    type="button"
                    onClick={() => setShowMoreFilters(false)}
                    className="px-3 py-1.5 rounded-lg bg-primary hover:bg-primary/90 text-primary-foreground text-xs font-semibold cursor-pointer"
                  >
                    Concluir
                  </button>
                </div>
              </div>
            )}
          </div>
        )}

        {/* 5. Seletor de Colunas Canônico */}
        {showColumnSelector && (
          <div className="flex items-center lg:h-9 lg:ml-auto lg:self-end">
            <ColumnSelector tableKey={tableKey} className="h-9 w-9" />
          </div>
        )}
      </div>

      {/* Linha 2: Chips de filtros selecionados */}
      {chips.length > 0 && (
        <div className="pt-1 space-y-1.5">
          <div className="text-[11px] font-semibold text-muted-foreground">
            {chipsHeading}
          </div>
          <div className="flex items-center gap-2 flex-wrap">
            {chips.map((chip) => (
              <span
                key={chip.key}
                className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-muted/70 border border-border text-foreground"
              >
                <span>{chip.label}</span>
                <button
                  type="button"
                  onClick={chip.onClear}
                  title="Remover filtro"
                  aria-label={`Remover filtro ${chip.label}`}
                  className="text-muted-foreground hover:text-destructive cursor-pointer"
                >
                  <IconX size={13} />
                </button>
              </span>
            ))}

            {onClearAllFilters && (
              <button
                type="button"
                onClick={onClearAllFilters}
                className="inline-flex items-center gap-1 px-2 py-1 text-xs font-semibold text-primary hover:underline cursor-pointer"
              >
                <IconTrash size={14} />
                <span>Limpar filtros</span>
              </button>
            )}
          </div>
        </div>
      )}

      {/* Linha 3: Faixa Conectada de Totalizadores */}
      {totals.length > 0 && (
        <div
          className={cn(
            "grid grid-cols-1 sm:grid-cols-2 divide-y sm:divide-y-0 sm:divide-x divide-border border border-border rounded-xl overflow-hidden bg-muted/20",
            totalsGridClass
          )}
        >
          {totals.map((item) => (
            <div
              key={item.key}
              className={cn(
                "p-3.5 text-center flex flex-col items-center justify-center",
                item.highlight && "bg-card border-t-2 border-t-primary"
              )}
            >
              <span
                className={cn(
                  "text-[11px] inline-flex items-center gap-1",
                  item.highlight
                    ? "font-semibold text-foreground"
                    : "font-medium text-muted-foreground"
                )}
                title={item.tooltip}
              >
                <span>{item.label}</span>
                {item.tooltip && (
                  <IconHelpCircle size={13} className="text-muted-foreground" />
                )}
              </span>
              <span
                className={cn(
                  "text-base font-bold font-mono mt-0.5 text-foreground",
                  item.valueClassName
                )}
              >
                {item.value}
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
