import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  IconCash,
  IconCheck,
  IconClock,
  IconEdit,
  IconExternalLink,
  IconFileInvoice,
  IconPaperclip,
  IconPlus,
  IconRefresh,
  IconTrash,
  IconUserPlus,
  IconUsers,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { MaskedInput } from "@/components/ui/masked-input";
import { Modal } from "@/components/ui/modal";
import { ListingHeader } from "@/components/ui/page-header";
import { PeriodListingFilters } from "@/components/ui/period-listing-filters";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import { EntityAttachments } from "@/features/storage/EntityAttachments";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { FinancasTitleSettlementsTab } from "./FinancasTitleSettlementsTab";

const RECURRENCE_TYPE_OPTIONS: SearchableOption[] = [
  { value: "single", label: "Único (À vista)" },
  { value: "installment", label: "Parcelado (1/N..N/N)" },
  { value: "recurring", label: "Recorrente Fixo" },
];

function formatPartyOption(p: any): SearchableOption {
  const label = String(p.display_name || p.trade_name || p.name || "").trim();
  const roleParts: string[] = [];
  if (p.is_customer) roleParts.push("Cliente");
  if (p.is_supplier) roleParts.push("Fornecedor");
  if (roleParts.length === 0 && p.source === "person") roleParts.push("Pessoa");
  const subtitleParts: string[] = [];
  if (p.document) subtitleParts.push(String(p.document));
  if (roleParts.length > 0) subtitleParts.push(roleParts.join(" · "));
  return {
    value: String(p.id),
    label,
    subtitle: subtitleParts.length > 0 ? subtitleParts.join(" · ") : undefined,
  };
}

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

export const SUMMARY_MAX_CHARS = 55;

