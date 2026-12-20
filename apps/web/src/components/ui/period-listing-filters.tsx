import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  IconCheck,
  IconChevronDown,
  IconChevronLeft,
  IconChevronRight,
  IconHelpCircle,
  IconSearch,
  IconTrash,
  IconX,
} from "@tabler/icons-react";
import { ColumnSelector } from "@/components/ui/column-selector";
import { MaskedInput } from "@/components/ui/masked-input";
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

const WEEKDAY_SHORT_PT = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"];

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
  onClick?: () => void;
  active?: boolean;
  activeClassName?: string;
  title?: string;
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

function toIsoDateLocal(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function parseIsoDateLocal(iso: string): Date | null {
  const clean = String(iso || "").trim();
  const match = clean.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (!match) return null;
  const y = Number(match[1]);
  const m = Number(match[2]);
  const day = Number(match[3]);
  if (m < 1 || m > 12 || day < 1 || day > 31) return null;
  const d = new Date(y, m - 1, day);
  if (d.getFullYear() !== y || d.getMonth() !== m - 1 || d.getDate() !== day) {
    return null;
  }
  return d;
}

function parseBrDateToIso(br: string): string | null {
  const clean = String(br || "").trim();
  const match = clean.match(/^(\d{2})\/(\d{2})\/(\d{4})$/);
  if (!match) return null;
  const iso = `${match[3]}-${match[2]}-${match[1]}`;
  return parseIsoDateLocal(iso) ? iso : null;
}

function addDaysLocal(d: Date, days: number): Date {
  return new Date(d.getFullYear(), d.getMonth(), d.getDate() + days);
}

function getIsoWeekMonday(d: Date): Date {
  const day = d.getDay(); // 0 = Domingo, 1 = Segunda, ...
  const diff = day === 0 ? -6 : 1 - day;
  return new Date(d.getFullYear(), d.getMonth(), d.getDate() + diff);
}

function parseCustomRange(period: string): { start: string; end: string } | null {
  if (!period.includes("..")) return null;
  const [leftRaw, rightRaw] = period.split("..", 2);
  const left = parseIsoDateLocal(leftRaw);
  const right = parseIsoDateLocal(rightRaw);
  if (!left || !right) return null;
  const leftIso = toIsoDateLocal(left);
  const rightIso = toIsoDateLocal(right);
  return leftIso <= rightIso
    ? { start: leftIso, end: rightIso }
    : { start: rightIso, end: leftIso };
}

function parseWeekPeriod(period: string): Date | null {
  if (!period.startsWith("week:")) return null;
  const parsed = parseIsoDateLocal(period.slice(5));
  if (!parsed) return null;
  return getIsoWeekMonday(parsed);
}

export function formatDateBrShort(isoDate: string | null | undefined): string {
  if (!isoDate) return "--";
  const parts = String(isoDate).trim().slice(0, 10).split("-");
  if (parts.length !== 3 || parts.some((p) => !/^\d+$/.test(p))) {
    return String(isoDate);
  }
  return `${parts[2]}/${parts[1]}/${parts[0]}`;
}

export function canStepPeriod(period: string): boolean {
  const p = String(period || "").trim();
  if (/^\d{4}$/.test(p)) return true;
  if (/^\d{4}-\d{2}$/.test(p)) return true;
  if (parseIsoDateLocal(p) !== null) return true;
  if (parseWeekPeriod(p) !== null) return true;
  return false;
}

export function resolvePeriodBounds(
  period: string,
  referenceDate: Date = new Date()
): { start: string; end: string } | null {
  const p = String(period || "").trim();
  if (!p || p === "all") return null;

  const ref = new Date(
    referenceDate.getFullYear(),
    referenceDate.getMonth(),
    referenceDate.getDate()
  );

  const single = parseIsoDateLocal(p);
  if (single) {
    const iso = toIsoDateLocal(single);
    return { start: iso, end: iso };
  }

  const monday = parseWeekPeriod(p);
  if (monday) {
    return {
      start: toIsoDateLocal(monday),
      end: toIsoDateLocal(addDaysLocal(monday, 6)),
    };
  }

  if (/^\d{4}-\d{2}$/.test(p)) {
    const [y, m] = p.split("-").map(Number);
    const month = Math.max(1, Math.min(12, m || 1));
    const lastDay = new Date(y, month, 0).getDate();
    const mm = String(month).padStart(2, "0");
    return {
      start: `${y}-${mm}-01`,
      end: `${y}-${mm}-${String(lastDay).padStart(2, "0")}`,
    };
  }

  if (/^\d{4}$/.test(p)) {
    return { start: `${p}-01-01`, end: `${p}-12-31` };
  }

  if (p === "last_30_days") {
    return {
      start: toIsoDateLocal(addDaysLocal(ref, -29)),
      end: toIsoDateLocal(ref),
    };
  }

  if (p === "last_12_months") {
    const targetYear = ref.getFullYear() - 1;
    const month = ref.getMonth();
    const maxDay = new Date(targetYear, month + 1, 0).getDate();
    const start = toIsoDateLocal(
      new Date(targetYear, month, Math.min(ref.getDate(), maxDay))
    );
    return { start, end: toIsoDateLocal(ref) };
  }

  return parseCustomRange(p);
}

export function formatPeriodDisplayLabel(
  period: string,
  referenceDate: Date = new Date()
): string {
  const p = String(period || "").trim();
  if (p === "all") return "Todo o período";
  if (p === "last_30_days") return "Últimos 30 dias";
  if (p === "last_12_months") return "Últimos 12 meses";

  const ref = new Date(
    referenceDate.getFullYear(),
    referenceDate.getMonth(),
    referenceDate.getDate()
  );

  const single = parseIsoDateLocal(p);
  if (single) {
    const iso = toIsoDateLocal(single);
    return iso === toIsoDateLocal(ref) ? "Hoje" : formatDateBrShort(iso);
  }

  const monday = parseWeekPeriod(p);
  if (monday) {
    const currentMonday = getIsoWeekMonday(ref);
    if (toIsoDateLocal(monday) === toIsoDateLocal(currentMonday)) {
      return "Esta semana";
    }
    const sunday = addDaysLocal(monday, 6);
    return `${formatDateBrShort(toIsoDateLocal(monday))} a ${formatDateBrShort(
      toIsoDateLocal(sunday)
    )}`;
  }

  if (/^\d{4}$/.test(p)) return `Ano de ${p}`;
  if (/^\d{4}-\d{2}$/.test(p)) {
    const [y, m] = p.split("-").map(Number);
    return `${MONTH_NAMES_PT[(m || 1) - 1] || ""} de ${y}`;
  }

  const custom = parseCustomRange(p);
  if (custom) {
    return custom.start === custom.end
      ? formatDateBrShort(custom.start)
      : `${formatDateBrShort(custom.start)} a ${formatDateBrShort(custom.end)}`;
  }

  return p;
}

export function stepPeriodValue(
  period: string,
  delta: number,
  referenceDate: Date = new Date()
): string {
  void referenceDate;
  const p = String(period || "").trim();
  if (!canStepPeriod(p)) return p;

  if (/^\d{4}$/.test(p)) {
    return String(Number(p) + delta);
  }

  if (/^\d{4}-\d{2}$/.test(p)) {
    const [y, m] = p.split("-").map(Number);
    const d = new Date(y, (m || 1) - 1 + delta, 1);
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
  }

  const single = parseIsoDateLocal(p);
  if (single) {
    return toIsoDateLocal(addDaysLocal(single, delta));
  }

  const monday = parseWeekPeriod(p);
  if (monday) {
    return `week:${toIsoDateLocal(addDaysLocal(monday, delta * 7))}`;
  }

  return p;
}

export function matchesIsoDatePeriod(
  isoDate: string | null | undefined,
  period: string,
  referenceDate: Date = new Date()
): boolean {
  if (!period || period === "all") return true;
  if (!isoDate) return false;
  const isoDay = String(isoDate).trim().slice(0, 10);
  const bounds = resolvePeriodBounds(period, referenceDate);
  if (!bounds) return true;
  return isoDay >= bounds.start && isoDay <= bounds.end;
}

const TOTALS_GRID_COLS: Record<number, string> = {
  1: "lg:grid-cols-1",
  2: "lg:grid-cols-2",
  3: "lg:grid-cols-3",
  4: "lg:grid-cols-4",
  5: "lg:grid-cols-5",
  6: "lg:grid-cols-6",
};

interface CalendarCell {
  iso: string;
  day: number;
}

function buildMonthCalendarCells(viewDate: Date): Array<CalendarCell | null> {
  const year = viewDate.getFullYear();
  const month = viewDate.getMonth();
  const firstOfMonth = new Date(year, month, 1);
  const jsDay = firstOfMonth.getDay(); // 0 = Dom
  const leadingEmpty = jsDay === 0 ? 6 : jsDay - 1; // Segunda = 0 .. Domingo = 6
  const totalDays = new Date(year, month + 1, 0).getDate();

  const cells: Array<CalendarCell | null> = [];
  for (let i = 0; i < leadingEmpty; i += 1) {
    cells.push(null);
  }
  for (let day = 1; day <= totalDays; day += 1) {
    cells.push({
      iso: toIsoDateLocal(new Date(year, month, day)),
      day,
    });
  }
  return cells;
}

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
  const [periodPopoverMode, setPeriodPopoverMode] = useState<"menu" | "custom">("menu");
  const [showMoreFilters, setShowMoreFilters] = useState(false);

  // Estado do painel "Período personalizado"
  const [customStartBr, setCustomStartBr] = useState("");
  const [customEndBr, setCustomEndBr] = useState("");
  const [customStartIso, setCustomStartIso] = useState("");
  const [customEndIso, setCustomEndIso] = useState("");
  const [pickingStage, setPickingStage] = useState<"start" | "end">("start");
  const [calendarViewDate, setCalendarViewDate] = useState<Date>(() => {
    const now = new Date();
    return new Date(now.getFullYear(), now.getMonth(), 1);
  });
  const [customError, setCustomError] = useState<string | null>(null);

  const periodDropdownRef = useRef<HTMLDivElement>(null);
  const moreFiltersRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (
        periodDropdownRef.current &&
        !periodDropdownRef.current.contains(e.target as Node)
      ) {
        setShowPeriodDropdown(false);
        setPeriodPopoverMode("menu");
        setCustomError(null);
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

  const canStep = useMemo(() => canStepPeriod(period), [period]);

  const periodDisplayLabel = useMemo(
    () => formatPeriodDisplayLabel(period),
    [period]
  );

  const nowLocal = new Date();
  const todayIso = toIsoDateLocal(nowLocal);
  const thisWeekVal = `week:${toIsoDateLocal(getIsoWeekMonday(nowLocal))}`;
  const currentMonthIso = `${nowLocal.getFullYear()}-${String(
    nowLocal.getMonth() + 1
  ).padStart(2, "0")}`;
  const currentYearIso = String(nowLocal.getFullYear());
  const isCustomActive = parseCustomRange(period) !== null;

  const menuOptions = [
    { key: "today", label: "Hoje", val: todayIso, active: period === todayIso },
    {
      key: "this_week",
      label: "Esta semana",
      val: thisWeekVal,
      active: period === thisWeekVal,
    },
    {
      key: "this_month",
      label: "Este mês",
      val: currentMonthIso,
      active: period === currentMonthIso,
    },
    {
      key: "this_year",
      label: "Este ano",
      val: currentYearIso,
      active: period === currentYearIso,
    },
    {
      key: "last_30_days",
      label: "Últimos 30 dias",
      val: "last_30_days",
      active: period === "last_30_days",
    },
    {
      key: "last_12_months",
      label: "Últimos 12 meses",
      val: "last_12_months",
      active: period === "last_12_months",
    },
    {
      key: "all",
      label: "Todo o período",
      val: "all",
      active: period === "all",
    },
  ];

  const handleTogglePeriodDropdown = () => {
    setShowPeriodDropdown((prev) => {
      const next = !prev;
      if (next) {
        setPeriodPopoverMode("menu");
        setCustomError(null);
      }
      return next;
    });
  };

  const handleStep = (delta: number) => {
    if (!canStep) return;
    onPeriodChange(stepPeriodValue(period, delta));
  };

  const handleSelectShortcut = (targetPeriod: string) => {
    onPeriodChange(targetPeriod);
    setShowPeriodDropdown(false);
    setPeriodPopoverMode("menu");
    setCustomError(null);
  };

  const handleOpenCustomMode = () => {
    const bounds = resolvePeriodBounds(period);
    const startIso = bounds?.start || todayIso;
    const endIso = bounds?.end || todayIso;
    const startDate = parseIsoDateLocal(startIso) || nowLocal;

    setCustomStartIso(startIso);
    setCustomEndIso(endIso);
    setCustomStartBr(formatDateBrShort(startIso));
    setCustomEndBr(formatDateBrShort(endIso));
    setPickingStage("start");
    setCalendarViewDate(new Date(startDate.getFullYear(), startDate.getMonth(), 1));
    setCustomError(null);
    setPeriodPopoverMode("custom");
  };

  const handleCustomStartChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const nextVal = e.target.value;
    setCustomStartBr(nextVal);
    setCustomError(null);
    const parsedIso = parseBrDateToIso(nextVal);
    if (parsedIso) {
      setCustomStartIso(parsedIso);
      const parsedDate = parseIsoDateLocal(parsedIso);
      if (parsedDate) {
        setCalendarViewDate(
          new Date(parsedDate.getFullYear(), parsedDate.getMonth(), 1)
        );
      }
    } else if (nextVal.length < 10) {
      setCustomStartIso("");
    }
  };

  const handleCustomEndChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const nextVal = e.target.value;
    setCustomEndBr(nextVal);
    setCustomError(null);
    const parsedIso = parseBrDateToIso(nextVal);
    if (parsedIso) {
      setCustomEndIso(parsedIso);
    } else if (nextVal.length < 10) {
      setCustomEndIso("");
    }
  };

  const handleCalendarDayClick = (iso: string) => {
    setCustomError(null);
    if (pickingStage === "start") {
      setCustomStartIso(iso);
      setCustomStartBr(formatDateBrShort(iso));
      setCustomEndIso("");
      setCustomEndBr("");
      setPickingStage("end");
      return;
    }

    if (customStartIso && iso < customStartIso) {
      setCustomStartIso(iso);
      setCustomStartBr(formatDateBrShort(iso));
      setCustomEndIso(customStartIso);
      setCustomEndBr(formatDateBrShort(customStartIso));
    } else {
      const startRef = customStartIso || iso;
      setCustomStartIso(startRef);
      setCustomStartBr(formatDateBrShort(startRef));
      setCustomEndIso(iso);
      setCustomEndBr(formatDateBrShort(iso));
    }
    setPickingStage("start");
  };

  const handleApplyCustom = () => {
    const startIso = parseBrDateToIso(customStartBr);
    const endIso = parseBrDateToIso(customEndBr);
    if (!startIso || !endIso) {
      setCustomError("Informe datas válidas no formato DD/MM/AAAA.");
      return;
    }
    if (startIso > endIso) {
      setCustomError("A data inicial deve ser menor ou igual à data final.");
      return;
    }
    onPeriodChange(`${startIso}..${endIso}`);
    setShowPeriodDropdown(false);
    setPeriodPopoverMode("menu");
    setCustomError(null);
  };

  const calendarCells = useMemo(
    () => buildMonthCalendarCells(calendarViewDate),
    [calendarViewDate]
  );

  const calendarMonthLabel = `${
    MONTH_NAMES_PT[calendarViewDate.getMonth()] || ""
  } de ${calendarViewDate.getFullYear()}`;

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
              disabled={!canStep}
              title="Período anterior"
              aria-label="Período anterior"
              className={cn(
                "px-2.5 h-full border-r border-border rounded-l-lg transition-colors",
                canStep
                  ? "hover:bg-muted text-foreground cursor-pointer"
                  : "opacity-40 text-muted-foreground cursor-not-allowed"
              )}
            >
              <IconChevronLeft size={15} />
            </button>

            <button
              type="button"
              onClick={handleTogglePeriodDropdown}
              data-testid="period-selector-trigger"
              aria-expanded={showPeriodDropdown}
              className="px-4 h-full min-w-[165px] text-xs font-semibold text-foreground hover:text-primary flex items-center justify-center gap-1.5 transition-colors cursor-pointer"
            >
              <span className="whitespace-nowrap">{periodDisplayLabel}</span>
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
              disabled={!canStep}
              title="Próximo período"
              aria-label="Próximo período"
              className={cn(
                "px-2.5 h-full border-l border-border rounded-r-lg transition-colors",
                canStep
                  ? "hover:bg-muted text-foreground cursor-pointer"
                  : "opacity-40 text-muted-foreground cursor-not-allowed"
              )}
            >
              <IconChevronRight size={15} />
            </button>
          </div>

          {showPeriodDropdown && periodPopoverMode === "menu" && (
            <div
              data-testid="period-selector-menu"
              className="absolute left-0 top-full mt-1.5 z-40 w-56 rounded-xl border border-border bg-card shadow-xl py-1.5 max-h-72 overflow-y-auto"
            >
              {menuOptions.map((item) => (
                <button
                  key={item.key}
                  type="button"
                  onClick={() => handleSelectShortcut(item.val)}
                  className={cn(
                    "w-full px-3.5 py-2 text-left text-xs flex items-center justify-between transition-colors cursor-pointer",
                    item.active
                      ? "bg-primary/10 text-primary font-semibold"
                      : "text-foreground font-medium hover:bg-muted/70"
                  )}
                >
                  <span>{item.label}</span>
                  {item.active && <IconCheck size={14} className="text-primary shrink-0" />}
                </button>
              ))}

              <div className="my-1 border-t border-border" />

              <button
                type="button"
                onClick={handleOpenCustomMode}
                className={cn(
                  "w-full px-3.5 py-2 text-left text-xs flex items-center justify-between transition-colors cursor-pointer",
                  isCustomActive
                    ? "bg-primary/10 text-primary font-semibold"
                    : "text-foreground font-medium hover:bg-muted/70"
                )}
              >
                <span>Período personalizado</span>
                {isCustomActive && (
                  <IconCheck size={14} className="text-primary shrink-0" />
                )}
              </button>
            </div>
          )}

          {showPeriodDropdown && periodPopoverMode === "custom" && (
            <div
              data-testid="period-custom-panel"
              className="absolute left-0 top-full mt-1.5 z-40 w-72 sm:w-80 rounded-xl border border-border bg-card shadow-xl p-3.5 space-y-3"
            >
              <div className="flex items-center justify-between border-b border-border pb-2">
                <button
                  type="button"
                  onClick={() => {
                    setPeriodPopoverMode("menu");
                    setCustomError(null);
                  }}
                  className="inline-flex items-center gap-1 text-xs font-medium text-muted-foreground hover:text-foreground cursor-pointer"
                >
                  <IconChevronLeft size={14} />
                  <span>Voltar</span>
                </button>
                <span className="text-xs font-semibold text-foreground">
                  Período personalizado
                </span>
              </div>

              <div className="grid grid-cols-2 gap-2">
                <div className="space-y-1">
                  <label className="text-[11px] font-medium text-muted-foreground">
                    Data inicial
                  </label>
                  <MaskedInput
                    mask="date"
                    aria-label="Data inicial"
                    value={customStartBr}
                    onChange={handleCustomStartChange}
                    className="h-8 text-xs font-mono"
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-[11px] font-medium text-muted-foreground">
                    Data final
                  </label>
                  <MaskedInput
                    mask="date"
                    aria-label="Data final"
                    value={customEndBr}
                    onChange={handleCustomEndChange}
                    className="h-8 text-xs font-mono"
                  />
                </div>
              </div>

              {/* Mini calendário clicável customizado (2 cliques) */}
              <div className="rounded-lg border border-border bg-muted/20 p-2.5 space-y-2">
                <div className="flex items-center justify-between">
                  <button
                    type="button"
                    aria-label="Mês anterior no calendário"
                    onClick={() =>
                      setCalendarViewDate(
                        (d) => new Date(d.getFullYear(), d.getMonth() - 1, 1)
                      )
                    }
                    className="p-1 rounded hover:bg-muted text-muted-foreground hover:text-foreground cursor-pointer"
                  >
                    <IconChevronLeft size={14} />
                  </button>
                  <span className="text-xs font-semibold text-foreground">
                    {calendarMonthLabel}
                  </span>
                  <button
                    type="button"
                    aria-label="Próximo mês no calendário"
                    onClick={() =>
                      setCalendarViewDate(
                        (d) => new Date(d.getFullYear(), d.getMonth() + 1, 1)
                      )
                    }
                    className="p-1 rounded hover:bg-muted text-muted-foreground hover:text-foreground cursor-pointer"
                  >
                    <IconChevronRight size={14} />
                  </button>
                </div>

                <div className="grid grid-cols-7 gap-0.5 text-center">
                  {WEEKDAY_SHORT_PT.map((wd) => (
                    <div
                      key={wd}
                      className="text-[10px] font-semibold text-muted-foreground py-1"
                    >
                      {wd}
                    </div>
                  ))}

                  {calendarCells.map((cell, idx) => {
                    if (!cell) {
                      return <div key={`empty-${idx}`} className="h-7" />;
                    }
                    const rangeStart =
                      customStartIso && customEndIso
                        ? customStartIso <= customEndIso
                          ? customStartIso
                          : customEndIso
                        : customStartIso;
                    const rangeEnd =
                      customStartIso && customEndIso
                        ? customStartIso <= customEndIso
                          ? customEndIso
                          : customStartIso
                        : "";
                    const isStart = Boolean(rangeStart && cell.iso === rangeStart);
                    const isEnd = Boolean(rangeEnd && cell.iso === rangeEnd);
                    const isInRange = Boolean(
                      rangeStart &&
                        rangeEnd &&
                        cell.iso > rangeStart &&
                        cell.iso < rangeEnd
                    );
                    const isToday = cell.iso === todayIso;

                    return (
                      <button
                        key={cell.iso}
                        type="button"
                        data-date={cell.iso}
                        aria-label={formatDateBrShort(cell.iso)}
                        aria-pressed={isStart || isEnd}
                        onClick={() => handleCalendarDayClick(cell.iso)}
                        className={cn(
                          "h-7 w-full text-[11px] font-mono transition-colors cursor-pointer flex items-center justify-center",
                          isStart || isEnd
                            ? "bg-primary text-primary-foreground font-semibold rounded-md"
                            : isInRange
                              ? "bg-primary/15 text-primary rounded-none"
                              : "text-foreground rounded-md hover:bg-muted",
                          !isStart &&
                            !isEnd &&
                            isToday &&
                            "ring-1 ring-primary/40"
                        )}
                      >
                        {cell.day}
                      </button>
                    );
                  })}
                </div>

                <div className="text-[10px] text-muted-foreground text-center">
                  {pickingStage === "end"
                    ? "Clique no calendário para definir a data final."
                    : "Clique em duas datas para definir o intervalo."}
                </div>
              </div>

              {customError && (
                <div
                  role="alert"
                  className="text-[11px] font-medium text-destructive"
                >
                  {customError}
                </div>
              )}

              <div className="flex items-center justify-between pt-2 border-t border-border">
                <button
                  type="button"
                  onClick={() => {
                    setShowPeriodDropdown(false);
                    setPeriodPopoverMode("menu");
                    setCustomError(null);
                  }}
                  className="px-2.5 py-1.5 rounded-lg text-xs font-medium text-muted-foreground hover:text-foreground hover:bg-muted transition-colors cursor-pointer"
                >
                  Cancelar
                </button>
                <button
                  type="button"
                  onClick={handleApplyCustom}
                  className="px-3.5 py-1.5 rounded-lg bg-primary hover:bg-primary/90 text-primary-foreground text-xs font-semibold transition-colors cursor-pointer"
                >
                  Filtrar
                </button>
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
          {totals.map((item) => {
            const inner = (
              <>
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
              </>
            );

            if (item.onClick) {
              return (
                <button
                  key={item.key}
                  type="button"
                  onClick={item.onClick}
                  title={item.title}
                  aria-pressed={item.active}
                  className={cn(
                    "p-3.5 text-center flex flex-col items-center justify-center transition-colors cursor-pointer",
                    item.highlight && "bg-card border-t-2 border-t-primary",
                    item.active
                      ? item.activeClassName || "bg-primary/10"
                      : "hover:bg-muted/40"
                  )}
                >
                  {inner}
                </button>
              );
            }

            return (
              <div
                key={item.key}
                title={item.title}
                className={cn(
                  "p-3.5 text-center flex flex-col items-center justify-center",
                  item.highlight && "bg-card border-t-2 border-t-primary"
                )}
              >
                {inner}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
