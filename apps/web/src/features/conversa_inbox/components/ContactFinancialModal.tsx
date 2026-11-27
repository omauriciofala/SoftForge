import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconAlertTriangle,
  IconArrowDownLeft,
  IconArrowUpRight,
  IconCheck,
  IconCurrencyDollar,
  IconExternalLink,
  IconPlus,
  IconQrcode,
  IconReceipt,
  IconSend,
  IconUserPlus,
  IconX,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { MaskedInput } from "@/components/ui/masked-input";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import { PersonFinancialAccountsSection } from "@/features/pessoas_todas/components/PersonFinancialAccountsSection";

export interface FinancasPersonKpis {
  open_receivable: number;
  open_payable: number;
  overdue_count: number;
  overdue_amount: number;
  paid_total: number;
  total_count: number;
}

export interface FinancasPersonEntryItem {
  id: string;
  code: string;
  entry_type: "receivable" | "payable" | string;
  description: string;
  document_number?: string | null;
  due_date: string;
  original_amount: number;
  paid_amount: number;
  balance_amount: number;
  status: "pending" | "partial" | "paid" | "cancelled" | string;
  is_overdue?: boolean;
  is_due_today?: boolean;
  category_id?: string | null;
  category_name?: string | null;
  account_id?: string | null;
  account_name?: string | null;
  payment_method_id?: string | null;
  payment_method_name?: string | null;
}

export interface FinancasPersonOverviewData {
  person_id: string;
  party_id: string | null;
  party_name: string | null;
  kpis: FinancasPersonKpis;
  entries: FinancasPersonEntryItem[];
  deps: {
    accounts?: Array<{ id: string; name: string; is_default?: boolean }>;
    categories?: Array<{ id: string; code: string; name: string; category_type: string }>;
    cost_centers?: Array<{ id: string; code: string; name: string }>;
    payment_methods?: Array<{ id: string; name: string }>;
  };
}

export interface ContactFinancialModalProps {
  open: boolean;
  workspaceId: string;
  contactName: string;
  personId: string | null;
  personName: string | null;
  canEdit: boolean;
  onClose: () => void;
  onRequestLinkPerson: () => void;
  onInsertIntoChat: (text: string) => void;
  onNavigateToFinancas: (path: string) => void;
  onFinancialChanged?: () => void;
}

