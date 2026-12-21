import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconAlertTriangle,
  IconArrowDown,
  IconArrowUp,
  IconCalendar,
  IconCheck,
  IconChevronLeft,
  IconChevronRight,
  IconCurrencyDollar,
  IconExternalLink,
  IconPaperclip,
  IconPlus,
  IconRefresh,
  IconScale,
  IconX,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { KpiCard, KpiGrid } from "@/components/ui/kpi-card";
import { MaskedInput } from "@/components/ui/masked-input";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import { EntityAttachments } from "@/features/storage/EntityAttachments";

export interface PersonStatementEntryItem {
  id: string;
  code: string;
  entry_type: "receivable" | "payable" | string;
  description: string;
  document_number?: string | null;
  competence_date?: string | null;
  due_date: string;
  original_amount: number;
  paid_amount: number;
  balance_amount: number;
  status: "pending" | "partial" | "paid" | "cancelled" | string;
  is_overdue?: boolean;
  is_due_today?: boolean;
  category_id?: string | null;
  category_name?: string | null;
  cost_center_id?: string | null;
  cost_center_name?: string | null;
  account_id?: string | null;
  account_name?: string | null;
  payment_method_id?: string | null;
  payment_method_name?: string | null;
  recurrence_type?: string | null;
  installment_number?: number | null;
  installment_total?: number | null;
  last_settlement_date?: string | null;
  observations?: string | null;
}

export interface PersonStatementDeps {
  accounts?: Array<{ id: string; name: string; is_default?: boolean }>;
  categories?: Array<{
    id: string;
    code?: string;
    name: string;
    full_path?: string;
    parent_name?: string | null;
    category_type?: string;
    has_children?: boolean;
    can_receive_entries?: boolean;
  }>;
  cost_centers?: Array<{ id: string; code?: string; name: string }>;
  payment_methods?: Array<{ id: string; name: string }>;
}

export interface PersonStatementOverviewData {
  person_id: string;
  party_id: string | null;
  party_name: string | null;
  kpis: {
    open_receivable: number;
    open_payable: number;
    overdue_count: number;
    overdue_amount: number;
    paid_total: number;
    total_count: number;
  };
  entries: PersonStatementEntryItem[];
  deps: PersonStatementDeps;
}

export interface PersonFinancialStatementSectionProps {
  workspaceId: string;
  personId: string;
  personName?: string;
  canEdit?: boolean;
  onNavigateToFinancas?: (path: string) => void;
  onSubModalOpenChange?: (open: boolean) => void;
  onChanged?: () => void;
}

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

const INSTALLMENT_VALUE_MODE_OPTIONS: SearchableOption[] = [
  { value: "repeat", label: "Repetir valor em cada parcela" },
  { value: "divide", label: "Dividir valor total entre parcelas" },
];

function currentMonthPeriod(): string {
  return new Date().toISOString().slice(0, 7);
}

function todayIso(): string {
  return new Date().toISOString().slice(0, 10);
}

function formatDateBr(iso?: string | null): string {
  if (!iso) return "—";
  const parts = String(iso).slice(0, 10).split("-");
  if (parts.length !== 3) return String(iso);
  return `${parts[2]}/${parts[1]}/${parts[0]}`;
}

function todayBr(): string {
  return formatDateBr(todayIso());
}

function brDateToIso(br: string): string {
  const parts = String(br || "").trim().split("/");
  if (parts.length === 3 && parts[2].length === 4) {
    return `${parts[2]}-${parts[1].padStart(2, "0")}-${parts[0].padStart(2, "0")}`;
  }
  return todayIso();
}

