import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  IconArrowDownLeft,
  IconArrowUpRight,
  IconArrowsLeftRight,
  IconCheck,
  IconChevronDown,
  IconChevronLeft,
  IconChevronRight,
  IconClock,
  IconHelpCircle,
  IconRefresh,
  IconSearch,
  IconTrash,
  IconX,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { useRouter } from "@/core/router";
import { Button } from "@/components/ui/button";
import { ColumnSelector } from "@/components/ui/column-selector";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { ListingHeader } from "@/components/ui/page-header";
import type { FeatureMetadata } from "@/features/registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "financas_cash_flow",
  appId: "financas",
  slug: "fluxo-de-caixa",
  aliases: ["cash_flow", "cash-flow", "fluxo"],
  label: "Fluxo de Caixa",
  icon: IconArrowsLeftRight,
  category: "addon",
  order: 10,
  showInSidebar: true,
};

const MONTH_NAMES = [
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

const REGIME_LABELS: Record<string, string> = {
  all: "Consolidado (Realizado + Previsto)",
  realized: "Somente Realizado (Caixa)",
  projected: "Somente Previsto (Em Aberto)",
};

const SITUATION_LABELS: Record<string, string> = {
  all: "Todos",
  overdue: "Vencidos",
  due_today: "Vencem hoje",
  upcoming: "A vencer",
  open: "Em aberto",
  realized: "Realizados",
};

const DIRECTION_LABELS: Record<string, string> = {
  all: "Receitas + Despesas",
  in: "Somente Receitas (Entradas)",
  out: "Somente Despesas (Saídas)",
};

function formatBrl(val: number | undefined | null): string {
  const n = typeof val === "number" && !Number.isNaN(val) ? val : 0;
  return n.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function formatDateBr(iso?: string | null): string {
  if (!iso) return "--";
  const parts = String(iso).slice(0, 10).split("-");
  if (parts.length !== 3) return String(iso);
  return `${parts[2]}/${parts[1]}/${parts[0]}`;
}

export const FinancasCashFlowView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const { navigate } = useRouter();

  const initialUrlParams = useMemo(
    () =>
      typeof window !== "undefined"
        ? new URLSearchParams(window.location.search)
        : new URLSearchParams(),
    []
  );

  const [period, setPeriod] = useState(
    () => initialUrlParams.get("period") || new Date().toISOString().slice(0, 7)
  );
  const [regime, setRegime] = useState(() => {
    const r = initialUrlParams.get("regime") || "all";
    return ["all", "realized", "projected"].includes(r) ? r : "all";
  });
  const [situation, setSituation] = useState(
    () => initialUrlParams.get("situation") || "all"
  );
  const [direction, setDirection] = useState(
    () => initialUrlParams.get("direction") || "all"
  );
  const [accountId, setAccountId] = useState(
    () => initialUrlParams.get("account_id") || initialUrlParams.get("financial_account_id") || "all"
  );
  const [categoryId, setCategoryId] = useState(
    () => initialUrlParams.get("category_id") || "all"
  );
  const [costCenterId, setCostCenterId] = useState(
    () => initialUrlParams.get("cost_center_id") || "all"
  );
  const [searchInput, setSearchInput] = useState(
    () => initialUrlParams.get("q") || ""
  );
  const [appliedSearch, setAppliedSearch] = useState(
    () => initialUrlParams.get("q") || ""
  );
  const [activeViewMode, setActiveViewMode] = useState<"movements" | "daily">("movements");

  // Popovers de Período e Mais Filtros
  const [showPeriodDropdown, setShowPeriodDropdown] = useState(false);
  const [pickerYear, setPickerYear] = useState<number>(() => {
    const y = parseInt(String(period).slice(0, 4), 10);
    return !Number.isNaN(y) ? y : new Date().getFullYear();
  });
  const [showMoreFilters, setShowMoreFilters] = useState(false);

  const periodDropdownRef = useRef<HTMLDivElement>(null);
  const moreFiltersRef = useRef<HTMLDivElement>(null);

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

  const [loading, setLoading] = useState(false);
  const [payload, setPayload] = useState<any | null>(null);

  const fetchCashFlow = useCallback(async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    try {
      const params = new URLSearchParams();
      params.set("period", period);
      params.set("regime", regime);
      params.set("situation", situation);
      params.set("direction", direction);
      if (accountId !== "all") params.set("account_id", accountId);
      if (categoryId !== "all") params.set("category_id", categoryId);
      if (costCenterId !== "all") params.set("cost_center_id", costCenterId);
      if (appliedSearch.trim()) params.set("q", appliedSearch.trim());

      const res = await AXIOS_INSTANCE.get(
        `/api/v1/workspaces/${activeWorkspace.id}/financas/cash-flow?${params.toString()}`
      );
      setPayload(res.data);
    } catch (err) {
      console.error("Erro ao carregar fluxo de caixa:", err);
    } finally {
      setLoading(false);
    }
  }, [
    activeWorkspace,
    period,
    regime,
    situation,
    direction,
    accountId,
    categoryId,
    costCenterId,
    appliedSearch,
  ]);

  useEffect(() => {
    fetchCashFlow();
  }, [fetchCashFlow]);

  const handleStepPeriod = (delta: number) => {
    if (/^\d{4}$/.test(period)) {
      const nextYear = String(Number(period) + delta);
      setPeriod(nextYear);
      setPickerYear(Number(nextYear));
      return;
    }
    const base = /^\d{4}-\d{2}$/.test(period)
      ? period
      : new Date().toISOString().slice(0, 7);
    const [y, m] = base.split("-").map(Number);
    const d = new Date(y, (m || 1) - 1 + delta, 1);
    const nextPeriod = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
    setPeriod(nextPeriod);
    setPickerYear(d.getFullYear());
  };

  const handleSelectPeriodShortcut = (targetPeriod: string) => {
    setPeriod(targetPeriod);
    if (/^\d{4}/.test(targetPeriod)) {
      setPickerYear(Number(targetPeriod.slice(0, 4)));
    }
    setShowPeriodDropdown(false);
  };

  const handleSelectRegime = (nextRegime: string) => {
    setRegime(nextRegime);
    try {
      const url = new URL(window.location.href);
      if (nextRegime === "all") {
        url.searchParams.delete("regime");
      } else {
        url.searchParams.set("regime", nextRegime);
      }
      window.history.replaceState({}, "", `${url.pathname}${url.search}`);
    } catch {
      // ignore
    }
  };

  const periodDisplayLabel = useMemo(() => {
    if (period === "all") return "Todo o período";
    if (/^\d{4}$/.test(period)) return `Ano de ${period}`;
    if (/^\d{4}-\d{2}$/.test(period)) {
      const [y, m] = period.split("-").map(Number);
      return `${MONTH_NAMES[(m || 1) - 1] || ""} de ${y}`;
    }
    return period;
  }, [period]);

  const metrics = payload?.metrics || {
    opening_balance: 0,
    realized_inflows: 0,
    realized_outflows: 0,
    projected_inflows: 0,
    projected_outflows: 0,
    total_inflows: 0,
    total_outflows: 0,
    net_result: 0,
    realized_net_result: 0,
    closing_realized_balance: 0,
    closing_projected_balance: 0,
    movements_count: 0,
  };

  const rows: any[] = payload?.rows || [];
  const dailySummary: any[] = payload?.daily_summary || [];
  const accounts: any[] = payload?.deps?.accounts || [];
  const categories: any[] = payload?.deps?.categories || [];
  const costCenters: any[] = payload?.deps?.cost_centers || [];

  const activeFilterChips = useMemo(() => {
    const chips: Array<{ key: string; label: string; onClear: () => void }> = [];

    if (regime !== "all") {
      chips.push({
        key: "regime",
        label: `Regime: ${REGIME_LABELS[regime] || regime}`,
        onClear: () => handleSelectRegime("all"),
      });
    }

    if (situation !== "all") {
      chips.push({
        key: "situation",
        label: `Situação: ${SITUATION_LABELS[situation] || situation}`,
        onClear: () => setSituation("all"),
      });
    }

    if (direction !== "all") {
      chips.push({
        key: "direction",
        label: `Tipo: ${DIRECTION_LABELS[direction] || direction}`,
        onClear: () => setDirection("all"),
      });
    }

    if (categoryId !== "all") {
      const cat = categories.find((c: any) => String(c.id) === String(categoryId));
      const catLabel = cat
        ? `${cat.code ? `${cat.code} - ` : ""}${cat.name}`
        : categoryId;
      chips.push({
        key: "category",
        label: `Categoria: ${catLabel}`,
        onClear: () => setCategoryId("all"),
      });
    }

    if (costCenterId !== "all") {
      const cc = costCenters.find((c: any) => String(c.id) === String(costCenterId));
      const ccLabel = cc
        ? `${cc.code ? `${cc.code} - ` : ""}${cc.name}`
        : costCenterId;
      chips.push({
        key: "costcenter",
        label: `Centro de Custo: ${ccLabel}`,
        onClear: () => setCostCenterId("all"),
      });
    }

    if (accountId !== "all") {
      const acc = accounts.find((a: any) => String(a.id) === String(accountId));
      chips.push({
        key: "account",
        label: `Conta: ${acc ? acc.name : accountId}`,
        onClear: () => setAccountId("all"),
      });
    }

    if (appliedSearch.trim() !== "") {
      chips.push({
        key: "search",
        label: `Pesquisa: "${appliedSearch.trim()}"`,
        onClear: () => {
          setSearchInput("");
          setAppliedSearch("");
        },
      });
    }

    return chips;
  }, [
    regime,
    situation,
    direction,
    categoryId,
    costCenterId,
    accountId,
    appliedSearch,
    categories,
    costCenters,
    accounts,
  ]);

  const handleClearAllFilters = () => {
    handleSelectRegime("all");
    setSituation("all");
    setDirection("all");
    setCategoryId("all");
    setCostCenterId("all");
    setAccountId("all");
    setSearchInput("");
    setAppliedSearch("");
  };

  const nowDate = new Date();
  const currentMonthIso = `${nowDate.getFullYear()}-${String(nowDate.getMonth() + 1).padStart(2, "0")}`;
  const prevMonthDate = new Date(nowDate.getFullYear(), nowDate.getMonth() - 1, 1);
  const prevMonthIso = `${prevMonthDate.getFullYear()}-${String(prevMonthDate.getMonth() + 1).padStart(2, "0")}`;
  const nextMonthDate = new Date(nowDate.getFullYear(), nowDate.getMonth() + 1, 1);
  const nextMonthIso = `${nextMonthDate.getFullYear()}-${String(nextMonthDate.getMonth() + 1).padStart(2, "0")}`;
  const currentYearIso = String(nowDate.getFullYear());

  const hasAdvancedFilterActive =
    regime !== "all" ||
    situation !== "all" ||
    direction !== "all" ||
    categoryId !== "all" ||
    costCenterId !== "all";

  if (!activeWorkspace) {
    return (
      <div className="p-8 text-center text-sm text-muted-foreground">
        Selecione um workspace para visualizar o Fluxo de Caixa.
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Fluxo de Caixa"
        subtitle="Entradas, saídas, saldo realizado e projeção financeira."
        sliceSettingsSlot={
          <div className="space-y-2.5">
            <div className="text-xs font-semibold text-foreground">
              Visão de Regime do Fluxo de Caixa
            </div>
            <div className="grid grid-cols-1 gap-1.5">
              {(["all", "realized", "projected"] as const).map((rKey) => {
                const isActive = regime === rKey;
                return (
                  <button
                    key={rKey}
                    type="button"
                    onClick={() => handleSelectRegime(rKey)}
                    className={`flex items-center justify-between px-3 py-2 rounded-lg border text-xs font-semibold transition-colors ${
                      isActive
                        ? "border-primary bg-primary/10 text-primary"
                        : "border-border bg-background hover:bg-muted/60 text-foreground"
                    }`}
                  >
                    <span>{REGIME_LABELS[rKey]}</span>
                    {isActive && <IconCheck size={14} />}
                  </button>
                );
              })}
            </div>
          </div>
        }
        actions={
          <div className="flex items-center gap-2 flex-wrap">
            <Button
              variant="outline"
              size="sm"
              onClick={() => navigate("/app/financas/contas-a-receber")}
            >
              <IconArrowDownLeft className="mr-1.5 h-4 w-4 text-emerald-600" />
              Contas a Receber
            </Button>
            <Button
              size="sm"
              onClick={() => navigate("/app/financas/contas-a-pagar")}
            >
              <IconArrowUpRight className="mr-1.5 h-4 w-4" />
              Contas a Pagar
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={fetchCashFlow}
              disabled={loading}
            >
              <IconRefresh className="mr-1.5 h-4 w-4" />
              Atualizar
            </Button>
          </div>
        }
      />

      {/* BARRA DE FILTROS + CHIPS SELECIONADOS + 5 TOTALIZADORES CONECTADOS (PADRÃO /fi/cash_flow) */}
      <div className="bg-card border border-border rounded-xl shadow-xs p-4 space-y-4">
        {/* Linha 1: Período | Pesquisar no período selecionado | Conta | Mais filtros ▾ */}
        <div className="flex flex-col lg:flex-row lg:items-end gap-3">
          {/* 1. Período */}
          <div ref={periodDropdownRef} className="relative flex flex-col gap-1">
            <label className="text-xs font-normal text-muted-foreground">
              Período
            </label>
            <div className="inline-flex items-center h-9 rounded-lg border border-input bg-muted/20">
              <button
                type="button"
                onClick={() => handleStepPeriod(-1)}
                title="Período anterior"
                aria-label="Período anterior"
                className="px-2.5 h-full border-r border-border hover:bg-muted text-foreground rounded-l-lg transition-colors cursor-pointer"
              >
                <IconChevronLeft size={15} />
              </button>

              <button
                type="button"
                onClick={() => setShowPeriodDropdown((prev) => !prev)}
                className="px-4 h-full min-w-[165px] text-xs font-semibold text-foreground hover:text-primary flex items-center justify-center gap-1.5 transition-colors cursor-pointer"
              >
                <span>{periodDisplayLabel}</span>
                <IconChevronDown
                  size={14}
                  className={`transition-transform ${
                    showPeriodDropdown ? "rotate-180 text-primary" : "text-muted-foreground"
                  }`}
                />
              </button>

              <button
                type="button"
                onClick={() => handleStepPeriod(1)}
                title="Próximo período"
                aria-label="Próximo período"
                className="px-2.5 h-full border-l border-border hover:bg-muted text-foreground rounded-r-lg transition-colors cursor-pointer"
              >
                <IconChevronRight size={15} />
              </button>
            </div>

            {/* Dropdown de Seleção de Período */}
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
                      onClick={() => handleSelectPeriodShortcut(item.val)}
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
                    {MONTH_NAMES.map((mName, idx) => {
                      const mIso = `${pickerYear}-${String(idx + 1).padStart(2, "0")}`;
                      const isSel = period === mIso;
                      return (
                        <button
                          key={mIso}
                          type="button"
                          onClick={() => handleSelectPeriodShortcut(mIso)}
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

          {/* 2. Pesquisar no período selecionado */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              setAppliedSearch(searchInput);
            }}
            className="flex flex-col gap-1 flex-1 max-w-xs"
          >
            <label className="text-xs font-normal text-muted-foreground">
              Pesquisar no período selecionado
            </label>
            <div className="flex items-center h-9 rounded-lg border border-input bg-background overflow-hidden focus-within:border-primary focus-within:ring-1 focus-within:ring-primary/30">
              <input
                type="text"
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                placeholder="Pesquisar"
                className="w-full h-full px-3 text-xs bg-transparent text-foreground placeholder:text-muted-foreground focus:outline-none"
              />
              {searchInput && (
                <button
                  type="button"
                  onClick={() => {
                    setSearchInput("");
                    setAppliedSearch("");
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

          {/* 3. Conta */}
          <div className="flex flex-col gap-1 min-w-[210px]">
            <label className="text-xs font-normal text-muted-foreground">
              Conta
            </label>
            <select
              value={accountId}
              onChange={(e) => setAccountId(e.target.value)}
              className="h-9 px-3 text-xs font-medium rounded-lg border border-input bg-background text-foreground focus:outline-none focus:border-primary focus:ring-1 focus:ring-primary/30"
            >
              <option value="all">Selecionar todas</option>
              {accounts.map((acc: any) => (
                <option key={acc.id} value={String(acc.id)}>
                  {acc.name} ({acc.account_type_label})
                </option>
              ))}
            </select>
          </div>

          {/* 4. Mais filtros ▾ */}
          <div ref={moreFiltersRef} className="relative flex items-center gap-2 lg:self-end">
            <button
              type="button"
              onClick={() => setShowMoreFilters((prev) => !prev)}
              className={`h-9 px-3.5 rounded-lg border text-xs font-semibold inline-flex items-center gap-1.5 transition-colors cursor-pointer ${
                showMoreFilters || hasAdvancedFilterActive
                  ? "border-primary bg-primary/10 text-primary"
                  : "border-input bg-muted/20 hover:bg-muted text-foreground"
              }`}
            >
              <span>Mais filtros</span>
              <IconChevronDown
                size={14}
                className={`transition-transform ${showMoreFilters ? "rotate-180" : ""}`}
              />
            </button>

            {/* Popover "Mais filtros" */}
            {showMoreFilters && (
              <div className="absolute left-0 lg:left-auto lg:right-0 top-full mt-1.5 z-40 w-80 sm:w-96 rounded-xl border border-border bg-card shadow-xl p-4 space-y-3.5">
                <div className="flex items-center justify-between border-b border-border pb-2">
                  <span className="text-xs font-bold uppercase tracking-wider text-foreground">
                    Filtros Avançados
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

                <div className="space-y-3">
                  {/* Visão de Regime */}
                  <div className="space-y-1">
                    <label className="text-xs font-normal text-muted-foreground">
                      Visão de Regime
                    </label>
                    <select
                      value={regime}
                      onChange={(e) => handleSelectRegime(e.target.value)}
                      className="w-full h-8 px-2.5 text-xs font-medium rounded-lg border border-input bg-background text-foreground focus:outline-none focus:border-primary"
                    >
                      <option value="all">Consolidado (Realizado + Previsto)</option>
                      <option value="realized">Somente Realizado (Caixa)</option>
                      <option value="projected">Somente Previsto (Em Aberto)</option>
                    </select>
                  </div>

                  {/* Situação */}
                  <div className="space-y-1">
                    <label className="text-xs font-normal text-muted-foreground">
                      Situação
                    </label>
                    <select
                      value={situation}
                      onChange={(e) => setSituation(e.target.value)}
                      className="w-full h-8 px-2.5 text-xs font-medium rounded-lg border border-input bg-background text-foreground focus:outline-none focus:border-primary"
                    >
                      <option value="all">Todos</option>
                      <option value="overdue">Vencidos</option>
                      <option value="due_today">Vencem hoje</option>
                      <option value="upcoming">A vencer</option>
                      <option value="open">Em aberto</option>
                      <option value="realized">Realizados</option>
                    </select>
                  </div>

                  {/* Tipo de Movimentação */}
                  <div className="space-y-1">
                    <label className="text-xs font-normal text-muted-foreground">
                      Tipo de Movimentação
                    </label>
                    <select
                      value={direction}
                      onChange={(e) => setDirection(e.target.value)}
                      className="w-full h-8 px-2.5 text-xs font-medium rounded-lg border border-input bg-background text-foreground focus:outline-none focus:border-primary"
                    >
                      <option value="all">Receitas + Despesas</option>
                      <option value="in">Somente Receitas (Entradas)</option>
                      <option value="out">Somente Despesas (Saídas)</option>
                    </select>
                  </div>

                  {/* Natureza Financeira (Categoria) */}
                  <div className="space-y-1">
                    <label className="text-xs font-normal text-muted-foreground">
                      Natureza Financeira (Categoria)
                    </label>
                    <select
                      value={categoryId}
                      onChange={(e) => setCategoryId(e.target.value)}
                      className="w-full h-8 px-2.5 text-xs font-medium rounded-lg border border-input bg-background text-foreground focus:outline-none focus:border-primary"
                    >
                      <option value="all">Todas as categorias</option>
                      {categories.map((cat: any) => (
                        <option key={cat.id} value={String(cat.id)}>
                          {cat.code ? `${cat.code} - ` : ""}
                          {cat.name}
                        </option>
                      ))}
                    </select>
                  </div>

                  {/* Centro de Custo */}
                  <div className="space-y-1">
                    <label className="text-xs font-normal text-muted-foreground">
                      Centro de Custo
                    </label>
                    <select
                      value={costCenterId}
                      onChange={(e) => setCostCenterId(e.target.value)}
                      className="w-full h-8 px-2.5 text-xs font-medium rounded-lg border border-input bg-background text-foreground focus:outline-none focus:border-primary"
                    >
                      <option value="all">Todos os centros de custo</option>
                      {costCenters.map((cc: any) => (
                        <option key={cc.id} value={String(cc.id)}>
                          {cc.code ? `${cc.code} - ` : ""}
                          {cc.name}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                <div className="flex items-center justify-between pt-2 border-t border-border">
                  <button
                    type="button"
                    onClick={handleClearAllFilters}
                    className="text-xs font-semibold text-destructive hover:underline cursor-pointer"
                  >
                    Limpar filtros
                  </button>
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

          <div className="lg:ml-auto lg:self-end">
            <ColumnSelector className="h-9 w-9 rounded-lg" />
          </div>
        </div>

        {/* Linha 2: "Mais filtros selecionados" (Chips ativos + Limpar filtros) */}
        {activeFilterChips.length > 0 && (
          <div className="pt-1 space-y-1.5">
            <div className="text-[11px] font-semibold text-muted-foreground">
              Mais filtros selecionados
            </div>
            <div className="flex items-center gap-2 flex-wrap">
              {activeFilterChips.map((chip) => (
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

              <button
                type="button"
                onClick={handleClearAllFilters}
                className="inline-flex items-center gap-1 px-2 py-1 text-xs font-semibold text-primary hover:underline cursor-pointer"
              >
                <IconTrash size={14} />
                <span>Limpar filtros</span>
              </button>
            </div>
          </div>
        )}

        {/* Linha 3: Faixa Conectada de 5 Totalizadores do Período */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 divide-y sm:divide-y-0 sm:divide-x divide-border border border-border rounded-xl overflow-hidden bg-muted/20">
          {/* 1. Receitas em aberto (R$) */}
          <div className="p-3.5 text-center flex flex-col items-center justify-center">
            <span className="text-[11px] font-medium text-muted-foreground">
              Receitas em aberto (R$)
            </span>
            <span className="text-base font-bold font-mono text-emerald-600 dark:text-emerald-400 mt-0.5">
              {formatBrl(metrics.projected_inflows)}
            </span>
          </div>

          {/* 2. Receitas realizadas (R$) */}
          <div className="p-3.5 text-center flex flex-col items-center justify-center">
            <span className="text-[11px] font-medium text-muted-foreground">
              Receitas realizadas (R$)
            </span>
            <span className="text-base font-bold font-mono text-emerald-600 dark:text-emerald-400 mt-0.5">
              {formatBrl(metrics.realized_inflows)}
            </span>
          </div>

          {/* 3. Despesas em aberto (R$) */}
          <div className="p-3.5 text-center flex flex-col items-center justify-center">
            <span className="text-[11px] font-medium text-muted-foreground">
              Despesas em aberto (R$)
            </span>
            <span className="text-base font-bold font-mono text-rose-600 dark:text-rose-400 mt-0.5">
              {formatBrl(metrics.projected_outflows)}
            </span>
          </div>

          {/* 4. Despesas realizadas (R$) */}
          <div className="p-3.5 text-center flex flex-col items-center justify-center">
            <span className="text-[11px] font-medium text-muted-foreground">
              Despesas realizadas (R$)
            </span>
            <span className="text-base font-bold font-mono text-rose-600 dark:text-rose-400 mt-0.5">
              {formatBrl(metrics.realized_outflows)}
            </span>
          </div>

          {/* 5. Total do período (R$) */}
          <div className="p-3.5 text-center flex flex-col items-center justify-center bg-card border-t-2 border-t-primary">
            <span
              className="text-[11px] font-semibold text-foreground inline-flex items-center gap-1"
              title={`Saldo Anterior: R$ ${formatBrl(metrics.opening_balance)} | Caixa Hoje: R$ ${formatBrl(metrics.closing_realized_balance)} | Saldo Final Projetado: R$ ${formatBrl(metrics.closing_projected_balance)}`}
            >
              <span>Total do período (R$)</span>
              <IconHelpCircle size={13} className="text-muted-foreground" />
            </span>
            <span
              className={`text-base font-bold font-mono mt-0.5 ${
                metrics.net_result >= 0
                  ? "text-foreground dark:text-primary"
                  : "text-rose-600 dark:text-rose-400"
              }`}
            >
              {formatBrl(metrics.net_result)}
            </span>
          </div>
        </div>
      </div>

      {/* Alternador Lista Detalhada vs Resumo Diário */}
      <div className="flex items-center justify-between border-b border-border pb-2">
        <div className="flex items-center gap-2">
          <Button
            size="sm"
            variant={activeViewMode === "movements" ? "default" : "outline"}
            onClick={() => setActiveViewMode("movements")}
          >
            Lançamentos Cronológicos ({rows.length})
          </Button>
          <Button
            size="sm"
            variant={activeViewMode === "daily" ? "default" : "outline"}
            onClick={() => setActiveViewMode("daily")}
          >
             Evolução Diária ({dailySummary.length} dias)
          </Button>
        </div>
        <span className="text-xs text-muted-foreground">
          Saldo de abertura em {formatDateBr(payload?.filters?.date_from)}:{" "}
          <strong className="font-mono text-foreground">
            R$ {formatBrl(metrics.opening_balance)}
          </strong>
        </span>
      </div>

      {activeViewMode === "daily" ? (
        <DataTableCard>
          {dailySummary.length === 0 ? (
            <EmptyState
              icon={<IconArrowsLeftRight className="h-5 w-5" />}
              title="Sem movimentações no período"
              description="Cadastre títulos em Contas a Pagar/Receber ou registre movimentações no Extrato."
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border/60 bg-muted/30 text-[11px] uppercase tracking-wider text-muted-foreground">
                  <tr>
                    <th className="px-4 py-3 font-semibold">Data</th>
                    <th className="px-4 py-3 text-right font-semibold text-emerald-600">
                      Entradas do Dia (+)
                    </th>
                    <th className="px-4 py-3 text-right font-semibold text-rose-600">
                      Saídas do Dia (-)
                    </th>
                    <th className="px-4 py-3 text-right font-semibold">
                      Resultado do Dia
                    </th>
                    <th className="px-4 py-3 text-right font-semibold">
                      Saldo Final Acumulado
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/60">
                  {dailySummary.map((d) => (
                    <tr key={d.date} className="hover:bg-muted/30">
                      <td className="px-4 py-3 font-mono font-medium text-foreground">
                        {formatDateBr(d.date)}
                      </td>
                      <td className="px-4 py-3 text-right font-mono text-emerald-600">
                        + R$ {formatBrl(d.inflows)}
                      </td>
                      <td className="px-4 py-3 text-right font-mono text-rose-600">
                        - R$ {formatBrl(d.outflows)}
                      </td>
                      <td
                        className={`px-4 py-3 text-right font-mono font-semibold ${
                          d.net >= 0 ? "text-emerald-600" : "text-rose-600"
                        }`}
                      >
                        {d.net >= 0 ? "+" : ""} R$ {formatBrl(d.net)}
                      </td>
                      <td
                        className={`px-4 py-3 text-right font-mono font-bold ${
                          d.closing_balance >= 0 ? "text-foreground" : "text-rose-600"
                        }`}
                      >
                        R$ {formatBrl(d.closing_balance)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </DataTableCard>
      ) : (
        <DataTableCard>
          {rows.length === 0 ? (
            <EmptyState
              icon={<IconArrowsLeftRight className="h-5 w-5" />}
              title="Nenhuma movimentação encontrada para os filtros selecionados"
              description="Utilize os botões Contas a Receber ou Contas a Pagar no topo para incluir novos lançamentos."
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border/60 bg-muted/30 text-[11px] uppercase tracking-wider text-muted-foreground">
                  <tr>
                    <th className="px-4 py-3 font-semibold">Data</th>
                    <th className="px-4 py-3 font-semibold">Regime / Status</th>
                    <th className="px-4 py-3 font-semibold">Descrição & Código</th>
                    <th className="px-4 py-3 font-semibold">Favorecido / Cliente</th>
                    <th className="px-4 py-3 font-semibold">Categoria & Centro de Custo</th>
                    <th className="px-4 py-3 font-semibold">Conta / Carteira</th>
                    <th className="px-4 py-3 text-right font-semibold">Valor (R$)</th>
                    <th className="px-4 py-3 text-right font-semibold">Saldo Acumulado</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/60">
                  {rows.map((m) => {
                    const isIn = m.direction === "in";
                    const isRealized = m.regime === "realized";
                    return (
                      <tr key={m.uid} className="hover:bg-muted/30 transition-colors">
                        <td className="px-4 py-3 font-mono text-foreground whitespace-nowrap">
                          {formatDateBr(m.movement_date)}
                        </td>
                        <td className="px-4 py-3 whitespace-nowrap">
                          <span className="inline-flex items-center gap-1.5 font-medium">
                            {isRealized ? (
                              <IconCheck className="h-3.5 w-3.5 text-emerald-600" />
                            ) : (
                              <IconClock className="h-3.5 w-3.5 text-amber-500" />
                            )}
                            <span
                              className={
                                isRealized
                                  ? "text-emerald-700 dark:text-emerald-400"
                                  : "text-amber-700 dark:text-amber-400"
                              }
                            >
                              {m.status_label}
                            </span>
                          </span>
                        </td>
                        <td className="px-4 py-3">
                          <div className="font-semibold text-foreground">
                            {m.description}
                          </div>
                          <div className="font-mono text-[10px] text-muted-foreground">
                            {m.code}
                            {m.document_number ? ` • Doc: ${m.document_number}` : ""}
                          </div>
                        </td>
                        <td className="px-4 py-3 text-muted-foreground">
                          {m.party_name}
                        </td>
                        <td className="px-4 py-3 text-muted-foreground">
                          <div className="truncate max-w-[200px]">{m.category_name}</div>
                          <div className="text-[10px] opacity-75 truncate max-w-[200px]">
                            {m.cost_center_name}
                          </div>
                        </td>
                        <td className="px-4 py-3 text-muted-foreground">
                          <div>{m.account_name}</div>
                          <div className="text-[10px] opacity-75">
                            {m.payment_method_name}
                          </div>
                        </td>
                        <td
                          className={`px-4 py-3 text-right font-mono font-semibold whitespace-nowrap ${
                            isIn ? "text-emerald-600" : "text-rose-600"
                          }`}
                        >
                          {isIn ? "+" : "-"} R$ {formatBrl(m.amount)}
                        </td>
                        <td
                          className={`px-4 py-3 text-right font-mono font-bold whitespace-nowrap ${
                            m.running_balance >= 0 ? "text-foreground" : "text-rose-600"
                          }`}
                        >
                          R$ {formatBrl(m.running_balance)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </DataTableCard>
      )}
    </div>
  );
};

export default FinancasCashFlowView;
