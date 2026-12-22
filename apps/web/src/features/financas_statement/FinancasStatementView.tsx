import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconArrowDownLeft,
  IconArrowUpRight,
  IconArrowsLeftRight,
  IconFileSpreadsheet,
  IconPaperclip,
  IconPlus,
  IconRefresh,
  IconTrash,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { ActionMenu, ActionMenuDivider, ActionMenuItem } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { MaskedInput } from "@/components/ui/masked-input";
import { ListingHeader } from "@/components/ui/page-header";
import { Modal } from "@/components/ui/modal";
import { PeriodListingFilters } from "@/components/ui/period-listing-filters";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { EntityAttachments } from "@/features/storage/EntityAttachments";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";

export { FEATURE_META } from "./meta";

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
  const [directModalError, setDirectModalError] = useState<string | null>(null);

  // Modal de Transferência entre Contas
  const [showTransferForm, setShowTransferForm] = useState(false);
  const [fromAccountId, setFromAccountId] = useState("");
  const [toAccountId, setToAccountId] = useState("");
  const [transferAmount, setTransferAmount] = useState("");
  const [transferDate, setTransferDate] = useState(() => todayBrDate());
  const [transferDesc, setTransferDesc] = useState("Transferência entre contas");
  const [transferModalError, setTransferModalError] = useState<string | null>(null);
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

  const handleSaveDirectMovement = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace) return;
    setDirectModalError(null);

    if (!directDescription.trim()) {
      setDirectModalError("Informe a descrição da movimentação.");
      return;
    }
    if (!directAccountId) {
      setDirectModalError("Selecione a conta / carteira.");
      return;
    }
    const numericAmount = parseFloat(directAmount.replace(/\./g, "").replace(",", ".")) || 0;
    if (numericAmount <= 0) {
      setDirectModalError("Informe um valor maior que zero.");
      return;
    }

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
      setDirectModalError(err?.response?.data?.detail || "Falha ao registrar movimentação.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleSaveTransfer = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace) return;
    setTransferModalError(null);

    if (!fromAccountId || !toAccountId) {
      setTransferModalError("Selecione as contas de origem e destino.");
      return;
    }
    if (fromAccountId === toAccountId) {
      setTransferModalError("Selecione contas de origem e destino diferentes.");
      return;
    }
    const numericAmount = parseFloat(transferAmount.replace(/\./g, "").replace(",", ".")) || 0;
    if (numericAmount <= 0) {
      setTransferModalError("Informe um valor maior que zero.");
      return;
    }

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
      setTransferModalError(err?.response?.data?.detail || "Erro ao transferir entre contas.");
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
                setDirectModalError(null);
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
                setDirectModalError(null);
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
                setTransferModalError(null);
                setShowDirectForm(false);
                setShowTransferForm(true);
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

      {/* Modal de Lançamento Avulso */}
      <Modal
        open={showDirectForm}
        onClose={() => {
          if (!submitting) setShowDirectForm(false);
        }}
        size="lg"
        closeOnBackdrop={false}
        icon={
          directDirection === "in" ? (
            <IconArrowDownLeft className="h-4 w-4 text-emerald-600" />
          ) : (
            <IconArrowUpRight className="h-4 w-4 text-rose-600" />
          )
        }
        title={
          directDirection === "in"
            ? "Registrar Entrada Avulsa em Conta / Caixa"
            : "Registrar Saída Avulsa de Conta / Caixa"
        }
        subtitle="Liquidação imediata com atualização de saldo na conta."
        bodyClassName="p-5 pb-16"
        footer={
          <>
            <div className="text-xs text-muted-foreground">
              {directDirection === "in"
                ? "Crédito imediato na conta selecionada."
                : "Débito imediato na conta selecionada."}
            </div>
            <div className="flex items-center gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={submitting}
                onClick={() => setShowDirectForm(false)}
              >
                Cancelar
              </Button>
              <Button type="submit" form="financas-direct-form" size="sm" disabled={submitting}>
                <IconPlus className="mr-1.5 h-4 w-4" />
                Confirmar no Extrato
              </Button>
            </div>
          </>
        }
      >
        <form
          id="financas-direct-form"
          onSubmit={handleSaveDirectMovement}
          className="space-y-4"
        >
          {directModalError && (
            <div
              role="alert"
              className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs font-medium text-destructive"
            >
              {directModalError}
            </div>
          )}

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div className="sm:col-span-2 space-y-1">
              <label
                htmlFor="direct-description-input"
                className="text-xs font-normal text-muted-foreground"
              >
                Descrição
              </label>
              <ClearableInput
                id="direct-description-input"
                value={directDescription}
                onChange={(e) => setDirectDescription(e.target.value)}
                onClear={() => setDirectDescription("")}
                placeholder="Descrição da movimentação..."
                required
              />
            </div>

            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground">
                Conta / Carteira
              </label>
              <SearchableSelect
                options={selectAccountOptions}
                value={directAccountId}
                onChange={setDirectAccountId}
                placeholder="Conta / Carteira"
              />
            </div>

            <div className="space-y-1">
              <label
                htmlFor="direct-amount-input"
                className="text-xs font-normal text-muted-foreground"
              >
                Valor (R$)
              </label>
              <ClearableInput
                id="direct-amount-input"
                value={directAmount}
                onChange={(e) => setDirectAmount(e.target.value)}
                onClear={() => setDirectAmount("")}
                placeholder="Valor (ex: 250,00)"
                required
              />
            </div>

            <div className="space-y-1">
              <label
                htmlFor="direct-date-input"
                className="text-xs font-normal text-muted-foreground"
              >
                Data
              </label>
              <MaskedInput
                id="direct-date-input"
                mask="date"
                value={directDate}
                onChange={(e) => setDirectDate(e.target.value)}
              />
            </div>

            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground">
                Meio de Pagamento
              </label>
              <SearchableSelect
                options={paymentMethodOptions}
                value={directPaymentMethodId}
                onChange={setDirectPaymentMethodId}
                placeholder="Meio de Pagto"
              />
            </div>

            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground">
                Categoria Financeira
              </label>
              <SearchableSelect
                options={categoryOptions}
                value={directCategoryId}
                onChange={setDirectCategoryId}
                placeholder="Categoria Financeira"
              />
            </div>

            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground">
                Centro de Custo
              </label>
              <SearchableSelect
                options={costCenterOptions}
                value={directCostCenterId}
                onChange={setDirectCostCenterId}
                placeholder="Centro de Custo"
              />
            </div>
          </div>
        </form>
      </Modal>

      {/* Modal de Transferência entre Contas */}
      <Modal
        open={showTransferForm}
        onClose={() => {
          if (!submitting) setShowTransferForm(false);
        }}
        size="lg"
        closeOnBackdrop={false}
        icon={<IconArrowsLeftRight className="h-4 w-4" />}
        title="Transferência entre Contas / Carteiras"
        subtitle="Debita a origem e credita o destino em operação atômica."
        bodyClassName="p-5 pb-16"
        footer={
          <>
            <div className="text-xs text-muted-foreground">
              Operação atômica entre duas contas diferentes.
            </div>
            <div className="flex items-center gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={submitting}
                onClick={() => setShowTransferForm(false)}
              >
                Cancelar
              </Button>
              <Button type="submit" form="financas-transfer-form" size="sm" disabled={submitting}>
                Transferir
              </Button>
            </div>
          </>
        }
      >
        <form
          id="financas-transfer-form"
          onSubmit={handleSaveTransfer}
          className="space-y-4"
        >
          {transferModalError && (
            <div
              role="alert"
              className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs font-medium text-destructive"
            >
              {transferModalError}
            </div>
          )}

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground">
                Conta de Origem (-)
              </label>
              <SearchableSelect
                options={selectAccountOptions}
                value={fromAccountId}
                onChange={setFromAccountId}
                placeholder="Origem"
              />
            </div>

            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground">
                Conta de Destino (+)
              </label>
              <SearchableSelect
                options={selectAccountOptions}
                value={toAccountId}
                onChange={setToAccountId}
                placeholder="Destino"
              />
            </div>

            <div className="space-y-1">
              <label
                htmlFor="transfer-amount-input"
                className="text-xs font-normal text-muted-foreground"
              >
                Valor (R$)
              </label>
              <ClearableInput
                id="transfer-amount-input"
                value={transferAmount}
                onChange={(e) => setTransferAmount(e.target.value)}
                onClear={() => setTransferAmount("")}
                placeholder="Ex: 1.500,00"
                required
              />
            </div>

            <div className="space-y-1">
              <label
                htmlFor="transfer-date-input"
                className="text-xs font-normal text-muted-foreground"
              >
                Data
              </label>
              <MaskedInput
                id="transfer-date-input"
                mask="date"
                value={transferDate}
                onChange={(e) => setTransferDate(e.target.value)}
              />
            </div>

            <div className="sm:col-span-2 space-y-1">
              <label
                htmlFor="transfer-desc-input"
                className="text-xs font-normal text-muted-foreground"
              >
                Histórico
              </label>
              <ClearableInput
                id="transfer-desc-input"
                value={transferDesc}
                onChange={(e) => setTransferDesc(e.target.value)}
                onClear={() => setTransferDesc("")}
                placeholder="Transferência entre contas"
              />
            </div>
          </div>
        </form>
      </Modal>

      {/* BARRA DE FILTROS + CHIPS SELECIONADOS + 5 TOTALIZADORES CONECTADOS (<PeriodListingFilters />) */}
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
          </>
        }
        totals={[
          {
            key: "opening_balance",
            label: "Saldo Inicial (R$)",
            value: formatBrl(metrics.opening_balance),
            valueClassName: "text-foreground",
          },
          {
            key: "total_inflows",
            label: "Créditos Efetivados (R$)",
            value: `+ ${formatBrl(metrics.total_inflows)}`,
            valueClassName: "text-emerald-600 dark:text-emerald-400",
          },
          {
            key: "total_outflows",
            label: "Débitos Efetivados (R$)",
            value: `- ${formatBrl(metrics.total_outflows)}`,
            valueClassName: "text-rose-600 dark:text-rose-400",
          },
          {
            key: "net_result",
            label: "Resultado do Período (R$)",
            value: `${metrics.net_result >= 0 ? "+ " : ""}${formatBrl(metrics.net_result)}`,
            valueClassName:
              metrics.net_result >= 0
                ? "text-emerald-600 dark:text-emerald-400"
                : "text-rose-600 dark:text-rose-400",
          },
          {
            key: "closing_balance",
            label: "Saldo Final Conciliado (R$)",
            value: formatBrl(metrics.closing_balance),
            highlight: true,
            tooltip:
              "Saldo Inicial + Créditos Efetivados - Débitos Efetivados no período selecionado",
            valueClassName:
              metrics.closing_balance >= 0
                ? "text-foreground dark:text-primary"
                : "text-rose-600 dark:text-rose-400",
          },
        ]}
      />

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
                  <th className="px-4 py-3 font-semibold whitespace-nowrap w-px">Data da Baixa</th>
                  <th className="px-4 py-3 font-semibold whitespace-nowrap w-px">
                    Conta / Carteira
                  </th>
                  <th className="px-4 py-3 font-semibold">Histórico & Documento</th>
                  <th className="px-4 py-3 font-semibold">Favorecido / Origem</th>
                  <th className="px-4 py-3 font-semibold">Classificação</th>
                  <th className="px-4 py-3 text-right font-semibold whitespace-nowrap w-px">
                    Valor Efetivado
                  </th>
                  <th className="px-4 py-3 text-right font-semibold whitespace-nowrap w-px">
                    Saldo Após Mov.
                  </th>
                  <th className="px-4 py-3 text-right font-semibold whitespace-nowrap w-px">
                    Ações
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {rows.map((r) => {
                  const isIn = r.direction === "in";
                  return (
                    <tr key={r.settlement_id} className="hover:bg-muted/30">
                      <td className="px-4 py-3 font-mono whitespace-nowrap w-px">
                        {formatDateBr(r.movement_date)}
                      </td>
                      <td className="px-4 py-3 font-medium text-foreground whitespace-nowrap w-px">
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
                        className={`px-4 py-3 text-right font-mono font-semibold whitespace-nowrap w-px ${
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
                        className={`px-4 py-3 text-right font-mono font-bold whitespace-nowrap w-px ${
                          r.running_balance >= 0 ? "text-foreground" : "text-rose-600"
                        }`}
                      >
                        R$ {formatBrl(r.running_balance)}
                      </td>
                      <td className="px-4 py-3 text-right whitespace-nowrap w-px">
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
