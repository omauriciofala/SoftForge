import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconArrowDownLeft,
  IconArrowUpRight,
  IconArrowsLeftRight,
  IconChevronLeft,
  IconChevronRight,
  IconFileSpreadsheet,
  IconPlus,
  IconRefresh,
  IconTrash,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { ActionMenu, ActionMenuItem } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { MaskedInput } from "@/components/ui/masked-input";
import { ListingHeader } from "@/components/ui/page-header";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import type { FeatureMetadata } from "@/features/registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "financas_statement",
  appId: "financas",
  slug: "extrato",
  aliases: ["statement", "extrato-movimentacoes", "movimentacoes"],
  label: "Extrato de Movimentações",
  icon: IconFileSpreadsheet,
  category: "addon",
  order: 20,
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

const DIRECTION_OPTIONS: SearchableOption[] = [
  { value: "all", label: "Todas as movimentações" },
  { value: "in", label: "Somente Entradas (+)" },
  { value: "out", label: "Somente Saídas (-)" },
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

function todayBrDate(): string {
  return formatDateBr(new Date().toISOString().slice(0, 10));
}

function brDateToIso(br: string): string {
  const parts = String(br || "").trim().split("/");
  if (parts.length === 3 && parts[2].length === 4) {
    return `${parts[2]}-${parts[1].padStart(2, "0")}-${parts[0].padStart(2, "0")}`;
  }
  return new Date().toISOString().slice(0, 10);
}

export const FinancasStatementView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();

  const [period, setPeriod] = useState(() => new Date().toISOString().slice(0, 7));
  const [accountId, setAccountId] = useState("all");
  const [direction, setDirection] = useState("all");
  const [searchTerm, setSearchTerm] = useState("");
  const [loading, setLoading] = useState(false);
  const [payload, setPayload] = useState<any | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  // Formulário de Lançamento Avulso Direto no Extrato
  const [showDirectForm, setShowDirectForm] = useState(false);
  const [directDirection, setDirectDirection] = useState<"in" | "out">("out");
  const [directAccountId, setDirectAccountId] = useState("");
  const [directAmount, setDirectAmount] = useState("");
  const [directDate, setDirectDate] = useState(() => todayBrDate());
  const [directDescription, setDirectDescription] = useState("");
  const [directCategoryId, setDirectCategoryId] = useState("");
  const [directCostCenterId, setDirectCostCenterId] = useState("");
  const [directPaymentMethodId, setDirectPaymentMethodId] = useState("");

  // Formulário de Transferência entre Contas
  const [showTransferForm, setShowTransferForm] = useState(false);
  const [fromAccountId, setFromAccountId] = useState("");
  const [toAccountId, setToAccountId] = useState("");
  const [transferAmount, setTransferAmount] = useState("");
  const [transferDate, setTransferDate] = useState(() => todayBrDate());
  const [transferDesc, setTransferDesc] = useState("Transferência entre contas");
  const [submitting, setSubmitting] = useState(false);

  const fetchStatement = useCallback(async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    try {
      const params = new URLSearchParams();
      params.set("period", period);
      params.set("direction", direction);
      if (accountId !== "all") params.set("account_id", accountId);
      if (searchTerm.trim()) params.set("q", searchTerm.trim());

      const res = await AXIOS_INSTANCE.get(
        `/api/v1/workspaces/${activeWorkspace.id}/financas/statement?${params.toString()}`
      );
      setPayload(res.data);
      const accs = res.data?.deps?.accounts || [];
      if (accs.length > 0 && !directAccountId) {
        setDirectAccountId(String(accs[0].id));
        setFromAccountId(String(accs[0].id));
        if (accs.length > 1) setToAccountId(String(accs[1].id));
      }
    } catch (err) {
      console.error("Erro ao carregar extrato:", err);
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, period, accountId, direction, searchTerm, directAccountId]);

  useEffect(() => {
    fetchStatement();
  }, [fetchStatement]);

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

  const handleSaveDirectMovement = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !directAccountId || !directDescription.trim()) return;
    const numericAmount = parseFloat(directAmount.replace(/\./g, "").replace(",", ".")) || 0;
    if (numericAmount <= 0) return;

    setSubmitting(true);
    setFeedback(null);
    try {
      const res = await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/financas/statement/direct-movement`,
        {
          direction: directDirection,
          account_id: directAccountId,
          amount: numericAmount,
          movement_date: brDateToIso(directDate),
          description: directDescription.trim(),
          category_id: directCategoryId || undefined,
          cost_center_id: directCostCenterId || undefined,
          payment_method_id: directPaymentMethodId || undefined,
        }
      );
      setFeedback(res.data?.message || "Movimentação registrada com sucesso!");
      setDirectDescription("");
      setDirectAmount("");
      setShowDirectForm(false);
      await fetchStatement();
    } catch (err: any) {
      setFeedback(err?.response?.data?.detail || "Falha ao registrar movimentação.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleSaveTransfer = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !fromAccountId || !toAccountId) return;
    const numericAmount = parseFloat(transferAmount.replace(/\./g, "").replace(",", ".")) || 0;
    if (numericAmount <= 0) return;

    setSubmitting(true);
    setFeedback(null);
    try {
      const res = await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/financas/accounts/transfer`,
        {
          from_account_id: fromAccountId,
          to_account_id: toAccountId,
          amount: numericAmount,
          transfer_date: brDateToIso(transferDate),
          description: transferDesc.trim(),
        }
      );
      setFeedback(res.data?.message || "Transferência realizada!");
      setTransferAmount("");
      setShowTransferForm(false);
      await fetchStatement();
    } catch (err: any) {
      setFeedback(err?.response?.data?.detail || "Erro ao transferir entre contas.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleReverseSettlement = async (settlementId: string) => {
    if (!activeWorkspace) return;
    try {
      const res = await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/financas/settlements/${settlementId}`
      );
      setFeedback(res.data?.message || "Movimentação estornada.");
      await fetchStatement();
    } catch (err) {
      console.error("Erro ao estornar baixa:", err);
    }
  };

  const rows: any[] = payload?.rows || [];
  const metrics = payload?.metrics || {
    opening_balance: 0,
    total_inflows: 0,
    total_outflows: 0,
    net_result: 0,
    closing_balance: 0,
    movements_count: 0,
  };
  const accounts: any[] = payload?.deps?.accounts || [];
  const categories: any[] = payload?.deps?.categories || [];
  const costCenters: any[] = payload?.deps?.cost_centers || [];
  const paymentMethods: any[] = payload?.deps?.payment_methods || [];

  const accountOptions: SearchableOption[] = useMemo(
    () => [
      { value: "all", label: "Todas as contas" },
      ...accounts.map((a) => ({
        value: String(a.id),
        label: `${a.name} (Saldo: R$ ${formatBrl(a.current_balance)})`,
      })),
    ],
    [accounts]
  );

  const selectAccountOptions: SearchableOption[] = useMemo(
    () =>
      accounts.map((a) => ({
        value: String(a.id),
        label: `${a.name} (${a.account_type_label})`,
      })),
    [accounts]
  );

  const categoryOptions: SearchableOption[] = useMemo(
    () => [
      { value: "", label: "Sem categoria" },
      ...categories.map((c) => ({
        value: String(c.id),
        label: `${c.code} - ${c.name}`,
      })),
    ],
    [categories]
  );

  const costCenterOptions: SearchableOption[] = useMemo(
    () => [
      { value: "", label: "Sem centro de custo" },
      ...costCenters.map((cc) => ({
        value: String(cc.id),
        label: `${cc.code} - ${cc.name}`,
      })),
    ],
    [costCenters]
  );

  const paymentMethodOptions: SearchableOption[] = useMemo(
    () => [
      { value: "", label: "Forma de pagamento" },
      ...paymentMethods.map((pm) => ({
        value: String(pm.id),
        label: pm.name,
      })),
    ],
    [paymentMethods]
  );

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Extrato de Movimentações"
        subtitle="Razão bancário e de caixa das baixas e transferências."
        actions={
          <div className="flex items-center gap-2 flex-wrap">
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                setDirectDirection("in");
                setShowTransferForm(false);
                setShowDirectForm(true);
              }}
            >
              <IconArrowDownLeft className="mr-1.5 h-4 w-4 text-emerald-600" />
              Entrada Avulsa
            </Button>
            <Button
              size="sm"
              onClick={() => {
                setDirectDirection("out");
                setShowTransferForm(false);
                setShowDirectForm(true);
              }}
            >
              <IconArrowUpRight className="mr-1.5 h-4 w-4" />
              Saída Avulsa
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                setShowDirectForm(false);
                setShowTransferForm((v) => !v);
              }}
            >
              <IconArrowsLeftRight className="mr-1.5 h-4 w-4" />
              Transferência
            </Button>
            <Button variant="outline" size="sm" onClick={fetchStatement} disabled={loading}>
              <IconRefresh className="mr-1.5 h-4 w-4" />
              Atualizar
            </Button>
          </div>
        }
      />

      {feedback && (
        <div className="rounded-md border border-primary/30 bg-primary/5 px-4 py-2.5 text-xs font-medium text-foreground">
          {feedback}
        </div>
      )}

      {/* Formulário de Lançamento Avulso */}
      {showDirectForm && (
        <Card className="border-primary/40 bg-primary/5">
          <CardHeader className="pb-3">
            <CardTitle className="text-sm">
              {directDirection === "in"
                ? "Registrar Entrada Avulsa em Conta / Caixa"
                : "Registrar Saída Avulsa de Conta / Caixa"}
            </CardTitle>
            <CardDescription className="text-xs">
              Gera o lançamento já liquidado na data escolhida e atualiza o saldo da carteira imediatamente.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSaveDirectMovement} className="grid grid-cols-1 gap-3 md:grid-cols-6">
              <div className="md:col-span-2">
                <ClearableInput
                  value={directDescription}
                  onChange={(e) => setDirectDescription(e.target.value)}
                  onClear={() => setDirectDescription("")}
                  placeholder="Descrição da movimentação..."
                  required
                />
              </div>
              <div>
                <SearchableSelect
                  options={selectAccountOptions}
                  value={directAccountId}
                  onChange={setDirectAccountId}
                  placeholder="Conta / Carteira"
                />
              </div>
              <div>
                <ClearableInput
                  value={directAmount}
                  onChange={(e) => setDirectAmount(e.target.value)}
                  onClear={() => setDirectAmount("")}
                  placeholder="Valor (ex: 250,00)"
                  required
                />
              </div>
              <div>
                <MaskedInput
                  mask="date"
                  value={directDate}
                  onChange={(e) => setDirectDate(e.target.value)}
                />
              </div>
              <div>
                <SearchableSelect
                  options={paymentMethodOptions}
                  value={directPaymentMethodId}
                  onChange={setDirectPaymentMethodId}
                  placeholder="Meio de Pagto"
                />
              </div>
              <div className="md:col-span-2">
                <SearchableSelect
                  options={categoryOptions}
                  value={directCategoryId}
                  onChange={setDirectCategoryId}
                  placeholder="Categoria Financeira"
                />
              </div>
              <div className="md:col-span-2">
                <SearchableSelect
                  options={costCenterOptions}
                  value={directCostCenterId}
                  onChange={setDirectCostCenterId}
                  placeholder="Centro de Custo"
                />
              </div>
              <div className="md:col-span-2 flex items-center justify-end gap-2">
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => setShowDirectForm(false)}
                >
                  Cancelar
                </Button>
                <Button type="submit" size="sm" disabled={submitting}>
                  <IconPlus className="mr-1.5 h-4 w-4" />
                  Confirmar no Extrato
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      {/* Formulário de Transferência entre Contas */}
      {showTransferForm && (
        <Card className="border-primary/40">
          <CardHeader className="pb-3">
            <CardTitle className="text-sm">Transferência entre Contas / Carteiras</CardTitle>
            <CardDescription className="text-xs">
              Debita a conta de origem e credita a conta de destino na mesma operação atômica.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSaveTransfer} className="grid grid-cols-1 gap-3 md:grid-cols-6">
              <div>
                <label className="text-[11px] font-normal text-muted-foreground">Conta de Origem (-)</label>
                <SearchableSelect
                  options={selectAccountOptions}
                  value={fromAccountId}
                  onChange={setFromAccountId}
                  placeholder="Origem"
                />
              </div>
              <div>
                <label className="text-[11px] font-normal text-muted-foreground">Conta de Destino (+)</label>
                <SearchableSelect
                  options={selectAccountOptions}
                  value={toAccountId}
                  onChange={setToAccountId}
                  placeholder="Destino"
                />
              </div>
              <div>
                <label className="text-[11px] font-normal text-muted-foreground">Valor (R$)</label>
                <ClearableInput
                  value={transferAmount}
                  onChange={(e) => setTransferAmount(e.target.value)}
                  onClear={() => setTransferAmount("")}
                  placeholder="Ex: 1.500,00"
                  required
                />
              </div>
              <div>
                <label className="text-[11px] font-normal text-muted-foreground">Data</label>
                <MaskedInput
                  mask="date"
                  value={transferDate}
                  onChange={(e) => setTransferDate(e.target.value)}
                />
              </div>
              <div>
                <label className="text-[11px] font-normal text-muted-foreground">Histórico</label>
                <ClearableInput
                  value={transferDesc}
                  onChange={(e) => setTransferDesc(e.target.value)}
                  onClear={() => setTransferDesc("")}
                  placeholder="Transferência entre contas"
                />
              </div>
              <div className="flex items-end justify-end gap-2">
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => setShowTransferForm(false)}
                >
                  Cancelar
                </Button>
                <Button type="submit" size="sm" disabled={submitting}>
                  Transferir
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      {/* Barra de Filtros do Extrato */}
      <Card>
        <CardContent className="pt-4 grid grid-cols-1 gap-3 md:grid-cols-12 items-end">
          <div className="md:col-span-3 space-y-1">
            <label className="text-xs font-normal text-muted-foreground">Período</label>
            <div className="flex items-center h-9 rounded-md border border-border bg-muted/20">
              <button
                type="button"
                onClick={() => handleStepPeriod(-1)}
                className="px-2.5 h-full border-r border-border hover:bg-muted"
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
                className="flex-1 text-center text-xs font-semibold px-2"
              >
                {periodLabel}
              </button>
              <button
                type="button"
                onClick={() => handleStepPeriod(1)}
                className="px-2.5 h-full border-l border-border hover:bg-muted"
              >
                <IconChevronRight className="h-4 w-4" />
              </button>
            </div>
          </div>

          <div className="md:col-span-4 space-y-1">
            <label className="text-xs font-normal text-muted-foreground">
              Filtrar por Conta / Carteira
            </label>
            <SearchableSelect
              options={accountOptions}
              value={accountId}
              onChange={setAccountId}
              placeholder="Todas as contas"
            />
          </div>

          <div className="md:col-span-2 space-y-1">
            <label className="text-xs font-normal text-muted-foreground">Tipo</label>
            <SearchableSelect
              options={DIRECTION_OPTIONS}
              value={direction}
              onChange={setDirection}
              placeholder="Tipo"
            />
          </div>

          <div className="md:col-span-3 space-y-1">
            <label className="text-xs font-normal text-muted-foreground">Buscar</label>
            <ClearableInput
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              onClear={() => setSearchTerm("")}
              placeholder="Descrição, documento ou código..."
            />
          </div>
        </CardContent>
      </Card>

      {/* Resumo do Extrato */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
        <Card>
          <CardHeader className="pb-1.5">
            <CardDescription className="text-[11px] uppercase">Saldo Inicial</CardDescription>
            <CardTitle className="text-base font-mono">
              R$ {formatBrl(metrics.opening_balance)}
            </CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-1.5">
            <CardDescription className="text-[11px] uppercase text-emerald-600">
              Créditos Efetivados (+)
            </CardDescription>
            <CardTitle className="text-base font-mono text-emerald-600">
              + R$ {formatBrl(metrics.total_inflows)}
            </CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-1.5">
            <CardDescription className="text-[11px] uppercase text-rose-600">
              Débitos Efetivados (-)
            </CardDescription>
            <CardTitle className="text-base font-mono text-rose-600">
              - R$ {formatBrl(metrics.total_outflows)}
            </CardTitle>
          </CardHeader>
        </Card>
        <Card className="border-primary/40 bg-primary/5">
          <CardHeader className="pb-1.5">
            <CardDescription className="text-[11px] uppercase text-primary font-semibold">
              Saldo Final Conciliado
            </CardDescription>
            <CardTitle className="text-base font-mono text-primary">
              R$ {formatBrl(metrics.closing_balance)}
            </CardTitle>
          </CardHeader>
        </Card>
      </div>

      <DataTableCard>
        {rows.length === 0 ? (
          <EmptyState
            icon={<IconFileSpreadsheet className="h-5 w-5" />}
            title="Nenhuma movimentação efetivada neste período"
            description="Registre uma Entrada/Saída Avulsa, uma Transferência ou dê baixa em títulos de Contas a Pagar/Receber."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border/60 bg-muted/30 text-[11px] uppercase tracking-wider text-muted-foreground">
                <tr>
                  <th className="px-4 py-3 font-semibold">Data da Baixa</th>
                  <th className="px-4 py-3 font-semibold">Conta / Carteira</th>
                  <th className="px-4 py-3 font-semibold">Histórico & Documento</th>
                  <th className="px-4 py-3 font-semibold">Favorecido / Origem</th>
                  <th className="px-4 py-3 font-semibold">Classificação</th>
                  <th className="px-4 py-3 text-right font-semibold">Valor Efetivado</th>
                  <th className="px-4 py-3 text-right font-semibold">Saldo Após Mov.</th>
                  <th className="px-4 py-3 text-right font-semibold">Ações</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {rows.map((r) => {
                  const isIn = r.direction === "in";
                  return (
                    <tr key={r.settlement_id} className="hover:bg-muted/30">
                      <td className="px-4 py-3 font-mono whitespace-nowrap">
                        {formatDateBr(r.movement_date)}
                      </td>
                      <td className="px-4 py-3 font-medium text-foreground">
                        <div>{r.account_name}</div>
                        <div className="text-[10px] text-muted-foreground">
                          {r.payment_method_name}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <div className="font-semibold text-foreground">{r.description}</div>
                        <div className="font-mono text-[10px] text-muted-foreground">
                          {r.code}
                          {r.document_ref ? ` • Ref: ${r.document_ref}` : ""}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-muted-foreground">{r.party_name}</td>
                      <td className="px-4 py-3 text-muted-foreground">
                        <div className="truncate max-w-[180px]">{r.category_name}</div>
                        <div className="text-[10px] opacity-75 truncate max-w-[180px]">
                          {r.cost_center_name}
                        </div>
                      </td>
                      <td
                        className={`px-4 py-3 text-right font-mono font-semibold whitespace-nowrap ${
                          isIn ? "text-emerald-600" : "text-rose-600"
                        }`}
                      >
                        {isIn ? "+" : "-"} R$ {formatBrl(r.amount)}
                      </td>
                      <td
                        className={`px-4 py-3 text-right font-mono font-bold whitespace-nowrap ${
                          r.running_balance >= 0 ? "text-foreground" : "text-rose-600"
                        }`}
                      >
                        R$ {formatBrl(r.running_balance)}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <ActionMenu align="right" title="Ações da Movimentação">
                          <ActionMenuItem
                            icon={<IconTrash className="h-4 w-4" />}
                            variant="danger"
                            onClick={() => handleReverseSettlement(r.settlement_id)}
                          >
                            Estornar Movimentação
                          </ActionMenuItem>
                        </ActionMenu>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </DataTableCard>
    </div>
  );
};

export default FinancasStatementView;
