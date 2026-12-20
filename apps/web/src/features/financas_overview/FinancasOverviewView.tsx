import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  IconBuildingBank,
  IconCalendar,
  IconCash,
  IconCheck,
  IconCreditCard,
  IconEye,
  IconEyeOff,
  IconPlus,
  IconStarFilled,
  IconWallet,
} from "@tabler/icons-react";
import {
  ActionMenu,
  ActionMenuItem,
  ActionMenuSeparator,
} from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { useRouter } from "@/core/router";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { cn } from "@/lib/utils";
import {
  DailyCashFlowChart,
  RevenueChart,
  type DailyCashFlowPoint,
  type RevenuePoint,
} from "./FinancasOverviewCharts";

export { FEATURE_META } from "./meta";

type ScopeFilter = "all" | "receivable" | "payable";
type CashFlowWindow = "5d" | "7d" | "15d" | "30d";
type CashFlowRegime = "all" | "realized";
type RevenueWindow = "6m" | "12m" | "30d";

interface OverviewSideSummary {
  overdue: number;
  due_today: number;
  rest_of_month: number;
  overdue_count: number;
  due_today_count: number;
  rest_of_month_count: number;
  today_iso: string;
  tomorrow_iso: string;
  month_end_iso: string;
}

interface OverviewAccountItem {
  id: string;
  name: string;
  account_type: string;
  account_type_label: string;
  bank_name?: string | null;
  current_balance: number;
  pending_outflows: number;
  color: string;
  is_default: boolean;
  status: boolean;
}

interface FinancasOverviewPayload {
  generated_at: string;
  receivable: OverviewSideSummary;
  payable: OverviewSideSummary;
  accounts_total_balance: number;
  accounts: OverviewAccountItem[];
  cash_flow_window: CashFlowWindow;
  cash_flow_regime: CashFlowRegime;
  cash_flow_points: DailyCashFlowPoint[];
  revenue_window: RevenueWindow;
  revenue_points: RevenuePoint[];
}

const HIDE_VALUES_STORAGE_PREFIX = "softforge_financas_hide_values_";
const MASKED_CURRENCY = "R$ •••••";
const INITIAL_ACCOUNTS_VISIBLE = 4;

const CASH_FLOW_WINDOW_OPTIONS: Array<{ value: CashFlowWindow; label: string }> = [
  { value: "5d", label: "5 dias" },
  { value: "7d", label: "7 dias (padrão)" },
  { value: "15d", label: "15 dias" },
  { value: "30d", label: "30 dias" },
];

const REVENUE_WINDOW_OPTIONS: Array<{ value: RevenueWindow; label: string }> = [
  { value: "6m", label: "Últimos 6 meses" },
  { value: "12m", label: "Últimos 12 meses" },
  { value: "30d", label: "Últimos 30 dias" },
];

function formatBRL(value: number): string {
  return value.toLocaleString("pt-BR", {
    style: "currency",
    currency: "BRL",
  });
}

function formatUpdatedAt(iso?: string): string {
  if (!iso) return "--";
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return "--";
  const dd = String(parsed.getDate()).padStart(2, "0");
  const mm = String(parsed.getMonth() + 1).padStart(2, "0");
  const yyyy = parsed.getFullYear();
  const hh = String(parsed.getHours()).padStart(2, "0");
  const min = String(parsed.getMinutes()).padStart(2, "0");
  return `${dd}/${mm}/${yyyy} às ${hh}h${min}`;
}

function getAccountIcon(accountType: string) {
  switch (accountType) {
    case "credit_card":
      return IconCreditCard;
    case "cash":
      return IconCash;
    case "digital_wallet":
      return IconWallet;
    default:
      return IconBuildingBank;
  }
}