export function truncateSummaryText(
  value: string | null | undefined,
  maxChars = SUMMARY_MAX_CHARS
): string {
  const normalized = String(value ?? "").trim();
  if (!normalized || normalized.length <= maxChars) {
    return normalized;
  }
  return `${normalized.slice(0, maxChars).trimEnd()}...`;
}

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
  const [remoteParties, setRemoteParties] = useState<any[] | null>(null);
  const [partySearchLoading, setPartySearchLoading] = useState(false);
  const [partyLabelCache, setPartyLabelCache] = useState<Record<string, string>>({});
  const partySearchTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  // Formulário de Título (Novo / Editar)
  const [showEntryForm, setShowEntryForm] = useState(false);
  const [editingEntryId, setEditingEntryId] = useState<string | null>(null);
  const [editingEntryRecord, setEditingEntryRecord] = useState<any | null>(null);
  const [entryModalTab, setEntryModalTab] = useState<"details" | "settlements">("details");
  const [showTitleAttachmentsModal, setShowTitleAttachmentsModal] = useState(false);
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
  const [entryModalError, setEntryModalError] = useState<string | null>(null);
  const [entryModalNotice, setEntryModalNotice] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  // Cadastro rápido de Fornecedor / Cliente (com BrasilAPI CNPJ)
  const [showQuickParty, setShowQuickParty] = useState(false);
  const [quickPartyDoc, setQuickPartyDoc] = useState("");
  const [quickPartyName, setQuickPartyName] = useState("");
  const [quickPartyLoading, setQuickPartyLoading] = useState(false);

  // Modal de Baixa Parcial ou Total
  const [settlingEntry, setSettlingEntry] = useState<any | null>(null);
  const [settleAccountId, setSettleAccountId] = useState("");
  const [settlePaymentMethodId, setSettlePaymentMethodId] = useState("");
  const [settleDate, setSettleDate] = useState(() => todayBrDate());
  const [settlePrincipal, setSettlePrincipal] = useState("");
  const [settleInterest, setSettleInterest] = useState("0,00");
  const [settleDiscount, setSettleDiscount] = useState("0,00");
  const [settleFee, setSettleFee] = useState("0,00");
  const [settleDocRef, setSettleDocRef] = useState("");
  const [settleModalError, setSettleModalError] = useState<string | null>(null);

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
      const initialParties = res.data?.deps?.parties || [];
      if (initialParties.length > 0) {
        setPartyLabelCache((prev) => {
          const next = { ...prev };
          for (const p of initialParties) {
            const label = String(p.display_name || p.trade_name || p.name || "").trim();
            if (label) next[String(p.id)] = label;
          }
          return next;
        });
      }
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

  const deps = payload?.deps || {};
  const accounts: any[] = deps.accounts || [];
  const categories: any[] = (deps.categories || []).filter((c: any) =>
    isPayable ? c.category_type === "expense" : c.category_type === "income"
  );
  const costCenters: any[] = deps.cost_centers || [];
  const parties: any[] = deps.parties || [];
  const paymentMethods: any[] = deps.payment_methods || [];

  const autoActionHandledRef = useRef(false);

  const handleOpenCreateEntry = useCallback(() => {
    setEditingEntryId(null);
    setEditingEntryRecord(null);
    setEntryModalTab("details");
    setShowTitleAttachmentsModal(false);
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
    setEntryModalError(null);
    setEntryModalNotice(null);
    setShowQuickParty(false);
    setSettlingEntry(null);
    setShowEntryForm(true);
  }, [accounts, categories, costCenters, parties, paymentMethods]);

  useEffect(() => {
    if (autoActionHandledRef.current || !payload || typeof window === "undefined") {
      return;
    }
    const params = new URLSearchParams(window.location.search);
    if (params.get("action") === "new") {
      autoActionHandledRef.current = true;
      handleOpenCreateEntry();
      params.delete("action");
      const nextSearch = params.toString();
      const nextUrl = `${window.location.pathname}${nextSearch ? `?${nextSearch}` : ""}${window.location.hash}`;
      window.history.replaceState({}, "", nextUrl);
    }
  }, [payload, handleOpenCreateEntry]);

  const refreshEditingEntry = useCallback(
    async (entryId: string) => {
      if (!activeWorkspace) return;
      try {
        const res = await AXIOS_INSTANCE.get(
          `/api/v1/workspaces/${activeWorkspace.id}/financas/entries/${entryId}`
        );
        if (res.data?.entry) {
          setEditingEntryRecord(res.data.entry);
        }
      } catch {
        // Fallback silencioso para manter o registro local visível
      }
    },
    [activeWorkspace]
  );

  const handleOpenEditEntry = (row: any) => {
    setEditingEntryId(row.id);
    setEditingEntryRecord(row);
    setEntryModalTab("details");
    setShowTitleAttachmentsModal(false);
    setEditingExternalSource(row.external_source || null);
    setEditingExternalMeta(
      row.external_metadata && typeof row.external_metadata === "object"
        ? row.external_metadata
        : null
    );
    setDescription(row.description || "");
    setDocumentNumber(row.document_number || "");
    setPartyId(row.party_id || "");
    if (row.party_id && row.party_name) {
      setPartyLabelCache((prev) => ({
        ...prev,
        [String(row.party_id)]: String(row.party_name),
      }));
    }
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
    setEntryModalError(null);
    setEntryModalNotice(null);
    setShowQuickParty(false);
    setSettlingEntry(null);
    setShowEntryForm(true);
    void refreshEditingEntry(row.id);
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
    setEntryModalError(null);
    setEntryModalNotice(null);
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
      setEntryModalNotice(`Favorecido "${created.display_name}" cadastrado com sucesso!`);
    } catch (err: any) {
      setEntryModalError(err?.response?.data?.detail || "Erro ao cadastrar favorecido.");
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

  const submitEntry = async (keepOpenAfterSave: boolean) => {
    if (!activeWorkspace) return;
    setEntryModalError(null);
    setEntryModalNotice(null);

    if (!description.trim()) {
      setEntryModalError("Informe a descrição do lançamento.");
      return;
    }
    const amt = parseBrlNumber(originalAmount);
    if (amt <= 0) {
      setEntryModalError("Informe um valor maior que zero.");
      return;
    }

    let allocationsPayload:
      | Array<{ category_id?: string; cost_center_id?: string; amount: number; percentage?: number }>
      | undefined;

    if (useAllocations) {
      if (allocationLines.length === 0) {
        setEntryModalError("Adicione ao menos uma linha no rateio.");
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
          setEntryModalError(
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
        setEntryModalError(
          `A soma do rateio (R$ ${formatBrl(sumAlloc)}) deve ser igual ao valor do título (R$ ${formatBrl(amt)}).`
        );
        return;
      }
      allocationsPayload = mapped;
    } else if (editingEntryId) {
      allocationsPayload = [];
    }

    setSubmitting(true);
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
        setShowEntryForm(false);
        setShowQuickParty(false);
        await fetchEntries();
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
        await fetchEntries();
        if (keepOpenAfterSave) {
          setDescription("");
          setDocumentNumber("");
          setOriginalAmount("");
          setObservations("");
          setUseAllocations(false);
          setAllocationLines([]);
          setSettleNow(false);
          setRecurrenceType("single");
          setInstallmentTotal("2");
          setEntryModalNotice(
            res.data?.message || "Título registrado. Pronto para o próximo lançamento."
          );
        } else {
          setFeedback(res.data?.message || "Título registrado.");
          setShowEntryForm(false);
          setShowQuickParty(false);
        }
      }
    } catch (err: any) {
      setEntryModalError(err?.response?.data?.detail || "Falha ao salvar título.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleOpenSettlement = (row: any) => {
    setShowEntryForm(false);
    setShowQuickParty(false);
    setSettleModalError(null);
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
    if (!activeWorkspace || !settlingEntry) return;
    setSettleModalError(null);

    if (!settleAccountId) {
      setSettleModalError("Selecione a conta / carteira da movimentação.");
      return;
    }
    const principal = parseBrlNumber(settlePrincipal);
    const interest = parseBrlNumber(settleInterest);
    const discount = parseBrlNumber(settleDiscount);
    const fee = Math.max(0, parseBrlNumber(settleFee));
    if (principal <= 0) {
      setSettleModalError("Informe um valor amortizado maior que zero.");
      return;
    }

    setSubmitting(true);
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
      setSettleModalError(err?.response?.data?.detail || "Erro ao registrar baixa do título.");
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

  const handlePartySearchChange = useCallback(
    (q: string) => {
      if (partySearchTimerRef.current) {
        clearTimeout(partySearchTimerRef.current);
        partySearchTimerRef.current = null;
      }
      const trimmed = q.trim();
      if (!trimmed || !activeWorkspace) {
        setRemoteParties(null);
        setPartySearchLoading(false);
        return;
      }
      setPartySearchLoading(true);
      partySearchTimerRef.current = setTimeout(async () => {
        try {
          const res = await AXIOS_INSTANCE.get(
            `/api/v1/workspaces/${activeWorkspace.id}/financas/parties`,
            { params: { q: trimmed } }
          );
          const list = Array.isArray(res.data) ? res.data : [];
          setRemoteParties(list);
          if (list.length > 0) {
            setPartyLabelCache((prev) => {
              const next = { ...prev };
              for (const p of list) {
                const label = String(p.display_name || p.trade_name || p.name || "").trim();
                if (label) next[String(p.id)] = label;
              }
              return next;
            });
          }
        } catch (err) {
          console.error("Erro ao buscar pessoas:", err);
        } finally {
          setPartySearchLoading(false);
        }
      }, 250);
    },
    [activeWorkspace]
  );

  useEffect(() => {
    return () => {
      if (partySearchTimerRef.current) {
        clearTimeout(partySearchTimerRef.current);
      }
    };
  }, []);

  const partyOptions: SearchableOption[] = useMemo(
    () => (remoteParties ?? parties).map(formatPartyOption),
    [remoteParties, parties]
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
      const opt = partyOptions.find((item) => item.value === String(partyFilter));
      const p = parties.find((item: any) => String(item.id) === String(partyFilter));
      chips.push({
        key: "party",
        label: `${isPayable ? "Fornecedor" : "Cliente"}: ${
          opt?.label || p?.display_name || partyLabelCache[partyFilter] || partyFilter
        }`,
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
    partyOptions,
    partyLabelCache,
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

      {/* Modal Tela Cheia de Criação / Edição de Título */}
      <Modal
        open={showEntryForm}
        onClose={() => {
          if (!submitting) {
            setShowEntryForm(false);
            setShowQuickParty(false);
          }
        }}
        size="full"
        closeOnBackdrop={false}
        icon={<IconFileInvoice className="h-4 w-4" />}
        title={
          editingEntryId
            ? "Editar Título Financeiro"
            : isPayable
              ? "Novo Lançamento de Contas a Pagar"
              : "Novo Lançamento de Contas a Receber"
        }
        subtitle="Suporta lançamento único, parcelado ou recorrente, rateio multi-categoria e cadastro rápido por CNPJ."
        headerActions={
          entryModalTab === "details" || !editingEntryId ? (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setShowQuickParty((v) => !v)}
            >
              <IconUserPlus className="mr-1.5 h-3.5 w-3.5" />
              {isPayable ? "Novo Fornecedor (CNPJ)" : "Novo Cliente (CNPJ)"}
            </Button>
          ) : undefined
        }
        bodyClassName="p-5 sm:p-6 pb-20"
        footer={
          editingEntryId && entryModalTab === "settlements" ? (
            <>
              <div className="text-xs text-muted-foreground">
                Alterações nas baixas atualizam automaticamente o saldo e a situação deste título.
              </div>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => {
                  setShowEntryForm(false);
                  setShowQuickParty(false);
                }}
              >
                Fechar
              </Button>
            </>
          ) : (
            <>
              <div className="text-xs text-muted-foreground">
                {editingEntryId
                  ? "As alterações serão salvas diretamente no lançamento selecionado."
                  : isPayable
                    ? "Preencha os dados do compromisso e salve para registrar em Contas a Pagar."
                    : "Preencha os dados do recebível e salve para registrar em Contas a Receber."}
              </div>
              <div className="flex items-center gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={submitting}
                  onClick={() => {
                    setShowEntryForm(false);
                    setShowQuickParty(false);
                  }}
                >
                  Cancelar
                </Button>
                {!editingEntryId && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={submitting}
                    onClick={() => void submitEntry(true)}
                  >
                    Criar e adicionar outro
                  </Button>
                )}
                <Button type="submit" form="financas-entry-form" size="sm" disabled={submitting}>
                  {submitting ? "Salvando..." : "Salvar"}
                </Button>
              </div>
            </>
          )
        }
      >
        <div className="mx-auto max-w-5xl space-y-6">
          {editingEntryId && (
            <div
              role="tablist"
              aria-label="Seções do título"
              className="flex items-center gap-1 border-b border-border"
            >
              <button
                type="button"
                role="tab"
                aria-selected={entryModalTab === "details"}
                onClick={() => setEntryModalTab("details")}
                className={`border-b-2 px-4 py-2 text-xs transition-colors ${
                  entryModalTab === "details"
                    ? "border-primary font-semibold text-primary"
                    : "border-transparent text-muted-foreground hover:text-foreground"
                }`}
              >
                Dados do Título
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={entryModalTab === "settlements"}
                onClick={() => setEntryModalTab("settlements")}
                className={`border-b-2 px-4 py-2 text-xs transition-colors ${
                  entryModalTab === "settlements"
                    ? "border-primary font-semibold text-primary"
                    : "border-transparent text-muted-foreground hover:text-foreground"
                }`}
              >
                Lançamentos (
                {Array.isArray(editingEntryRecord?.settlements)
                  ? editingEntryRecord.settlements.length
                  : editingEntryRecord?.settlements_count || 0}
                )
              </button>
            </div>
          )}

          {editingEntryId && entryModalTab === "settlements" ? (
            <FinancasTitleSettlementsTab
              workspaceId={activeWorkspace?.id || ""}
              entry={editingEntryRecord || { id: editingEntryId, entry_type: entryType, settlements: [] }}
              accounts={accounts}
              paymentMethods={paymentMethods}
              onChanged={async () => {
                await refreshEditingEntry(editingEntryId);
                await fetchEntries();
              }}
              onOpenAttachments={() => setShowTitleAttachmentsModal(true)}
            />
          ) : (
            <>
          {entryModalError && (
            <div
              role="alert"
              className="rounded-md border border-destructive/40 bg-destructive/10 px-4 py-2.5 text-xs font-medium text-destructive"
            >
              {entryModalError}
            </div>
          )}

          {entryModalNotice && (
            <div
              role="status"
              className="rounded-md border border-emerald-500/40 bg-emerald-500/10 px-4 py-2.5 text-xs font-medium text-emerald-700 dark:text-emerald-300"
            >
              {entryModalNotice}
            </div>
          )}

          {showQuickParty && (
            <div className="rounded-lg border border-primary/30 bg-primary/5 p-4 space-y-3">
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

          <form
            id="financas-entry-form"
            onSubmit={(e) => {
              e.preventDefault();
              void submitEntry(false);
            }}
            className="space-y-6"
          >
            {/* Seção 1: Informações do lançamento */}
            <section className="rounded-lg border border-border bg-background/60 p-4 space-y-4">
              <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground border-b border-border/60 pb-2">
                Informações do lançamento
              </h4>
              <div className="grid grid-cols-1 gap-4 md:grid-cols-4">
                <div className="md:col-span-2 space-y-1">
                  <label
                    htmlFor="entry-description-input"
                    className="text-xs font-normal text-muted-foreground"
                  >
                    Descrição do Lançamento
                  </label>
                  <ClearableInput
                    id="entry-description-input"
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
                    onSearchChange={handlePartySearchChange}
                    loading={partySearchLoading}
                    selectedLabel={partyId ? partyLabelCache[partyId] : undefined}
                    placeholder={isPayable ? "Selecionar Fornecedor..." : "Selecionar Cliente..."}
                    searchPlaceholder="Buscar em Pessoas (nome ou CPF/CNPJ)..."
                  />
                </div>

                <div className="space-y-1">
                  <label
                    htmlFor="entry-amount-input"
                    className="text-xs font-normal text-muted-foreground"
                  >
                    Valor (R$)
                  </label>
                  <ClearableInput
                    id="entry-amount-input"
                    value={originalAmount}
                    onChange={(e) => setOriginalAmount(e.target.value)}
                    onClear={() => setOriginalAmount("")}
                    placeholder="Ex: 1.250,00"
                    required
                  />
                </div>

                <div className="space-y-1">
                  <label
                    htmlFor="entry-competence-date-input"
                    className="text-xs font-normal text-muted-foreground"
                  >
                    Data de Competência
                  </label>
                  <MaskedInput
                    id="entry-competence-date-input"
                    mask="date"
                    value={competenceDate}
                    onChange={(e) => setCompetenceDate(e.target.value)}
                  />
                </div>

                <div className="space-y-1">
                  <label
                    htmlFor="entry-due-date-input"
                    className="text-xs font-normal text-muted-foreground"
                  >
                    Data de Vencimento
                  </label>
                  <MaskedInput
                    id="entry-due-date-input"
                    mask="date"
                    value={dueDate}
                    onChange={(e) => setDueDate(e.target.value)}
                    required
                  />
                </div>

                <div className="md:col-span-2 space-y-1">
                  <label
                    htmlFor="entry-doc-number-input"
                    className="text-xs font-normal text-muted-foreground"
                  >
                    Nº Documento / NF / Boleto
                  </label>
                  <ClearableInput
                    id="entry-doc-number-input"
                    value={documentNumber}
                    onChange={(e) => setDocumentNumber(e.target.value)}
                    onClear={() => setDocumentNumber("")}
                    placeholder="NF-00123"
                  />
                </div>
              </div>
            </section>

            {/* Seção 2: Classificação e Rateio */}
            <section className="rounded-lg border border-border bg-background/60 p-4 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/60 pb-2">
                <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                  Classificação e Rateio
                </h4>
                <div className="flex items-center gap-2">
                  <span className="text-xs text-muted-foreground">
                    Ratear entre múltiplas categorias / centros de custo
                  </span>
                  <Switch checked={useAllocations} onCheckedChange={handleToggleAllocations} />
                </div>
              </div>

              {!useAllocations ? (
                <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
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
                </div>
              ) : (
                <div className="space-y-2">
                  <div className="text-[11px] text-muted-foreground">
                    Distribua o valor total do título em múltiplas classificações proporcionais.
                  </div>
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
            </section>

            {/* Seção 3: Pagamento e Recorrência */}
            <section className="rounded-lg border border-border bg-background/60 p-4 space-y-4">
              <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground border-b border-border/60 pb-2">
                Pagamento e Recorrência
              </h4>
              <div className="grid grid-cols-1 gap-4 md:grid-cols-4">
                <div className="md:col-span-2 space-y-1">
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

                <div className="md:col-span-2 space-y-1">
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

                    <div className="md:col-span-2 flex items-center justify-between rounded-md border border-border bg-card px-3 py-2 self-end">
                      <span className="text-xs font-medium text-foreground">
                        {isPayable ? "Já foi pago (baixar agora)" : "Já foi recebido (baixar agora)"}
                      </span>
                      <Switch checked={settleNow} onCheckedChange={setSettleNow} />
                    </div>
                  </>
                )}
              </div>
            </section>

            {/* Seção 4: Observações e Anexos */}
            <section className="rounded-lg border border-border bg-background/60 p-4 space-y-4">
              <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground border-b border-border/60 pb-2">
                Observações e Anexos
              </h4>

              <div className="space-y-1">
                <label
                  htmlFor="entry-observations-input"
                  className="text-xs font-normal text-muted-foreground"
                >
                  Observações
                </label>
                <textarea
                  id="entry-observations-input"
                  value={observations}
                  onChange={(e) => setObservations(e.target.value)}
                  rows={3}
                  placeholder="Anotações internas, referências ou detalhes adicionais do lançamento..."
                  className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs text-foreground placeholder:text-muted-foreground focus:outline-none focus:border-primary focus:ring-1 focus:ring-primary/30"
                />
              </div>

              {editingEntryId && editingExternalSource === "conta_azul" && editingExternalMeta && (
                <div className="rounded-lg border border-border bg-muted/20 p-3 text-xs space-y-1.5">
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
                  <div className="rounded-md border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-[11px] text-foreground space-y-1">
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
                <div className="pt-1">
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
            </section>
          </form>
            </>
          )}
        </div>
      </Modal>

      {/* Modal de Comprovantes do Título (aberto pela aba Lançamentos) */}
      <Modal
        open={Boolean(showTitleAttachmentsModal && editingEntryId)}
        onClose={() => setShowTitleAttachmentsModal(false)}
        size="lg"
        closeOnBackdrop
        icon={<IconPaperclip className="h-4 w-4" />}
        title={`Comprovantes — ${editingEntryRecord?.code || description || "Título"}`}
        subtitle="Acervo unificado de notas fiscais, boletos e comprovantes deste título."
      >
        {editingEntryId && (
          <EntityAttachments
            entityType="financas"
            entityId={editingEntryId}
            entityLabel={description || editingEntryRecord?.description || "Título Financeiro"}
            contextGroup="lancamentos"
            targetRoute={isPayable ? "/fin/pagar" : "/fin/receber"}
            defaultCategory="comprovante"
            title="Notas Fiscais, Boletos & Comprovantes"
          />
        )}
      </Modal>

      {/* Modal de Baixa Parcial ou Total */}
      <Modal
        open={Boolean(settlingEntry)}
        onClose={() => {
          if (!submitting) setSettlingEntry(null);
        }}
        size="lg"
        closeOnBackdrop={false}
        icon={<IconCash className="h-4 w-4" />}
        title={
          settlingEntry
            ? `Registrar Baixa — ${settlingEntry.description} (${settlingEntry.code})`
            : "Registrar Baixa"
        }
        subtitle={
          settlingEntry ? (
            <>
              Saldo em aberto atual: <strong>R$ {formatBrl(settlingEntry.balance_amount)}</strong>. Você pode registrar uma baixa parcial ou total.
            </>
          ) : undefined
        }
        bodyClassName="p-5 pb-16"
        footer={
          <>
            <div className="text-xs text-muted-foreground">
              Líquido no caixa:{" "}
              <strong className="font-mono text-foreground">R$ {formatBrl(settleNetPreview)}</strong>
            </div>
            <div className="flex items-center gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={submitting}
                onClick={() => setSettlingEntry(null)}
              >
                Cancelar
              </Button>
              <Button
                type="submit"
                form="financas-settlement-form"
                size="sm"
                disabled={submitting}
              >
                <IconCheck className="mr-1.5 h-4 w-4" />
                Confirmar Baixa no Caixa
              </Button>
            </div>
          </>
        }
      >
        {settlingEntry && (
          <form
            id="financas-settlement-form"
            onSubmit={handleSaveSettlement}
            className="space-y-4"
          >
            {settleModalError && (
              <div
                role="alert"
                className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs font-medium text-destructive"
              >
                {settleModalError}
              </div>
            )}

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div className="sm:col-span-2 space-y-1">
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
                <label
                  htmlFor="settle-principal-input"
                  className="text-xs font-normal text-muted-foreground"
                >
                  Valor Amortizado (R$)
                </label>
                <ClearableInput
                  id="settle-principal-input"
                  value={settlePrincipal}
                  onChange={(e) => setSettlePrincipal(e.target.value)}
                  onClear={() => setSettlePrincipal(formatBrl(settlingEntry.balance_amount))}
                  required
                />
              </div>
              <div className="space-y-1">
                <label
                  htmlFor="settle-date-input"
                  className="text-xs font-normal text-muted-foreground"
                >
                  Data da Baixa
                </label>
                <MaskedInput
                  id="settle-date-input"
                  mask="date"
                  value={settleDate}
                  onChange={(e) => setSettleDate(e.target.value)}
                />
              </div>
              <div className="space-y-1">
                <label
                  htmlFor="settle-interest-input"
                  className="text-xs font-normal text-muted-foreground"
                >
                  Juros / Multa (+)
                </label>
                <ClearableInput
                  id="settle-interest-input"
                  value={settleInterest}
                  onChange={(e) => setSettleInterest(e.target.value)}
                  onClear={() => setSettleInterest("0,00")}
                />
              </div>
              <div className="space-y-1">
                <label
                  htmlFor="settle-discount-input"
                  className="text-xs font-normal text-muted-foreground"
                >
                  Desconto (-)
                </label>
                <ClearableInput
                  id="settle-discount-input"
                  value={settleDiscount}
                  onChange={(e) => setSettleDiscount(e.target.value)}
                  onClear={() => setSettleDiscount("0,00")}
                />
              </div>
              <div className="space-y-1">
                <label
                  htmlFor="settle-fee-input"
                  className="text-xs font-normal text-muted-foreground"
                >
                  {isPayable ? "Taxa / Tarifa (+)" : "Taxa / Tarifa (-)"}
                </label>
                <ClearableInput
                  id="settle-fee-input"
                  value={settleFee}
                  onChange={(e) => setSettleFee(e.target.value)}
                  onClear={() => setSettleFee("0,00")}
                />
              </div>
              <div className="space-y-1">
                <label
                  htmlFor="settle-doc-ref-input"
                  className="text-xs font-normal text-muted-foreground"
                >
                  Nº Documento / Comprovante
                </label>
                <ClearableInput
                  id="settle-doc-ref-input"
                  value={settleDocRef}
                  onChange={(e) => setSettleDocRef(e.target.value)}
                  onClear={() => setSettleDocRef("")}
                />
              </div>
            </div>

            <div className="pt-1">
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
          </form>
        )}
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
        }
        hasMoreFiltersActive={hasAdvancedFilterActive}
        onClearAllFilters={handleClearAllFilters}
        chips={activeFilterChips}
        moreFiltersContent={
          <>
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
              <SearchableSelect
                options={partyOptions}
                value={partyFilter === "all" ? "" : partyFilter}
                onChange={(val) => setPartyFilter(val || "all")}
                onSearchChange={handlePartySearchChange}
                loading={partySearchLoading}
                selectedLabel={
                  partyFilter !== "all" ? partyLabelCache[partyFilter] : undefined
                }
                placeholder={isPayable ? "Todos os fornecedores" : "Todos os clientes"}
                searchPlaceholder="Buscar em Pessoas (nome ou CPF/CNPJ)..."
                triggerClassName="h-8 rounded-lg"
              />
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
          </>
        }
        totals={[
          {
            key: "overdue",
            label: "Vencidos (R$)",
            value: formatBrl(metrics.overdue_amount),
            valueClassName: "text-rose-600 dark:text-rose-400",
            title: `Filtrar Vencidos (${metrics.overdue_count} títulos)`,
            active: statusTab === "overdue",
            activeClassName: "bg-rose-500/10",
            onClick: () => setStatusTab((prev) => (prev === "overdue" ? "all" : "overdue")),
          },
          {
            key: "due_today",
            label: "Vencem hoje (R$)",
            value: formatBrl(metrics.due_today_amount),
            valueClassName: "text-amber-600 dark:text-amber-400",
            title: `Filtrar Vencem hoje (${metrics.due_today_count} títulos)`,
            active: statusTab === "due_today",
            activeClassName: "bg-amber-500/10",
            onClick: () => setStatusTab((prev) => (prev === "due_today" ? "all" : "due_today")),
          },
          {
            key: "open",
            label: isPayable ? "A pagar em aberto (R$)" : "A receber em aberto (R$)",
            value: formatBrl(metrics.open_amount),
            valueClassName: "text-amber-600 dark:text-amber-400",
            title: `Filtrar Em aberto (${metrics.open_count} títulos)`,
            active: statusTab === "open",
            activeClassName: "bg-amber-500/10",
            onClick: () => setStatusTab((prev) => (prev === "open" ? "all" : "open")),
          },
          {
            key: "paid",
            label: isPayable ? "Pagos (R$)" : "Recebidos (R$)",
            value: formatBrl(metrics.paid_amount),
            valueClassName: "text-emerald-600 dark:text-emerald-400",
            title: `Filtrar ${isPayable ? "Pagos" : "Recebidos"} (${metrics.paid_count} títulos)`,
            active: statusTab === "paid",
            activeClassName: "bg-emerald-500/10",
            onClick: () => setStatusTab((prev) => (prev === "paid" ? "all" : "paid")),
          },
          {
            key: "total",
            label: "Total do período (R$)",
            value: formatBrl(metrics.total_amount),
            valueClassName: "text-foreground dark:text-primary",
            highlight: true,
            tooltip: `Total de títulos: ${metrics.total_count} | Em aberto: ${metrics.open_count} | Vencidos: ${metrics.overdue_count} | ${isPayable ? "Pagos" : "Recebidos"}: ${metrics.paid_count}`,
            onClick: () => setStatusTab("all"),
          },
        ]}
      />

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
                  <th className="px-4 py-3 font-semibold whitespace-nowrap w-px">Vencimento</th>
                  <th className="px-4 py-3 font-semibold whitespace-nowrap">Resumo de Lançamento</th>
                  <th className="px-4 py-3 font-semibold whitespace-nowrap">
                    {isPayable ? "Fornecedor" : "Cliente"}
                  </th>
                  <th className="px-4 py-3 text-right font-semibold whitespace-nowrap w-px">
                    Valor Original
                  </th>
                  <th className="px-4 py-3 text-right font-semibold whitespace-nowrap w-px">
                    {isPayable ? "Pago" : "Recebido"}
                  </th>
                  <th className="px-4 py-3 text-right font-semibold whitespace-nowrap w-px">
                    Saldo Aberto
                  </th>
                  <th className="px-4 py-3 font-semibold whitespace-nowrap w-px">Situação</th>
                  <th className="px-4 py-3 text-right font-semibold whitespace-nowrap w-px">
                    Ações
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {rows.map((r) => {
                  const isPaid = r.status === "paid";
                  const isCancelled = r.status === "cancelled";
                  const isOverdue = r.is_overdue;
                  const fullDescription = String(r.description || "").trim();
                  const displayDescription = truncateSummaryText(fullDescription);
                  const classificationSummary = [r.category_name, r.cost_center_name]
                    .filter((part): part is string => typeof part === "string" && part.trim().length > 0)
                    .join(" • ");
                  const displayClassification = classificationSummary
                    ? truncateSummaryText(classificationSummary)
                    : "--";
                  const hasMultipleAllocations = Array.isArray(r.allocations) && r.allocations.length > 1;
                  return (
                    <tr key={r.id} className="hover:bg-muted/30">
                      <td className="px-4 py-3 font-mono whitespace-nowrap w-px">
                        <div className={isOverdue ? "font-bold text-rose-600" : "text-foreground"}>
                          {formatDateBr(r.due_date)}
                        </div>
                        {r.last_settlement_date && (
                          <div className="text-[10px] text-emerald-600">
                            PG: {formatDateBr(r.last_settlement_date)}
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <button
                          type="button"
                          onClick={() => handleOpenEditEntry(r)}
                          className={`block text-left font-semibold whitespace-nowrap transition-colors hover:text-primary hover:underline cursor-pointer ${
                            isCancelled ? "line-through text-muted-foreground" : "text-foreground"
                          }`}
                          title={fullDescription || undefined}
                        >
                          {displayDescription}
                        </button>
                        <div
                          className="text-[11px] text-muted-foreground whitespace-nowrap"
                          title={
                            hasMultipleAllocations
                              ? r.allocations
                                  .map(
                                    (a: any) =>
                                      `${a.category_name || a.cost_center_name || "Item"}: R$ ${formatBrl(a.amount)}`
                                  )
                                  .join(" | ")
                              : classificationSummary || undefined
                          }
                        >
                          {displayClassification}
                          {hasMultipleAllocations && (
                            <span className="ml-1 text-[10px] font-medium text-primary">
                              (+{r.allocations.length - 1} rateios)
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-muted-foreground">
                        <div
                          className="font-medium text-foreground truncate max-w-[220px]"
                          title={r.party_name || undefined}
                        >
                          {r.party_name}
                        </div>
                        {r.party_document && (
                          <div className="font-mono text-[10px] whitespace-nowrap">
                            {r.party_document}
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-3 text-right font-mono whitespace-nowrap w-px tabular-nums">
                        R$ {formatBrl(r.original_amount)}
                      </td>
                      <td className="px-4 py-3 text-right font-mono text-emerald-600 whitespace-nowrap w-px tabular-nums">
                        <div>R$ {formatBrl(r.paid_amount)}</div>
                        {Number(r.fee_amount || 0) > 0 && (
                          <div className="text-[10px] text-muted-foreground whitespace-nowrap">
                            Taxa: R$ {formatBrl(r.fee_amount)}
                          </div>
                        )}
                      </td>
                      <td
                        className={`px-4 py-3 text-right font-mono font-bold whitespace-nowrap w-px tabular-nums ${
                          r.balance_amount > 0
                            ? isOverdue
                              ? "text-rose-600"
                              : "text-amber-600"
                            : "text-muted-foreground"
                        }`}
                      >
                        R$ {formatBrl(r.balance_amount)}
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap w-px">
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
                      <td className="px-4 py-3 text-right whitespace-nowrap w-px">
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

export interface FinancasTitleEditModalProps {
  open: boolean;
  workspaceId: string;
  entryId: string | null;
  initialTab?: "details" | "settlements";
  initialEditingSettlementId?: string | null;
  onClose: () => void;
  onChanged: () => Promise<void> | void;
}

export const FinancasTitleEditModal: React.FC<FinancasTitleEditModalProps> = ({
  open,
  workspaceId,
  entryId,
  initialTab = "details",
  initialEditingSettlementId = null,
  onClose,
  onChanged,
}) => {
  const [activeTab, setActiveTab] = useState<"details" | "settlements">(initialTab);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [entryRecord, setEntryRecord] = useState<any | null>(null);
  const [deps, setDeps] = useState<any>({
    accounts: [],
    categories: [],
    cost_centers: [],
    parties: [],
    payment_methods: [],
  });
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [noticeMsg, setNoticeMsg] = useState<string | null>(null);
  const [showAttachmentsModal, setShowAttachmentsModal] = useState(false);

  const [description, setDescription] = useState("");
  const [documentNumber, setDocumentNumber] = useState("");
  const [originalAmount, setOriginalAmount] = useState("");
  const [dueDate, setDueDate] = useState(() => todayBrDate());
  const [competenceDate, setCompetenceDate] = useState(() => todayBrDate());
  const [partyId, setPartyId] = useState("");
  const [partyLabelCache, setPartyLabelCache] = useState<Record<string, string>>({});
  const [remoteParties, setRemoteParties] = useState<any[] | null>(null);
  const [partySearchLoading, setPartySearchLoading] = useState(false);
  const partySearchTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [categoryId, setCategoryId] = useState("");
  const [costCenterId, setCostCenterId] = useState("");
  const [observations, setObservations] = useState("");

  const populateForm = useCallback((entry: any) => {
    setDescription(entry?.description || "");
    setDocumentNumber(entry?.document_number || "");
    setOriginalAmount(formatBrl(entry?.original_amount));
    setDueDate(entry?.due_date ? formatDateBr(entry.due_date) : todayBrDate());
    setCompetenceDate(
      entry?.competence_date
        ? formatDateBr(entry.competence_date)
        : entry?.due_date
          ? formatDateBr(entry.due_date)
          : todayBrDate()
    );
    setPartyId(entry?.party_id ? String(entry.party_id) : "");
    if (entry?.party_id && entry?.party_name) {
      setPartyLabelCache((prev) => ({
        ...prev,
        [String(entry.party_id)]: String(entry.party_name),
      }));
    }
    setCategoryId(entry?.category_id ? String(entry.category_id) : "");
    setCostCenterId(entry?.cost_center_id ? String(entry.cost_center_id) : "");
    setObservations(entry?.observations || "");
  }, []);

  const loadDetail = useCallback(
    async (populateFields: boolean) => {
      if (!workspaceId || !entryId) return;
      setLoading(true);
      setErrorMsg(null);
      try {
        const res = await AXIOS_INSTANCE.get(
          `/api/v1/workspaces/${workspaceId}/financas/entries/${entryId}`
        );
        const nextEntry = res.data?.entry || null;
        setEntryRecord(nextEntry);
        if (res.data?.deps) {
          setDeps(res.data.deps);
          const initialParties = res.data.deps.parties || [];
          if (initialParties.length > 0) {
            setPartyLabelCache((prev) => {
              const next = { ...prev };
              for (const p of initialParties) {
                const label = String(p.display_name || p.trade_name || p.name || "").trim();
                if (label) next[String(p.id)] = label;
              }
              return next;
            });
          }
        }
        if (populateFields && nextEntry) {
          populateForm(nextEntry);
        }
      } catch (err: any) {
        setErrorMsg(
          err?.response?.data?.detail ||
            err?.response?.data?.message ||
            "Não foi possível carregar os dados do título."
        );
      } finally {
        setLoading(false);
      }
    },
    [workspaceId, entryId, populateForm]
  );

  useEffect(() => {
    if (!open || !entryId) return;
    setActiveTab(initialTab);
    setNoticeMsg(null);
    setErrorMsg(null);
    setShowAttachmentsModal(false);
    void loadDetail(true);
  }, [open, entryId, initialTab, loadDetail]);

  useEffect(() => {
    return () => {
      if (partySearchTimerRef.current) {
        clearTimeout(partySearchTimerRef.current);
      }
    };
  }, []);

  const handlePartySearchChange = useCallback(
    (q: string) => {
      if (partySearchTimerRef.current) {
        clearTimeout(partySearchTimerRef.current);
        partySearchTimerRef.current = null;
      }
      const trimmed = q.trim();
      if (!trimmed || !workspaceId) {
        setRemoteParties(null);
        setPartySearchLoading(false);
        return;
      }
      setPartySearchLoading(true);
      partySearchTimerRef.current = setTimeout(async () => {
        try {
          const res = await AXIOS_INSTANCE.get(
            `/api/v1/workspaces/${workspaceId}/financas/parties`,
            { params: { q: trimmed } }
          );
          const list = Array.isArray(res.data) ? res.data : [];
          setRemoteParties(list);
          if (list.length > 0) {
            setPartyLabelCache((prev) => {
              const next = { ...prev };
              for (const p of list) {
                const label = String(p.display_name || p.trade_name || p.name || "").trim();
                if (label) next[String(p.id)] = label;
              }
              return next;
            });
          }
        } catch {
          // ignore
        } finally {
          setPartySearchLoading(false);
        }
      }, 250);
    },
    [workspaceId]
  );

  const isPayable = entryRecord?.entry_type !== "receivable";
  const partyOptions: SearchableOption[] = useMemo(
    () => (remoteParties ?? deps.parties ?? []).map(formatPartyOption),
    [remoteParties, deps.parties]
  );
  const categoryOptions: SearchableOption[] = useMemo(
    () =>
      (deps.categories || [])
        .filter((c: any) => !c.has_children && c.can_receive_entries !== false)
        .map((c: any) => ({
          value: String(c.id),
          label: `${c.code ? `${c.code} · ` : ""}${c.full_path || c.name}`,
        })),
    [deps.categories]
  );
  const costCenterOptions: SearchableOption[] = useMemo(
    () =>
      (deps.cost_centers || []).map((cc: any) => ({
        value: String(cc.id),
        label: `${cc.code ? `${cc.code} · ` : ""}${cc.name}`,
      })),
    [deps.cost_centers]
  );

  const handleSaveDetails = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !entryId) return;
    setErrorMsg(null);
    setNoticeMsg(null);
    if (!description.trim()) {
      setErrorMsg("Informe a descrição do título.");
      return;
    }
    const amt = parseBrlNumber(originalAmount);
    if (amt <= 0) {
      setErrorMsg("Informe um valor maior que zero.");
      return;
    }
    setSaving(true);
    try {
      await AXIOS_INSTANCE.patch(
        `/api/v1/workspaces/${workspaceId}/financas/entries/${entryId}`,
        {
          description: description.trim(),
          document_number: documentNumber.trim() || null,
          original_amount: amt,
          due_date: brDateToIso(dueDate),
          competence_date: brDateToIso(competenceDate),
          party_id: partyId || null,
          category_id: categoryId || null,
          cost_center_id: costCenterId || null,
          observations: observations.trim() || null,
        }
      );
      setNoticeMsg("Título atualizado com sucesso.");
      await loadDetail(true);
      await onChanged();
    } catch (err: any) {
      setErrorMsg(
        err?.response?.data?.detail ||
          err?.response?.data?.message ||
          "Erro ao atualizar título."
      );
    } finally {
      setSaving(false);
    }
  };

  const settlementsCount = Array.isArray(entryRecord?.settlements)
    ? entryRecord.settlements.length
    : entryRecord?.settlements_count || 0;

  return (
    <>
      <Modal
        open={open && Boolean(entryId)}
        onClose={() => {
          if (!saving) onClose();
        }}
        size="full"
        closeOnBackdrop={false}
        icon={<IconFileInvoice className="h-4 w-4" />}
        title={
          entryRecord?.code
            ? `Editar Título Financeiro — ${entryRecord.code}`
            : "Editar Título Financeiro"
        }
        subtitle="Gerencie os dados cadastrais do título e todas as baixas (lançamentos) em um único lugar."
        bodyClassName="p-5 sm:p-6 pb-20"
        footer={
          activeTab === "settlements" ? (
            <>
              <div className="text-xs text-muted-foreground">
                Alterações nas baixas atualizam automaticamente o saldo e a situação deste título.
              </div>
              <Button type="button" variant="outline" size="sm" onClick={onClose}>
                Fechar
              </Button>
            </>
          ) : (
            <>
              <div className="text-xs text-muted-foreground">
                As alterações serão salvas diretamente no título selecionado.
              </div>
              <div className="flex items-center gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={saving}
                  onClick={onClose}
                >
                  Cancelar
                </Button>
                <Button
                  type="submit"
                  form="financas-unified-title-form"
                  size="sm"
                  disabled={saving || loading}
                >
                  {saving ? "Salvando..." : "Salvar"}
                </Button>
              </div>
            </>
          )
        }
      >
        <div className="mx-auto max-w-5xl space-y-5">
          <div
            role="tablist"
            aria-label="Seções do título"
            className="flex items-center gap-1 border-b border-border"
          >
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "details"}
              onClick={() => setActiveTab("details")}
              className={`border-b-2 px-4 py-2 text-xs transition-colors ${
                activeTab === "details"
                  ? "border-primary font-semibold text-primary"
                  : "border-transparent text-muted-foreground hover:text-foreground"
              }`}
            >
              Dados do Título
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "settlements"}
              onClick={() => setActiveTab("settlements")}
              className={`border-b-2 px-4 py-2 text-xs transition-colors ${
                activeTab === "settlements"
                  ? "border-primary font-semibold text-primary"
                  : "border-transparent text-muted-foreground hover:text-foreground"
              }`}
            >
              Lançamentos ({settlementsCount})
            </button>
          </div>

          {errorMsg && (
            <div
              role="alert"
              className="rounded-md border border-destructive/40 bg-destructive/10 px-4 py-2.5 text-xs font-medium text-destructive"
            >
              {errorMsg}
            </div>
          )}

          {noticeMsg && (
            <div
              role="status"
              className="rounded-md border border-emerald-500/40 bg-emerald-500/10 px-4 py-2.5 text-xs font-medium text-emerald-700 dark:text-emerald-300"
            >
              {noticeMsg}
            </div>
          )}

          {loading && !entryRecord ? (
            <div className="flex items-center justify-center gap-2 py-12 text-xs text-muted-foreground">
              <IconRefresh size={15} className="animate-spin" />
              <span>Carregando dados do título...</span>
            </div>
          ) : activeTab === "settlements" && entryRecord ? (
            <FinancasTitleSettlementsTab
              workspaceId={workspaceId}
              entry={entryRecord}
              accounts={deps.accounts || []}
              paymentMethods={deps.payment_methods || []}
              initialEditingSettlementId={initialEditingSettlementId}
              onChanged={async () => {
                await loadDetail(true);
                await onChanged();
              }}
              onOpenAttachments={() => setShowAttachmentsModal(true)}
            />
          ) : (
            <form
              id="financas-unified-title-form"
              onSubmit={handleSaveDetails}
              className="space-y-5"
            >
              <section className="rounded-lg border border-border bg-background/60 p-4 space-y-4">
                <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground border-b border-border/60 pb-2">
                  Informações do título
                </h4>
                <div className="grid grid-cols-1 gap-4 md:grid-cols-4">
                  <div className="md:col-span-2 space-y-1">
                    <label
                      htmlFor="unified-title-description-input"
                      className="text-xs font-normal text-muted-foreground"
                    >
                      Descrição
                    </label>
                    <ClearableInput
                      id="unified-title-description-input"
                      value={description}
                      onChange={(e) => setDescription(e.target.value)}
                      onClear={() => setDescription("")}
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
                      onSearchChange={handlePartySearchChange}
                      loading={partySearchLoading}
                      selectedLabel={partyId ? partyLabelCache[partyId] : undefined}
                      placeholder="Selecione..."
                      searchPlaceholder="Buscar em Pessoas (nome ou CPF/CNPJ)..."
                    />
                  </div>
                  <div className="space-y-1">
                    <label
                      htmlFor="unified-title-amount-input"
                      className="text-xs font-normal text-muted-foreground"
                    >
                      Valor do Título (R$)
                    </label>
                    <ClearableInput
                      id="unified-title-amount-input"
                      inputMode="decimal"
                      value={originalAmount}
                      onChange={(e) => setOriginalAmount(e.target.value)}
                      onClear={() => setOriginalAmount("")}
                      required
                    />
                  </div>
                  <div className="space-y-1">
                    <label
                      htmlFor="unified-title-competence-input"
                      className="text-xs font-normal text-muted-foreground"
                    >
                      Data de Competência
                    </label>
                    <MaskedInput
                      id="unified-title-competence-input"
                      mask="date"
                      value={competenceDate}
                      onChange={(e) => setCompetenceDate(e.target.value)}
                    />
                  </div>
                  <div className="space-y-1">
                    <label
                      htmlFor="unified-title-due-input"
                      className="text-xs font-normal text-muted-foreground"
                    >
                      Data de Vencimento
                    </label>
                    <MaskedInput
                      id="unified-title-due-input"
                      mask="date"
                      value={dueDate}
                      onChange={(e) => setDueDate(e.target.value)}
                      required
                    />
                  </div>
                  <div className="md:col-span-2 space-y-1">
                    <label
                      htmlFor="unified-title-doc-input"
                      className="text-xs font-normal text-muted-foreground"
                    >
                      Nº Documento / NF / Boleto
                    </label>
                    <ClearableInput
                      id="unified-title-doc-input"
                      value={documentNumber}
                      onChange={(e) => setDocumentNumber(e.target.value)}
                      onClear={() => setDocumentNumber("")}
                    />
                  </div>
                </div>
              </section>

              <section className="rounded-lg border border-border bg-background/60 p-4 space-y-4">
                <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground border-b border-border/60 pb-2">
                  Classificação
                </h4>
                <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                  <div className="space-y-1">
                    <label className="text-xs font-normal text-muted-foreground">Categoria</label>
                    <SearchableSelect
                      options={categoryOptions}
                      value={categoryId}
                      onChange={setCategoryId}
                      placeholder="Selecione a categoria..."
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
                      placeholder="Selecione o centro de custo..."
                    />
                  </div>
                </div>
              </section>

              <section className="rounded-lg border border-border bg-background/60 p-4 space-y-4">
                <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground border-b border-border/60 pb-2">
                  Observações e Anexos
                </h4>
                <div className="space-y-1">
                  <label
                    htmlFor="unified-title-obs-input"
                    className="text-xs font-normal text-muted-foreground"
                  >
                    Observações
                  </label>
                  <textarea
                    id="unified-title-obs-input"
                    rows={3}
                    value={observations}
                    onChange={(e) => setObservations(e.target.value)}
                    className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs text-foreground focus:outline-none focus:border-primary"
                  />
                </div>
                {entryId && (
                  <EntityAttachments
                    entityType="financas"
                    entityId={entryId}
                    entityLabel={description || "Título Financeiro"}
                    contextGroup="lancamentos"
                    targetRoute={isPayable ? "/fin/pagar" : "/fin/receber"}
                    defaultCategory="comprovante"
                    title="Notas Fiscais, Boletos & Comprovantes"
                    compact={true}
                  />
                )}
              </section>
            </form>
          )}
        </div>
      </Modal>

      <Modal
        open={Boolean(showAttachmentsModal && entryId)}
        onClose={() => setShowAttachmentsModal(false)}
        size="lg"
        closeOnBackdrop
        icon={<IconPaperclip className="h-4 w-4" />}
        title={`Comprovantes — ${entryRecord?.code || description || "Título"}`}
        subtitle="Acervo unificado de notas fiscais, boletos e comprovantes deste título."
      >
        {entryId && (
          <EntityAttachments
            entityType="financas"
            entityId={entryId}
            entityLabel={description || entryRecord?.description || "Título Financeiro"}
            contextGroup="lancamentos"
            targetRoute={isPayable ? "/fin/pagar" : "/fin/receber"}
            defaultCategory="comprovante"
            title="Notas Fiscais, Boletos & Comprovantes"
          />
        )}
      </Modal>
    </>
  );
};
