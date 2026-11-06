import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconCheck,
  IconChevronLeft,
  IconChevronRight,
  IconClock,
  IconEdit,
  IconPlus,
  IconRefresh,
  IconTrash,
  IconUserPlus,
  IconUsers,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { MaskedInput } from "@/components/ui/masked-input";
import { ListingHeader } from "@/components/ui/page-header";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";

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

const RECURRENCE_TYPE_OPTIONS: SearchableOption[] = [
  { value: "single", label: "Único (À vista)" },
  { value: "installment", label: "Parcelado (1/N..N/N)" },
  { value: "recurring", label: "Recorrente Fixo" },
];

const FREQUENCY_OPTIONS: SearchableOption[] = [
  { value: "monthly", label: "Mensal" },
  { value: "weekly", label: "Semanal" },
  { value: "biweekly", label: "Quinzenal" },
  { value: "yearly", label: "Anual" },
];

const VALUE_MODE_OPTIONS: SearchableOption[] = [
  { value: "repeat", label: "Repetir valor em cada parcela" },
  { value: "divide", label: "Dividir valor total entre as parcelas" },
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

export interface FinancasEntriesWorkspaceProps {
  entryType: "payable" | "receivable";
  renderHeader?: (actions: React.ReactNode) => React.ReactNode;
}

export const FinancasEntriesWorkspace: React.FC<FinancasEntriesWorkspaceProps> = ({
  entryType,
  renderHeader,
}) => {
  const { activeWorkspace } = useWorkspaces();
  const isPayable = entryType === "payable";

  const [period, setPeriod] = useState(() => new Date().toISOString().slice(0, 7));
  const [statusTab, setStatusTab] = useState("all");
  const [accountFilter, setAccountFilter] = useState("all");
  const [categoryFilter, setCategoryFilter] = useState("all");
  const [costCenterFilter, setCostCenterFilter] = useState("all");
  const [searchTerm, setSearchTerm] = useState("");
  const [loading, setLoading] = useState(false);
  const [payload, setPayload] = useState<any | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  // Formulário de Título (Novo / Editar)
  const [showEntryForm, setShowEntryForm] = useState(false);
  const [editingEntryId, setEditingEntryId] = useState<string | null>(null);
  const [description, setDescription] = useState("");
  const [documentNumber, setDocumentNumber] = useState("");
  const [partyId, setPartyId] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [costCenterId, setCostCenterId] = useState("");
  const [accountId, setAccountId] = useState("");
  const [paymentMethodId, setPaymentMethodId] = useState("");
  const [dueDate, setDueDate] = useState(() => todayBrDate());
  const [competenceDate, setCompetenceDate] = useState(() => todayBrDate());
  const [originalAmount, setOriginalAmount] = useState("");
  const [recurrenceType, setRecurrenceType] = useState("single");
  const [recurrenceFrequency, setRecurrenceFrequency] = useState("monthly");
  const [installmentTotal, setInstallmentTotal] = useState("2");
  const [installmentValueMode, setInstallmentValueMode] = useState("repeat");
  const [settleNow, setSettleNow] = useState(false);
  const [observations, setObservations] = useState("");
  const [submitting, setSubmitting] = useState(false);

  // Cadastro rápido de Fornecedor / Cliente (com BrasilAPI CNPJ)
  const [showQuickParty, setShowQuickParty] = useState(false);
  const [quickPartyDoc, setQuickPartyDoc] = useState("");
  const [quickPartyName, setQuickPartyName] = useState("");
  const [quickPartyLoading, setQuickPartyLoading] = useState(false);

  // Modal/Card de Baixa Parcial ou Total
  const [settlingEntry, setSettlingEntry] = useState<any | null>(null);
  const [settleAccountId, setSettleAccountId] = useState("");
  const [settlePaymentMethodId, setSettlePaymentMethodId] = useState("");
  const [settleDate, setSettleDate] = useState(() => todayBrDate());
  const [settlePrincipal, setSettlePrincipal] = useState("");
  const [settleInterest, setSettleInterest] = useState("0,00");
  const [settleDiscount, setSettleDiscount] = useState("0,00");
  const [settleDocRef, setSettleDocRef] = useState("");

  const fetchEntries = useCallback(async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    try {
      const params = new URLSearchParams();
      params.set("entry_type", entryType);
      params.set("period", period);
      params.set("status_tab", statusTab);
      if (accountFilter !== "all") params.set("account_id", accountFilter);
      if (categoryFilter !== "all") params.set("category_id", categoryFilter);
      if (costCenterFilter !== "all") params.set("cost_center_id", costCenterFilter);
      if (searchTerm.trim()) params.set("q", searchTerm.trim());

      const res = await AXIOS_INSTANCE.get(
        `/api/v1/workspaces/${activeWorkspace.id}/financas/entries?${params.toString()}`
      );
      setPayload(res.data);
    } catch (err) {
      console.error("Erro ao carregar títulos:", err);
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, entryType, period, statusTab, accountFilter, categoryFilter, costCenterFilter, searchTerm]);

  useEffect(() => {
    fetchEntries();
  }, [fetchEntries]);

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

  const deps = payload?.deps || {};
  const accounts: any[] = deps.accounts || [];
  const categories: any[] = (deps.categories || []).filter((c: any) =>
    isPayable ? c.category_type === "expense" : c.category_type === "income"
  );
  const costCenters: any[] = deps.cost_centers || [];
  const parties: any[] = deps.parties || [];
  const paymentMethods: any[] = deps.payment_methods || [];

  const handleOpenCreateEntry = () => {
    setEditingEntryId(null);
    setDescription("");
    setDocumentNumber("");
    setPartyId(parties[0]?.id ? String(parties[0].id) : "");
    setCategoryId(categories[0]?.id ? String(categories[0].id) : "");
    setCostCenterId(costCenters[0]?.id ? String(costCenters[0].id) : "");
    const defAcc = accounts.find((a) => a.is_default) || accounts[0];
    setAccountId(defAcc ? String(defAcc.id) : "");
    setPaymentMethodId(paymentMethods[0]?.id ? String(paymentMethods[0].id) : "");
    const todayBr = todayBrDate();
    setDueDate(todayBr);
    setCompetenceDate(todayBr);
    setOriginalAmount("");
    setRecurrenceType("single");
    setRecurrenceFrequency("monthly");
    setInstallmentTotal("2");
    setInstallmentValueMode("repeat");
    setSettleNow(false);
    setObservations("");
    setSettlingEntry(null);
    setShowEntryForm(true);
  };

  const handleOpenEditEntry = (row: any) => {
    setEditingEntryId(row.id);
    setDescription(row.description || "");
    setDocumentNumber(row.document_number || "");
    setPartyId(row.party_id || "");
    setCategoryId(row.category_id || "");
    setCostCenterId(row.cost_center_id || "");
    setAccountId(row.account_id || "");
    setPaymentMethodId(row.payment_method_id || "");
    setDueDate(row.due_date ? formatDateBr(row.due_date) : todayBrDate());
    setCompetenceDate(
      row.competence_date
        ? formatDateBr(row.competence_date)
        : row.due_date
          ? formatDateBr(row.due_date)
          : todayBrDate()
    );
    setOriginalAmount(formatBrl(row.original_amount));
    setObservations(row.observations || "");
    setSettlingEntry(null);
    setShowEntryForm(true);
  };

  const handleLookupQuickPartyCnpj = async () => {
    const digits = quickPartyDoc.replace(/\D/g, "");
    if (digits.length !== 14) return;
    setQuickPartyLoading(true);
    try {
      const res = await AXIOS_INSTANCE.get(`/api/v1/brasilapi/cnpj/${digits}`);
      const info = res.data;
      if (info?.nome_fantasia || info?.razao_social) {
        setQuickPartyName(info.nome_fantasia || info.razao_social);
      }
    } catch {
      // ignore
    } finally {
      setQuickPartyLoading(false);
    }
  };

  const handleSaveQuickParty = async () => {
    if (!activeWorkspace || (!quickPartyName.trim() && !quickPartyDoc.trim())) return;
    setQuickPartyLoading(true);
    try {
      const res = await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/financas/parties`,
        {
          name: quickPartyName.trim() || quickPartyDoc.trim(),
          document: quickPartyDoc.trim() || undefined,
          is_supplier: isPayable,
          is_customer: !isPayable,
          enrich_cnpj: true,
        }
      );
      const created = res.data;
      setShowQuickParty(false);
      setQuickPartyDoc("");
      setQuickPartyName("");
      await fetchEntries();
      if (created?.id) {
        setPartyId(String(created.id));
      }
      setFeedback(`Favorecido "${created.display_name}" cadastrado com sucesso!`);
    } catch (err: any) {
      setFeedback(err?.response?.data?.detail || "Erro ao cadastrar favorecido.");
    } finally {
      setQuickPartyLoading(false);
    }
  };

  const handleSyncFromConversa = async () => {
    if (!activeWorkspace) return;
    try {
      const res = await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/financas/parties/sync-conversa`
      );
      setFeedback(res.data?.message || "Contatos sincronizados do Conversa.");
      await fetchEntries();
    } catch (err: any) {
      setFeedback(err?.response?.data?.detail || "Erro ao importar contatos do Conversa.");
    }
  };

  const handleSaveEntry = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !description.trim()) return;
    const amt = parseFloat(originalAmount.replace(/\./g, "").replace(",", ".")) || 0;
    if (amt <= 0) return;

    setSubmitting(true);
    setFeedback(null);
    const isoDue = brDateToIso(dueDate);
    const isoComp = brDateToIso(competenceDate || dueDate);
    try {
      if (editingEntryId) {
        const res = await AXIOS_INSTANCE.patch(
          `/api/v1/workspaces/${activeWorkspace.id}/financas/entries/${editingEntryId}`,
          {
            description: description.trim(),
            document_number: documentNumber.trim() || undefined,
            party_id: partyId || undefined,
            category_id: categoryId || undefined,
            cost_center_id: costCenterId || undefined,
            account_id: accountId || undefined,
            payment_method_id: paymentMethodId || undefined,
            due_date: isoDue,
            competence_date: isoComp,
            original_amount: amt,
            observations: observations.trim() || undefined,
          }
        );
        setFeedback(res.data?.message || "Título atualizado.");
      } else {
        const res = await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${activeWorkspace.id}/financas/entries`,
          {
            entry_type: entryType,
            description: description.trim(),
            document_number: documentNumber.trim() || undefined,
            party_id: partyId || undefined,
            category_id: categoryId || undefined,
            cost_center_id: costCenterId || undefined,
            account_id: accountId || undefined,
            payment_method_id: paymentMethodId || undefined,
            due_date: isoDue,
            competence_date: isoComp,
            original_amount: amt,
            recurrence_type: recurrenceType,
            recurrence_frequency: recurrenceFrequency,
            installment_total: parseInt(installmentTotal, 10) || 2,
            installment_value_mode: installmentValueMode,
            settle_now: settleNow,
            settlement_date: isoDue,
            observations: observations.trim() || undefined,
          }
        );
        setFeedback(res.data?.message || "Título registrado.");
      }
      setShowEntryForm(false);
      await fetchEntries();
    } catch (err: any) {
      setFeedback(err?.response?.data?.detail || "Falha ao salvar título.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleOpenSettlement = (row: any) => {
    setShowEntryForm(false);
    setSettlingEntry(row);
    const defAcc = row.account_id || accounts.find((a) => a.is_default)?.id || accounts[0]?.id || "";
    setSettleAccountId(String(defAcc));
    setSettlePaymentMethodId(row.payment_method_id || paymentMethods[0]?.id || "");
    setSettleDate(todayBrDate());
    setSettlePrincipal(formatBrl(row.balance_amount));
    setSettleInterest("0,00");
    setSettleDiscount("0,00");
    setSettleDocRef(row.document_number || "");
  };

  const handleSaveSettlement = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !settlingEntry || !settleAccountId) return;
    const principal = parseFloat(settlePrincipal.replace(/\./g, "").replace(",", ".")) || 0;
    const interest = parseFloat(settleInterest.replace(/\./g, "").replace(",", ".")) || 0;
    const discount = parseFloat(settleDiscount.replace(/\./g, "").replace(",", ".")) || 0;
    if (principal <= 0) return;

    setSubmitting(true);
    setFeedback(null);
    try {
      const res = await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/financas/entries/${settlingEntry.id}/settlements`,
        {
          account_id: settleAccountId,
          payment_method_id: settlePaymentMethodId || undefined,
          settlement_date: brDateToIso(settleDate),
          principal_amount: principal,
          interest_amount: interest,
          discount_amount: discount,
          document_ref: settleDocRef.trim() || undefined,
        }
      );
      setFeedback(res.data?.message || "Baixa registrada com sucesso!");
      setSettlingEntry(null);
      await fetchEntries();
    } catch (err: any) {
      setFeedback(err?.response?.data?.detail || "Erro ao registrar baixa do título.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleDeleteEntry = async (entryId: string, deleteFutureGroup = false) => {
    if (!activeWorkspace) return;
    setFeedback(null);
    try {
      const res = await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/financas/entries/${entryId}?delete_future_group=${deleteFutureGroup}`
      );
      setFeedback(res.data?.message || "Título excluído.");
      await fetchEntries();
    } catch (err: any) {
      setFeedback(err?.response?.data?.detail || "Erro ao excluir título.");
    }
  };

  const rows: any[] = payload?.rows || [];
  const metrics = payload?.metrics || {
    total_count: 0,
    total_amount: 0,
    paid_amount: 0,
    open_amount: 0,
    overdue_amount: 0,
    overdue_count: 0,
    due_today_amount: 0,
    due_today_count: 0,
    pending_count: 0,
    partial_count: 0,
    paid_count: 0,
    open_count: 0,
  };

  const partyOptions: SearchableOption[] = useMemo(
    () => [
      { value: "", label: isPayable ? "Selecionar Fornecedor..." : "Selecionar Cliente..." },
      ...parties.map((p) => ({
        value: String(p.id),
        label: `${p.display_name}${p.document ? ` (${p.document})` : ""}`,
      })),
    ],
    [parties, isPayable]
  );

  const accountOptions: SearchableOption[] = useMemo(
    () => [
      { value: "", label: "Selecionar Conta / Carteira..." },
      ...accounts.map((a) => ({
        value: String(a.id),
        label: `${a.name} (${a.account_type_label})`,
      })),
    ],
    [accounts]
  );

  const filterAccountOptions: SearchableOption[] = useMemo(
    () => [
      { value: "all", label: "Todas as contas" },
      ...accounts.map((a) => ({
        value: String(a.id),
        label: a.name,
      })),
    ],
    [accounts]
  );

  const categoryOptions: SearchableOption[] = useMemo(
    () => [
      { value: "", label: "Selecionar Categoria..." },
      ...categories.map((c) => ({
        value: String(c.id),
        label: `${c.code} - ${c.name}`,
      })),
    ],
    [categories]
  );

  const filterCategoryOptions: SearchableOption[] = useMemo(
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
      { value: "", label: "Selecionar Centro de Custo..." },
      ...costCenters.map((cc) => ({
        value: String(cc.id),
        label: `${cc.code} - ${cc.name}`,
      })),
    ],
    [costCenters]
  );

  const filterCostCenterOptions: SearchableOption[] = useMemo(
    () => [
      { value: "all", label: "Todos os centros de custo" },
      ...costCenters.map((cc) => ({
        value: String(cc.id),
        label: `${cc.code} - ${cc.name}`,
      })),
    ],
    [costCenters]
  );

  const paymentMethodOptions: SearchableOption[] = useMemo(
    () => [
      { value: "", label: "Meio de Pagamento..." },
      ...paymentMethods.map((pm) => ({
        value: String(pm.id),
        label: pm.name,
      })),
    ],
    [paymentMethods]
  );

  const headerActions = (
    <div className="flex items-center gap-2 flex-wrap">
      <Button variant="outline" size="sm" onClick={handleSyncFromConversa}>
        <IconUsers className="mr-1.5 h-4 w-4" />
        Sincronizar Contatos do Conversa
      </Button>
      <Button variant="outline" size="sm" onClick={fetchEntries} disabled={loading}>
        <IconRefresh className="mr-1.5 h-4 w-4" />
        Atualizar
      </Button>
      <Button size="sm" onClick={handleOpenCreateEntry}>
        <IconPlus className="mr-1.5 h-4 w-4" />
        {isPayable ? "Nova Conta a Pagar" : "Nova Conta a Receber"}
      </Button>
    </div>
  );

  return (
    <div className="space-y-6">
      {renderHeader ? (
        renderHeader(headerActions)
      ) : (
        <ListingHeader
          title={isPayable ? "Contas a Pagar" : "Contas a Receber"}
          subtitle={
            isPayable
              ? "Gestão de compromissos, fornecedores, recorrências e baixas."
              : "Gestão de recebíveis, clientes, parcelamentos e liquidações."
          }
          actions={headerActions}
        />
      )}

      {feedback && (
        <div className="rounded-md border border-primary/30 bg-primary/5 px-4 py-2.5 text-xs font-medium text-foreground">
          {feedback}
        </div>
      )}

      {/* 5 Cards de Métricas do Período */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <Card>
          <CardHeader className="pb-1.5">
            <CardDescription className="text-[11px] uppercase">
              Total no Período ({metrics.total_count})
            </CardDescription>
            <CardTitle className="text-base font-mono">
              R$ {formatBrl(metrics.total_amount)}
            </CardTitle>
          </CardHeader>
        </Card>

        <Card>
          <CardHeader className="pb-1.5">
            <CardDescription className="text-[11px] uppercase text-amber-600">
              Em Aberto ({metrics.open_count})
            </CardDescription>
            <CardTitle className="text-base font-mono text-amber-600">
              R$ {formatBrl(metrics.open_amount)}
            </CardTitle>
          </CardHeader>
        </Card>

        <Card>
          <CardHeader className="pb-1.5">
            <CardDescription className="text-[11px] uppercase text-rose-600">
              Vencidos ({metrics.overdue_count})
            </CardDescription>
            <CardTitle className="text-base font-mono text-rose-600">
              R$ {formatBrl(metrics.overdue_amount)}
            </CardTitle>
          </CardHeader>
        </Card>

        <Card>
          <CardHeader className="pb-1.5">
            <CardDescription className="text-[11px] uppercase">
              Vencem Hoje ({metrics.due_today_count})
            </CardDescription>
            <CardTitle className="text-base font-mono">
              R$ {formatBrl(metrics.due_today_amount)}
            </CardTitle>
          </CardHeader>
        </Card>

        <Card className="border-emerald-500/30 bg-emerald-500/5">
          <CardHeader className="pb-1.5">
            <CardDescription className="text-[11px] uppercase text-emerald-600 font-semibold">
              {isPayable ? "Total Pago" : "Total Recebido"} ({metrics.paid_count})
            </CardDescription>
            <CardTitle className="text-base font-mono text-emerald-600">
              R$ {formatBrl(metrics.paid_amount)}
            </CardTitle>
          </CardHeader>
        </Card>
      </div>

      {/* Formulário de Criação / Edição de Título */}
      {showEntryForm && (
        <Card className="border-primary/40">
          <CardHeader className="pb-3">
            <div className="flex items-center justify-between">
              <div>
                <CardTitle className="text-sm">
                  {editingEntryId
                    ? "Editar Título Financeiro"
                    : isPayable
                      ? "Novo Lançamento de Contas a Pagar"
                      : "Novo Lançamento de Contas a Receber"}
                </CardTitle>
                <CardDescription className="text-xs">
                  Suporta lançamento único, parcelado ou recorrente, além de cadastro rápido de CNPJ via BrasilAPI.
                </CardDescription>
              </div>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setShowQuickParty((v) => !v)}
              >
                <IconUserPlus className="mr-1.5 h-3.5 w-3.5" />
                {isPayable ? "Novo Fornecedor (CNPJ)" : "Novo Cliente (CNPJ)"}
              </Button>
            </div>
          </CardHeader>
          <CardContent className="space-y-4">
            {showQuickParty && (
              <div className="rounded-md border border-primary/30 bg-primary/5 p-3 space-y-2">
                <div className="text-xs font-semibold text-foreground">
                  Cadastro Rápido de {isPayable ? "Fornecedor" : "Cliente"} (com enriquecimento BrasilAPI CNPJ)
                </div>
                <div className="grid grid-cols-1 gap-2 md:grid-cols-4">
                  <ClearableInput
                    value={quickPartyDoc}
                    onChange={(e) => setQuickPartyDoc(e.target.value)}
                    onClear={() => setQuickPartyDoc("")}
                    placeholder="CNPJ (14 dígitos) ou CPF"
                  />
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={handleLookupQuickPartyCnpj}
                    disabled={quickPartyLoading}
                  >
                    Buscar CNPJ na Receita
                  </Button>
                  <ClearableInput
                    value={quickPartyName}
                    onChange={(e) => setQuickPartyName(e.target.value)}
                    onClear={() => setQuickPartyName("")}
                    placeholder="Nome / Razão Social"
                  />
                  <Button
                    type="button"
                    size="sm"
                    onClick={handleSaveQuickParty}
                    disabled={quickPartyLoading}
                  >
                    Salvar e Vincular
                  </Button>
                </div>
              </div>
            )}

            <form onSubmit={handleSaveEntry} className="grid grid-cols-1 gap-3 md:grid-cols-4">
              <div className="md:col-span-2 space-y-1">
                <label className="text-xs font-normal text-muted-foreground">
                  Descrição do Lançamento
                </label>
                <ClearableInput
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  onClear={() => setDescription("")}
                  placeholder={
                    isPayable
                      ? "Ex: Link Dedicado Fibra / Energia Elétrica"
                      : "Ex: Mensalidade Contrato Corporativo"
                  }
                  required
                />
              </div>

              <div className="space-y-1">
                <label className="text-xs font-normal text-muted-foreground">
                  {isPayable ? "Fornecedor / Favorecido" : "Cliente / Pagador"}
                </label>
                <SearchableSelect
                  options={partyOptions}
                  value={partyId}
                  onChange={setPartyId}
                  placeholder="Selecionar pessoa..."
                />
              </div>

              <div className="space-y-1">
                <label className="text-xs font-normal text-muted-foreground">
                  Valor (R$)
                </label>
                <ClearableInput
                  value={originalAmount}
                  onChange={(e) => setOriginalAmount(e.target.value)}
                  onClear={() => setOriginalAmount("")}
                  placeholder="Ex: 1.250,00"
                  required
                />
              </div>

              <div className="space-y-1">
                <label className="text-xs font-normal text-muted-foreground">
                  Data de Vencimento
                </label>
                <MaskedInput
                  mask="date"
                  value={dueDate}
                  onChange={(e) => setDueDate(e.target.value)}
                  required
                />
              </div>

              <div className="space-y-1">
                <label className="text-xs font-normal text-muted-foreground">
                  Categoria Financeira
                </label>
                <SearchableSelect
                  options={categoryOptions}
                  value={categoryId}
                  onChange={setCategoryId}
                  placeholder="Categoria..."
                />
              </div>

              <div className="space-y-1">
                <label className="text-xs font-normal text-muted-foreground">
                  Centro de Custo
                </label>
                <SearchableSelect
                  options={costCenterOptions}
                  value={costCenterId}
                  onChange={setCostCenterId}
                  placeholder="Centro de Custo..."
                />
              </div>

              <div className="space-y-1">
                <label className="text-xs font-normal text-muted-foreground">
                  Conta / Carteira Prevista
                </label>
                <SearchableSelect
                  options={accountOptions}
                  value={accountId}
                  onChange={setAccountId}
                  placeholder="Conta..."
                />
              </div>

              <div className="space-y-1">
                <label className="text-xs font-normal text-muted-foreground">
                  Meio de Pagamento
                </label>
                <SearchableSelect
                  options={paymentMethodOptions}
                  value={paymentMethodId}
                  onChange={setPaymentMethodId}
                  placeholder="Forma de Pagamento..."
                />
              </div>

              <div className="space-y-1">
                <label className="text-xs font-normal text-muted-foreground">
                  Nº Documento / NF / Boleto
                </label>
                <ClearableInput
                  value={documentNumber}
                  onChange={(e) => setDocumentNumber(e.target.value)}
                  onClear={() => setDocumentNumber("")}
                  placeholder="NF-00123"
                />
              </div>

              {!editingEntryId && (
                <>
                  <div className="space-y-1">
                    <label className="text-xs font-normal text-muted-foreground">
                      Recorrência / Parcelamento
                    </label>
                    <SearchableSelect
                      options={RECURRENCE_TYPE_OPTIONS}
                      value={recurrenceType}
                      onChange={setRecurrenceType}
                      placeholder="Recorrência"
                    />
                  </div>

                  {recurrenceType !== "single" && (
                    <>
                      <div className="space-y-1">
                        <label className="text-xs font-normal text-muted-foreground">
                          Quantidade de Ocorrências (2 a 60)
                        </label>
                        <ClearableInput
                          value={installmentTotal}
                          onChange={(e) => setInstallmentTotal(e.target.value)}
                          onClear={() => setInstallmentTotal("2")}
                          placeholder="12"
                        />
                      </div>

                      {recurrenceType === "recurring" ? (
                        <div className="space-y-1">
                          <label className="text-xs font-normal text-muted-foreground">
                            Periodicidade
                          </label>
                          <SearchableSelect
                            options={FREQUENCY_OPTIONS}
                            value={recurrenceFrequency}
                            onChange={setRecurrenceFrequency}
                            placeholder="Periodicidade"
                          />
                        </div>
                      ) : (
                        <div className="space-y-1">
                          <label className="text-xs font-normal text-muted-foreground">
                            Regra de Valor das Parcelas
                          </label>
                          <SearchableSelect
                            options={VALUE_MODE_OPTIONS}
                            value={installmentValueMode}
                            onChange={setInstallmentValueMode}
                            placeholder="Modo"
                          />
                        </div>
                      )}
                    </>
                  )}

                  <div className="flex items-center justify-between rounded-md border border-border px-3 py-2">
                    <span className="text-xs font-medium text-foreground">
                      {isPayable ? "Já foi pago (baixar agora)" : "Já foi recebido (baixar agora)"}
                    </span>
                    <Switch checked={settleNow} onCheckedChange={setSettleNow} />
                  </div>
                </>
              )}

              <div className="md:col-span-4 flex items-center justify-end gap-2 pt-2">
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => setShowEntryForm(false)}
                >
                  Cancelar
                </Button>
                <Button type="submit" size="sm" disabled={submitting}>
                  {editingEntryId ? "Salvar Alterações" : "Confirmar Lançamento"}
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      {/* Modal/Card de Baixa Parcial ou Total */}
      {settlingEntry && (
        <Card className="border-emerald-500/40 bg-emerald-500/5">
          <CardHeader className="pb-3">
            <CardTitle className="text-sm">
              Registrar Baixa — {settlingEntry.description} ({settlingEntry.code})
            </CardTitle>
            <CardDescription className="text-xs">
              Saldo em aberto atual: <strong>R$ {formatBrl(settlingEntry.balance_amount)}</strong>. Você pode registrar uma baixa parcial ou total.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSaveSettlement} className="grid grid-cols-1 gap-3 md:grid-cols-6">
              <div className="md:col-span-2 space-y-1">
                <label className="text-xs font-normal text-muted-foreground">
                  Conta / Carteira da Movimentação
                </label>
                <SearchableSelect
                  options={accountOptions}
                  value={settleAccountId}
                  onChange={setSettleAccountId}
                  placeholder="Conta..."
                />
              </div>
              <div className="space-y-1">
                <label className="text-xs font-normal text-muted-foreground">
                  Valor Amortizado (R$)
                </label>
                <ClearableInput
                  value={settlePrincipal}
                  onChange={(e) => setSettlePrincipal(e.target.value)}
                  onClear={() => setSettlePrincipal(formatBrl(settlingEntry.balance_amount))}
                  required
                />
              </div>
              <div className="space-y-1">
                <label className="text-xs font-normal text-muted-foreground">
                  Juros / Multa (+)
                </label>
                <ClearableInput
                  value={settleInterest}
                  onChange={(e) => setSettleInterest(e.target.value)}
                  onClear={() => setSettleInterest("0,00")}
                />
              </div>
              <div className="space-y-1">
                <label className="text-xs font-normal text-muted-foreground">
                  Desconto (-)
                </label>
                <ClearableInput
                  value={settleDiscount}
                  onChange={(e) => setSettleDiscount(e.target.value)}
                  onClear={() => setSettleDiscount("0,00")}
                />
              </div>
              <div className="space-y-1">
                <label className="text-xs font-normal text-muted-foreground">
                  Data da Baixa
                </label>
                <MaskedInput
                  mask="date"
                  value={settleDate}
                  onChange={(e) => setSettleDate(e.target.value)}
                />
              </div>
              <div className="md:col-span-6 flex items-center justify-end gap-2">
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => setSettlingEntry(null)}
                >
                  Cancelar
                </Button>
                <Button type="submit" size="sm" disabled={submitting}>
                  <IconCheck className="mr-1.5 h-4 w-4" />
                  Confirmar Baixa no Caixa
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      {/* Barra de Período, Abas de Situação e Filtros */}
      <Card>
        <CardContent className="pt-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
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
                className="px-4 text-xs font-semibold"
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

            <div className="flex items-center gap-1.5 flex-wrap">
              {[
                { id: "all", label: `Todos (${metrics.total_count})` },
                { id: "open", label: `Em Aberto (${metrics.open_count})` },
                { id: "overdue", label: `Vencidos (${metrics.overdue_count})` },
                { id: "due_today", label: `Vencem Hoje (${metrics.due_today_count})` },
                { id: "partial", label: `Parciais (${metrics.partial_count})` },
                {
                  id: "paid",
                  label: `${isPayable ? "Pagos" : "Recebidos"} (${metrics.paid_count})`,
                },
              ].map((t) => (
                <Button
                  key={t.id}
                  size="sm"
                  variant={statusTab === t.id ? "default" : "outline"}
                  onClick={() => setStatusTab(t.id)}
                >
                  {t.label}
                </Button>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-1 gap-3 md:grid-cols-4 pt-2 border-t border-border/60">
            <ClearableInput
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              onClear={() => setSearchTerm("")}
              placeholder="Buscar por descrição, código ou pessoa..."
            />
            <SearchableSelect
              options={filterAccountOptions}
              value={accountFilter}
              onChange={setAccountFilter}
              placeholder="Conta / Carteira"
            />
            <SearchableSelect
              options={filterCategoryOptions}
              value={categoryFilter}
              onChange={setCategoryFilter}
              placeholder="Categoria"
            />
            <SearchableSelect
              options={filterCostCenterOptions}
              value={costCenterFilter}
              onChange={setCostCenterFilter}
              placeholder="Centro de Custo"
            />
          </div>
        </CardContent>
      </Card>

      <DataTableCard>
        {rows.length === 0 ? (
          <EmptyState
            icon={<IconClock className="h-5 w-5" />}
            title={
              isPayable
                ? "Nenhuma conta a pagar encontrada neste período"
                : "Nenhuma conta a receber encontrada neste período"
            }
            description="Clique no botão de novo lançamento no topo para cadastrar títulos únicos, parcelados ou recorrentes."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border/60 bg-muted/30 text-[11px] uppercase tracking-wider text-muted-foreground">
                <tr>
                  <th className="px-4 py-3 font-semibold">Vencimento</th>
                  <th className="px-4 py-3 font-semibold">Descrição & Código</th>
                  <th className="px-4 py-3 font-semibold">
                    {isPayable ? "Fornecedor" : "Cliente"}
                  </th>
                  <th className="px-4 py-3 font-semibold">Classificação</th>
                  <th className="px-4 py-3 text-right font-semibold">Valor Original</th>
                  <th className="px-4 py-3 text-right font-semibold">
                    {isPayable ? "Pago" : "Recebido"}
                  </th>
                  <th className="px-4 py-3 text-right font-semibold">Saldo Aberto</th>
                  <th className="px-4 py-3 font-semibold">Situação</th>
                  <th className="px-4 py-3 text-right font-semibold">Ações</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {rows.map((r) => {
                  const isPaid = r.status === "paid";
                  const isOverdue = r.is_overdue;
                  return (
                    <tr key={r.id} className="hover:bg-muted/30">
                      <td className="px-4 py-3 font-mono whitespace-nowrap">
                        <div className={isOverdue ? "font-bold text-rose-600" : "text-foreground"}>
                          {formatDateBr(r.due_date)}
                        </div>
                        {r.last_settlement_date && (
                          <div className="text-[10px] text-emerald-600">
                            Baixa: {formatDateBr(r.last_settlement_date)}
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <div className="font-semibold text-foreground">{r.description}</div>
                        <div className="font-mono text-[10px] text-muted-foreground">
                          {r.code}
                          {r.installment_total > 1
                            ? ` • Parcela ${r.installment_number}/${r.installment_total}`
                            : ""}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-muted-foreground">
                        <div className="font-medium text-foreground">{r.party_name}</div>
                        {r.party_document && (
                          <div className="font-mono text-[10px]">{r.party_document}</div>
                        )}
                      </td>
                      <td className="px-4 py-3 text-muted-foreground">
                        <div className="truncate max-w-[180px]">
                          {r.category_code ? `${r.category_code} - ` : ""}
                          {r.category_name || "--"}
                        </div>
                        <div className="text-[10px] opacity-75 truncate max-w-[180px]">
                          {r.cost_center_code ? `${r.cost_center_code} - ` : ""}
                          {r.cost_center_name || "--"}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-right font-mono">
                        R$ {formatBrl(r.original_amount)}
                      </td>
                      <td className="px-4 py-3 text-right font-mono text-emerald-600">
                        R$ {formatBrl(r.paid_amount)}
                      </td>
                      <td
                        className={`px-4 py-3 text-right font-mono font-bold ${
                          r.balance_amount > 0
                            ? isOverdue
                              ? "text-rose-600"
                              : "text-amber-600"
                            : "text-muted-foreground"
                        }`}
                      >
                        R$ {formatBrl(r.balance_amount)}
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap">
                        <span className="inline-flex items-center gap-1.5 font-medium">
                          <span
                            className={`h-2 w-2 rounded-full ${
                              isPaid
                                ? "bg-emerald-500"
                                : isOverdue
                                  ? "bg-rose-500"
                                  : r.status === "partial"
                                    ? "bg-sky-500"
                                    : "bg-amber-500"
                            }`}
                          />
                          {isPaid
                            ? isPayable
                              ? "Pago"
                              : "Recebido"
                            : isOverdue
                              ? "Vencido"
                              : r.status === "partial"
                                ? "Parcial"
                                : "Em aberto"}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-right">
                        <div className="inline-flex items-center justify-end gap-1">
                          {!isPaid && (
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => handleOpenSettlement(r)}
                            >
                              <IconCheck className="mr-1 h-3.5 w-3.5 text-emerald-600" />
                              Baixar
                            </Button>
                          )}
                          <ActionMenu align="right" title={`Ações de ${r.code}`}>
                            {!isPaid && (
                              <ActionMenuItem
                                icon={<IconCheck className="h-4 w-4" />}
                                onClick={() => handleOpenSettlement(r)}
                              >
                                Registrar Baixa (Total / Parcial)
                              </ActionMenuItem>
                            )}
                            <ActionMenuItem
                              icon={<IconEdit className="h-4 w-4" />}
                              onClick={() => handleOpenEditEntry(r)}
                            >
                              Editar Título
                            </ActionMenuItem>
                            <ActionMenuSeparator />
                            <ActionMenuItem
                              icon={<IconTrash className="h-4 w-4" />}
                              variant="danger"
                              onClick={() => handleDeleteEntry(r.id, false)}
                            >
                              Excluir Título
                            </ActionMenuItem>
                            {r.recurrence_group_id && (
                              <ActionMenuItem
                                icon={<IconTrash className="h-4 w-4" />}
                                variant="danger"
                                onClick={() => handleDeleteEntry(r.id, true)}
                              >
                                Excluir Este e Futuros Pendentes
                              </ActionMenuItem>
                            )}
                          </ActionMenu>
                        </div>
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