export const FinancasOverviewView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const { navigate } = useRouter();
  const workspaceId = activeWorkspace?.id || "";

  const [scope, setScope] = useState<ScopeFilter>("all");
  const [cashFlowWindow, setCashFlowWindow] = useState<CashFlowWindow>("7d");
  const [cashFlowRegime, setCashFlowRegime] = useState<CashFlowRegime>("all");
  const [revenueWindow, setRevenueWindow] = useState<RevenueWindow>("6m");
  const [visibleAccountsCount, setVisibleAccountsCount] = useState(
    INITIAL_ACCOUNTS_VISIBLE
  );

  const storageKey = workspaceId
    ? `${HIDE_VALUES_STORAGE_PREFIX}${workspaceId}`
    : `${HIDE_VALUES_STORAGE_PREFIX}default`;

  const [hideValues, setHideValues] = useState<boolean>(() => {
    if (typeof window === "undefined") return false;
    return window.localStorage.getItem(storageKey) === "1";
  });

  useEffect(() => {
    if (typeof window === "undefined") return;
    setHideValues(window.localStorage.getItem(storageKey) === "1");
  }, [storageKey]);

  const toggleHideValues = useCallback(() => {
    setHideValues((prev) => {
      const next = !prev;
      if (typeof window !== "undefined") {
        window.localStorage.setItem(storageKey, next ? "1" : "0");
      }
      return next;
    });
  }, [storageKey]);

  const money = useCallback(
    (value: number) => (hideValues ? MASKED_CURRENCY : formatBRL(value)),
    [hideValues]
  );

  const { data, isLoading, isFetching, isError, refetch } =
    useQuery<FinancasOverviewPayload>({
      queryKey: [
        "financas",
        "overview",
        workspaceId,
        cashFlowWindow,
        cashFlowRegime,
        revenueWindow,
      ],
      enabled: Boolean(workspaceId),
      queryFn: async () => {
        const res = await AXIOS_INSTANCE.get(
          `/api/v1/workspaces/${workspaceId}/financas/overview`,
          {
            params: {
              cash_flow_window: cashFlowWindow,
              cash_flow_regime: cashFlowRegime,
              revenue_window: revenueWindow,
            },
          }
        );
        return res.data;
      },
    });

  const lastUpdatedLabel = useMemo(
    () => formatUpdatedAt(data?.generated_at),
    [data?.generated_at]
  );

  const allAccounts = data?.accounts ?? [];
  const visibleAccounts = allAccounts.slice(0, visibleAccountsCount);
  const hasMoreAccounts = allAccounts.length > visibleAccountsCount;

  if (!activeWorkspace) {
    return (
      <div className="p-8 text-center text-sm text-muted-foreground">
        Selecione um workspace para visualizar a Visão Geral financeira.
      </div>
    );
  }

  const receivable = data?.receivable;
  const payable = data?.payable;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Visão Geral"
        subtitle="Resumo de contas a receber, a pagar, saldos e gráficos."
        sliceId="financas_overview"
        sliceLabel="Visão Geral"
        actions={
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={toggleHideValues}
            className="gap-1.5"
            aria-pressed={hideValues}
          >
            {hideValues ? <IconEye size={15} /> : <IconEyeOff size={15} />}
            <span>{hideValues ? "Mostrar valores" : "Ocultar valores"}</span>
          </Button>
        }
      />

      {/* Sub-barra de ações e escopo */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-4">
        <div className="flex items-center gap-2">
          <label htmlFor="financas-overview-scope" className="sr-only">
            Filtrar visualização de contas
          </label>
          <select
            id="financas-overview-scope"
            aria-label="Filtrar visualização de contas"
            value={scope}
            onChange={(e) => setScope(e.target.value as ScopeFilter)}
            className="h-9 rounded-md border border-border bg-card px-3 text-xs font-medium text-foreground shadow-2xs focus:outline-none focus:ring-1 focus:ring-ring"
          >
            <option value="all">A receber e a pagar</option>
            <option value="receivable">Somente a receber</option>
            <option value="payable">Somente a pagar</option>
          </select>
        </div>

        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={() => navigate("/fin/fluxo")}
        >
          Relação de contas a receber/pagar
        </Button>
      </div>

      {isError && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-3 text-xs text-destructive">
          <span>Não foi possível carregar os dados da Visão Geral financeira.</span>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => {
              void refetch();
            }}
          >
            Tentar novamente
          </Button>
        </div>
      )}

      {/* Bloco Superior: A receber & A pagar */}
      <div
        className={cn(
          "grid grid-cols-1 gap-6",
          scope === "all" && "lg:grid-cols-2"
        )}
      >
        {scope !== "payable" && (
          <section className="space-y-3" aria-label="Resumo A receber">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-foreground">
                A receber
              </h2>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => navigate("/fin/receber?action=new")}
                className="gap-1.5 text-xs"
              >
                <IconPlus size={14} />
                Nova receita
              </Button>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <button
                type="button"
                onClick={() => navigate("/fin/receber?status_tab=overdue&period=all")}
                className="flex flex-col items-center justify-center rounded-lg border border-border bg-card px-4 py-6 text-center shadow-xs transition-colors hover:border-emerald-500/40 hover:bg-muted/30"
              >
                <span className="text-2xl font-bold tracking-tight text-emerald-600 dark:text-emerald-400 tabular-nums">
                  {isLoading ? "..." : money(receivable?.overdue ?? 0)}
                </span>
                <span className="mt-2 text-xs font-semibold text-foreground">
                  Vencidos
                </span>
                {!isLoading && (receivable?.overdue_count ?? 0) > 0 && (
                  <span className="mt-0.5 text-[11px] text-muted-foreground">
                    {receivable?.overdue_count}{" "}
                    {receivable?.overdue_count === 1 ? "título" : "títulos"}
                  </span>
                )}
              </button>

              <div
                role="button"
                tabIndex={0}
                onClick={() => navigate("/fin/receber?status_tab=open&period=today")}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    navigate("/fin/receber?status_tab=open&period=today");
                  }
                }}
                className="flex cursor-pointer flex-col items-center justify-center rounded-lg border border-border bg-card px-4 py-6 text-center shadow-xs transition-colors hover:border-emerald-500/40 hover:bg-muted/30"
              >
                <span className="text-2xl font-bold tracking-tight text-emerald-600 dark:text-emerald-400 tabular-nums">
                  {isLoading ? "..." : money(receivable?.due_today ?? 0)}
                </span>
                <span className="mt-2 text-xs font-semibold text-foreground">
                  Vencem hoje
                </span>
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    const period = receivable
                      ? `${receivable.tomorrow_iso}..${receivable.month_end_iso}`
                      : "all";
                    navigate(`/fin/receber?status_tab=open&period=${period}`);
                  }}
                  className="mt-1 text-[11px] text-muted-foreground hover:text-foreground hover:underline tabular-nums"
                >
                  Restante do mês:{" "}
                  {isLoading ? "..." : money(receivable?.rest_of_month ?? 0)}
                </button>
              </div>
            </div>
          </section>
        )}

        {scope !== "receivable" && (
          <section className="space-y-3" aria-label="Resumo A pagar">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-foreground">A pagar</h2>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => navigate("/fin/pagar?action=new")}
                className="gap-1.5 text-xs"
              >
                <IconPlus size={14} />
                Nova despesa
              </Button>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <button
                type="button"
                onClick={() => navigate("/fin/pagar?status_tab=overdue&period=all")}
                className="flex flex-col items-center justify-center rounded-lg border border-border bg-card px-4 py-6 text-center shadow-xs transition-colors hover:border-rose-500/40 hover:bg-muted/30"
              >
                <span className="text-2xl font-bold tracking-tight text-rose-600 dark:text-rose-400 tabular-nums">
                  {isLoading ? "..." : money(payable?.overdue ?? 0)}
                </span>
                <span className="mt-2 text-xs font-semibold text-foreground">
                  Vencidos
                </span>
                {!isLoading && (payable?.overdue_count ?? 0) > 0 && (
                  <span className="mt-0.5 text-[11px] text-muted-foreground">
                    {payable?.overdue_count}{" "}
                    {payable?.overdue_count === 1 ? "título" : "títulos"}
                  </span>
                )}
              </button>

              <div
                role="button"
                tabIndex={0}
                onClick={() => navigate("/fin/pagar?status_tab=open&period=today")}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    navigate("/fin/pagar?status_tab=open&period=today");
                  }
                }}
                className="flex cursor-pointer flex-col items-center justify-center rounded-lg border border-border bg-card px-4 py-6 text-center shadow-xs transition-colors hover:border-rose-500/40 hover:bg-muted/30"
              >
                <span className="text-2xl font-bold tracking-tight text-rose-600 dark:text-rose-400 tabular-nums">
                  {isLoading ? "..." : money(payable?.due_today ?? 0)}
                </span>
                <span className="mt-2 text-xs font-semibold text-foreground">
                  Vencem hoje
                </span>
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    const period = payable
                      ? `${payable.tomorrow_iso}..${payable.month_end_iso}`
                      : "all";
                    navigate(`/fin/pagar?status_tab=open&period=${period}`);
                  }}
                  className="mt-1 text-[11px] text-muted-foreground hover:text-foreground hover:underline tabular-nums"
                >
                  Restante do mês:{" "}
                  {isLoading ? "..." : money(payable?.rest_of_month ?? 0)}
                </button>
              </div>
            </div>
          </section>
        )}
      </div>

      {/* Bloco Inferior: 3 Colunas */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6 items-stretch">
        {/* Coluna 1: Contas financeiras */}
        <Card className="flex flex-col">
          <CardHeader className="pb-3">
            <CardTitle className="text-sm font-semibold">
              Contas financeiras
            </CardTitle>
          </CardHeader>
          <CardContent className="flex flex-1 flex-col gap-4">
            <div className="text-center border-b border-border pb-3">
              <div
                data-testid="accounts-total-balance"
                className={cn(
                  "text-xl font-bold tracking-tight tabular-nums",
                  (data?.accounts_total_balance ?? 0) < 0
                    ? "text-rose-600 dark:text-rose-400"
                    : "text-foreground"
                )}
              >
                {isLoading ? "..." : money(data?.accounts_total_balance ?? 0)}
              </div>
              <div className="mt-1 text-[11px] text-muted-foreground">
                Valor total
              </div>
            </div>

            {isLoading ? (
              <div className="py-8 text-center text-xs text-muted-foreground">
                Carregando contas...
              </div>
            ) : visibleAccounts.length === 0 ? (
              <div className="py-8 text-center text-xs text-muted-foreground">
                Nenhuma conta financeira ativa cadastrada.
              </div>
            ) : (
              <div className="max-h-[340px] space-y-2.5 overflow-y-auto pr-1">
                {visibleAccounts.map((acc) => {
                  const Icon = getAccountIcon(acc.account_type);
                  const isCard = acc.account_type === "credit_card";
                  const displayValue = isCard
                    ? acc.pending_outflows
                    : acc.current_balance;
                  const valueLabel = isCard ? "Fatura em aberto" : "Valor";

                  return (
                    <button
                      key={acc.id}
                      type="button"
                      onClick={() => navigate(`/fin/extrato?account_id=${acc.id}`)}
                      className="flex w-full items-start gap-3 rounded-lg border border-border bg-background p-3 text-left transition-colors hover:border-primary/40 hover:bg-muted/40"
                    >
                      <span
                        className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-border bg-card text-foreground"
                        style={
                          acc.color
                            ? { color: acc.color, borderColor: `${acc.color}40` }
                            : undefined
                        }
                      >
                        <Icon size={16} stroke={1.8} />
                      </span>
                      <div className="min-w-0 flex-1 space-y-0.5">
                        <div className="text-[11px] font-semibold text-foreground">
                          {acc.account_type_label}
                        </div>
                        <div className="flex items-center gap-1 text-xs text-muted-foreground">
                          {acc.is_default && (
                            <IconStarFilled
                              size={12}
                              className="shrink-0 text-amber-500"
                              aria-label="Conta padrão"
                            />
                          )}
                          <span className="truncate">{acc.name}</span>
                        </div>
                        <div className="pt-0.5 text-xs text-foreground tabular-nums">
                          <span className="text-muted-foreground">
                            {valueLabel}{" "}
                          </span>
                          <span
                            className={cn(
                              "font-semibold",
                              !isCard &&
                                displayValue < 0 &&
                                "text-rose-600 dark:text-rose-400"
                            )}
                          >
                            {money(displayValue)}
                          </span>
                        </div>
                      </div>
                    </button>
                  );
                })}
              </div>
            )}

            {hasMoreAccounts && (
              <div className="mt-auto flex justify-center pt-1">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() =>
                    setVisibleAccountsCount((prev) => prev + INITIAL_ACCOUNTS_VISIBLE)
                  }
                  className="text-xs"
                >
                  Carregar mais
                </Button>
              </div>
            )}
          </CardContent>
        </Card>

        {/* Coluna 2: Fluxo de caixa diário */}
        <Card className="flex flex-col">
          <CardHeader className="pb-2">
            <div className="flex items-center justify-between gap-2">
              <CardTitle className="text-sm font-semibold">
                Fluxo de caixa diário
              </CardTitle>
              <ActionMenu
                align="right"
                title="Opções do fluxo de caixa diário"
              >
                {CASH_FLOW_WINDOW_OPTIONS.map((opt) => (
                  <ActionMenuItem
                    key={opt.value}
                    icon={
                      cashFlowWindow === opt.value ? (
                        <IconCheck size={14} className="text-primary" />
                      ) : (
                        <IconCalendar size={14} />
                      )
                    }
                    label={opt.label}
                    onClick={() => setCashFlowWindow(opt.value)}
                  />
                ))}
                <ActionMenuSeparator />
                <ActionMenuItem
                  icon={
                    cashFlowRegime === "all" ? (
                      <IconCheck size={14} className="text-primary" />
                    ) : (
                      <IconCalendar size={14} />
                    )
                  }
                  label="Realizado + Previsto"
                  onClick={() => setCashFlowRegime("all")}
                />
                <ActionMenuItem
                  icon={
                    cashFlowRegime === "realized" ? (
                      <IconCheck size={14} className="text-primary" />
                    ) : (
                      <IconCalendar size={14} />
                    )
                  }
                  label="Somente Realizado"
                  onClick={() => setCashFlowRegime("realized")}
                />
              </ActionMenu>
            </div>
          </CardHeader>
          <CardContent className="flex flex-1 flex-col pt-2">
            <DailyCashFlowChart
              points={data?.cash_flow_points ?? []}
              hideValues={hideValues}
              isRefreshing={isFetching}
              onRefresh={() => {
                void refetch();
              }}
              lastUpdatedLabel={lastUpdatedLabel}
            />
          </CardContent>
        </Card>

        {/* Coluna 3: Gráfico de receitas / faturamento */}
        <Card className="flex flex-col">
          <CardHeader className="pb-2">
            <div className="flex items-center justify-between gap-2">
              <CardTitle className="text-sm font-semibold">
                Gráfico de receitas
              </CardTitle>
              <ActionMenu
                align="right"
                title="Opções do gráfico de receitas"
              >
                {REVENUE_WINDOW_OPTIONS.map((opt) => (
                  <ActionMenuItem
                    key={opt.value}
                    icon={
                      revenueWindow === opt.value ? (
                        <IconCheck size={14} className="text-primary" />
                      ) : (
                        <IconCalendar size={14} />
                      )
                    }
                    label={opt.label}
                    onClick={() => setRevenueWindow(opt.value)}
                  />
                ))}
              </ActionMenu>
            </div>
          </CardHeader>
          <CardContent className="flex flex-1 flex-col pt-2">
            <RevenueChart
              points={data?.revenue_points ?? []}
              hideValues={hideValues}
              isRefreshing={isFetching}
              onRefresh={() => {
                void refetch();
              }}
              lastUpdatedLabel={lastUpdatedLabel}
            />
          </CardContent>
        </Card>
      </div>
    </div>
  );
};

export default FinancasOverviewView;
