import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconArrowDownLeft,
  IconArrowUpRight,
  IconArrowsLeftRight,
  IconBuildingBank,
  IconChartPie,
  IconCheck,
  IconChevronLeft,
  IconChevronRight,
  IconClock,
  IconFileSpreadsheet,
  IconFolders,
  IconRefresh,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { useRouter } from "@/core/router";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { ListingHeader } from "@/components/ui/page-header";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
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

const REGIME_OPTIONS: SearchableOption[] = [
  { value: "all", label: "Consolidado (Realizado + Previsto)" },
  { value: "realized", label: "Somente Realizado (Caixa)" },
  { value: "projected", label: "Somente Previsto (Em Aberto)" },
];

const SITUATION_OPTIONS: SearchableOption[] = [
  { value: "all", label: "Todas as situações" },
  { value: "realized", label: "Realizados (Liquidados)" },
  { value: "open", label: "Em aberto (A vencer + Vencidos)" },
  { value: "overdue", label: "Vencidos (Em atraso)" },
  { value: "due_today", label: "Vencem hoje" },
  { value: "upcoming", label: "A vencer" },
];

const DIRECTION_OPTIONS: SearchableOption[] = [
  { value: "all", label: "Receitas + Despesas" },
  { value: "in", label: "Somente Entradas (Receitas)" },
  { value: "out", label: "Somente Saídas (Despesas)" },
];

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

  const [period, setPeriod] = useState(() => new Date().toISOString().slice(0, 7));
  const [regime, setRegime] = useState("all");
  const [situation, setSituation] = useState("all");
  const [direction, setDirection] = useState("all");
  const [accountId, setAccountId] = useState("all");
  const [categoryId, setCategoryId] = useState("all");
  const [costCenterId, setCostCenterId] = useState("all");
  const [searchTerm, setSearchTerm] = useState("");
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
      if (searchTerm.trim()) params.set("q", searchTerm.trim());

      const res = await AXIOS_INSTANCE.get(
        `/api/v1/workspaces/${activeWorkspace.id}/financas/cash-flow?${params.toString()}`
      );
      setPayload(res.data);
    } catch (err) {
      console.error("Erro ao carregar fluxo de caixa:", err);
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, period, regime, situation, direction, accountId, categoryId, costCenterId, searchTerm]);

  useEffect(() => {
    fetchCashFlow();
  }, [fetchCashFlow]);

  const handleStepPeriod = (delta: number) => {
    if (period === "all") {
      setPeriod(new Date().toISOString().slice(0, 7));
      return;
    }
    const [y, m] = period.split("-").map(Number);
    const d = new Date(y, (m || 1) - 1 + delta, 1);
    setPeriod(`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`);
  };

  const periodLabel = useMemo(() => {
    if (period === "all") return "Todo o período";
    const [y, m] = period.split("-").map(Number);
    return `${MONTH_NAMES[(m || 1) - 1] || ""} de ${y}`;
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
    closing_realized_balance: 0,
    closing_projected_balance: 0,
    movements_count: 0,
  };

  const rows: any[] = payload?.rows || [];
  const dailySummary: any[] = payload?.daily_summary || [];
  const accounts: any[] = payload?.deps?.accounts || [];
  const categories: any[] = payload?.deps?.categories || [];
  const costCenters: any[] = payload?.deps?.cost_centers || [];

  const accountOptions: SearchableOption[] = useMemo(
    () => [
      { value: "all", label: "Todas as contas" },
      ...accounts.map((a) => ({
        value: String(a.id),
        label: `${a.name} (${a.account_type_label})`,
      })),
    ],
    [accounts]
  );

  const categoryOptions: SearchableOption[] = useMemo(
    () => [
      { value: "all", label: "Todas as categorias" },
      ...categories.map((c) => ({
        value: String(c.id),
        label: `${c.code} - ${c.name}`,
      })),
    ],
    [categories]
  );

  const costCenterOptions: SearchableOption[] = useMemo(
    () => [
      { value: "all", label: "Todos os centros de custo" },
      ...costCenters.map((cc) => ({
        value: String(cc.id),
        label: `${cc.code} - ${cc.name}`,
      })),
    ],
    [costCenters]
  );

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
            <ActionMenu align="right" title="Atalhos do Finanças">
              <ActionMenuItem
                icon={<IconFileSpreadsheet className="h-4 w-4" />}
                onClick={() => navigate("/app/financas/extrato")}
              >
                Extrato de Movimentações
              </ActionMenuItem>
              <ActionMenuItem
                icon={<IconBuildingBank className="h-4 w-4" />}
                onClick={() => navigate("/app/financas/contas")}
              >
                Cadastros de Contas
              </ActionMenuItem>
              <ActionMenuSeparator />
              <ActionMenuItem
                icon={<IconChartPie className="h-4 w-4" />}
                onClick={() => navigate("/app/financas/centros-de-custo")}
              >
                Centro de Custos
              </ActionMenuItem>
              <ActionMenuItem
                icon={<IconFolders className="h-4 w-4" />}
                onClick={() => navigate("/app/financas/categorias")}
              >
                Categorias Financeiras
              </ActionMenuItem>
            </ActionMenu>
          </div>
        }
      />

      {/* Seletor de Período + Regime + Filtros */}
      <Card>
        <CardContent className="pt-4 space-y-4">
          <div className="grid grid-cols-1 gap-3 md:grid-cols-12 items-end">
            <div className="md:col-span-3 space-y-1">
              <label className="text-xs font-medium text-muted-foreground">
                Período de Competência / Caixa
              </label>
              <div className="flex items-center h-9 rounded-md border border-border bg-muted/20">
                <button
                  type="button"
                  onClick={() => handleStepPeriod(-1)}
                  className="px-2.5 h-full border-r border-border hover:bg-muted text-foreground"
                  title="Mês anterior"
                >
                  <IconChevronLeft className="h-4 w-4" />
                </button>
                <button
                  type="button"
                  onClick={() =>
                    setPeriod((p) =>
                      p === "all" ? new Date().toISOString().slice(0, 7) : "all"
                    )
                  }
                  className="flex-1 text-center text-xs font-semibold text-foreground px-2"
                  title="Clique para alternar entre mês atual e Todo o período"
                >
                  {periodLabel}
                </button>
                <button
                  type="button"
                  onClick={() => handleStepPeriod(1)}
                  className="px-2.5 h-full border-l border-border hover:bg-muted text-foreground"
                  title="Próximo mês"
                >
                  <IconChevronRight className="h-4 w-4" />
                </button>
              </div>
            </div>

            <div className="md:col-span-3 space-y-1">
              <label className="text-xs font-medium text-muted-foreground">
                Visão de Regime
              </label>
              <SearchableSelect
                options={REGIME_OPTIONS}
                value={regime}
                onChange={setRegime}
                placeholder="Regime"
              />
            </div>

            <div className="md:col-span-3 space-y-1">
              <label className="text-xs font-medium text-muted-foreground">
                Conta / Carteira
              </label>
              <SearchableSelect
                options={accountOptions}
                value={accountId}
                onChange={setAccountId}
                placeholder="Todas as contas"
              />
            </div>

            <div className="md:col-span-3 space-y-1">
              <label className="text-xs font-medium text-muted-foreground">
                Buscar no período
              </label>
              <ClearableInput
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                onClear={() => setSearchTerm("")}
                placeholder="Descrição, código ou favorecido..."
              />
            </div>
          </div>

          <div className="grid grid-cols-1 gap-3 md:grid-cols-4 pt-1 border-t border-border/60">
            <SearchableSelect
              options={SITUATION_OPTIONS}
              value={situation}
              onChange={setSituation}
              placeholder="Situação"
            />
            <SearchableSelect
              options={DIRECTION_OPTIONS}
              value={direction}
              onChange={setDirection}
              placeholder="Entradas / Saídas"
            />
            <SearchableSelect
              options={categoryOptions}
              value={categoryId}
              onChange={setCategoryId}
              placeholder="Categoria Financeira"
            />
            <SearchableSelect
              options={costCenterOptions}
              value={costCenterId}
              onChange={setCostCenterId}
              placeholder="Centro de Custo"
            />
          </div>
        </CardContent>
      </Card>

      {/* 5 Cards Totalizadores (Saldo Inicial, Entradas, Saídas, Saldo Realizado, Saldo Projetado) */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <Card>
          <CardHeader className="pb-1.5">
            <CardDescription className="text-[11px] uppercase tracking-wider">
              1. Saldo Anterior
            </CardDescription>
            <CardTitle className="text-base font-mono">
              R$ {formatBrl(metrics.opening_balance)}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-[11px] text-muted-foreground">
            Acumulado antes do período
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-1.5">
            <CardDescription className="text-[11px] uppercase tracking-wider text-emerald-600">
              2. Total Entradas (+)
            </CardDescription>
            <CardTitle className="text-base font-mono text-emerald-600">
              + R$ {formatBrl(metrics.total_inflows)}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-[11px] text-muted-foreground">
            Realizado: R$ {formatBrl(metrics.realized_inflows)} • Previsto: R${" "}
            {formatBrl(metrics.projected_inflows)}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-1.5">
            <CardDescription className="text-[11px] uppercase tracking-wider text-rose-600">
              3. Total Saídas (-)
            </CardDescription>
            <CardTitle className="text-base font-mono text-rose-600">
              - R$ {formatBrl(metrics.total_outflows)}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-[11px] text-muted-foreground">
            Realizado: R$ {formatBrl(metrics.realized_outflows)} • Previsto: R${" "}
            {formatBrl(metrics.projected_outflows)}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-1.5">
            <CardDescription className="text-[11px] uppercase tracking-wider">
              4. Saldo Realizado (Caixa)
            </CardDescription>
            <CardTitle
              className={`text-base font-mono ${
                metrics.closing_realized_balance >= 0
                  ? "text-foreground"
                  : "text-rose-600"
              }`}
            >
              R$ {formatBrl(metrics.closing_realized_balance)}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-[11px] text-muted-foreground">
            Resultado Realizado: R$ {formatBrl(metrics.realized_net_result)}
          </CardContent>
        </Card>

        <Card className="border-primary/40 bg-primary/5">
          <CardHeader className="pb-1.5">
            <CardDescription className="text-[11px] uppercase tracking-wider text-primary font-semibold">
              5. Saldo Final Projetado
            </CardDescription>
            <CardTitle
              className={`text-base font-mono ${
                metrics.closing_projected_balance >= 0
                  ? "text-primary"
                  : "text-rose-600"
              }`}
            >
              R$ {formatBrl(metrics.closing_projected_balance)}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-[11px] text-muted-foreground">
            Resultado Líquido: R$ {formatBrl(metrics.net_result)} (
            {metrics.movements_count} mov.)
          </CardContent>
        </Card>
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
