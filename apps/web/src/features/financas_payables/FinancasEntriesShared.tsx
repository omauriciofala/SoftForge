import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  IconCheck,
  IconChevronDown,
  IconChevronLeft,
  IconChevronRight,
  IconClock,
  IconEdit,
  IconExternalLink,
  IconHelpCircle,
  IconPaperclip,
  IconPlus,
  IconRefresh,
  IconSearch,
  IconTrash,
  IconUserPlus,
  IconUsers,
  IconX,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { ColumnSelector } from "@/components/ui/column-selector";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { MaskedInput } from "@/components/ui/masked-input";
import { ListingHeader } from "@/components/ui/page-header";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import { EntityAttachments } from "@/features/storage/EntityAttachments";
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

function parseBrlNumber(raw: string): number {
  const clean = String(raw || "").trim();
  if (!clean) return 0;
  if (clean.includes(",")) {
    return parseFloat(clean.replace(/\./g, "").replace(",", ".")) || 0;
  }
  return parseFloat(clean) || 0;
}

interface EntryAllocationDraft {
  category_id: string;
  cost_center_id: string;
  amount: string;
  percentage: string;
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
  const [statusTab, setStatusTab] = useState(
    () => initialUrlParams.get("status_tab") || "all"
  );
  const [accountFilter, setAccountFilter] = useState(
    () => initialUrlParams.get("account_id") || initialUrlParams.get("financial_account_id") || "all"
  );
  const [partyFilter, setPartyFilter] = useState(
    () => initialUrlParams.get("party_id") || "all"
  );
  const [categoryFilter, setCategoryFilter] = useState(
    () => initialUrlParams.get("category_id") || "all"
  );
  const [costCenterFilter, setCostCenterFilter] = useState(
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
  const [useAllocations, setUseAllocations] = useState(false);
  const [allocationLines, setAllocationLines] = useState<EntryAllocationDraft[]>([]);
  const [editingExternalMeta, setEditingExternalMeta] = useState<Record<string, any> | null>(null);
  const [editingExternalSource, setEditingExternalSource] = useState<string | null>(null);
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
  const [settleFee, setSettleFee] = useState("0,00");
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
      if (partyFilter !== "all") params.set("party_id", partyFilter);
      if (categoryFilter !== "all") params.set("category_id", categoryFilter);
      if (costCenterFilter !== "all") params.set("cost_center_id", costCenterFilter);
      if (appliedSearch.trim()) params.set("q", appliedSearch.trim());

      const res = await AXIOS_INSTANCE.get(
        `/api/v1/workspaces/${activeWorkspace.id}/financas/entries?${params.toString()}`
      );
      setPayload(res.data);
    } catch (err) {
      console.error("Erro ao carregar títulos:", err);
    } finally {
      setLoading(false);
    }
  }, [
    activeWorkspace,
    entryType,
    period,
    statusTab,
    accountFilter,
    partyFilter,
    categoryFilter,
    costCenterFilter,
    appliedSearch,
  ]);

  useEffect(() => {
    fetchEntries();
  }, [fetchEntries]);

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
    const firstLeafCategory = categories.find((c: any) => c.can_receive_entries !== false);
    setCategoryId(firstLeafCategory?.id ? String(firstLeafCategory.id) : "");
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
    setUseAllocations(false);
    setAllocationLines([]);
    setEditingExternalMeta(null);
    setEditingExternalSource(null);
    setSettlingEntry(null);
    setShowEntryForm(true);
  };

  const handleOpenEditEntry = (row: any) => {
    setEditingEntryId(row.id);
    setEditingExternalSource(row.external_source || null);
    setEditingExternalMeta(
      row.external_metadata && typeof row.external_metadata === "object"
        ? row.external_metadata
        : null
    );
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
    if (Array.isArray(row.allocations) && row.allocations.length > 1) {
      setUseAllocations(true);
      setAllocationLines(
        row.allocations.map((a: any) => ({
          category_id: a.category_id || "",
          cost_center_id: a.cost_center_id || "",
          amount: formatBrl(a.amount),
          percentage:
            a.percentage !== null && a.percentage !== undefined
              ? Number(a.percentage).toFixed(2).replace(".", ",")
              : "",
        }))
      );
    } else {
      setUseAllocations(false);
      setAllocationLines([]);
    }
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

  const parsedEntryAmount = useMemo(() => parseBrlNumber(originalAmount), [originalAmount]);

  const allocationSummary = useMemo(() => {
    const sum = allocationLines.reduce((acc, line) => acc + parseBrlNumber(line.amount), 0);
    const diff = Number((parsedEntryAmount - sum).toFixed(2));
    return { sum: Number(sum.toFixed(2)), diff };
  }, [allocationLines, parsedEntryAmount]);

  const handleToggleAllocations = (checked: boolean) => {
    setUseAllocations(checked);
    if (checked && allocationLines.length === 0) {
      const half = parsedEntryAmount > 0 ? parsedEntryAmount / 2 : 0;
      const firstAmt = parsedEntryAmount > 0 ? Number(half.toFixed(2)) : 0;
      const secondAmt = parsedEntryAmount > 0 ? Number((parsedEntryAmount - firstAmt).toFixed(2)) : 0;
      setAllocationLines([
        {
          category_id: categoryId || "",
          cost_center_id: costCenterId || "",
          amount: firstAmt > 0 ? formatBrl(firstAmt) : "",
          percentage: parsedEntryAmount > 0 ? "50,00" : "",
        },
        {
          category_id: "",
          cost_center_id: "",
          amount: secondAmt > 0 ? formatBrl(secondAmt) : "",
          percentage: parsedEntryAmount > 0 ? "50,00" : "",
        },
      ]);
    }
  };

  const handleUpdateAllocationLine = (
    idx: number,
    field: keyof EntryAllocationDraft,
    value: string
  ) => {
    setAllocationLines((prev) =>
      prev.map((line, i) => {
        if (i !== idx) return line;
        const next = { ...line, [field]: value };
        if (field === "amount" && parsedEntryAmount > 0) {
          const lineAmt = parseBrlNumber(value);
          next.percentage = ((lineAmt / parsedEntryAmount) * 100).toFixed(2).replace(".", ",");
        } else if (field === "percentage" && parsedEntryAmount > 0) {
          const pct = parseBrlNumber(value);
          next.amount = formatBrl((parsedEntryAmount * pct) / 100);
        }
        return next;
      })
    );
  };

  const handleSaveEntry = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !description.trim()) return;
    const amt = parseBrlNumber(originalAmount);
    if (amt <= 0) return;

    let allocationsPayload:
      | Array<{ category_id?: string; cost_center_id?: string; amount: number; percentage?: number }>
      | undefined;

    if (useAllocations) {
      if (allocationLines.length === 0) {
        setFeedback("Adicione ao menos uma linha no rateio.");
        return;
      }
      const mapped: Array<{
        category_id?: string;
        cost_center_id?: string;
        amount: number;
        percentage?: number;
      }> = [];
      let sumAlloc = 0;
      for (let i = 0; i < allocationLines.length; i += 1) {
        const line = allocationLines[i];
        const lineAmt = parseBrlNumber(line.amount);
        if (lineAmt <= 0 || (!line.category_id && !line.cost_center_id)) {
          setFeedback(
            `Linha ${i + 1} do rateio deve informar categoria ou centro de custo e valor maior que zero.`
          );
          return;
        }
        const pct = parseBrlNumber(line.percentage);
        sumAlloc += lineAmt;
        mapped.push({
          category_id: line.category_id || undefined,
          cost_center_id: line.cost_center_id || undefined,
          amount: Number(lineAmt.toFixed(2)),
          percentage: pct > 0 ? Number(pct.toFixed(4)) : undefined,
        });
      }
      if (Math.abs(sumAlloc - amt) > 0.02) {
        setFeedback(
          `A soma do rateio (R$ ${formatBrl(sumAlloc)}) deve ser igual ao valor do título (R$ ${formatBrl(amt)}).`
        );
        return;
      }
      allocationsPayload = mapped;
    } else if (editingEntryId) {
      allocationsPayload = [];
    }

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
            category_id: useAllocations ? undefined : categoryId || undefined,
            cost_center_id: useAllocations ? undefined : costCenterId || undefined,
            allocations: allocationsPayload,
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
            category_id: useAllocations ? undefined : categoryId || undefined,
            cost_center_id: useAllocations ? undefined : costCenterId || undefined,
            allocations: allocationsPayload,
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
    setSettleFee("0,00");
    setSettleDocRef(row.document_number || "");
  };

  const settleNetPreview = useMemo(() => {
    const p = parseBrlNumber(settlePrincipal);
    const i = parseBrlNumber(settleInterest);
    const d = parseBrlNumber(settleDiscount);
    const f = parseBrlNumber(settleFee);
    return Math.max(0, Number((isPayable ? p + i + f - d : p + i - d - f).toFixed(2)));
  }, [settlePrincipal, settleInterest, settleDiscount, settleFee, isPayable]);

  const handleSaveSettlement = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !settlingEntry || !settleAccountId) return;
    const principal = parseBrlNumber(settlePrincipal);
    const interest = parseBrlNumber(settleInterest);
    const discount = parseBrlNumber(settleDiscount);
    const fee = Math.max(0, parseBrlNumber(settleFee));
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
          fee_amount: fee,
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

  const launchableCategories = useMemo(
    () =>
      categories.filter(
        (c: any) =>
          c.can_receive_entries !== false ||
          (editingEntryId && String(c.id) === String(categoryId))
      ),
    [categories, editingEntryId, categoryId]
  );

  const categoryOptions: SearchableOption[] = useMemo(
    () => [
      { value: "", label: "Selecionar Categoria..." },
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
      { value: "", label: "Selecionar Centro de Custo..." },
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

  const statusLabels: Record<string, string> = useMemo(
    () => ({
      all: "Todos",
      open: "Em aberto",
      overdue: "Vencidos",
      due_today: "Vencem hoje",
      partial: "Parciais",
      paid: isPayable ? "Pagos" : "Recebidos",
      cancelled: "Cancelados",
    }),
    [isPayable]
  );

  const activeFilterChips = useMemo(() => {
    const chips: Array<{ key: string; label: string; onClear: () => void }> = [];

    if (statusTab !== "all") {
      chips.push({
        key: "status",
        label: `Situação: ${statusLabels[statusTab] || statusTab}`,
        onClear: () => setStatusTab("all"),
      });
    }

    if (partyFilter !== "all") {
      const p = parties.find((item: any) => String(item.id) === String(partyFilter));
      chips.push({
        key: "party",
        label: `${isPayable ? "Fornecedor" : "Cliente"}: ${p ? p.display_name : partyFilter}`,
        onClear: () => setPartyFilter("all"),
      });
    }

    if (categoryFilter !== "all") {
      const cat = categories.find((c: any) => String(c.id) === String(categoryFilter));
      const catLabel = cat
        ? `${cat.code ? `${cat.code} - ` : ""}${cat.name}`
        : categoryFilter;
      chips.push({
        key: "category",
        label: `Categoria: ${catLabel}`,
        onClear: () => setCategoryFilter("all"),
      });
    }

    if (costCenterFilter !== "all") {
      const cc = costCenters.find((c: any) => String(c.id) === String(costCenterFilter));
      const ccLabel = cc
        ? `${cc.code ? `${cc.code} - ` : ""}${cc.name}`
        : costCenterFilter;
      chips.push({
        key: "costcenter",
        label: `Centro de Custo: ${ccLabel}`,
        onClear: () => setCostCenterFilter("all"),
      });
    }

    if (accountFilter !== "all") {
      const acc = accounts.find((a: any) => String(a.id) === String(accountFilter));
      chips.push({
        key: "account",
        label: `Conta: ${acc ? acc.name : accountFilter}`,
        onClear: () => setAccountFilter("all"),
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
    statusTab,
    statusLabels,
    partyFilter,
    parties,
    isPayable,
    categoryFilter,
    categories,
    costCenterFilter,
    costCenters,
    accountFilter,
    accounts,
    appliedSearch,
  ]);

  const handleClearAllFilters = () => {
    setStatusTab("all");
    setPartyFilter("all");
    setCategoryFilter("all");
    setCostCenterFilter("all");
    setAccountFilter("all");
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
    statusTab !== "all" ||
    partyFilter !== "all" ||
    categoryFilter !== "all" ||
    costCenterFilter !== "all";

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
                    {quickPartyLoading ? "Salvando..." : "Salvar"}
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

              {!useAllocations && (
                <>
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
                </>
              )}

              <div className="md:col-span-4 rounded-lg border border-border bg-muted/20 p-3 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="text-xs font-semibold text-foreground">
                      Ratear entre múltiplas categorias / centros de custo
                    </div>
                    <div className="text-[11px] text-muted-foreground">
                      Distribua o valor total do título em múltiplas classificações proporcionais.
                    </div>
                  </div>
                  <Switch checked={useAllocations} onCheckedChange={handleToggleAllocations} />
                </div>

                {useAllocations && (
                  <div className="space-y-2 pt-1">
                    {allocationLines.map((line, idx) => (
                      <div
                        key={`alloc-${idx}`}
                        className="grid grid-cols-1 gap-2 md:grid-cols-12 items-end rounded-md border border-border bg-card p-2.5"
                      >
                        <div className="md:col-span-4 space-y-1">
                          <label className="text-[11px] text-muted-foreground">Categoria</label>
                          <SearchableSelect
                            options={categoryOptions}
                            value={line.category_id}
                            onChange={(v) => handleUpdateAllocationLine(idx, "category_id", v)}
                            placeholder="Categoria..."
                          />
                        </div>
                        <div className="md:col-span-3 space-y-1">
                          <label className="text-[11px] text-muted-foreground">Centro de Custo</label>
                          <SearchableSelect
                            options={costCenterOptions}
                            value={line.cost_center_id}
                            onChange={(v) => handleUpdateAllocationLine(idx, "cost_center_id", v)}
                            placeholder="Centro de Custo..."
                          />
                        </div>
                        <div className="md:col-span-2 space-y-1">
                          <label className="text-[11px] text-muted-foreground">Valor (R$)</label>
                          <ClearableInput
                            value={line.amount}
                            onChange={(e) => handleUpdateAllocationLine(idx, "amount", e.target.value)}
                            onClear={() => handleUpdateAllocationLine(idx, "amount", "")}
                            placeholder="0,00"
                          />
                        </div>
                        <div className="md:col-span-2 space-y-1">
                          <label className="text-[11px] text-muted-foreground">%</label>
                          <ClearableInput
                            value={line.percentage}
                            onChange={(e) => handleUpdateAllocationLine(idx, "percentage", e.target.value)}
                            onClear={() => handleUpdateAllocationLine(idx, "percentage", "")}
                            placeholder="0,00"
                          />
                        </div>
                        <div className="md:col-span-1 flex justify-end">
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            disabled={allocationLines.length <= 1}
                            onClick={() =>
                              setAllocationLines((prev) => prev.filter((_, i) => i !== idx))
                            }
                            aria-label="Remover linha de rateio"
                          >
                            <IconTrash className="h-4 w-4 text-destructive" />
                          </Button>
                        </div>
                      </div>
                    ))}

                    <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() =>
                          setAllocationLines((prev) => [
                            ...prev,
                            {
                              category_id: "",
                              cost_center_id: "",
                              amount:
                                allocationSummary.diff > 0 ? formatBrl(allocationSummary.diff) : "",
                              percentage:
                                parsedEntryAmount > 0 && allocationSummary.diff > 0
                                  ? ((allocationSummary.diff / parsedEntryAmount) * 100)
                                      .toFixed(2)
                                      .replace(".", ",")
                                  : "",
                            },
                          ])
                        }
                      >
                        <IconPlus className="mr-1 h-3.5 w-3.5" />
                        Adicionar linha
                      </Button>

                      <div className="flex flex-wrap items-center gap-3 text-xs font-mono">
                        <span className="text-muted-foreground">
                          Rateado: <strong className="text-foreground">R$ {formatBrl(allocationSummary.sum)}</strong>
                        </span>
                        <span
                          className={
                            Math.abs(allocationSummary.diff) <= 0.02
                              ? "text-emerald-600 font-semibold"
                              : "text-rose-600 font-semibold"
                          }
                        >
                          Diferença: R$ {formatBrl(allocationSummary.diff)}
                        </span>
                      </div>
                    </div>
                  </div>
                )}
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

              {editingEntryId && editingExternalSource === "conta_azul" && editingExternalMeta && (
                <div className="md:col-span-4 rounded-lg border border-border bg-muted/20 p-3 text-xs space-y-1.5">
                  <div className="font-semibold text-foreground">
                    Origem Conta Azul & Dados de Cobrança
                  </div>
                  <div className="flex flex-wrap gap-x-4 gap-y-1 text-muted-foreground">
                    {editingExternalMeta.conta_azul_status && (
                      <span>
                        Status origem: <strong className="text-foreground">{String(editingExternalMeta.conta_azul_status)}</strong>
                      </span>
                    )}
                    {editingExternalMeta.sale_number && (
                      <span>
                        Nº Venda/Contrato: <strong className="font-mono text-foreground">{String(editingExternalMeta.sale_number)}</strong>
                      </span>
                    )}
                    {editingExternalMeta.our_number && (
                      <span>
                        Nosso número: <strong className="font-mono text-foreground">{String(editingExternalMeta.our_number)}</strong>
                      </span>
                    )}
                    {editingExternalMeta.digitable_line && (
                      <span className="font-mono">
                        Linha digitável: {String(editingExternalMeta.digitable_line)}
                      </span>
                    )}
                  </div>
                  {editingExternalMeta.boleto_url && (
                    <div>
                      <a
                        href={String(editingExternalMeta.boleto_url)}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-primary hover:underline font-medium"
                      >
                        <IconExternalLink size={13} />
                        Abrir boleto / cobrança no Conta Azul
                      </a>
                    </div>
                  )}
                </div>
              )}

              {editingEntryId &&
                Array.isArray(editingExternalMeta?.conta_azul_attachments) &&
                editingExternalMeta.conta_azul_attachments.some(
                  (att: { status?: string }) => att?.status && att.status !== "linked"
                ) && (
                  <div className="md:col-span-4 rounded-md border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-[11px] text-foreground space-y-1">
                    <div className="flex flex-wrap items-center justify-between gap-2 font-medium">
                      <span className="inline-flex items-center gap-1.5">
                        <IconPaperclip size={13} className="text-amber-600 dark:text-amber-400" />
                        Anexos catalogados no Conta Azul aguardando arquivo físico:
                      </span>
                      <a
                        href="/tools/conexoes/conta-azul?tab=anexos"
                        className="text-primary hover:underline font-medium"
                      >
                        Abrir ToolBox › Anexos
                      </a>
                    </div>
                    <div className="text-muted-foreground">
                      {(
                        editingExternalMeta.conta_azul_attachments as Array<{
                          filename?: string;
                          tipo?: string | null;
                          status?: string;
                        }>
                      )
                        .filter((att) => att?.status && att.status !== "linked")
                        .map((att) =>
                          att.tipo ? `${att.filename || "Anexo"} (${att.tipo})` : att.filename || "Anexo"
                        )
                        .join(" · ")}
                    </div>
                  </div>
                )}

              {editingEntryId && (
                <div className="md:col-span-4 pt-1">
                  <EntityAttachments
                    entityType="financas"
                    entityId={editingEntryId}
                    entityLabel={description || "Lançamento Financeiro"}
                    contextGroup="lancamentos"
                    targetRoute={isPayable ? "/fin/pagar" : "/fin/receber"}
                    defaultCategory="comprovante"
                    title="Notas Fiscais, Boletos & Comprovantes"
                    compact={true}
                  />
                </div>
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
                  {submitting ? "Salvando..." : "Salvar"}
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
                  {isPayable ? "Taxa / Tarifa (+)" : "Taxa / Tarifa (-)"}
                </label>
                <ClearableInput
                  value={settleFee}
                  onChange={(e) => setSettleFee(e.target.value)}
                  onClear={() => setSettleFee("0,00")}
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
                <div className="text-[11px] text-muted-foreground">
                  Líquido no caixa: <strong className="font-mono text-foreground">R$ {formatBrl(settleNetPreview)}</strong>
                </div>
              </div>
              <div className="md:col-span-6">
                <EntityAttachments
                  entityType="financas"
                  entityId={settlingEntry.id}
                  entityLabel={`${settlingEntry.code} — ${settlingEntry.description}`}
                  contextGroup="lancamentos"
                  targetRoute={isPayable ? "/fin/pagar" : "/fin/receber"}
                  defaultCategory="comprovante"
                  title="Comprovante de Pagamento / Recibo da Baixa"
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
              value={accountFilter}
              onChange={(e) => setAccountFilter(e.target.value)}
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
                  {/* Situação */}
                  <div className="space-y-1">
                    <label className="text-xs font-normal text-muted-foreground">
                      Situação
                    </label>
                    <select
                      value={statusTab}
                      onChange={(e) => setStatusTab(e.target.value)}
                      className="w-full h-8 px-2.5 text-xs font-medium rounded-lg border border-input bg-background text-foreground focus:outline-none focus:border-primary"
                    >
                      <option value="all">Todos ({metrics.total_count})</option>
                      <option value="open">Em aberto ({metrics.open_count})</option>
                      <option value="overdue">Vencidos ({metrics.overdue_count})</option>
                      <option value="due_today">Vencem hoje ({metrics.due_today_count})</option>
                      <option value="partial">Parciais ({metrics.partial_count})</option>
                      <option value="paid">
                        {isPayable ? "Pagos" : "Recebidos"} ({metrics.paid_count})
                      </option>
                      <option value="cancelled">
                        Cancelados ({metrics.cancelled_count || 0})
                      </option>
                    </select>
                  </div>

                  {/* Fornecedor / Cliente */}
                  <div className="space-y-1">
                    <label className="text-xs font-normal text-muted-foreground">
                      {isPayable ? "Fornecedor / Favorecido" : "Cliente / Pagador"}
                    </label>
                    <select
                      value={partyFilter}
                      onChange={(e) => setPartyFilter(e.target.value)}
                      className="w-full h-8 px-2.5 text-xs font-medium rounded-lg border border-input bg-background text-foreground focus:outline-none focus:border-primary"
                    >
                      <option value="all">
                        {isPayable ? "Todos os fornecedores" : "Todos os clientes"}
                      </option>
                      {parties.map((p: any) => (
                        <option key={p.id} value={String(p.id)}>
                          {p.display_name}
                          {p.document ? ` (${p.document})` : ""}
                        </option>
                      ))}
                    </select>
                  </div>

                  {/* Natureza Financeira (Categoria) */}
                  <div className="space-y-1">
                    <label className="text-xs font-normal text-muted-foreground">
                      Natureza Financeira (Categoria)
                    </label>
                    <select
                      value={categoryFilter}
                      onChange={(e) => setCategoryFilter(e.target.value)}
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
                      value={costCenterFilter}
                      onChange={(e) => setCostCenterFilter(e.target.value)}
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

        {/* Linha 3: Faixa Conectada de 5 Totalizadores do Período (clicáveis por situação) */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 divide-y sm:divide-y-0 sm:divide-x divide-border border border-border rounded-xl overflow-hidden bg-muted/20">
          {/* 1. Vencidos (R$) */}
          <button
            type="button"
            onClick={() => setStatusTab((prev) => (prev === "overdue" ? "all" : "overdue"))}
            title={`Filtrar Vencidos (${metrics.overdue_count} títulos)`}
            className={`p-3.5 text-center flex flex-col items-center justify-center transition-colors cursor-pointer ${
              statusTab === "overdue" ? "bg-rose-500/10" : "hover:bg-muted/40"
            }`}
          >
            <span className="text-[11px] font-medium text-muted-foreground">
              Vencidos (R$)
            </span>
            <span className="text-base font-bold font-mono text-rose-600 dark:text-rose-400 mt-0.5">
              {formatBrl(metrics.overdue_amount)}
            </span>
          </button>

          {/* 2. Vencem hoje (R$) */}
          <button
            type="button"
            onClick={() => setStatusTab((prev) => (prev === "due_today" ? "all" : "due_today"))}
            title={`Filtrar Vencem hoje (${metrics.due_today_count} títulos)`}
            className={`p-3.5 text-center flex flex-col items-center justify-center transition-colors cursor-pointer ${
              statusTab === "due_today" ? "bg-amber-500/10" : "hover:bg-muted/40"
            }`}
          >
            <span className="text-[11px] font-medium text-muted-foreground">
              Vencem hoje (R$)
            </span>
            <span className="text-base font-bold font-mono text-amber-600 dark:text-amber-400 mt-0.5">
              {formatBrl(metrics.due_today_amount)}
            </span>
          </button>

          {/* 3. A pagar / A receber em aberto (R$) */}
          <button
            type="button"
            onClick={() => setStatusTab((prev) => (prev === "open" ? "all" : "open"))}
            title={`Filtrar Em aberto (${metrics.open_count} títulos)`}
            className={`p-3.5 text-center flex flex-col items-center justify-center transition-colors cursor-pointer ${
              statusTab === "open" ? "bg-amber-500/10" : "hover:bg-muted/40"
            }`}
          >
            <span className="text-[11px] font-medium text-muted-foreground">
              {isPayable ? "A pagar em aberto (R$)" : "A receber em aberto (R$)"}
            </span>
            <span className="text-base font-bold font-mono text-amber-600 dark:text-amber-400 mt-0.5">
              {formatBrl(metrics.open_amount)}
            </span>
          </button>

          {/* 4. Pagos / Recebidos (R$) */}
          <button
            type="button"
            onClick={() => setStatusTab((prev) => (prev === "paid" ? "all" : "paid"))}
            title={`Filtrar ${isPayable ? "Pagos" : "Recebidos"} (${metrics.paid_count} títulos)`}
            className={`p-3.5 text-center flex flex-col items-center justify-center transition-colors cursor-pointer ${
              statusTab === "paid" ? "bg-emerald-500/10" : "hover:bg-muted/40"
            }`}
          >
            <span className="text-[11px] font-medium text-muted-foreground">
              {isPayable ? "Pagos (R$)" : "Recebidos (R$)"}
            </span>
            <span className="text-base font-bold font-mono text-emerald-600 dark:text-emerald-400 mt-0.5">
              {formatBrl(metrics.paid_amount)}
            </span>
          </button>

          {/* 5. Total do período (R$) */}
          <button
            type="button"
            onClick={() => setStatusTab("all")}
            className="p-3.5 text-center flex flex-col items-center justify-center bg-card border-t-2 border-t-primary hover:bg-muted/30 transition-colors cursor-pointer"
          >
            <span
              className="text-[11px] font-semibold text-foreground inline-flex items-center gap-1"
              title={`Total de títulos: ${metrics.total_count} | Em aberto: ${metrics.open_count} | Vencidos: ${metrics.overdue_count} | ${isPayable ? "Pagos" : "Recebidos"}: ${metrics.paid_count}`}
            >
              <span>Total do período (R$)</span>
              <IconHelpCircle size={13} className="text-muted-foreground" />
            </span>
            <span className="text-base font-bold font-mono text-foreground dark:text-primary mt-0.5">
              {formatBrl(metrics.total_amount)}
            </span>
          </button>
        </div>
      </div>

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
                  const isCancelled = r.status === "cancelled";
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
                        <div
                          className={`font-semibold ${
                            isCancelled ? "line-through text-muted-foreground" : "text-foreground"
                          }`}
                        >
                          {r.description}
                        </div>
                        <div className="font-mono text-[10px] text-muted-foreground">
                          {r.code}
                          {r.installment_total > 1
                            ? ` • Parcela ${r.installment_number}/${r.installment_total}`
                            : ""}
                          {r.external_source === "conta_azul" ? " • Conta Azul" : ""}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-muted-foreground">
                        <div className="font-medium text-foreground">{r.party_name}</div>
                        {r.party_document && (
                          <div className="font-mono text-[10px]">{r.party_document}</div>
                        )}
                      </td>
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
                          {r.category_code ? `${r.category_code} - ` : ""}
                          {r.category_name || "--"}
                          {Array.isArray(r.allocations) && r.allocations.length > 1 && (
                            <span className="ml-1 text-[10px] font-medium text-primary">
                              (+{r.allocations.length - 1} rateios)
                            </span>
                          )}
                        </div>
                        <div className="text-[10px] opacity-75 truncate max-w-[200px]">
                          {r.cost_center_code ? `${r.cost_center_code} - ` : ""}
                          {r.cost_center_name || "--"}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-right font-mono">
                        R$ {formatBrl(r.original_amount)}
                      </td>
                      <td className="px-4 py-3 text-right font-mono text-emerald-600">
                        <div>R$ {formatBrl(r.paid_amount)}</div>
                        {Number(r.fee_amount || 0) > 0 && (
                          <div className="text-[10px] text-muted-foreground">
                            Taxa: R$ {formatBrl(r.fee_amount)}
                          </div>
                        )}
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
                              isCancelled
                                ? "bg-muted-foreground/50"
                                : isPaid
                                  ? "bg-emerald-500"
                                  : isOverdue
                                    ? "bg-rose-500"
                                    : r.status === "partial"
                                      ? "bg-sky-500"
                                      : "bg-amber-500"
                            }`}
                          />
                          {isCancelled
                            ? "Cancelado"
                            : isPaid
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
                          {!isPaid && !isCancelled && (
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
                            {!isPaid && !isCancelled && (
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