function formatBrl(val: number | undefined | null): string {
  const n = typeof val === "number" && !Number.isNaN(val) ? val : 0;
  return `R$ ${n.toLocaleString("pt-BR", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function formatNumberToCurrencyInput(val: number | undefined | null): string {
  const n = typeof val === "number" && !Number.isNaN(val) ? val : 0;
  return `R$ ${n.toLocaleString("pt-BR", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function parseBrlCurrency(raw: string): number {
  const clean = String(raw || "")
    .replace(/R\$/gi, "")
    .trim();
  if (!clean) return 0;
  if (clean.includes(",")) {
    return parseFloat(clean.replace(/\./g, "").replace(",", ".")) || 0;
  }
  return parseFloat(clean) || 0;
}

function formatPeriodLabel(period: string): string {
  if (period === "all") return "Todo o período";
  const match = period.match(/^(\d{4})-(\d{2})$/);
  if (!match) return period;
  const year = Number(match[1]);
  const monthIdx = Number(match[2]) - 1;
  return `${MONTH_NAMES[monthIdx] || match[2]} de ${year}`;
}

function shiftMonthPeriod(period: string, delta: number): string {
  const base = period.match(/^(\d{4})-(\d{2})$/)
    ? new Date(Number(period.slice(0, 4)), Number(period.slice(5, 7)) - 1, 1)
    : new Date();
  base.setDate(1);
  base.setMonth(base.getMonth() + delta);
  const yyyy = base.getFullYear();
  const mm = String(base.getMonth() + 1).padStart(2, "0");
  return `${yyyy}-${mm}`;
}

function isEntryOverdue(entry: PersonStatementEntryItem, refTodayIso: string): boolean {
  if (typeof entry.is_overdue === "boolean") return entry.is_overdue;
  return (
    (entry.status === "pending" || entry.status === "partial") &&
    Boolean(entry.due_date) &&
    entry.due_date.slice(0, 10) < refTodayIso
  );
}

function getStatusInfo(
  entry: PersonStatementEntryItem,
  refTodayIso: string
): { label: string; className: string } {
  if (entry.status === "paid") {
    return { label: "Quitado", className: "text-emerald-600 dark:text-emerald-400 font-medium" };
  }
  if (isEntryOverdue(entry, refTodayIso)) {
    return { label: "Vencido", className: "text-rose-600 dark:text-rose-400 font-semibold" };
  }
  if (entry.is_due_today) {
    return { label: "Vence hoje", className: "text-amber-600 dark:text-amber-400 font-semibold" };
  }
  if (entry.status === "partial") {
    return { label: "Parcial", className: "text-sky-600 dark:text-sky-400 font-medium" };
  }
  return { label: "Em aberto", className: "text-muted-foreground" };
}

function extractApiError(err: unknown, fallback: string): string {
  if (typeof err === "object" && err !== null) {
    const data = (err as { response?: { data?: { detail?: unknown; message?: unknown } } })
      .response?.data;
    if (typeof data?.detail === "string" && data.detail.trim()) return data.detail;
    if (typeof data?.message === "string" && data.message.trim()) return data.message;
  }
  return fallback;
}

export const PersonFinancialStatementSection: React.FC<
  PersonFinancialStatementSectionProps
> = ({
  workspaceId,
  personId,
  personName,
  canEdit = true,
  onNavigateToFinancas,
  onSubModalOpenChange,
  onChanged,
}) => {
  const [overview, setOverview] = useState<PersonStatementOverviewData | null>(null);
  const [loading, setLoading] = useState(false);
  const [unavailable, setUnavailable] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ type: "success" | "error"; text: string } | null>(
    null
  );

  // Período e filtros
  const [period, setPeriod] = useState<string>(() => currentMonthPeriod());
  const [typeFilter, setTypeFilter] = useState<"all" | "receivable" | "payable">("all");
  const [statusFilter, setStatusFilter] = useState<"all" | "open" | "overdue" | "paid">("all");
  const [searchQuery, setSearchQuery] = useState("");

  // Sub-modal: Novo Lançamento completo
  const [newModalOpen, setNewModalOpen] = useState(false);
  const [newType, setNewType] = useState<"receivable" | "payable">("receivable");
  const [newDesc, setNewDesc] = useState("");
  const [newDoc, setNewDoc] = useState("");
  const [newAmount, setNewAmount] = useState("");
  const [newDueDateBr, setNewDueDateBr] = useState(() => todayBr());
  const [newCompetenceDateBr, setNewCompetenceDateBr] = useState(() => todayBr());
  const [newAccountId, setNewAccountId] = useState("");
  const [newCategoryId, setNewCategoryId] = useState("");
  const [newCostCenterId, setNewCostCenterId] = useState("");
  const [newPaymentMethodId, setNewPaymentMethodId] = useState("");
  const [newRecurrenceType, setNewRecurrenceType] = useState<"single" | "installment" | "recurring">(
    "single"
  );
  const [newRecurrenceFreq, setNewRecurrenceFreq] = useState("monthly");
  const [newInstallmentTotal, setNewInstallmentTotal] = useState("2");
  const [newInstallmentValueMode, setNewInstallmentValueMode] = useState<"repeat" | "divide">(
    "repeat"
  );
  const [newObservations, setNewObservations] = useState("");
  const [newSettleNow, setNewSettleNow] = useState(false);
  const [newSettlementDateBr, setNewSettlementDateBr] = useState(() => todayBr());
  const [savingNew, setSavingNew] = useState(false);
  const [newError, setNewError] = useState<string | null>(null);

  // Sub-modal: Registrar Baixa
  const [settleEntry, setSettleEntry] = useState<PersonStatementEntryItem | null>(null);
  const [settleAccountId, setSettleAccountId] = useState("");
  const [settlePaymentMethodId, setSettlePaymentMethodId] = useState("");
  const [settleDateBr, setSettleDateBr] = useState(() => todayBr());
  const [settlePrincipal, setSettlePrincipal] = useState("");
  const [settleInterest, setSettleInterest] = useState("");
  const [settleDiscount, setSettleDiscount] = useState("");
  const [settleFee, setSettleFee] = useState("");
  const [settleObservations, setSettleObservations] = useState("");
  const [savingSettle, setSavingSettle] = useState(false);
  const [settleError, setSettleError] = useState<string | null>(null);

  // Sub-modal: Anexos
  const [attachmentsEntry, setAttachmentsEntry] = useState<PersonStatementEntryItem | null>(null);

  const anySubModalOpen = newModalOpen || Boolean(settleEntry) || Boolean(attachmentsEntry);

  useEffect(() => {
    onSubModalOpenChange?.(anySubModalOpen);
  }, [anySubModalOpen, onSubModalOpenChange]);

  useEffect(() => {
    return () => {
      onSubModalOpenChange?.(false);
    };
  }, [onSubModalOpenChange]);

  const fetchOverview = useCallback(async () => {
    if (!workspaceId || !personId) return;
    setLoading(true);
    setUnavailable(false);
    setErrorMsg(null);
    try {
      const res = await AXIOS_INSTANCE.get<PersonStatementOverviewData>(
        `/api/v1/workspaces/${workspaceId}/financas/person/${personId}/overview`
      );
      setOverview(res.data);
    } catch (err) {
      const status = (err as { response?: { status?: number } })?.response?.status;
      if (status === 404) {
        setUnavailable(true);
        setOverview(null);
      } else {
        setErrorMsg(extractApiError(err, "Erro ao carregar extrato financeiro da pessoa."));
      }
    } finally {
      setLoading(false);
    }
  }, [workspaceId, personId]);

  useEffect(() => {
    void fetchOverview();
  }, [fetchOverview]);

  const refTodayIso = useMemo(() => todayIso(), []);

  // Todos os lançamentos ativos (exclui cancelados defensivamente)
  const activeEntries = useMemo(
    () => (overview?.entries || []).filter((e) => e.status !== "cancelled"),
    [overview?.entries]
  );

  // Recorte do período selecionado (usado pelos KPIs e base da tabela)
  const periodEntries = useMemo(() => {
    if (period === "all") return activeEntries;
    return activeEntries.filter((e) => String(e.due_date || "").slice(0, 7) === period);
  }, [activeEntries, period]);

  // KPIs recalculados conforme o período selecionado
  const periodKpis = useMemo(() => {
    let openReceivable = 0;
    let openPayable = 0;
    let overdueCount = 0;
    let overdueAmount = 0;
    let paidTotal = 0;
    let totalReceivable = 0;
    let totalPayable = 0;

    for (const entry of periodEntries) {
      const orig = Number(entry.original_amount || 0);
      const paid = Number(entry.paid_amount || 0);
      const bal = Number(entry.balance_amount || 0);
      const isRec = entry.entry_type === "receivable";

      if (isRec) totalReceivable += orig;
      else totalPayable += orig;

      paidTotal += paid;

      if (entry.status === "pending" || entry.status === "partial") {
        if (isRec) openReceivable += bal;
        else openPayable += bal;
        if (isEntryOverdue(entry, refTodayIso)) {
          overdueCount += 1;
          overdueAmount += bal;
        }
      }
    }

    return {
      openTotal: openReceivable + openPayable,
      openReceivable,
      openPayable,
      overdueCount,
      overdueAmount,
      paidTotal,
      totalReceivable,
      totalPayable,
      periodBalance: totalReceivable - totalPayable,
      count: periodEntries.length,
    };
  }, [periodEntries, refTodayIso]);

  // Aplicação de filtros de Tipo, Situação e busca textual
  const filteredEntries = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return periodEntries.filter((entry) => {
      if (typeFilter !== "all" && entry.entry_type !== typeFilter) return false;
      if (statusFilter === "open" && entry.status !== "pending" && entry.status !== "partial") {
        return false;
      }
      if (statusFilter === "overdue" && !isEntryOverdue(entry, refTodayIso)) return false;
      if (statusFilter === "paid" && entry.status !== "paid") return false;
      if (q) {
        const hay = [
          entry.description,
          entry.code,
          entry.document_number,
          entry.category_name,
          entry.cost_center_name,
          entry.account_name,
        ]
          .filter(Boolean)
          .join(" ")
          .toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [periodEntries, typeFilter, statusFilter, searchQuery, refTodayIso]);

  // Opções para os selects
  const accountOptions: SearchableOption[] = useMemo(
    () =>
      (overview?.deps?.accounts || []).map((a) => ({
        value: String(a.id),
        label: a.name,
      })),
    [overview?.deps?.accounts]
  );

  const categoryOptions: SearchableOption[] = useMemo(() => {
    const targetType = newType === "receivable" ? "income" : "expense";
    return [
      { value: "", label: "Sem categoria" },
      ...(overview?.deps?.categories || [])
        .filter(
          (c) =>
            c.can_receive_entries !== false &&
            !c.has_children &&
            (!c.category_type || c.category_type === targetType)
        )
        .map((c) => ({
          value: String(c.id),
          label: `${c.code ? `${c.code} · ` : ""}${c.name}${c.parent_name ? ` (${c.parent_name})` : ""}`,
          subtitle: c.full_path || undefined,
        })),
    ];
  }, [overview?.deps?.categories, newType]);

  const costCenterOptions: SearchableOption[] = useMemo(
    () => [
      { value: "", label: "Sem centro de custo" },
      ...(overview?.deps?.cost_centers || []).map((cc) => ({
        value: String(cc.id),
        label: `${cc.code ? `${cc.code} · ` : ""}${cc.name}`,
      })),
    ],
    [overview?.deps?.cost_centers]
  );

  const paymentMethodOptions: SearchableOption[] = useMemo(
    () => [
      { value: "", label: "Sem forma definida" },
      ...(overview?.deps?.payment_methods || []).map((pm) => ({
        value: String(pm.id),
        label: pm.name,
      })),
    ],
    [overview?.deps?.payment_methods]
  );

  const openFinancasPath = useMemo(() => {
    if (!overview?.party_id) return null;
    const params = new URLSearchParams();
    params.set("party_id", overview.party_id);
    params.set("period", period);
    return `/fin/lancamentos?${params.toString()}`;
  }, [overview?.party_id, period]);

  const handleOpenNewModal = () => {
    const defaultAcc =
      overview?.deps?.accounts?.find((a) => a.is_default)?.id ||
      overview?.deps?.accounts?.[0]?.id ||
      "";
    setNewType("receivable");
    setNewDesc("");
    setNewDoc("");
    setNewAmount("");
    setNewDueDateBr(todayBr());
    setNewCompetenceDateBr(todayBr());
    setNewAccountId(defaultAcc ? String(defaultAcc) : "");
    setNewCategoryId("");
    setNewCostCenterId("");
    setNewPaymentMethodId("");
    setNewRecurrenceType("single");
    setNewRecurrenceFreq("monthly");
    setNewInstallmentTotal("2");
    setNewInstallmentValueMode("repeat");
    setNewObservations("");
    setNewSettleNow(false);
    setNewSettlementDateBr(todayBr());
    setNewError(null);
    setFeedback(null);
    setNewModalOpen(true);
  };

  const handleSaveNewEntry = async () => {
    const numericAmount = parseBrlCurrency(newAmount);
    if (!newDesc.trim()) {
      setNewError("Informe a descrição do lançamento.");
      return;
    }
    if (!numericAmount || numericAmount <= 0) {
      setNewError("Informe um valor maior que zero.");
      return;
    }
    const totalInstallments =
      newRecurrenceType === "single"
        ? 1
        : Math.max(2, Math.min(60, parseInt(newInstallmentTotal, 10) || 2));

    setSavingNew(true);
    setNewError(null);
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${workspaceId}/financas/person/${personId}/entries`,
        {
          entry_type: newType,
          description: newDesc.trim(),
          document_number: newDoc.trim() || null,
          original_amount: numericAmount,
          due_date: brDateToIso(newDueDateBr),
          competence_date: brDateToIso(newCompetenceDateBr),
          account_id: newAccountId || null,
          category_id: newCategoryId || null,
          cost_center_id: newCostCenterId || null,
          payment_method_id: newPaymentMethodId || null,
          recurrence_type: newRecurrenceType,
          recurrence_frequency: newRecurrenceFreq,
          installment_total: totalInstallments,
          installment_value_mode:
            newRecurrenceType === "installment" ? newInstallmentValueMode : "repeat",
          observations: newObservations.trim() || null,
          settle_now: newSettleNow,
          settlement_date: newSettleNow ? brDateToIso(newSettlementDateBr) : null,
        }
      );
      setNewModalOpen(false);
      setFeedback({ type: "success", text: "Lançamento financeiro criado com sucesso." });
      await fetchOverview();
      onChanged?.();
    } catch (err) {
      setNewError(extractApiError(err, "Erro ao criar lançamento financeiro."));
    } finally {
      setSavingNew(false);
    }
  };

  const handleOpenSettle = (entry: PersonStatementEntryItem) => {
    const defaultAcc =
      entry.account_id ||
      overview?.deps?.accounts?.find((a) => a.is_default)?.id ||
      overview?.deps?.accounts?.[0]?.id ||
      "";
    setSettleEntry(entry);
    setSettleAccountId(defaultAcc ? String(defaultAcc) : "");
    setSettlePaymentMethodId(entry.payment_method_id ? String(entry.payment_method_id) : "");
    setSettleDateBr(todayBr());
    setSettlePrincipal(
      formatNumberToCurrencyInput(entry.balance_amount || entry.original_amount)
    );
    setSettleInterest("");
    setSettleDiscount("");
    setSettleFee("");
    setSettleObservations("");
    setSettleError(null);
    setFeedback(null);
  };

  const handleSaveSettlement = async () => {
    if (!settleEntry) return;
    const principal = parseBrlCurrency(settlePrincipal);
    const interest = parseBrlCurrency(settleInterest);
    const discount = parseBrlCurrency(settleDiscount);
    const fee = parseBrlCurrency(settleFee);

    if (!settleAccountId) {
      setSettleError("Selecione a conta financeira para a baixa.");
      return;
    }
    if (!principal || principal <= 0) {
      setSettleError("Informe um valor principal maior que zero.");
      return;
    }

    setSavingSettle(true);
    setSettleError(null);
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${workspaceId}/financas/entries/${settleEntry.id}/settlements`,
        {
          account_id: settleAccountId,
          payment_method_id: settlePaymentMethodId || null,
          settlement_date: brDateToIso(settleDateBr),
          principal_amount: principal,
          interest_amount: interest,
          discount_amount: discount,
          fee_amount: fee,
          observations: settleObservations.trim() || null,
        }
      );
      setSettleEntry(null);
      setFeedback({ type: "success", text: "Baixa registrada com sucesso." });
      await fetchOverview();
      onChanged?.();
    } catch (err) {
      setSettleError(extractApiError(err, "Erro ao registrar baixa do lançamento."));
    } finally {
      setSavingSettle(false);
    }
  };

  return (
    <div className="space-y-4" data-testid="person-financial-statement-section">
      {/* Cabeçalho da seção */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-card px-4 py-3">
        <div>
          <h4 className="text-sm font-bold text-foreground">Extrato Financeiro</h4>
          <p className="text-xs text-muted-foreground">
            {personName
              ? `Lançamentos ativos (A Receber e A Pagar) vinculados a ${personName}.`
              : "Lançamentos ativos (A Receber e A Pagar) vinculados a esta pessoa."}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {openFinancasPath && onNavigateToFinancas && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => onNavigateToFinancas(openFinancasPath)}
              data-testid="statement-open-financas-btn"
              className="h-8 gap-1.5 text-xs"
            >
              <IconExternalLink size={14} />
              <span>Abrir no Finanças</span>
            </Button>
          )}
          {canEdit && (
            <Button
              type="button"
              size="sm"
              onClick={handleOpenNewModal}
              disabled={unavailable}
              data-testid="statement-new-entry-btn"
              className="h-8 gap-1.5 text-xs"
            >
              <IconPlus size={14} />
              <span>Novo Lançamento</span>
            </Button>
          )}
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => void fetchOverview()}
            disabled={loading}
            aria-label="Atualizar extrato"
            className="h-8 px-2.5 text-xs"
          >
            <IconRefresh size={14} className={loading ? "animate-spin" : ""} />
          </Button>
        </div>
      </div>

      {feedback && (
        <div
          role={feedback.type === "error" ? "alert" : "status"}
          className={`flex items-center justify-between gap-2 rounded-lg border px-3 py-2 text-xs ${
            feedback.type === "success"
              ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
              : "border-destructive/40 bg-destructive/10 text-destructive"
          }`}
        >
          <span>{feedback.text}</span>
          <button
            type="button"
            onClick={() => setFeedback(null)}
            aria-label="Fechar aviso"
            className="opacity-70 hover:opacity-100"
          >
            <IconX size={13} />
          </button>
        </div>
      )}

      {errorMsg && (
        <div
          role="alert"
          className="rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive"
        >
          {errorMsg}
        </div>
      )}

      {unavailable ? (
        <div className="rounded-xl border border-border bg-card p-6 text-center space-y-2">
          <IconAlertTriangle size={22} className="mx-auto text-amber-600" />
          <p className="text-xs text-muted-foreground">
            O módulo de Finanças não está disponível neste workspace. Você ainda pode gerenciar
            Chaves PIX e Contas Bancárias no menu <strong>Contas &amp; PIX</strong>.
          </p>
        </div>
      ) : (
        <>
          {/* KPIs recalculados pelo período selecionado */}
          <KpiGrid cols={4}>
            <KpiCard
              label="Em Aberto"
              value={<span className="font-mono">{formatBrl(periodKpis.openTotal)}</span>}
              subtitle={`Receber: ${formatBrl(periodKpis.openReceivable)} · Pagar: ${formatBrl(periodKpis.openPayable)}`}
              icon={<IconCurrencyDollar size={18} />}
              variant="default"
            />
            <KpiCard
              label="Vencido"
              value={
                <span
                  className={`font-mono ${
                    periodKpis.overdueCount > 0 ? "text-rose-600 dark:text-rose-400" : ""
                  }`}
                >
                  {formatBrl(periodKpis.overdueAmount)}
                </span>
              }
              subtitle={`${periodKpis.overdueCount} título(s) vencido(s)`}
              icon={<IconAlertTriangle size={18} />}
              variant={periodKpis.overdueCount > 0 ? "danger" : "default"}
            />
            <KpiCard
              label="Quitado"
              value={
                <span className="font-mono text-emerald-600 dark:text-emerald-400">
                  {formatBrl(periodKpis.paidTotal)}
                </span>
              }
              subtitle={`${periodKpis.count} lançamento(s) no período`}
              icon={<IconCheck size={18} />}
              variant="success"
            />
            <KpiCard
              label="Saldo do Período"
              value={
                <span
                  className={`font-mono ${
                    periodKpis.periodBalance >= 0
                      ? "text-sky-600 dark:text-sky-400"
                      : "text-rose-600 dark:text-rose-400"
                  }`}
                >
                  {formatBrl(periodKpis.periodBalance)}
                </span>
              }
              subtitle={`Receber: ${formatBrl(periodKpis.totalReceivable)} · Pagar: ${formatBrl(periodKpis.totalPayable)}`}
              icon={<IconScale size={18} />}
              variant={periodKpis.periodBalance >= 0 ? "info" : "danger"}
            />
          </KpiGrid>

          {/* Barra de Período + Filtros + Tabela */}
          <DataTableCard>
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-4 py-2.5">
              {/* Navegador de período */}
              <div className="flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setPeriod((p) => shiftMonthPeriod(p, -1))}
                  aria-label="Mês anterior"
                  className="flex h-7 w-7 items-center justify-center rounded border border-border bg-background text-muted-foreground hover:bg-muted hover:text-foreground"
                >
                  <IconChevronLeft size={15} />
                </button>
                <button
                  type="button"
                  data-testid="statement-period-label"
                  onClick={() =>
                    setPeriod((p) => (p === "all" ? currentMonthPeriod() : "all"))
                  }
                  title="Alternar entre mês selecionado e todo o período"
                  className="min-w-[140px] rounded px-2.5 py-1 text-center text-xs font-semibold text-primary hover:bg-muted"
                >
                  {formatPeriodLabel(period)}
                </button>
                <button
                  type="button"
                  onClick={() => setPeriod((p) => shiftMonthPeriod(p, 1))}
                  aria-label="Próximo mês"
                  className="flex h-7 w-7 items-center justify-center rounded border border-border bg-background text-muted-foreground hover:bg-muted hover:text-foreground"
                >
                  <IconChevronRight size={15} />
                </button>
                <Button
                  type="button"
                  variant={period === "all" ? "default" : "outline"}
                  size="sm"
                  data-testid="statement-period-all-toggle"
                  onClick={() =>
                    setPeriod((p) => (p === "all" ? currentMonthPeriod() : "all"))
                  }
                  className="h-7 px-2.5 text-[11px]"
                >
                  {period === "all" ? "Mês atual" : "Todo o período"}
                </Button>
              </div>

              {/* Busca textual */}
              <div className="w-full sm:w-64">
                <ClearableInput
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  onClear={() => setSearchQuery("")}
                  placeholder="Buscar descrição, código, doc..."
                />
              </div>
            </div>

            {/* Filtros de Tipo e Situação */}
            <div className="flex flex-wrap items-center gap-2 border-b border-border bg-muted/20 px-4 py-2">
              <div className="flex flex-wrap items-center gap-1">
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
                    className={`h-7 rounded-md border px-2.5 text-xs font-medium transition-colors ${
                      typeFilter === item.id
                        ? "border-primary bg-primary/10 text-primary"
                        : "border-border bg-card text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    {item.label}
                  </button>
                ))}
              </div>

              <span className="hidden sm:inline-block h-4 w-px bg-border" />

              <div className="flex flex-wrap items-center gap-1">
                {(
                  [
                    { id: "all", label: "Todas" },
                    { id: "open", label: "Em aberto" },
                    { id: "overdue", label: "Vencidos" },
                    { id: "paid", label: "Quitados" },
                  ] as const
                ).map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => setStatusFilter(item.id)}
                    className={`h-7 rounded-md border px-2.5 text-xs font-medium transition-colors ${
                      statusFilter === item.id
                        ? "border-primary bg-primary/10 text-primary"
                        : "border-border bg-card text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    {item.label}
                  </button>
                ))}
              </div>
            </div>

            {/* Tabela */}
            {loading && !overview ? (
              <div className="flex items-center justify-center gap-2 py-10 text-xs text-muted-foreground">
                <IconRefresh size={15} className="animate-spin" />
                <span>Carregando extrato financeiro...</span>
              </div>
            ) : filteredEntries.length === 0 ? (
              <EmptyState
                icon={<IconCalendar className="h-5 w-5" />}
                title="Nenhum lançamento encontrado"
                description={
                  period !== "all" && activeEntries.length > 0
                    ? "Não há lançamentos no mês selecionado. Clique em \"Todo o período\" para consultar o histórico completo."
                    : "Ajuste os filtros acima ou clique em \"+ Novo Lançamento\" para registrar um título para esta pessoa."
                }
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border bg-muted/30 text-[11px] uppercase tracking-wider text-muted-foreground">
                    <tr>
                      <th className="px-3 py-2.5 font-semibold whitespace-nowrap">Vencimento</th>
                      <th className="px-3 py-2.5 font-semibold whitespace-nowrap">Código / Doc</th>
                      <th className="px-3 py-2.5 font-semibold">Descrição</th>
                      <th className="px-3 py-2.5 font-semibold whitespace-nowrap">Tipo</th>
                      <th className="px-3 py-2.5 font-semibold whitespace-nowrap">Conta</th>
                      <th className="px-3 py-2.5 font-semibold whitespace-nowrap text-right">
                        Valor
                      </th>
                      <th className="px-3 py-2.5 font-semibold whitespace-nowrap">Situação</th>
                      <th className="px-3 py-2.5 font-semibold whitespace-nowrap text-right">
                        Ações
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/60">
                    {filteredEntries.map((entry) => {
                      const isReceivable = entry.entry_type === "receivable";
                      const st = getStatusInfo(entry, refTodayIso);
                      const canSettle =
                        canEdit && (entry.status === "pending" || entry.status === "partial");
                      const recurrenceText =
                        entry.recurrence_type === "installment" &&
                        (entry.installment_total || 0) > 1
                          ? `${entry.installment_number || 1}/${entry.installment_total}`
                          : entry.recurrence_type === "recurring"
                            ? "Recorrente"
                            : null;
                      const catSummary = [entry.category_name, entry.cost_center_name]
                        .filter(Boolean)
                        .join(" · ");

                      return (
                        <tr key={entry.id} className="hover:bg-muted/30 transition-colors">
                          <td className="px-3 py-2.5 font-mono whitespace-nowrap">
                            {formatDateBr(entry.due_date)}
                          </td>
                          <td className="px-3 py-2.5 font-mono whitespace-nowrap text-muted-foreground">
                            <div>{entry.code || "—"}</div>
                            {entry.document_number && (
                              <div className="text-[10px]">{entry.document_number}</div>
                            )}
                          </td>
                          <td className="px-3 py-2.5 max-w-[260px]">
                            <div className="font-medium text-foreground truncate" title={entry.description}>
                              {entry.description}
                              {recurrenceText && (
                                <span className="ml-1.5 text-[11px] font-normal text-muted-foreground">
                                  ({recurrenceText})
                                </span>
                              )}
                            </div>
                            {catSummary && (
                              <div
                                className="text-[11px] text-muted-foreground truncate"
                                title={catSummary}
                              >
                                {catSummary}
                              </div>
                            )}
                          </td>
                          <td className="px-3 py-2.5 whitespace-nowrap">
                            <span
                              className={`inline-flex items-center gap-1 font-medium ${
                                isReceivable
                                  ? "text-emerald-600 dark:text-emerald-400"
                                  : "text-rose-600 dark:text-rose-400"
                              }`}
                            >
                              {isReceivable ? (
                                <IconArrowDown size={13} />
                              ) : (
                                <IconArrowUp size={13} />
                              )}
                              {isReceivable ? "A Receber" : "A Pagar"}
                            </span>
                          </td>
                          <td className="px-3 py-2.5 whitespace-nowrap text-muted-foreground">
                            {entry.account_name || "—"}
                          </td>
                          <td className="px-3 py-2.5 text-right whitespace-nowrap font-mono tabular-nums">
                            <div
                              className={`font-semibold ${
                                isReceivable
                                  ? "text-emerald-600 dark:text-emerald-400"
                                  : "text-rose-600 dark:text-rose-400"
                              }`}
                            >
                              {formatBrl(entry.original_amount)}
                            </div>
                            {entry.status === "partial" && (
                              <div className="text-[10px] text-muted-foreground">
                                Saldo: {formatBrl(entry.balance_amount)}
                              </div>
                            )}
                          </td>
                          <td className={`px-3 py-2.5 whitespace-nowrap ${st.className}`}>
                            {st.label}
                          </td>
                          <td className="px-3 py-2.5 text-right whitespace-nowrap">
                            <div className="inline-flex items-center gap-1">
                              {canSettle && (
                                <button
                                  type="button"
                                  onClick={() => handleOpenSettle(entry)}
                                  title="Registrar Baixa"
                                  aria-label={`Registrar baixa ${entry.description}`}
                                  data-testid={`statement-settle-btn-${entry.id}`}
                                  className="flex h-7 w-7 items-center justify-center rounded border border-border text-emerald-600 hover:bg-muted dark:text-emerald-400"
                                >
                                  <IconCheck size={14} />
                                </button>
                              )}
                              <ActionMenu align="right">
                                {canSettle && (
                                  <ActionMenuItem
                                    icon={<IconCheck size={14} />}
                                    onClick={() => handleOpenSettle(entry)}
                                  >
                                    Registrar Baixa
                                  </ActionMenuItem>
                                )}
                                <ActionMenuItem
                                  icon={<IconPaperclip size={14} />}
                                  onClick={() => setAttachmentsEntry(entry)}
                                >
                                  Anexos
                                </ActionMenuItem>
                                {openFinancasPath && onNavigateToFinancas && (
                                  <>
                                    <ActionMenuSeparator />
                                    <ActionMenuItem
                                      icon={<IconExternalLink size={14} />}
                                      onClick={() => onNavigateToFinancas(openFinancasPath)}
                                    >
                                      Abrir no Finanças
                                    </ActionMenuItem>
                                  </>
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
        </>
      )}

      {/* Sub-modal: Novo Lançamento Completo (Portal fora de person-master-form) */}
      <Modal
        open={newModalOpen}
        onClose={() => setNewModalOpen(false)}
        closeOnBackdrop={false}
        size="xl"
        icon={
          newType === "receivable" ? (
            <IconArrowDown size={18} className="text-emerald-600" />
          ) : (
            <IconArrowUp size={18} className="text-rose-600" />
          )
        }
        title={newType === "receivable" ? "Nova Receita (A Receber)" : "Nova Despesa (A Pagar)"}
        subtitle={
          personName
            ? `Lançamento financeiro vinculado a ${personName}.`
            : "Preencha os dados completos do lançamento."
        }
        footer={
          <div className="flex w-full items-center justify-end gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setNewModalOpen(false)}
            >
              Cancelar
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={savingNew}
              data-testid="statement-new-save-btn"
              onClick={() => void handleSaveNewEntry()}
            >
              {savingNew ? "Salvando..." : "Salvar"}
            </Button>
          </div>
        }
      >
        <div className="space-y-4">
          {newError && (
            <div
              role="alert"
              className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive"
            >
              {newError}
            </div>
          )}

          {/* Tipo de Lançamento */}
          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={() => {
                setNewType("receivable");
                setNewCategoryId("");
              }}
              className={`flex items-center justify-center gap-2 rounded-lg border px-3 py-2 text-xs font-semibold transition-colors ${
                newType === "receivable"
                  ? "border-emerald-500 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                  : "border-border bg-card text-muted-foreground hover:text-foreground"
              }`}
            >
              <IconArrowDown size={15} />
              <span>Receita (A Receber)</span>
            </button>
            <button
              type="button"
              onClick={() => {
                setNewType("payable");
                setNewCategoryId("");
              }}
              className={`flex items-center justify-center gap-2 rounded-lg border px-3 py-2 text-xs font-semibold transition-colors ${
                newType === "payable"
                  ? "border-rose-500 bg-rose-500/10 text-rose-700 dark:text-rose-300"
                  : "border-border bg-card text-muted-foreground hover:text-foreground"
              }`}
            >
              <IconArrowUp size={15} />
              <span>Despesa (A Pagar)</span>
            </button>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div className="md:col-span-2">
              <label className="block text-xs font-medium text-muted-foreground mb-1">
                Descrição
              </label>
              <ClearableInput
                value={newDesc}
                onChange={(e) => setNewDesc(e.target.value)}
                onClear={() => setNewDesc("")}
                placeholder="Ex.: Mensalidade, Reembolso, Nota Fiscal..."
                data-testid="statement-new-desc-input"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-muted-foreground mb-1">
                Valor (R$)
              </label>
              <MaskedInput
                mask="currency"
                value={newAmount}
                onValueChange={(masked) => setNewAmount(masked)}
                data-testid="statement-new-amount-input"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div>
              <label className="block text-xs font-medium text-muted-foreground mb-1">
                Vencimento
              </label>
              <MaskedInput
                mask="date"
                value={newDueDateBr}
                onValueChange={(masked) => setNewDueDateBr(masked)}
                data-testid="statement-new-due-date-input"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-muted-foreground mb-1">
                Data de Competência
              </label>
              <MaskedInput
                mask="date"
                value={newCompetenceDateBr}
                onValueChange={(masked) => setNewCompetenceDateBr(masked)}
                data-testid="statement-new-competence-date-input"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-muted-foreground mb-1">
                Nº Documento
              </label>
              <ClearableInput
                value={newDoc}
                onChange={(e) => setNewDoc(e.target.value)}
                onClear={() => setNewDoc("")}
                placeholder="NF / Recibo"
                data-testid="statement-new-doc-input"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-muted-foreground mb-1">
                Conta Financeira
              </label>
              <SearchableSelect
                options={accountOptions}
                value={newAccountId}
                onChange={setNewAccountId}
                placeholder="Selecione a conta..."
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-muted-foreground mb-1">
                Forma de Pagamento
              </label>
              <SearchableSelect
                options={paymentMethodOptions}
                value={newPaymentMethodId}
                onChange={setNewPaymentMethodId}
                placeholder="Selecione a forma..."
              />
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-muted-foreground mb-1">
                Categoria
              </label>
              <SearchableSelect
                options={categoryOptions}
                value={newCategoryId}
                onChange={setNewCategoryId}
                placeholder="Selecione a categoria..."
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-muted-foreground mb-1">
                Centro de Custo
              </label>
              <SearchableSelect
                options={costCenterOptions}
                value={newCostCenterId}
                onChange={setNewCostCenterId}
                placeholder="Selecione o centro de custo..."
              />
            </div>
          </div>

          {/* Recorrência e Parcelamento */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 rounded-lg border border-border bg-muted/20 p-3">
            <div>
              <label className="block text-xs font-medium text-muted-foreground mb-1">
                Recorrência
              </label>
              <SearchableSelect
                options={RECURRENCE_TYPE_OPTIONS}
                value={newRecurrenceType}
                onChange={(val) =>
                  setNewRecurrenceType((val as "single" | "installment" | "recurring") || "single")
                }
                clearable={false}
              />
            </div>
            {newRecurrenceType !== "single" && (
              <>
                <div>
                  <label className="block text-xs font-medium text-muted-foreground mb-1">
                    Frequência
                  </label>
                  <SearchableSelect
                    options={FREQUENCY_OPTIONS}
                    value={newRecurrenceFreq}
                    onChange={(val) => setNewRecurrenceFreq(val || "monthly")}
                    clearable={false}
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-muted-foreground mb-1">
                    Parcelas / Ocorrências
                  </label>
                  <input
                    type="number"
                    min={2}
                    max={60}
                    value={newInstallmentTotal}
                    onChange={(e) => setNewInstallmentTotal(e.target.value)}
                    data-testid="statement-new-installments-input"
                    className="h-9 w-full rounded-md border border-input bg-background px-3 text-xs font-mono"
                  />
                </div>
              </>
            )}
            {newRecurrenceType === "installment" && (
              <div className="md:col-span-3">
                <label className="block text-xs font-medium text-muted-foreground mb-1">
                  Modo de Valor nas Parcelas
                </label>
                <SearchableSelect
                  options={INSTALLMENT_VALUE_MODE_OPTIONS}
                  value={newInstallmentValueMode}
                  onChange={(val) =>
                    setNewInstallmentValueMode((val as "repeat" | "divide") || "repeat")
                  }
                  clearable={false}
                />
              </div>
            )}
          </div>

          <div>
            <label className="block text-xs font-medium text-muted-foreground mb-1">
              Observações
            </label>
            <textarea
              rows={2}
              value={newObservations}
              onChange={(e) => setNewObservations(e.target.value)}
              placeholder="Anotações internas sobre o lançamento..."
              data-testid="statement-new-observations-input"
              className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs text-foreground focus:outline-none focus:ring-2 focus:ring-primary/30"
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-muted/20 px-3 py-2.5">
            <Switch
              checked={newSettleNow}
              onCheckedChange={setNewSettleNow}
              label="Já liquidar agora"
            />
            {newSettleNow && (
              <div className="w-44">
                <label className="block text-[11px] font-medium text-muted-foreground mb-1">
                  Data da Liquidação
                </label>
                <MaskedInput
                  mask="date"
                  value={newSettlementDateBr}
                  onValueChange={(masked) => setNewSettlementDateBr(masked)}
                  data-testid="statement-new-settlement-date-input"
                />
              </div>
            )}
          </div>
        </div>
      </Modal>

      {/* Sub-modal: Registrar Baixa */}
      <Modal
        open={Boolean(settleEntry)}
        onClose={() => setSettleEntry(null)}
        closeOnBackdrop={false}
        size="lg"
        icon={<IconCheck size={18} className="text-emerald-600" />}
        title="Registrar Baixa"
        subtitle={settleEntry ? `${settleEntry.code} · ${settleEntry.description}` : ""}
        footer={
          <div className="flex w-full items-center justify-end gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setSettleEntry(null)}
            >
              Cancelar
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={savingSettle}
              data-testid="statement-settle-confirm-btn"
              onClick={() => void handleSaveSettlement()}
            >
              {savingSettle ? "Registrando..." : "Confirmar Baixa"}
            </Button>
          </div>
        }
      >
        <div className="space-y-4">
          {settleError && (
            <div
              role="alert"
              className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive"
            >
              {settleError}
            </div>
          )}

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div>
              <label className="block text-xs font-medium text-muted-foreground mb-1">
                Conta Financeira
              </label>
              <SearchableSelect
                options={accountOptions}
                value={settleAccountId}
                onChange={setSettleAccountId}
                placeholder="Selecione a conta..."
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-muted-foreground mb-1">
                Forma de Pagamento
              </label>
              <SearchableSelect
                options={paymentMethodOptions}
                value={settlePaymentMethodId}
                onChange={setSettlePaymentMethodId}
                placeholder="Selecione a forma..."
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-muted-foreground mb-1">
                Data da Baixa
              </label>
              <MaskedInput
                mask="date"
                value={settleDateBr}
                onValueChange={(masked) => setSettleDateBr(masked)}
              />
            </div>
          </div>

          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            <div>
              <label className="block text-xs font-medium text-muted-foreground mb-1">
                Valor Principal
              </label>
              <MaskedInput
                mask="currency"
                value={settlePrincipal}
                onValueChange={(masked) => setSettlePrincipal(masked)}
                data-testid="statement-settle-principal-input"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-muted-foreground mb-1">
                Juros / Multa
              </label>
              <MaskedInput
                mask="currency"
                value={settleInterest}
                onValueChange={(masked) => setSettleInterest(masked)}
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-muted-foreground mb-1">
                Desconto
              </label>
              <MaskedInput
                mask="currency"
                value={settleDiscount}
                onValueChange={(masked) => setSettleDiscount(masked)}
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-muted-foreground mb-1">
                Taxa Bancária
              </label>
              <MaskedInput
                mask="currency"
                value={settleFee}
                onValueChange={(masked) => setSettleFee(masked)}
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium text-muted-foreground mb-1">
              Observações
            </label>
            <textarea
              rows={2}
              value={settleObservations}
              onChange={(e) => setSettleObservations(e.target.value)}
              placeholder="Detalhes do pagamento ou recebimento..."
              className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs text-foreground focus:outline-none focus:ring-2 focus:ring-primary/30"
            />
          </div>
        </div>
      </Modal>

      {/* Sub-modal: Anexos */}
      <Modal
        open={Boolean(attachmentsEntry)}
        onClose={() => setAttachmentsEntry(null)}
        size="lg"
        icon={<IconPaperclip size={18} />}
        title="Anexos do Lançamento"
        subtitle={attachmentsEntry?.description || ""}
      >
        {attachmentsEntry && (
          <EntityAttachments
            entityType="financas_entry"
            entityId={String(attachmentsEntry.id)}
          />
        )}
      </Modal>
    </div>
  );
};

export default PersonFinancialStatementSection;