function formatBrl(val: number | undefined | null): string {
  const n = typeof val === "number" && !Number.isNaN(val) ? val : 0;
  return `R$ ${n.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function formatDateBr(iso?: string | null): string {
  if (!iso) return "--";
  const parts = String(iso).slice(0, 10).split("-");
  if (parts.length !== 3) return String(iso);
  return `${parts[2]}/${parts[1]}/${parts[0]}`;
}

function todayBr(): string {
  return formatDateBr(new Date().toISOString().slice(0, 10));
}

function brDateToIso(br: string): string {
  const parts = String(br || "").trim().split("/");
  if (parts.length === 3 && parts[2].length === 4) {
    return `${parts[2]}-${parts[1].padStart(2, "0")}-${parts[0].padStart(2, "0")}`;
  }
  return new Date().toISOString().slice(0, 10);
}

function formatEntryForChat(entry: FinancasPersonEntryItem): string {
  const tipo = entry.entry_type === "payable" ? "Conta a Pagar" : "Conta a Receber";
  const statusLabel =
    entry.status === "paid"
      ? "Quitado"
      : entry.is_overdue
        ? "Vencido"
        : entry.status === "partial"
          ? "Parcial"
          : "Em aberto";
  const valor =
    entry.status === "paid" ? formatBrl(entry.original_amount) : formatBrl(entry.balance_amount);
  return [
    `*Resumo Financeiro (${tipo}):*`,
    `• Título: ${entry.description} (${entry.code})`,
    `• Vencimento: ${formatDateBr(entry.due_date)} | Situação: ${statusLabel}`,
    `• Valor: ${valor}`,
  ].join("\n");
}

function extractApiError(err: unknown, fallback: string): string {
  if (typeof err === "object" && err !== null) {
    const data = (err as { response?: { data?: { detail?: unknown; message?: unknown } } }).response
      ?.data;
    if (typeof data?.detail === "string" && data.detail.trim()) return data.detail;
    if (typeof data?.message === "string" && data.message.trim()) return data.message;
  }
  return fallback;
}

export const ContactFinancialModal: React.FC<ContactFinancialModalProps> = ({
  open,
  workspaceId,
  contactName,
  personId,
  personName,
  canEdit,
  onClose,
  onRequestLinkPerson,
  onInsertIntoChat,
  onNavigateToFinancas,
  onFinancialChanged,
}) => {
  const [activeTab, setActiveTab] = useState<"entries" | "accounts">("entries");
  const [overview, setOverview] = useState<FinancasPersonOverviewData | null>(null);
  const [loading, setLoading] = useState(false);
  const [financasUnavailable, setFinancasUnavailable] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [typeFilter, setTypeFilter] = useState<"all" | "receivable" | "payable">("all");
  const [statusFilter, setStatusFilter] = useState<"all" | "open" | "overdue" | "paid">("all");

  // Novo Título
  const [showNewForm, setShowNewForm] = useState(false);
  const [newType, setNewType] = useState<"receivable" | "payable">("receivable");
  const [newDesc, setNewDesc] = useState("");
  const [newAmount, setNewAmount] = useState("");
  const [newDueDateBr, setNewDueDateBr] = useState(todayBr);
  const [newAccountId, setNewAccountId] = useState("");
  const [newCategoryId, setNewCategoryId] = useState("");
  const [newPaymentMethodId, setNewPaymentMethodId] = useState("");
  const [newSettleNow, setNewSettleNow] = useState(false);
  const [savingNew, setSavingNew] = useState(false);

  // Baixa (Settlement)
  const [settlingEntry, setSettlingEntry] = useState<FinancasPersonEntryItem | null>(null);
  const [settleAccountId, setSettleAccountId] = useState("");
  const [settlePaymentMethodId, setSettlePaymentMethodId] = useState("");
  const [settleDateBr, setSettleDateBr] = useState(todayBr);
  const [settlePrincipal, setSettlePrincipal] = useState("");
  const [settleInterest, setSettleInterest] = useState("0");
  const [settleDiscount, setSettleDiscount] = useState("0");
  const [savingSettle, setSavingSettle] = useState(false);

  const fetchOverview = useCallback(async () => {
    if (!open || !workspaceId || !personId) return;
    setLoading(true);
    setFinancasUnavailable(false);
    setErrorMsg(null);
    try {
      const res = await AXIOS_INSTANCE.get<FinancasPersonOverviewData>(
        `/api/v1/workspaces/${workspaceId}/financas/person/${personId}/overview`
      );
      setOverview(res.data);
    } catch (err) {
      const status = (err as { response?: { status?: number } })?.response?.status;
      if (status === 404) {
        setFinancasUnavailable(true);
        setOverview(null);
      } else {
        setErrorMsg(extractApiError(err, "Erro ao carregar dados financeiros."));
      }
    } finally {
      setLoading(false);
    }
  }, [open, workspaceId, personId]);

  useEffect(() => {
    if (!open) {
      setShowNewForm(false);
      setSettlingEntry(null);
      setErrorMsg(null);
      return;
    }
    setActiveTab("entries");
    if (personId) {
      void fetchOverview();
    } else {
      setOverview(null);
    }
  }, [open, personId, fetchOverview]);

  const accountOptions: SearchableOption[] = useMemo(
    () =>
      (overview?.deps?.accounts || []).map((a) => ({
        value: a.id,
        label: a.name,
      })),
    [overview?.deps?.accounts]
  );

  const categoryOptions: SearchableOption[] = useMemo(() => {
    const targetType = newType === "receivable" ? "income" : "expense";
    return (overview?.deps?.categories || [])
      .filter((c) => c.category_type === targetType)
      .map((c) => ({
        value: c.id,
        label: `${c.code} · ${c.name}`,
      }));
  }, [overview?.deps?.categories, newType]);

  const paymentMethodOptions: SearchableOption[] = useMemo(
    () =>
      (overview?.deps?.payment_methods || []).map((pm) => ({
        value: pm.id,
        label: pm.name,
      })),
    [overview?.deps?.payment_methods]
  );

  const filteredEntries = useMemo(() => {
    const list = overview?.entries || [];
    return list.filter((e) => {
      if (typeFilter !== "all" && e.entry_type !== typeFilter) return false;
      if (statusFilter === "open" && e.status !== "pending" && e.status !== "partial") return false;
      if (statusFilter === "overdue" && !e.is_overdue) return false;
      if (statusFilter === "paid" && e.status !== "paid") return false;
      return true;
    });
  }, [overview?.entries, typeFilter, statusFilter]);

  const handleOpenNewEntry = () => {
    const defaultAcc =
      overview?.deps?.accounts?.find((a) => a.is_default)?.id ||
      overview?.deps?.accounts?.[0]?.id ||
      "";
    setNewType("receivable");
    setNewDesc("");
    setNewAmount("");
    setNewDueDateBr(todayBr());
    setNewAccountId(defaultAcc);
    setNewCategoryId("");
    setNewPaymentMethodId("");
    setNewSettleNow(false);
    setSettlingEntry(null);
    setErrorMsg(null);
    setShowNewForm(true);
  };

  const handleSaveNewEntry = async () => {
    if (!personId) return;
    const numericAmount = Number(String(newAmount).replace(",", "."));
    if (!newDesc.trim() || !numericAmount || numericAmount <= 0) {
      setErrorMsg("Informe descrição e valor maior que zero.");
      return;
    }
    setSavingNew(true);
    setErrorMsg(null);
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${workspaceId}/financas/person/${personId}/entries`,
        {
          entry_type: newType,
          description: newDesc.trim(),
          due_date: brDateToIso(newDueDateBr),
          original_amount: numericAmount,
          account_id: newAccountId || null,
          category_id: newCategoryId || null,
          payment_method_id: newPaymentMethodId || null,
          settle_now: newSettleNow,
        }
      );
      setShowNewForm(false);
      await fetchOverview();
      onFinancialChanged?.();
    } catch (err) {
      setErrorMsg(extractApiError(err, "Erro ao criar título financeiro."));
    } finally {
      setSavingNew(false);
    }
  };

  const handleOpenSettle = (entry: FinancasPersonEntryItem) => {
    const defaultAcc =
      entry.account_id ||
      overview?.deps?.accounts?.find((a) => a.is_default)?.id ||
      overview?.deps?.accounts?.[0]?.id ||
      "";
    setSettlingEntry(entry);
    setSettleAccountId(defaultAcc);
    setSettlePaymentMethodId(entry.payment_method_id || "");
    setSettleDateBr(todayBr());
    setSettlePrincipal(String(entry.balance_amount || entry.original_amount));
    setSettleInterest("0");
    setSettleDiscount("0");
    setShowNewForm(false);
    setErrorMsg(null);
  };

  const handleSaveSettlement = async () => {
    if (!settlingEntry) return;
    const principal = Number(String(settlePrincipal).replace(",", "."));
    const interest = Number(String(settleInterest || "0").replace(",", ".")) || 0;
    const discount = Number(String(settleDiscount || "0").replace(",", ".")) || 0;
    if (!settleAccountId || !principal || principal <= 0) {
      setErrorMsg("Selecione a conta financeira e informe um valor principal maior que zero.");
      return;
    }
    setSavingSettle(true);
    setErrorMsg(null);
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${workspaceId}/financas/entries/${settlingEntry.id}/settlements`,
        {
          account_id: settleAccountId,
          payment_method_id: settlePaymentMethodId || null,
          settlement_date: brDateToIso(settleDateBr),
          principal_amount: principal,
          interest_amount: interest,
          discount_amount: discount,
        }
      );
      setSettlingEntry(null);
      await fetchOverview();
      onFinancialChanged?.();
    } catch (err) {
      setErrorMsg(extractApiError(err, "Erro ao registrar baixa do título."));
    } finally {
      setSavingSettle(false);
    }
  };

  const kpis = overview?.kpis;

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="xl"
      icon={<IconCurrencyDollar size={18} />}
      title="Dados Financeiros"
      subtitle={personName ? `${personName} · ${contactName}` : contactName}
      headerActions={
        personId && overview?.party_id ? (
          <div className="hidden sm:flex items-center gap-1.5">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() =>
                onNavigateToFinancas(
                  `/fin/contas-a-receber?party_id=${encodeURIComponent(overview.party_id!)}`
                )
              }
              className="h-7 px-2 text-[11px] gap-1"
            >
              <IconExternalLink size={12} />
              <span>Receber</span>
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() =>
                onNavigateToFinancas(
                  `/fin/contas-a-pagar?party_id=${encodeURIComponent(overview.party_id!)}`
                )
              }
              className="h-7 px-2 text-[11px] gap-1"
            >
              <IconExternalLink size={12} />
              <span>Pagar</span>
            </Button>
          </div>
        ) : undefined
      }
      subHeader={
        personId ? (
          <div className="flex items-center gap-1 -mb-2.5">
            <button
              type="button"
              data-testid="financial-modal-tab-entries"
              onClick={() => setActiveTab("entries")}
              className={`inline-flex items-center gap-1.5 border-b-2 px-4 py-2 text-xs font-semibold transition-colors cursor-pointer ${
                activeTab === "entries"
                  ? "border-primary text-primary"
                  : "border-transparent text-muted-foreground hover:text-foreground"
              }`}
            >
              <IconReceipt size={15} />
              <span>Títulos (Receber &amp; Pagar)</span>
            </button>

            <button
              type="button"
              data-testid="financial-modal-tab-accounts"
              onClick={() => setActiveTab("accounts")}
              className={`inline-flex items-center gap-1.5 border-b-2 px-4 py-2 text-xs font-semibold transition-colors cursor-pointer ${
                activeTab === "accounts"
                  ? "border-primary text-primary"
                  : "border-transparent text-muted-foreground hover:text-foreground"
              }`}
            >
              <IconQrcode size={15} />
              <span>Chaves PIX &amp; Bancos</span>
            </button>
          </div>
        ) : undefined
      }
      bodyClassName="p-4 sm:p-5 space-y-4 bg-muted/10"
      footer={
        <div className="flex w-full items-center justify-end">
          <Button type="button" variant="outline" size="sm" onClick={onClose}>
            Fechar
          </Button>
        </div>
      }
    >
      {!personId ? (
        <div
          data-testid="financial-modal-unlinked-state"
          className="rounded-xl border border-border bg-card p-6 text-center space-y-3"
        >
          <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-full bg-muted text-muted-foreground">
            <IconUserPlus size={20} />
          </div>
          <div className="space-y-1">
            <h4 className="text-sm font-bold text-foreground">
              Nenhuma Pessoa vinculada a este contato
            </h4>
            <p className="text-xs text-muted-foreground max-w-md mx-auto">
              Para consultar títulos financeiros, cadastrar chaves PIX ou registrar recebimentos,
              vincule este contato a uma Pessoa cadastrada.
            </p>
          </div>
          <div>
            <Button
              type="button"
              size="sm"
              onClick={onRequestLinkPerson}
              data-testid="financial-modal-link-person-btn"
              className="gap-1.5"
            >
              <IconUserPlus size={15} />
              <span>Vincular / Criar Pessoa</span>
            </Button>
          </div>
        </div>
      ) : activeTab === "accounts" ? (
        <PersonFinancialAccountsSection
          workspaceId={workspaceId}
          personId={personId}
          canEdit={canEdit}
          onInsertIntoChat={(txt) => {
            onInsertIntoChat(txt);
            onClose();
          }}
        />
      ) : (
        <div className="space-y-4">
          {errorMsg && (
            <div
              role="alert"
              className="rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive flex items-center justify-between gap-2"
            >
              <span>{errorMsg}</span>
              <button
                type="button"
                onClick={() => setErrorMsg(null)}
                aria-label="Fechar erro"
              >
                <IconX size={13} />
              </button>
            </div>
          )}

          {financasUnavailable ? (
            <div className="rounded-xl border border-border bg-card p-5 text-center space-y-2">
              <IconAlertTriangle size={20} className="mx-auto text-amber-600" />
              <p className="text-xs text-muted-foreground">
                Módulo de Finanças indisponível ou sem títulos vinculados. Você ainda pode gerenciar
                Chaves PIX &amp; Contas Bancárias na aba ao lado.
              </p>
            </div>
          ) : loading && !overview ? (
            <div className="py-8 text-center text-xs text-muted-foreground">
              Carregando resumo financeiro...
            </div>
          ) : (
            <>
              {/* KPIs Resumidos */}
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div className="rounded-xl border border-border bg-card p-3 space-y-1">
                  <div className="text-[11px] font-medium text-muted-foreground">Em Aberto</div>
                  <div className="text-base font-bold font-mono text-foreground">
                    {formatBrl((kpis?.open_receivable || 0) + (kpis?.open_payable || 0))}
                  </div>
                  <div className="text-[11px] text-muted-foreground">
                    Receber: {formatBrl(kpis?.open_receivable)} · Pagar:{" "}
                    {formatBrl(kpis?.open_payable)}
                  </div>
                </div>

                <div className="rounded-xl border border-border bg-card p-3 space-y-1">
                  <div className="text-[11px] font-medium text-muted-foreground">Vencido</div>
                  <div
                    className={`text-base font-bold font-mono ${
                      (kpis?.overdue_count || 0) > 0 ? "text-destructive" : "text-foreground"
                    }`}
                  >
                    {formatBrl(kpis?.overdue_amount)}
                  </div>
                  <div className="text-[11px] text-muted-foreground">
                    {kpis?.overdue_count || 0} título(s) vencido(s)
                  </div>
                </div>

                <div className="rounded-xl border border-border bg-card p-3 space-y-1">
                  <div className="text-[11px] font-medium text-muted-foreground">Quitado</div>
                  <div className="text-base font-bold font-mono text-emerald-600">
                    {formatBrl(kpis?.paid_total)}
                  </div>
                  <div className="text-[11px] text-muted-foreground">
                    {kpis?.total_count || 0} título(s) no histórico
                  </div>
                </div>
              </div>

              {/* Barra de filtros + Novo Título */}
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-1.5">
                  {(
                    [
                      { id: "all", label: "Todos" },
                      { id: "receivable", label: "A Receber" },
                      { id: "payable", label: "A Pagar" },
                    ] as const
                  ).map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => setTypeFilter(item.id)}
                      className={`h-7 px-2.5 rounded-md border text-xs font-medium transition-colors cursor-pointer ${
                        typeFilter === item.id
                          ? "border-primary bg-primary/10 text-primary"
                          : "border-border bg-card text-muted-foreground hover:text-foreground"
                      }`}
                    >
                      {item.label}
                    </button>
                  ))}

                  <span className="h-4 w-px bg-border mx-1" />

                  {(
                    [
                      { id: "all", label: "Situação: Todas" },
                      { id: "open", label: "Em aberto" },
                      { id: "overdue", label: "Vencidos" },
                      { id: "paid", label: "Quitados" },
                    ] as const
                  ).map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => setStatusFilter(item.id)}
                      className={`h-7 px-2.5 rounded-md border text-xs font-medium transition-colors cursor-pointer ${
                        statusFilter === item.id
                          ? "border-primary bg-primary/10 text-primary"
                          : "border-border bg-card text-muted-foreground hover:text-foreground"
                      }`}
                    >
                      {item.label}
                    </button>
                  ))}
                </div>

                {canEdit && !showNewForm && (
                  <Button
                    type="button"
                    size="sm"
                    onClick={handleOpenNewEntry}
                    data-testid="financial-modal-new-entry-btn"
                    className="h-8 gap-1 text-xs"
                  >
                    <IconPlus size={14} />
                    <span>Novo</span>
                  </Button>
                )}
              </div>

              {/* Formulário Novo Título */}
              {showNewForm && (
                <div
                  data-testid="financial-modal-new-entry-form"
                  className="rounded-xl border border-border bg-card p-4 space-y-3"
                >
                  <div className="flex items-center justify-between border-b border-border pb-2">
                    <span className="text-xs font-bold text-foreground">
                      Novo Título Financeiro
                    </span>
                    <button
                      type="button"
                      onClick={() => setShowNewForm(false)}
                      className="text-muted-foreground hover:text-foreground"
                      aria-label="Cancelar novo título"
                    >
                      <IconX size={14} />
                    </button>
                  </div>

                  <div className="flex items-center gap-2">
                    <Button
                      type="button"
                      size="sm"
                      variant={newType === "receivable" ? "default" : "outline"}
                      onClick={() => {
                        setNewType("receivable");
                        setNewCategoryId("");
                      }}
                      className="h-7 text-xs gap-1"
                    >
                      <IconArrowDownLeft size={13} />
                      <span>A Receber</span>
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant={newType === "payable" ? "default" : "outline"}
                      onClick={() => {
                        setNewType("payable");
                        setNewCategoryId("");
                      }}
                      className="h-7 text-xs gap-1"
                    >
                      <IconArrowUpRight size={13} />
                      <span>A Pagar</span>
                    </Button>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                    <div className="sm:col-span-2">
                      <label className="block text-xs font-normal text-muted-foreground mb-1">
                        Descrição
                      </label>
                      <ClearableInput
                        value={newDesc}
                        onChange={(e) => setNewDesc(e.target.value)}
                        onClear={() => setNewDesc("")}
                        placeholder="Ex: Mensalidade, Serviço avulso..."
                      />
                    </div>

                    <div>
                      <label className="block text-xs font-normal text-muted-foreground mb-1">
                        Valor (R$)
                      </label>
                      <ClearableInput
                        type="number"
                        step="0.01"
                        value={newAmount}
                        onChange={(e) => setNewAmount(e.target.value)}
                        onClear={() => setNewAmount("")}
                        placeholder="0,00"
                      />
                    </div>

                    <div>
                      <label className="block text-xs font-normal text-muted-foreground mb-1">
                        Vencimento
                      </label>
                      <MaskedInput
                        mask="date"
                        value={newDueDateBr}
                        onValueChange={(val) => setNewDueDateBr(val)}
                      />
                    </div>

                    <div>
                      <label className="block text-xs font-normal text-muted-foreground mb-1">
                        Conta / Carteira
                      </label>
                      <SearchableSelect
                        options={accountOptions}
                        value={newAccountId}
                        onChange={(val) => setNewAccountId(val)}
                        placeholder="Selecione a conta..."
                      />
                    </div>

                    <div>
                      <label className="block text-xs font-normal text-muted-foreground mb-1">
                        Categoria
                      </label>
                      <SearchableSelect
                        options={categoryOptions}
                        value={newCategoryId}
                        onChange={(val) => setNewCategoryId(val)}
                        placeholder="Opcional..."
                      />
                    </div>

                    <div>
                      <label className="block text-xs font-normal text-muted-foreground mb-1">
                        Forma de Pagamento
                      </label>
                      <SearchableSelect
                        options={paymentMethodOptions}
                        value={newPaymentMethodId}
                        onChange={(val) => setNewPaymentMethodId(val)}
                        placeholder="Opcional..."
                      />
                    </div>

                    <div className="sm:col-span-2 flex items-end pb-1">
                      <Switch
                        checked={newSettleNow}
                        onCheckedChange={setNewSettleNow}
                        label="Baixar agora (liquidar automaticamente)"
                      />
                    </div>
                  </div>

                  <div className="flex items-center justify-end gap-2 pt-2 border-t border-border">
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => setShowNewForm(false)}
                    >
                      Cancelar
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      disabled={savingNew}
                      onClick={() => void handleSaveNewEntry()}
                      data-testid="financial-modal-save-entry-btn"
                    >
                      <IconCheck size={14} className="mr-1" />
                      {savingNew ? "Salvando..." : "Salvar"}
                    </Button>
                  </div>
                </div>
              )}

              {/* Formulário Registrar Baixa */}
              {settlingEntry && (
                <div
                  data-testid="financial-modal-settle-form"
                  className="rounded-xl border border-primary/40 bg-card p-4 space-y-3"
                >
                  <div className="flex items-center justify-between border-b border-border pb-2">
                    <span className="text-xs font-bold text-foreground">
                      Registrar Baixa — {settlingEntry.description} ({settlingEntry.code})
                    </span>
                    <button
                      type="button"
                      onClick={() => setSettlingEntry(null)}
                      className="text-muted-foreground hover:text-foreground"
                      aria-label="Cancelar baixa"
                    >
                      <IconX size={14} />
                    </button>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                    <div>
                      <label className="block text-xs font-normal text-muted-foreground mb-1">
                        Conta Financeira
                      </label>
                      <SearchableSelect
                        options={accountOptions}
                        value={settleAccountId}
                        onChange={(val) => setSettleAccountId(val)}
                        placeholder="Selecione..."
                      />
                    </div>

                    <div>
                      <label className="block text-xs font-normal text-muted-foreground mb-1">
                        Data da Baixa
                      </label>
                      <MaskedInput
                        mask="date"
                        value={settleDateBr}
                        onValueChange={(val) => setSettleDateBr(val)}
                      />
                    </div>

                    <div>
                      <label className="block text-xs font-normal text-muted-foreground mb-1">
                        Valor Principal (R$)
                      </label>
                      <ClearableInput
                        type="number"
                        step="0.01"
                        value={settlePrincipal}
                        onChange={(e) => setSettlePrincipal(e.target.value)}
                        onClear={() => setSettlePrincipal("")}
                      />
                    </div>

                    <div>
                      <label className="block text-xs font-normal text-muted-foreground mb-1">
                        Juros / Multa (R$)
                      </label>
                      <ClearableInput
                        type="number"
                        step="0.01"
                        value={settleInterest}
                        onChange={(e) => setSettleInterest(e.target.value)}
                        onClear={() => setSettleInterest("0")}
                      />
                    </div>

                    <div>
                      <label className="block text-xs font-normal text-muted-foreground mb-1">
                        Desconto (R$)
                      </label>
                      <ClearableInput
                        type="number"
                        step="0.01"
                        value={settleDiscount}
                        onChange={(e) => setSettleDiscount(e.target.value)}
                        onClear={() => setSettleDiscount("0")}
                      />
                    </div>

                    <div>
                      <label className="block text-xs font-normal text-muted-foreground mb-1">
                        Forma de Pagamento
                      </label>
                      <SearchableSelect
                        options={paymentMethodOptions}
                        value={settlePaymentMethodId}
                        onChange={(val) => setSettlePaymentMethodId(val)}
                        placeholder="Opcional..."
                      />
                    </div>
                  </div>

                  <div className="flex items-center justify-end gap-2 pt-2 border-t border-border">
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => setSettlingEntry(null)}
                    >
                      Cancelar
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      disabled={savingSettle}
                      onClick={() => void handleSaveSettlement()}
                      data-testid="financial-modal-save-settle-btn"
                    >
                      <IconCheck size={14} className="mr-1" />
                      {savingSettle ? "Salvando..." : "Salvar"}
                    </Button>
                  </div>
                </div>
              )}

              {/* Lista de Títulos */}
              {filteredEntries.length === 0 ? (
                <div className="rounded-xl border border-border bg-card p-6 text-center text-xs text-muted-foreground">
                  Nenhum título encontrado para os filtros selecionados.
                </div>
              ) : (
                <div className="space-y-2">
                  {filteredEntries.map((entry) => {
                    const isPaid = entry.status === "paid";
                    const isOverdue = Boolean(entry.is_overdue);
                    const statusText = isPaid
                      ? "Quitado"
                      : isOverdue
                        ? "Vencido"
                        : entry.status === "partial"
                          ? "Parcial"
                          : "Em aberto";

                    return (
                      <div
                        key={entry.id}
                        data-testid={`financial-entry-row-${entry.id}`}
                        className="rounded-xl border border-border bg-card p-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5"
                      >
                        <div className="min-w-0 space-y-1">
                          <div className="flex items-center gap-2 flex-wrap">
                            {entry.entry_type === "payable" ? (
                              <IconArrowUpRight size={14} className="text-amber-600 shrink-0" />
                            ) : (
                              <IconArrowDownLeft size={14} className="text-emerald-600 shrink-0" />
                            )}
                            <span className="text-xs font-bold text-foreground truncate">
                              {entry.description}
                            </span>
                            <span className="font-mono text-[11px] text-muted-foreground">
                              {entry.code}
                            </span>
                          </div>
                          <div className="flex items-center gap-2 flex-wrap text-[11px] text-muted-foreground">
                            <span>
                              {entry.entry_type === "payable" ? "A Pagar" : "A Receber"}
                            </span>
                            <span>·</span>
                            <span>Venc.: {formatDateBr(entry.due_date)}</span>
                            <span>·</span>
                            <span
                              className={
                                isPaid
                                  ? "font-semibold text-emerald-600"
                                  : isOverdue
                                    ? "font-semibold text-destructive"
                                    : "font-semibold text-foreground"
                              }
                            >
                              {statusText}
                            </span>
                          </div>
                        </div>

                        <div className="flex items-center gap-2 shrink-0 flex-wrap justify-end">
                          <div className="text-right mr-1">
                            <div className="font-mono text-xs font-bold text-foreground">
                              {isPaid
                                ? formatBrl(entry.original_amount)
                                : formatBrl(entry.balance_amount)}
                            </div>
                            {!isPaid && entry.paid_amount > 0 && (
                              <div className="font-mono text-[10px] text-muted-foreground">
                                Orig: {formatBrl(entry.original_amount)}
                              </div>
                            )}
                          </div>

                          {canEdit && !isPaid && (
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              onClick={() => handleOpenSettle(entry)}
                              data-testid={`financial-entry-settle-btn-${entry.id}`}
                              className="h-7 px-2 text-xs gap-1"
                            >
                              <IconCheck size={13} />
                              <span>Baixar</span>
                            </Button>
                          )}

                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            onClick={() => {
                              onInsertIntoChat(formatEntryForChat(entry));
                              onClose();
                            }}
                            data-testid={`financial-entry-insert-btn-${entry.id}`}
                            className="h-7 px-2 text-xs gap-1 text-primary border-primary/30 hover:bg-primary/10"
                          >
                            <IconSend size={13} />
                            <span>Inserir no chat</span>
                          </Button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </>
          )}
        </div>
      )}
    </Modal>
  );
};
