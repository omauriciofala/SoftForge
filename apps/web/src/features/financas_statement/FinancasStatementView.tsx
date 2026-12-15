import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  IconArrowDownLeft,
  IconArrowUpRight,
  IconArrowsLeftRight,
  IconChevronDown,
  IconChevronLeft,
  IconChevronRight,
  IconFileSpreadsheet,
  IconHelpCircle,
  IconPaperclip,
  IconPlus,
  IconRefresh,
  IconSearch,
  IconTrash,
  IconX,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { ActionMenu, ActionMenuDivider, ActionMenuItem } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { ColumnSelector } from "@/components/ui/column-selector";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { MaskedInput } from "@/components/ui/masked-input";
import { ListingHeader } from "@/components/ui/page-header";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { EntityAttachments } from "@/features/storage/EntityAttachments";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";

export { FEATURE_META } from "./meta";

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

const DIRECTION_LABELS: Record<string, string> = {
  all: "Todas as movimentações",
  in: "Somente Entradas (+)",
  out: "Somente Saídas (-)",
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
  const [accountId, setAccountId] = useState(
    () => initialUrlParams.get("account_id") || initialUrlParams.get("financial_account_id") || "all"
  );
  const [direction, setDirection] = useState(
    () => initialUrlParams.get("direction") || "all"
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
  const [loading, setLoading] = useState(false);
  const [payload, setPayload] = useState<any | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [attachmentRow, setAttachmentRow] = useState<any | null>(null);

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
      if (categoryId !== "all") params.set("category_id", categoryId);
      if (costCenterId !== "all") params.set("cost_center_id", costCenterId);
      if (appliedSearch.trim()) params.set("q", appliedSearch.trim());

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
  }, [
    activeWorkspace,
    period,
    accountId,
    direction,
    categoryId,
    costCenterId,
    appliedSearch,
    directAccountId,
  ]);

  useEffect(() => {
    fetchStatement();
  }, [fetchStatement]);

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

  const periodDisplayLabel = useMemo(() => {
    if (period === "all") return "Todo o período";
    if (/^\d{4}$/.test(period)) return `Ano de ${period}`;
    if (/^\d{4}-\d{2}$/.test(period)) {
      const [y, m] = period.split("-").map(Number);
      return `${MONTH_NAMES[(m || 1) - 1] || ""} de ${y}`;
    }
    return period;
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

  const selectAccountOptions: SearchableOption[] = useMemo(
    () =>
      accounts.map((a) => ({
        value: String(a.id),
        label: `${a.name} (${a.account_type_label})`,
      })),
    [accounts]
  );

  const launchableCategories = useMemo(
    () =>
      categories.filter(
        (c: any) =>
          c.can_receive_entries !== false &&
          c.category_type === (directDirection === "in" ? "income" : "expense")
      ),
    [categories, directDirection]
  );

  const categoryOptions: SearchableOption[] = useMemo(
    () => [
      { value: "", label: "Sem categoria" },
      ...launchableCategories.map((c: any) => ({
        value: String(c.id),
        label: `${c.code} - ${c.name}${c.parent_name ? ` (${c.parent_name})` : ""}`,
        subtitle: c.full_path || undefined,
      })),
    ],
    [launchableCategories]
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

  // Active filter chips ("Mais filtros selecionados")
  const activeFilterChips = useMemo(() => {
    const chips: Array<{ key: string; label: string; onClear: () => void }> = [];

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
  }, [accountId, accounts, direction, categoryId, categories, costCenterId, costCenters, appliedSearch]);

  const handleClearAllFilters = () => {
    setAccountId("all");
    setDirection("all");
    setCategoryId("all");
    setCostCenterId("all");
    setSearchInput("");
    setAppliedSearch("");
  };

  // Period shortcuts
  const nowDate = new Date();
  const currentMonthIso = `${nowDate.getFullYear()}-${String(nowDate.getMonth() + 1).padStart(2, "0")}`;
  const prevMonthDate = new Date(nowDate.getFullYear(), nowDate.getMonth() - 1, 1);
  const prevMonthIso = `${prevMonthDate.getFullYear()}-${String(prevMonthDate.getMonth() + 1).padStart(2, "0")}`;
  const nextMonthDate = new Date(nowDate.getFullYear(), nowDate.getMonth() + 1, 1);
  const nextMonthIso = `${nextMonthDate.getFullYear()}-${String(nextMonthDate.getMonth() + 1).padStart(2, "0")}`;
  const currentYearIso = String(nowDate.getFullYear());

  const hasAdvancedFilterActive = direction !== "all" || categoryId !== "all" || costCenterId !== "all";

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Extrato"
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
                <label className="text-xs font-normal text-muted-foreground">Conta de Origem (-)</label>
                <SearchableSelect
                  options={selectAccountOptions}
                  value={fromAccountId}
                  onChange={setFromAccountId}
                  placeholder="Origem"
                />
              </div>
              <div>
                <label className="text-xs font-normal text-muted-foreground">Conta de Destino (+)</label>
                <SearchableSelect
                  options={selectAccountOptions}
                  value={toAccountId}
                  onChange={setToAccountId}
                  placeholder="Destino"
                />
              </div>
              <div>
                <label className="text-xs font-normal text-muted-foreground">Valor (R$)</label>
                <ClearableInput
                  value={transferAmount}
                  onChange={(e) => setTransferAmount(e.target.value)}
                  onClear={() => setTransferAmount("")}
                  placeholder="Ex: 1.500,00"
                  required
                />
              </div>
              <div>
                <label className="text-xs font-normal text-muted-foreground">Data</label>
                <MaskedInput
                  mask="date"
                  value={transferDate}
                  onChange={(e) => setTransferDate(e.target.value)}
                />
              </div>
              <div>
                <label className="text-xs font-normal text-muted-foreground">Histórico</label>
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
                      <option value="all">Todas as movimentações</option>
                      <option value="in">Somente Entradas (+)</option>
                      <option value="out">Somente Saídas (-)</option>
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
                          {"— ".repeat(Math.max(0, (cat.level || 1) - 1))}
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
            <ColumnSelector />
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
          {/* 1. Saldo Inicial (R$) */}
          <div className="p-3.5 text-center flex flex-col items-center justify-center">
            <span className="text-[11px] font-medium text-muted-foreground">
              Saldo Inicial (R$)
            </span>
            <span className="text-base font-bold font-mono text-foreground mt-0.5">
              {formatBrl(metrics.opening_balance)}
            </span>
          </div>

          {/* 2. Créditos Efetivados (R$) */}
          <div className="p-3.5 text-center flex flex-col items-center justify-center">
            <span className="text-[11px] font-medium text-muted-foreground">
              Créditos Efetivados (R$)
            </span>
            <span className="text-base font-bold font-mono text-emerald-600 dark:text-emerald-400 mt-0.5">
              + {formatBrl(metrics.total_inflows)}
            </span>
          </div>

          {/* 3. Débitos Efetivados (R$) */}
          <div className="p-3.5 text-center flex flex-col items-center justify-center">
            <span className="text-[11px] font-medium text-muted-foreground">
              Débitos Efetivados (R$)
            </span>
            <span className="text-base font-bold font-mono text-rose-600 dark:text-rose-400 mt-0.5">
              - {formatBrl(metrics.total_outflows)}
            </span>
          </div>

          {/* 4. Resultado do Período (R$) */}
          <div className="p-3.5 text-center flex flex-col items-center justify-center">
            <span className="text-[11px] font-medium text-muted-foreground">
              Resultado do Período (R$)
            </span>
            <span
              className={`text-base font-bold font-mono mt-0.5 ${
                metrics.net_result >= 0
                  ? "text-emerald-600 dark:text-emerald-400"
                  : "text-rose-600 dark:text-rose-400"
              }`}
            >
              {metrics.net_result >= 0 ? "+ " : ""}
              {formatBrl(metrics.net_result)}
            </span>
          </div>

          {/* 5. Saldo Final Conciliado (R$) */}
          <div className="p-3.5 text-center flex flex-col items-center justify-center bg-card border-t-2 border-t-primary">
            <span
              className="text-[11px] font-semibold text-foreground inline-flex items-center gap-1"
              title="Saldo Inicial + Créditos Efetivados - Débitos Efetivados no período selecionado"
            >
              <span>Saldo Final Conciliado (R$)</span>
              <IconHelpCircle size={13} className="text-muted-foreground" />
            </span>
            <span
              className={`text-base font-bold font-mono mt-0.5 ${
                metrics.closing_balance >= 0
                  ? "text-foreground dark:text-primary"
                  : "text-rose-600 dark:text-rose-400"
              }`}
            >
              {formatBrl(metrics.closing_balance)}
            </span>
          </div>
        </div>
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
                        <div
                          className="truncate max-w-[200px]"
                          title={
                            Array.isArray(r.allocations) && r.allocations.length > 1
                              ? r.allocations
                                  .map(
                                    (a: any) =>
                                      `${a.category_name || a.cost_center_name || "Item"}: R$ ${formatBrl(a.amount)}`
                                  )
                                  .join(" | ")
                              : undefined
                          }
                        >
                          {r.category_name}
                          {Array.isArray(r.allocations) && r.allocations.length > 1 && (
                            <span className="ml-1 text-[10px] font-medium text-primary">
                              (+{r.allocations.length - 1} rateios)
                            </span>
                          )}
                        </div>
                        <div className="text-[10px] opacity-75 truncate max-w-[200px]">
                          {r.cost_center_name}
                        </div>
                      </td>
                      <td
                        className={`px-4 py-3 text-right font-mono font-semibold whitespace-nowrap ${
                          isIn ? "text-emerald-600" : "text-rose-600"
                        }`}
                      >
                        <div>
                          {isIn ? "+" : "-"} R$ {formatBrl(r.amount)}
                        </div>
                        {Number(r.fee_amount || 0) > 0 && (
                          <div className="text-[10px] font-normal text-muted-foreground">
                            Taxa: R$ {formatBrl(r.fee_amount)}
                          </div>
                        )}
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
                            icon={<IconPaperclip className="h-4 w-4" />}
                            onClick={() => setAttachmentRow(r)}
                          >
                            Comprovantes & Anexos
                          </ActionMenuItem>
                          <ActionMenuDivider />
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

      <Modal
        open={Boolean(attachmentRow)}
        onClose={() => setAttachmentRow(null)}
        size="lg"
        closeOnBackdrop
        title={
          attachmentRow
            ? `Comprovantes & Anexos — ${attachmentRow.code || attachmentRow.description}`
            : "Comprovantes da Movimentação"
        }
        subtitle="Recibos, notas e comprovantes vinculados ao lançamento."
      >
        {attachmentRow && (
          <EntityAttachments
            entityType="financas"
            entityId={String(attachmentRow.entry_id || attachmentRow.settlement_id)}
            entityLabel={`${attachmentRow.code ? `${attachmentRow.code} — ` : ""}${attachmentRow.description}`}
            contextGroup="lancamentos"
            targetRoute="/fin/extrato"
            defaultCategory="comprovante"
            title="Comprovantes, Recibos e Documentos da Movimentação"
          />
        )}
      </Modal>
    </div>
  );
};

export default FinancasStatementView;
