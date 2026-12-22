import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconArrowDownLeft,
  IconArrowUpRight,
  IconArrowsLeftRight,
  IconCheck,
  IconClock,
  IconRefresh,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { useRouter } from "@/core/router";
import { Button } from "@/components/ui/button";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { ListingHeader } from "@/components/ui/page-header";
import {
  PeriodListingFilters,
  formatDateBrShort,
} from "@/components/ui/period-listing-filters";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";

export { FEATURE_META } from "./meta";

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
              onClick={() => navigate("/fin/receber")}
            >
              <IconArrowDownLeft className="mr-1.5 h-4 w-4 text-emerald-600" />
              Contas a Receber
            </Button>
            <Button
              size="sm"
              onClick={() => navigate("/fin/pagar")}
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
      <PeriodListingFilters
        period={period}
        onPeriodChange={setPeriod}
        searchValue={searchInput}
        onSearchChange={setSearchInput}
        onSearchSubmit={() => setAppliedSearch(searchInput)}
        onSearchClear={() => setAppliedSearch("")}
        primaryFilterSlot={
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
        }
        hasMoreFiltersActive={hasAdvancedFilterActive}
        onClearAllFilters={handleClearAllFilters}
        chips={activeFilterChips}
        moreFiltersContent={
          <>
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
          </>
        }
        totals={[
          {
            key: "projected_inflows",
            label: "Receitas em aberto (R$)",
            value: formatBrl(metrics.projected_inflows),
            valueClassName: "text-emerald-600 dark:text-emerald-400",
          },
          {
            key: "realized_inflows",
            label: "Receitas realizadas (R$)",
            value: formatBrl(metrics.realized_inflows),
            valueClassName: "text-emerald-600 dark:text-emerald-400",
          },
          {
            key: "projected_outflows",
            label: "Despesas em aberto (R$)",
            value: formatBrl(metrics.projected_outflows),
            valueClassName: "text-rose-600 dark:text-rose-400",
          },
          {
            key: "realized_outflows",
            label: "Despesas realizadas (R$)",
            value: formatBrl(metrics.realized_outflows),
            valueClassName: "text-rose-600 dark:text-rose-400",
          },
          {
            key: "net_result",
            label: "Total do período (R$)",
            value: formatBrl(metrics.net_result),
            highlight: true,
            tooltip: `Saldo Anterior: R$ ${formatBrl(metrics.opening_balance)} | Caixa Hoje: R$ ${formatBrl(metrics.closing_realized_balance)} | Saldo Final Projetado: R$ ${formatBrl(metrics.closing_projected_balance)}`,
            valueClassName:
              metrics.net_result >= 0
                ? "text-foreground dark:text-primary"
                : "text-rose-600 dark:text-rose-400",
          },
        ]}
      />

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
          Saldo de abertura em {formatDateBrShort(payload?.filters?.date_from)}:{" "}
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
                    <th className="px-4 py-3 font-semibold whitespace-nowrap w-px">Data</th>
                    <th className="px-4 py-3 text-right font-semibold text-emerald-600 whitespace-nowrap">
                      Entradas do Dia (+)
                    </th>
                    <th className="px-4 py-3 text-right font-semibold text-rose-600 whitespace-nowrap">
                      Saídas do Dia (-)
                    </th>
                    <th className="px-4 py-3 text-right font-semibold whitespace-nowrap">
                      Resultado do Dia
                    </th>
                    <th className="px-4 py-3 text-right font-semibold whitespace-nowrap">
                      Saldo Final Acumulado
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/60">
                  {dailySummary.map((d) => (
                    <tr key={d.date} className="hover:bg-muted/30">
                      <td className="px-4 py-3 font-mono font-medium text-foreground whitespace-nowrap w-px tabular-nums">
                        {formatDateBrShort(d.date)}
                      </td>
                      <td className="px-4 py-3 text-right font-mono text-emerald-600 whitespace-nowrap tabular-nums">
                        + R$ {formatBrl(d.inflows)}
                      </td>
                      <td className="px-4 py-3 text-right font-mono text-rose-600 whitespace-nowrap tabular-nums">
                        - R$ {formatBrl(d.outflows)}
                      </td>
                      <td
                        className={`px-4 py-3 text-right font-mono font-semibold whitespace-nowrap tabular-nums ${
                          d.net >= 0 ? "text-emerald-600" : "text-rose-600"
                        }`}
                      >
                        {d.net >= 0 ? "+" : ""} R$ {formatBrl(d.net)}
                      </td>
                      <td
                        className={`px-4 py-3 text-right font-mono font-bold whitespace-nowrap tabular-nums ${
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
                    <th className="px-4 py-3 font-semibold whitespace-nowrap w-px">Data</th>
                    <th className="px-4 py-3 font-semibold whitespace-nowrap w-px">
                      Regime / Status
                    </th>
                    <th className="px-4 py-3 font-semibold whitespace-nowrap">Descrição & Código</th>
                    <th className="px-4 py-3 font-semibold whitespace-nowrap">Favorecido / Cliente</th>
                    <th className="px-4 py-3 font-semibold whitespace-nowrap">Categoria & Centro de Custo</th>
                    <th className="px-4 py-3 font-semibold whitespace-nowrap w-px">
                      Conta / Carteira
                    </th>
                    <th className="px-4 py-3 text-right font-semibold whitespace-nowrap w-px">
                      Valor (R$)
                    </th>
                    <th className="px-4 py-3 text-right font-semibold whitespace-nowrap w-px">
                      Saldo Acumulado
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/60">
                  {rows.map((m) => {
                    const isIn = m.direction === "in";
                    const isRealized = m.regime === "realized";
                    return (
                      <tr key={m.uid} className="hover:bg-muted/30 transition-colors">
                        <td className="px-4 py-3 font-mono text-foreground whitespace-nowrap w-px">
                          {formatDateBrShort(m.movement_date)}
                        </td>
                        <td className="px-4 py-3 whitespace-nowrap w-px">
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
                        <td className="px-4 py-3 text-muted-foreground whitespace-nowrap w-px">
                          <div>{m.account_name}</div>
                          <div className="text-[10px] opacity-75">
                            {m.payment_method_name}
                          </div>
                        </td>
                        <td
                          className={`px-4 py-3 text-right font-mono font-semibold whitespace-nowrap w-px tabular-nums ${
                            isIn ? "text-emerald-600" : "text-rose-600"
                          }`}
                        >
                          {isIn ? "+" : "-"} R$ {formatBrl(m.amount)}
                        </td>
                        <td
                          className={`px-4 py-3 text-right font-mono font-bold whitespace-nowrap w-px tabular-nums ${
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
