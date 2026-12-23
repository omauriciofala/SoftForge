import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  IconArrowDown,
  IconArrowUp,
  IconArrowsUpDown,
  IconCalendar,
  IconDownload,
  IconEdit,
  IconPaperclip,
  IconPlus,
  IconPrinter,
  IconRefresh,
  IconTrash,
} from "@tabler/icons-react";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { MaskedInput } from "@/components/ui/masked-input";
import { Modal } from "@/components/ui/modal";
import { ListingHeader } from "@/components/ui/page-header";
import {
  PeriodListingFilters,
  type PeriodFilterChip,
} from "@/components/ui/period-listing-filters";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import { truncateSummaryText } from "@/features/financas_payables/FinancasEntriesShared";
import { EntityAttachments } from "@/features/storage/EntityAttachments";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { AXIOS_INSTANCE } from "@/lib/api-client";

export { FEATURE_META } from "./meta";

type MovementTab = "all" | "receivable" | "payable" | "transfers";

const MOVEMENT_TABS: Array<{ id: MovementTab; label: string; icon: React.ElementType }> = [
  { id: "all", label: "Todos", icon: IconCalendar },
  { id: "receivable", label: "Receitas", icon: IconArrowDown },
  { id: "payable", label: "Despesas", icon: IconArrowUp },
  { id: "transfers", label: "Transferências", icon: IconArrowsUpDown },
];

const SETTLEMENT_KIND_OPTIONS = [
  { value: "all", label: "Todos os tipos" },
  { value: "full", label: "Baixa total" },
  { value: "partial", label: "Baixa parcial" },
  { value: "direct", label: "Avulso / Direto" },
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

function todayIso(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function todayBr(): string {
  return formatDateBr(todayIso());
}

function brToIso(br: string): string {
  const parts = String(br || "").trim().split("/");
  if (parts.length === 3 && parts[2].length === 4) {
    return `${parts[2]}-${parts[1].padStart(2, "0")}-${parts[0].padStart(2, "0")}`;
  }
  return todayIso();
}

function parseBrlNumber(raw: string): number {
  const clean = String(raw || "").replace(/[^\d.,-]/g, "").trim();
  if (!clean) return 0;
  if (clean.includes(",")) {
    return parseFloat(clean.replace(/\./g, "").replace(",", ".")) || 0;
  }
  return parseFloat(clean) || 0;
}

function csvCell(val: unknown): string {
  const str = String(val ?? "").replace(/"/g, '""');
  return `"${str}"`;
}

function settlementKindClass(kind: string): string {
  if (kind === "full") return "text-emerald-600 dark:text-emerald-400";
  if (kind === "partial") return "text-sky-600 dark:text-sky-400 font-medium";
  if (kind === "direct") return "text-foreground";
  return "text-muted-foreground";
}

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

export const FinancasEntriesView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const workspaceId = activeWorkspace?.id || "";

  const initialUrlParams = useMemo(
    () =>
      typeof window !== "undefined"
        ? new URLSearchParams(window.location.search)
        : new URLSearchParams(),
    []
  );

  const [activeTab, setActiveTab] = useState<MovementTab>("all");
  const [period, setPeriod] = useState<string>(
    () => initialUrlParams.get("period") || new Date().toISOString().slice(0, 7)
  );
  const [settlementKind, setSettlementKind] = useState<string>("all");
  const [accountId, setAccountId] = useState<string>(
    () => initialUrlParams.get("account_id") || ""
  );
  const [categoryId, setCategoryId] = useState<string>("");
  const [costCenterId, setCostCenterId] = useState<string>("");
  const [partyId, setPartyId] = useState<string>(() => initialUrlParams.get("party_id") || "");
  const [paymentMethodId, setPaymentMethodId] = useState<string>("");
  const [searchInput, setSearchInput] = useState<string>(() => initialUrlParams.get("q") || "");
  const [appliedSearch, setAppliedSearch] = useState<string>(() => initialUrlParams.get("q") || "");
  const [detailed, setDetailed] = useState(false);
  const [addMenuOpen, setAddMenuOpen] = useState(false);

  const [rows, setRows] = useState<any[]>([]);
  const [deps, setDeps] = useState<any>({
    accounts: [],
    categories: [],
    cost_centers: [],
    parties: [],
    payment_methods: [],
  });
  const [remoteParties, setRemoteParties] = useState<any[] | null>(null);
  const [partySearchLoading, setPartySearchLoading] = useState(false);
  const [partyLabelCache, setPartyLabelCache] = useState<Record<string, string>>({});
  const partySearchTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [loading, setLoading] = useState(false);
  const [printingPdf, setPrintingPdf] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [feedbackMsg, setFeedbackMsg] = useState<string | null>(null);

  // Modal Novo Lançamento Direto efetivado na conta (POST /statement/direct-movement)
  const [directModalOpen, setDirectModalOpen] = useState(false);
  const [directDirection, setDirectDirection] = useState<"out" | "in">("out");
  const [directDesc, setDirectDesc] = useState("");
  const [directDoc, setDirectDoc] = useState("");
  const [directAmount, setDirectAmount] = useState("");
  const [directDate, setDirectDate] = useState(todayBr());
  const [directAccountId, setDirectAccountId] = useState("");
  const [directPaymentMethodId, setDirectPaymentMethodId] = useState("");
  const [directCategoryId, setDirectCategoryId] = useState("");
  const [directCostCenterId, setDirectCostCenterId] = useState("");
  const [directPartyId, setDirectPartyId] = useState("");
  const [directObs, setDirectObs] = useState("");
  const [directSaving, setDirectSaving] = useState(false);
  const [directError, setDirectError] = useState<string | null>(null);

  // Modal Ver / Editar Título de origem (PATCH /entries/{entry_id})
  const [editingRow, setEditingRow] = useState<any | null>(null);
  const [editDesc, setEditDesc] = useState("");
  const [editDoc, setEditDoc] = useState("");
  const [editAmount, setEditAmount] = useState("");
  const [editDueDate, setEditDueDate] = useState(todayBr());
  const [editCompetenceDate, setEditCompetenceDate] = useState(todayBr());
  const [editCategoryId, setEditCategoryId] = useState("");
  const [editCostCenterId, setEditCostCenterId] = useState("");
  const [editPartyId, setEditPartyId] = useState("");
  const [editObs, setEditObs] = useState("");
  const [editSaving, setEditSaving] = useState(false);
  const [editError, setEditError] = useState<string | null>(null);

  // Modal Nova Transferência (POST /accounts/transfer)
  const [transferModalOpen, setTransferModalOpen] = useState(false);
  const [trfFromId, setTrfFromId] = useState("");
  const [trfToId, setTrfToId] = useState("");
  const [trfAmount, setTrfAmount] = useState("");
  const [trfDate, setTrfDate] = useState(todayBr());
  const [trfDesc, setTrfDesc] = useState("");
  const [trfSaving, setTrfSaving] = useState(false);
  const [trfError, setTrfError] = useState<string | null>(null);

  // Modal Anexos (vinculado ao entry_id)
  const [attachmentsRow, setAttachmentsRow] = useState<any | null>(null);

  const loadSettlements = useCallback(async () => {
    if (!workspaceId) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await AXIOS_INSTANCE.get(
        `/api/v1/workspaces/${workspaceId}/financas/settlements`,
        {
          params: {
            tab: activeTab,
            period,
            settlement_kind: settlementKind,
            account_id: accountId || undefined,
            category_id: categoryId || undefined,
            cost_center_id: costCenterId || undefined,
            party_id: partyId || undefined,
            payment_method_id: paymentMethodId || undefined,
            q: appliedSearch.trim() || undefined,
          },
        }
      );
      setRows(res.data?.rows || []);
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
    } catch (err: any) {
      setErrorMsg(
        err?.response?.data?.detail ||
          err?.response?.data?.message ||
          "Não foi possível carregar os lançamentos efetivados."
      );
    } finally {
      setLoading(false);
    }
  }, [
    workspaceId,
    activeTab,
    period,
    settlementKind,
    accountId,
    categoryId,
    costCenterId,
    partyId,
    paymentMethodId,
    appliedSearch,
  ]);

  useEffect(() => {
    void loadSettlements();
  }, [loadSettlements]);

  const accountOptions: SearchableOption[] = useMemo(
    () =>
      (deps.accounts || []).map((a: any) => ({
        value: String(a.id),
        label: a.name,
      })),
    [deps.accounts]
  );

  const categoryOptions: SearchableOption[] = useMemo(
    () =>
      (deps.categories || [])
        .filter((c: any) => !c.has_children)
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
        } catch (err) {
          console.error("Erro ao buscar pessoas:", err);
        } finally {
          setPartySearchLoading(false);
        }
      }, 250);
    },
    [workspaceId]
  );

  useEffect(() => {
    return () => {
      if (partySearchTimerRef.current) {
        clearTimeout(partySearchTimerRef.current);
      }
    };
  }, []);

  const partyOptions: SearchableOption[] = useMemo(
    () => (remoteParties ?? deps.parties ?? []).map(formatPartyOption),
    [remoteParties, deps.parties]
  );

  const paymentMethodOptions: SearchableOption[] = useMemo(
    () =>
      (deps.payment_methods || []).map((pm: any) => ({
        value: String(pm.id),
        label: pm.name,
      })),
    [deps.payment_methods]
  );

  const hasMoreFiltersActive =
    settlementKind !== "all" ||
    Boolean(categoryId) ||
    Boolean(costCenterId) ||
    Boolean(partyId) ||
    Boolean(paymentMethodId);

  const handleClearAllFilters = () => {
    setSettlementKind("all");
    setCategoryId("");
    setCostCenterId("");
    setPartyId("");
    setPaymentMethodId("");
  };

  const activeFilterChips: PeriodFilterChip[] = useMemo(() => {
    const chips: PeriodFilterChip[] = [];
    if (settlementKind !== "all") {
      const opt = SETTLEMENT_KIND_OPTIONS.find((o) => o.value === settlementKind);
      chips.push({
        key: "settlement_kind",
        label: `Baixa: ${opt?.label || settlementKind}`,
        onClear: () => setSettlementKind("all"),
      });
    }
    if (categoryId) {
      const opt = categoryOptions.find((o) => o.value === categoryId);
      chips.push({
        key: "category",
        label: `Categoria: ${opt?.label || categoryId}`,
        onClear: () => setCategoryId(""),
      });
    }
    if (costCenterId) {
      const opt = costCenterOptions.find((o) => o.value === costCenterId);
      chips.push({
        key: "cost_center",
        label: `Centro de Custo: ${opt?.label || costCenterId}`,
        onClear: () => setCostCenterId(""),
      });
    }
    if (partyId) {
      const opt = partyOptions.find((o) => o.value === partyId);
      chips.push({
        key: "party",
        label: `Cliente/Fornecedor: ${opt?.label || partyLabelCache[partyId] || partyId}`,
        onClear: () => setPartyId(""),
      });
    }
    if (paymentMethodId) {
      const opt = paymentMethodOptions.find((o) => o.value === paymentMethodId);
      chips.push({
        key: "payment_method",
        label: `Forma: ${opt?.label || paymentMethodId}`,
        onClear: () => setPaymentMethodId(""),
      });
    }
    return chips;
  }, [
    settlementKind,
    categoryId,
    costCenterId,
    partyId,
    paymentMethodId,
    categoryOptions,
    costCenterOptions,
    partyOptions,
    paymentMethodOptions,
    partyLabelCache,
  ]);

  const resetDirectForm = (direction: "out" | "in") => {
    setDirectDirection(direction);
    setDirectDesc("");
    setDirectDoc("");
    setDirectAmount("");
    setDirectDate(todayBr());
    setDirectAccountId(accountId || (deps.accounts?.[0]?.id ? String(deps.accounts[0].id) : ""));
    setDirectPaymentMethodId("");
    setDirectCategoryId("");
    setDirectCostCenterId("");
    setDirectPartyId("");
    setDirectObs("");
    setDirectError(null);
  };

  const openNewDirectModal = (direction: "out" | "in") => {
    resetDirectForm(direction);
    setDirectModalOpen(true);
  };

  const handleSaveDirectMovement = async (addAnother = false) => {
    if (!workspaceId) return;
    if (!directDesc.trim()) {
      setDirectError("Informe a descrição do lançamento.");
      return;
    }
    if (!directAccountId) {
      setDirectError("Selecione a conta financeira onde ocorreu a movimentação.");
      return;
    }
    const amt = parseBrlNumber(directAmount);
    if (amt <= 0) {
      setDirectError("Informe um valor maior que zero.");
      return;
    }
    setDirectSaving(true);
    setDirectError(null);
    setFeedbackMsg(null);
    try {
      const res = await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${workspaceId}/financas/statement/direct-movement`,
        {
          direction: directDirection,
          account_id: directAccountId,
          amount: amt,
          movement_date: brToIso(directDate),
          description: directDesc.trim(),
          category_id: directCategoryId || null,
          cost_center_id: directCostCenterId || null,
          party_id: directPartyId || null,
          payment_method_id: directPaymentMethodId || null,
          document_number: directDoc.trim() || null,
          observations: directObs.trim() || null,
        }
      );
      setFeedbackMsg(res.data?.message || "Lançamento registrado na conta com sucesso.");
      await loadSettlements();
      if (addAnother) {
        resetDirectForm(directDirection);
      } else {
        setDirectModalOpen(false);
      }
    } catch (err: any) {
      setDirectError(
        err?.response?.data?.detail ||
          err?.response?.data?.message ||
          "Erro ao registrar lançamento na conta."
      );
    } finally {
      setDirectSaving(false);
    }
  };

  const openEditTitleModal = (row: any) => {
    if (row.entry_type === "transfer_out" || row.entry_type === "transfer_in") return;
    setEditingRow(row);
    setEditDesc(row.description || "");
    setEditDoc(row.document_number || "");
    setEditAmount(formatBrl(row.entry_original_amount ?? row.amount));
    setEditDueDate(formatDateBr(row.due_date));
    setEditCompetenceDate(formatDateBr(row.competence_date || row.movement_date));
    setEditCategoryId(row.category_id ? String(row.category_id) : "");
    setEditCostCenterId(row.cost_center_id ? String(row.cost_center_id) : "");
    setEditPartyId(row.party_id ? String(row.party_id) : "");
    if (row.party_id && row.party_name) {
      setPartyLabelCache((prev) => ({
        ...prev,
        [String(row.party_id)]: String(row.party_name),
      }));
    }
    setEditObs(row.entry_observations ?? row.observations ?? "");
    setEditError(null);
  };

  const handleSaveTitleEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !editingRow) return;
    if (!editDesc.trim()) {
      setEditError("Informe a descrição do título.");
      return;
    }
    const amt = parseBrlNumber(editAmount);
    if (amt <= 0) {
      setEditError("Informe um valor maior que zero.");
      return;
    }
    setEditSaving(true);
    setEditError(null);
    setFeedbackMsg(null);
    try {
      await AXIOS_INSTANCE.patch(
        `/api/v1/workspaces/${workspaceId}/financas/entries/${editingRow.entry_id}`,
        {
          description: editDesc.trim(),
          document_number: editDoc.trim() || null,
          original_amount: amt,
          due_date: brToIso(editDueDate),
          competence_date: brToIso(editCompetenceDate),
          category_id: editCategoryId || null,
          cost_center_id: editCostCenterId || null,
          party_id: editPartyId || null,
          observations: editObs.trim() || null,
        }
      );
      setEditingRow(null);
      setFeedbackMsg("Título de origem atualizado com sucesso.");
      await loadSettlements();
    } catch (err: any) {
      setEditError(
        err?.response?.data?.detail ||
          err?.response?.data?.message ||
          "Erro ao atualizar o título de origem."
      );
    } finally {
      setEditSaving(false);
    }
  };

  const openTransferModal = () => {
    const first = deps.accounts?.[0]?.id ? String(deps.accounts[0].id) : "";
    const second = deps.accounts?.[1]?.id ? String(deps.accounts[1].id) : "";
    setTrfFromId(first);
    setTrfToId(second);
    setTrfAmount("");
    setTrfDate(todayBr());
    setTrfDesc("");
    setTrfError(null);
    setTransferModalOpen(true);
  };

  const handleSaveTransfer = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId) return;
    if (!trfFromId || !trfToId) {
      setTrfError("Selecione as contas de origem e destino.");
      return;
    }
    if (trfFromId === trfToId) {
      setTrfError("Selecione contas de origem e destino diferentes.");
      return;
    }
    const amt = parseBrlNumber(trfAmount);
    if (amt <= 0) {
      setTrfError("Informe um valor maior que zero.");
      return;
    }
    setTrfSaving(true);
    setTrfError(null);
    setFeedbackMsg(null);
    try {
      const res = await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${workspaceId}/financas/accounts/transfer`,
        {
          from_account_id: trfFromId,
          to_account_id: trfToId,
          amount: amt,
          transfer_date: brToIso(trfDate),
          description: trfDesc.trim() || null,
        }
      );
      setTransferModalOpen(false);
      setFeedbackMsg(res.data?.message || "Transferência registrada com sucesso.");
      await loadSettlements();
    } catch (err: any) {
      setTrfError(
        err?.response?.data?.detail ||
          err?.response?.data?.message ||
          "Erro ao realizar transferência."
      );
    } finally {
      setTrfSaving(false);
    }
  };

  const handleReverseSettlement = async (row: any) => {
    if (!workspaceId) return;
    const isTransfer =
      row.entry_type === "transfer_out" || row.entry_type === "transfer_in";
    const confirmText = isTransfer
      ? `Deseja estornar a transferência "${row.description}" nas contas de origem e destino?`
      : row.settlement_kind === "direct"
        ? `Deseja estornar o lançamento avulso "${row.description}"?`
        : `Deseja estornar esta baixa de "${row.description}"? O saldo do título será reaberto.`;
    if (!window.confirm(confirmText)) return;

    setFeedbackMsg(null);
    setErrorMsg(null);
    try {
      const res = await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${workspaceId}/financas/settlements/${row.settlement_id}`
      );
      setFeedbackMsg(res.data?.message || "Lançamento estornado com sucesso.");
      await loadSettlements();
    } catch (err: any) {
      setErrorMsg(
        err?.response?.data?.detail ||
          err?.response?.data?.message ||
          "Erro ao estornar lançamento."
      );
    }
  };

  const handlePrintPdf = async () => {
    if (!workspaceId || printingPdf || rows.length === 0) return;
    const popup = window.open("", "_blank");
    setPrintingPdf(true);
    setErrorMsg(null);
    try {
      const res = await AXIOS_INSTANCE.get(
        `/api/v1/workspaces/${workspaceId}/financas/settlements/report.pdf`,
        {
          params: {
            tab: activeTab,
            period,
            settlement_kind: settlementKind,
            account_id: accountId || undefined,
            category_id: categoryId || undefined,
            cost_center_id: costCenterId || undefined,
            party_id: partyId || undefined,
            payment_method_id: paymentMethodId || undefined,
            q: appliedSearch.trim() || undefined,
          },
          responseType: "blob",
        }
      );
      const blob =
        res.data instanceof Blob
          ? res.data
          : new Blob([res.data], { type: "application/pdf" });
      const blobUrl = URL.createObjectURL(blob);
      if (popup && !popup.closed) {
        popup.location.href = blobUrl;
      } else {
        const fallback = window.open(blobUrl, "_blank", "noopener,noreferrer");
        if (!fallback) {
          const link = document.createElement("a");
          link.href = blobUrl;
          link.target = "_blank";
          link.rel = "noopener noreferrer";
          link.click();
        }
      }
      window.setTimeout(() => URL.revokeObjectURL(blobUrl), 60_000);
    } catch (err: any) {
      if (popup && !popup.closed) {
        popup.close();
      }
      setErrorMsg(
        err?.response?.data?.detail ||
          err?.response?.data?.message ||
          "Não foi possível gerar o relatório PDF dos lançamentos."
      );
    } finally {
      setPrintingPdf(false);
    }
  };

  const handleExportCsv = () => {
    const headers = [
      "Data",
      "Tipo",
      "Baixa",
      "Descrição",
      "Cliente/Fornecedor",
      "Conta",
      "Valor",
      "Categoria",
      "Centro de Custo",
      "Forma de Pagamento",
      "Título/Documento",
      "Vencimento Título",
      "Observações",
    ];
    const lines = [headers.map(csvCell).join(";")];
    for (const row of rows) {
      const tipoLabel =
        row.entry_type === "receivable"
          ? "Receita"
          : row.entry_type === "payable"
            ? "Despesa"
            : "Transferência";
      const partyOrRoute =
        row.entry_type === "transfer_out"
          ? `${row.account_name || "Origem"} -> ${row.counterpart_account_name || "Destino"}`
          : row.entry_type === "transfer_in"
            ? `${row.counterpart_account_name || "Origem"} -> ${row.account_name || "Destino"}`
            : row.party_name || "";
      const baixaLabel = row.settlement_sequence
        ? `${row.settlement_kind_label} (${row.settlement_sequence})`
        : row.settlement_kind_label || "";
      lines.push(
        [
          formatDateBr(row.movement_date),
          tipoLabel,
          baixaLabel,
          row.description,
          partyOrRoute,
          row.account_name || "",
          formatBrl(row.amount),
          row.category_name || "",
          row.cost_center_name || "",
          row.payment_method_name || "",
          row.document_ref || row.code || "",
          row.settlement_kind === "full" || row.settlement_kind === "partial"
            ? formatDateBr(row.due_date)
            : "",
          row.observations || row.entry_observations || "",
        ]
          .map(csvCell)
          .join(";")
      );
    }
    const blob = new Blob([`\uFEFF${lines.join("\n")}`], {
      type: "text/csv;charset=utf-8;",
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `lancamentos-${period}.csv`;
    link.click();
    URL.revokeObjectURL(url);
  };

  if (!activeWorkspace) {
    return (
      <div className="p-8 text-center text-sm text-muted-foreground">
        Selecione um workspace para acessar os Lançamentos financeiros.
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <ListingHeader
        title="Lançamentos"
        subtitle="Baixas totais/parciais, avulsos e transferências nas contas."
        sliceId="financas_entries"
      />

      {/* Barra Superior de Ações Operacionais */}
      <div className="flex flex-wrap items-center justify-between gap-3 print:hidden">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Button
              type="button"
              size="sm"
              className="gap-1.5"
              aria-expanded={addMenuOpen}
              onClick={() => setAddMenuOpen((prev) => !prev)}
            >
              <IconPlus size={15} />
              <span>Adicionar</span>
            </Button>
            {addMenuOpen && (
              <div
                role="menu"
                className="absolute left-0 top-full z-30 mt-1 w-52 rounded-md border border-border bg-card p-1 text-card-foreground shadow-lg"
              >
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setAddMenuOpen(false);
                    openNewDirectModal("out");
                  }}
                  className="flex w-full items-center gap-2 rounded px-2.5 py-1.5 text-left text-xs font-medium text-foreground hover:bg-muted"
                >
                  <IconArrowUp size={15} className="text-rose-600 dark:text-rose-400" />
                  Nova Despesa (na conta)
                </button>
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setAddMenuOpen(false);
                    openNewDirectModal("in");
                  }}
                  className="flex w-full items-center gap-2 rounded px-2.5 py-1.5 text-left text-xs font-medium text-foreground hover:bg-muted"
                >
                  <IconArrowDown size={15} className="text-emerald-600 dark:text-emerald-400" />
                  Nova Receita (na conta)
                </button>
                <div className="my-1 border-t border-border" />
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setAddMenuOpen(false);
                    openTransferModal();
                  }}
                  className="flex w-full items-center gap-2 rounded px-2.5 py-1.5 text-left text-xs font-medium text-foreground hover:bg-muted"
                >
                  <IconArrowsUpDown size={15} />
                  Nova Transferência
                </button>
              </div>
            )}
          </div>

          <div className="inline-flex items-center rounded-md border border-border bg-card overflow-hidden">
            <button
              type="button"
              onClick={() => openNewDirectModal("out")}
              title="Nova Despesa"
              aria-label="Nova Despesa"
              className="flex h-8 w-8 items-center justify-center border-r border-border text-rose-600 hover:bg-muted dark:text-rose-400"
            >
              <IconArrowUp size={15} />
            </button>
            <button
              type="button"
              onClick={() => openNewDirectModal("in")}
              title="Nova Receita"
              aria-label="Nova Receita"
              className="flex h-8 w-8 items-center justify-center text-sky-600 hover:bg-muted dark:text-sky-400"
            >
              <IconArrowDown size={15} />
            </button>
          </div>

          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={openTransferModal}
            title="Nova Transferência"
            aria-label="Nova Transferência"
            className="h-8 w-8 p-0"
          >
            <IconArrowsUpDown size={15} />
          </Button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={loading || printingPdf || rows.length === 0}
            onClick={() => void handlePrintPdf()}
            title={
              rows.length === 0
                ? "Nenhum lançamento para imprimir"
                : printingPdf
                  ? "Gerando relatório PDF..."
                  : "Imprimir relatório (PDF)"
            }
            aria-label="Imprimir"
            className="h-8 w-8 p-0"
          >
            {printingPdf ? (
              <IconRefresh size={15} className="animate-spin" />
            ) : (
              <IconPrinter size={15} />
            )}
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={handleExportCsv}
            title="Exportar CSV"
            aria-label="Exportar CSV"
            className="h-8 w-8 p-0"
          >
            <IconDownload size={15} />
          </Button>
        </div>
      </div>

      {/* Barra Canônica de Filtros por Data da Movimentação (<PeriodListingFilters /> sem barra de totais) */}
      <PeriodListingFilters
        period={period}
        onPeriodChange={setPeriod}
        periodLabel="Data da movimentação"
        searchLabel="Pesquisar nos lançamentos"
        searchValue={searchInput}
        onSearchChange={setSearchInput}
        onSearchSubmit={() => setAppliedSearch(searchInput)}
        onSearchClear={() => {
          setSearchInput("");
          setAppliedSearch("");
        }}
        searchPlaceholder="Descrição, código, documento ou favorecido"
        primaryFilterSlot={
          <div className="flex flex-col gap-1 min-w-[200px]">
            <label className="text-xs font-normal text-muted-foreground">
              Conta ou Cartão
            </label>
            <select
              aria-label="Conta ou Cartão"
              value={accountId}
              onChange={(e) => setAccountId(e.target.value)}
              className="h-9 px-3 text-xs font-medium rounded-lg border border-input bg-background text-foreground focus:outline-none focus:border-primary focus:ring-1 focus:ring-primary/30"
            >
              <option value="">Todas as contas</option>
              {(deps.accounts || []).map((a: any) => (
                <option key={a.id} value={String(a.id)}>
                  {a.name}
                </option>
              ))}
            </select>
          </div>
        }
        hasMoreFiltersActive={hasMoreFiltersActive}
        onClearAllFilters={handleClearAllFilters}
        chips={activeFilterChips}
        totals={[]}
        showColumnSelector={true}
        tableKey="financas_entries"
        moreFiltersContent={
          <>
            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground">
                Tipo de Baixa
              </label>
              <select
                aria-label="Tipo de Baixa"
                value={settlementKind}
                onChange={(e) => setSettlementKind(e.target.value)}
                className="w-full h-8 px-2.5 text-xs font-medium rounded-lg border border-input bg-background text-foreground focus:outline-none focus:border-primary"
              >
                {SETTLEMENT_KIND_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>
            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground">
                Categoria
              </label>
              <SearchableSelect
                options={categoryOptions}
                value={categoryId}
                onChange={setCategoryId}
                placeholder="Todas as categorias"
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
                placeholder="Todos centros de custo"
              />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground">
                Cliente / Fornecedor
              </label>
              <SearchableSelect
                options={partyOptions}
                value={partyId}
                onChange={setPartyId}
                onSearchChange={handlePartySearchChange}
                loading={partySearchLoading}
                selectedLabel={partyId ? partyLabelCache[partyId] : undefined}
                placeholder="Todos clientes/fornecedores"
                searchPlaceholder="Buscar em Pessoas (nome ou CPF/CNPJ)..."
              />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground">
                Forma de Pagamento
              </label>
              <SearchableSelect
                options={paymentMethodOptions}
                value={paymentMethodId}
                onChange={setPaymentMethodId}
                placeholder="Todas as formas"
              />
            </div>
          </>
        }
      />

      {feedbackMsg && (
        <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-700 dark:text-emerald-300">
          {feedbackMsg}
        </div>
      )}

      {errorMsg && (
        <div className="rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-3 text-xs text-destructive">
          {errorMsg}
        </div>
      )}

      {/* Card Unificado: 4 Abas + Switch Detalhar + Tabela de Lançamentos Efetivados */}
      <DataTableCard>
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-3 print:hidden">
          <div
            role="tablist"
            aria-label="Tipos de lançamentos"
            className="flex items-stretch overflow-x-auto flex-1"
          >
            {MOVEMENT_TABS.map((tab) => {
              const Icon = tab.icon;
              const isActive = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  role="tab"
                  type="button"
                  aria-selected={isActive}
                  onClick={() => setActiveTab(tab.id)}
                  className={`flex min-w-[125px] items-center justify-center gap-2 border-b-2 px-4 py-2.5 text-xs transition-colors whitespace-nowrap ${
                    isActive
                      ? "border-primary text-primary font-semibold"
                      : "border-transparent text-muted-foreground hover:bg-muted/40 hover:text-foreground"
                  }`}
                >
                  <Icon size={15} />
                  <span>{tab.label}</span>
                </button>
              );
            })}
          </div>

          <div className="flex items-center gap-2 py-2 pl-2 shrink-0">
            <span className="text-xs font-medium text-muted-foreground select-none">
              Detalhar
            </span>
            <Switch
              aria-label="Detalhar"
              checked={detailed}
              onCheckedChange={setDetailed}
            />
          </div>
        </div>

        {loading ? (
          <div className="flex items-center justify-center gap-2 py-12 text-xs text-muted-foreground">
            <IconRefresh size={15} className="animate-spin" />
            <span>Carregando lançamentos...</span>
          </div>
        ) : rows.length === 0 ? (
          <EmptyState
            icon={<IconCalendar className="h-5 w-5" />}
            title="Nenhum lançamento encontrado"
            description="Títulos em aberto são gerenciados em Contas a Pagar e Contas a Receber. Ajuste o período ou clique em + Adicionar para registrar uma movimentação efetivada."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border bg-muted/30 text-[11px] uppercase tracking-wider text-muted-foreground">
                <tr>
                  <th className="px-3 py-2.5 font-semibold whitespace-nowrap w-px">Data</th>
                  <th className="px-2 py-2.5 font-semibold whitespace-nowrap w-px text-center">
                    Tipo
                  </th>
                  <th className="px-3 py-2.5 font-semibold whitespace-nowrap">Descrição</th>
                  <th className="px-3 py-2.5 font-semibold whitespace-nowrap">
                    Cliente / Fornecedor
                  </th>
                  <th className="px-3 py-2.5 font-semibold whitespace-nowrap w-px">Conta</th>
                  {detailed && (
                    <th className="px-3 py-2.5 font-semibold whitespace-nowrap w-px">Baixa</th>
                  )}
                  {detailed && (
                    <th className="px-3 py-2.5 font-semibold whitespace-nowrap">
                      Categoria / Centro de Custo
                    </th>
                  )}
                  {detailed && (
                    <th className="px-3 py-2.5 font-semibold whitespace-nowrap w-px">
                      Forma de Pagamento
                    </th>
                  )}
                  {detailed && (
                    <th className="px-3 py-2.5 font-semibold whitespace-nowrap w-px">
                      Título / Vencimento
                    </th>
                  )}
                  {detailed && (
                    <th className="px-3 py-2.5 font-semibold whitespace-nowrap">Observações</th>
                  )}
                  <th className="px-3 py-2.5 font-semibold whitespace-nowrap w-px text-right">
                    Valor
                  </th>
                  <th className="px-3 py-2.5 font-semibold whitespace-nowrap w-px text-right print:hidden">
                    Ações
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {rows.map((row) => {
                  const isTransfer =
                    row.entry_type === "transfer_out" || row.entry_type === "transfer_in";
                  const isIn = row.direction === "in" || row.entry_type === "receivable" || row.entry_type === "transfer_in";
                  const partyOrRoute =
                    row.entry_type === "transfer_out"
                      ? `${row.account_name || "Origem"} → ${row.counterpart_account_name || "Destino"}`
                      : row.entry_type === "transfer_in"
                        ? `${row.counterpart_account_name || "Origem"} → ${row.account_name || "Destino"}`
                        : row.party_name || "Não vinculado";
                  const hasAdjustments =
                    Number(row.interest_amount || 0) > 0 ||
                    Number(row.discount_amount || 0) > 0 ||
                    Number(row.fee_amount || 0) > 0;
                  const adjustmentParts: string[] = [];
                  if (Number(row.interest_amount || 0) > 0) {
                    adjustmentParts.push(`+Juros R$ ${formatBrl(row.interest_amount)}`);
                  }
                  if (Number(row.discount_amount || 0) > 0) {
                    adjustmentParts.push(`-Desc R$ ${formatBrl(row.discount_amount)}`);
                  }
                  if (Number(row.fee_amount || 0) > 0) {
                    adjustmentParts.push(`Taxa R$ ${formatBrl(row.fee_amount)}`);
                  }

                  return (
                    <tr key={row.settlement_id} className="hover:bg-muted/30 transition-colors">
                      <td className="px-3 py-2.5 font-mono whitespace-nowrap w-px">
                        {formatDateBr(row.movement_date)}
                      </td>
                      <td className="px-2 py-2.5 text-center whitespace-nowrap w-px">
                        {isTransfer ? (
                          <IconArrowsUpDown
                            size={14}
                            className="inline text-muted-foreground"
                            aria-label="Transferência"
                          />
                        ) : isIn ? (
                          <IconArrowDown
                            size={14}
                            className="inline text-emerald-600 dark:text-emerald-400"
                            aria-label="Receita"
                          />
                        ) : (
                          <IconArrowUp
                            size={14}
                            className="inline text-rose-600 dark:text-rose-400"
                            aria-label="Despesa"
                          />
                        )}
                      </td>
                      <td className="px-3 py-2.5 max-w-[280px]">
                        {isTransfer ? (
                          <span
                            className="font-medium text-foreground block truncate"
                            title={row.description}
                          >
                            {truncateSummaryText(row.description)}
                          </span>
                        ) : (
                          <button
                            type="button"
                            onClick={() => openEditTitleModal(row)}
                            title={row.description}
                            className="text-left font-medium text-foreground hover:text-primary hover:underline truncate max-w-full block"
                          >
                            {truncateSummaryText(row.description)}
                          </button>
                        )}
                      </td>
                      <td
                        className="px-3 py-2.5 max-w-[220px] truncate text-muted-foreground"
                        title={partyOrRoute}
                      >
                        {partyOrRoute}
                      </td>
                      <td className="px-3 py-2.5 whitespace-nowrap w-px text-muted-foreground">
                        {row.account_name || "—"}
                      </td>
                      {detailed && (
                        <td
                          className={`px-3 py-2.5 whitespace-nowrap w-px ${settlementKindClass(
                            row.settlement_kind
                          )}`}
                        >
                          {row.settlement_kind_label || "—"}
                          {row.settlement_sequence ? (
                            <span className="ml-1 font-mono text-[11px] text-muted-foreground">
                              ({row.settlement_sequence})
                            </span>
                          ) : null}
                        </td>
                      )}
                      {detailed && (
                        <td className="px-3 py-2.5 max-w-[240px] truncate text-muted-foreground">
                          {truncateSummaryText(
                            [row.category_name, row.cost_center_name]
                              .filter(Boolean)
                              .join(" • ") || "—"
                          )}
                          {row.allocations_count > 1 && (
                            <span className="ml-1 text-[11px]">
                              (+{row.allocations_count - 1} rateios)
                            </span>
                          )}
                        </td>
                      )}
                      {detailed && (
                        <td className="px-3 py-2.5 whitespace-nowrap w-px text-muted-foreground">
                          {row.payment_method_name || "—"}
                        </td>
                      )}
                      {detailed && (
                        <td className="px-3 py-2.5 whitespace-nowrap w-px text-muted-foreground">
                          <div className="font-mono">{row.document_ref || row.code || "—"}</div>
                          {(row.settlement_kind === "full" ||
                            row.settlement_kind === "partial") && (
                            <div className="text-[11px]">
                              Venc. {formatDateBr(row.due_date)}
                            </div>
                          )}
                          {hasAdjustments && (
                            <div className="text-[11px] font-mono">
                              {adjustmentParts.join(" · ")}
                            </div>
                          )}
                        </td>
                      )}
                      {detailed && (
                        <td
                          className="px-3 py-2.5 max-w-[220px] truncate text-muted-foreground"
                          title={row.observations || row.entry_observations || ""}
                        >
                          {row.observations || row.entry_observations || "—"}
                        </td>
                      )}
                      <td
                        className={`px-3 py-2.5 font-mono font-semibold text-right whitespace-nowrap w-px tabular-nums ${
                          isTransfer
                            ? "text-foreground"
                            : isIn
                              ? "text-emerald-600 dark:text-emerald-400"
                              : "text-rose-600 dark:text-rose-400"
                        }`}
                      >
                        R$ {formatBrl(row.amount)}
                      </td>
                      <td className="px-3 py-2.5 text-right whitespace-nowrap w-px print:hidden">
                        <ActionMenu>
                          {!isTransfer && (
                            <ActionMenuItem
                              icon={<IconEdit size={14} />}
                              onClick={() => openEditTitleModal(row)}
                            >
                              Ver / Editar Título
                            </ActionMenuItem>
                          )}
                          <ActionMenuItem
                            icon={<IconPaperclip size={14} />}
                            onClick={() => setAttachmentsRow(row)}
                          >
                            Anexos
                          </ActionMenuItem>
                          <ActionMenuSeparator />
                          <ActionMenuItem
                            icon={<IconTrash size={14} />}
                            variant="danger"
                            onClick={() => void handleReverseSettlement(row)}
                          >
                            {isTransfer ? "Estornar transferência" : "Estornar baixa"}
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

      {/* Modal Novo Lançamento Direto na Conta (já efetivado) */}
      <Modal
        open={directModalOpen}
        onClose={() => setDirectModalOpen(false)}
        closeOnBackdrop={false}
        size="xl"
        title={
          directDirection === "in"
            ? "Nova Receita (direta na conta)"
            : "Nova Despesa (direta na conta)"
        }
        subtitle="Movimentação já efetivada diretamente na conta financeira."
        footer={
          <div className="flex items-center justify-end gap-2 w-full">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setDirectModalOpen(false)}
            >
              Cancelar
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={directSaving}
              onClick={() => void handleSaveDirectMovement(true)}
            >
              Salvar e adicionar outro
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={directSaving}
              onClick={() => void handleSaveDirectMovement(false)}
            >
              {directSaving ? "Salvando..." : "Salvar"}
            </Button>
          </div>
        }
      >
        <div className="space-y-4">
          {directError && (
            <div className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive">
              {directError}
            </div>
          )}

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div className="md:col-span-2">
              <label className="block text-xs font-medium mb-1">Descrição</label>
              <input
                type="text"
                value={directDesc}
                onChange={(e) => setDirectDesc(e.target.value)}
                placeholder="Ex.: Tarifa bancária, Recebimento avulso no caixa..."
                className="h-9 w-full rounded-md border border-input bg-background px-3 text-xs"
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Valor (R$)</label>
              <MaskedInput
                mask="currency"
                value={directAmount}
                onValueChange={(masked) => setDirectAmount(masked)}
              />
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div>
              <label className="block text-xs font-medium mb-1">Data da movimentação</label>
              <MaskedInput
                mask="date"
                value={directDate}
                onValueChange={(masked) => setDirectDate(masked)}
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Conta Financeira</label>
              <SearchableSelect
                options={accountOptions}
                value={directAccountId}
                onChange={setDirectAccountId}
                placeholder="Selecione a conta..."
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Forma de Pagamento</label>
              <SearchableSelect
                options={paymentMethodOptions}
                value={directPaymentMethodId}
                onChange={setDirectPaymentMethodId}
                placeholder="Selecione..."
              />
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium mb-1">
                {directDirection === "in" ? "Cliente" : "Fornecedor"}
              </label>
              <SearchableSelect
                options={partyOptions}
                value={directPartyId}
                onChange={setDirectPartyId}
                onSearchChange={handlePartySearchChange}
                loading={partySearchLoading}
                selectedLabel={directPartyId ? partyLabelCache[directPartyId] : undefined}
                placeholder="Selecione..."
                searchPlaceholder="Buscar em Pessoas (nome ou CPF/CNPJ)..."
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Documento</label>
              <input
                type="text"
                value={directDoc}
                onChange={(e) => setDirectDoc(e.target.value)}
                placeholder="Comprovante / Recibo / NF"
                className="h-9 w-full rounded-md border border-input bg-background px-3 text-xs"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium mb-1">Categoria</label>
              <SearchableSelect
                options={categoryOptions}
                value={directCategoryId}
                onChange={setDirectCategoryId}
                placeholder="Selecione a categoria..."
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Centro de Custo</label>
              <SearchableSelect
                options={costCenterOptions}
                value={directCostCenterId}
                onChange={setDirectCostCenterId}
                placeholder="Selecione o centro de custo..."
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium mb-1">Observações</label>
            <textarea
              rows={2}
              value={directObs}
              onChange={(e) => setDirectObs(e.target.value)}
              placeholder="Anotações internas sobre a movimentação..."
              className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs"
            />
          </div>
        </div>
      </Modal>

      {/* Modal Ver / Editar Título de Origem */}
      <Modal
        open={Boolean(editingRow)}
        onClose={() => setEditingRow(null)}
        closeOnBackdrop={false}
        size="xl"
        title="Ver / Editar Título de Origem"
        subtitle={
          editingRow
            ? `Título ${editingRow.code || ""} vinculado à baixa em ${formatDateBr(
                editingRow.movement_date
              )}`
            : ""
        }
        footer={
          <div className="flex items-center justify-end gap-2 w-full">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setEditingRow(null)}
            >
              Cancelar
            </Button>
            <Button
              type="submit"
              form="financas-entries-edit-title-form"
              size="sm"
              disabled={editSaving}
            >
              {editSaving ? "Salvando..." : "Salvar"}
            </Button>
          </div>
        }
      >
        {editingRow && (
          <form
            id="financas-entries-edit-title-form"
            onSubmit={handleSaveTitleEdit}
            className="space-y-4"
          >
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3 rounded-lg border border-border bg-muted/20 p-3 text-xs">
              <div>
                <div className="text-[11px] text-muted-foreground">Data da movimentação</div>
                <div className="font-mono font-semibold text-foreground">
                  {formatDateBr(editingRow.movement_date)}
                </div>
              </div>
              <div>
                <div className="text-[11px] text-muted-foreground">Conta</div>
                <div className="font-medium text-foreground truncate">
                  {editingRow.account_name || "—"}
                </div>
              </div>
              <div>
                <div className="text-[11px] text-muted-foreground">Valor movimentado</div>
                <div className="font-mono font-semibold text-foreground">
                  R$ {formatBrl(editingRow.amount)}
                </div>
              </div>
              <div>
                <div className="text-[11px] text-muted-foreground">Tipo de baixa</div>
                <div className={`font-medium ${settlementKindClass(editingRow.settlement_kind)}`}>
                  {editingRow.settlement_kind_label}
                  {editingRow.settlement_sequence ? ` (${editingRow.settlement_sequence})` : ""}
                </div>
              </div>
            </div>

            {editError && (
              <div className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive">
                {editError}
              </div>
            )}

            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <div className="md:col-span-2">
                <label className="block text-xs font-medium mb-1">Descrição</label>
                <input
                  type="text"
                  value={editDesc}
                  onChange={(e) => setEditDesc(e.target.value)}
                  className="h-9 w-full rounded-md border border-input bg-background px-3 text-xs"
                />
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">Valor do Título (R$)</label>
                <MaskedInput
                  mask="currency"
                  value={editAmount}
                  onValueChange={(masked) => setEditAmount(masked)}
                />
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <div>
                <label className="block text-xs font-medium mb-1">Vencimento do Título</label>
                <MaskedInput
                  mask="date"
                  value={editDueDate}
                  onValueChange={(masked) => setEditDueDate(masked)}
                />
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">Data de Competência</label>
                <MaskedInput
                  mask="date"
                  value={editCompetenceDate}
                  onValueChange={(masked) => setEditCompetenceDate(masked)}
                />
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">Documento</label>
                <input
                  type="text"
                  value={editDoc}
                  onChange={(e) => setEditDoc(e.target.value)}
                  className="h-9 w-full rounded-md border border-input bg-background px-3 text-xs"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <div>
                <label className="block text-xs font-medium mb-1">Cliente / Fornecedor</label>
                <SearchableSelect
                  options={partyOptions}
                  value={editPartyId}
                  onChange={setEditPartyId}
                  onSearchChange={handlePartySearchChange}
                  loading={partySearchLoading}
                  selectedLabel={editPartyId ? partyLabelCache[editPartyId] : undefined}
                  placeholder="Selecione..."
                  searchPlaceholder="Buscar em Pessoas (nome ou CPF/CNPJ)..."
                />
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">Categoria</label>
                <SearchableSelect
                  options={categoryOptions}
                  value={editCategoryId}
                  onChange={setEditCategoryId}
                  placeholder="Selecione a categoria..."
                />
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">Centro de Custo</label>
                <SearchableSelect
                  options={costCenterOptions}
                  value={editCostCenterId}
                  onChange={setEditCostCenterId}
                  placeholder="Selecione o centro de custo..."
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-medium mb-1">Observações do Título</label>
              <textarea
                rows={2}
                value={editObs}
                onChange={(e) => setEditObs(e.target.value)}
                className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs"
              />
            </div>
          </form>
        )}
      </Modal>

      {/* Modal Nova Transferência */}
      <Modal
        open={transferModalOpen}
        onClose={() => setTransferModalOpen(false)}
        closeOnBackdrop={false}
        size="lg"
        title="Nova Transferência entre Contas"
        subtitle="Movimente valores entre contas sem impactar o resultado."
        footer={
          <div className="flex items-center justify-end gap-2 w-full">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setTransferModalOpen(false)}
            >
              Cancelar
            </Button>
            <Button
              type="submit"
              form="financas-entries-transfer-form"
              size="sm"
              disabled={trfSaving}
            >
              {trfSaving ? "Transferindo..." : "Confirmar Transferência"}
            </Button>
          </div>
        }
      >
        <form
          id="financas-entries-transfer-form"
          onSubmit={handleSaveTransfer}
          className="space-y-4"
        >
          {trfError && (
            <div className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive">
              {trfError}
            </div>
          )}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium mb-1">Conta de Origem</label>
              <SearchableSelect
                options={accountOptions}
                value={trfFromId}
                onChange={setTrfFromId}
                placeholder="Selecione a origem..."
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Conta de Destino</label>
              <SearchableSelect
                options={accountOptions}
                value={trfToId}
                onChange={setTrfToId}
                placeholder="Selecione o destino..."
              />
            </div>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium mb-1">Valor (R$)</label>
              <MaskedInput
                mask="currency"
                value={trfAmount}
                onValueChange={(masked) => setTrfAmount(masked)}
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Data</label>
              <MaskedInput
                mask="date"
                value={trfDate}
                onValueChange={(masked) => setTrfDate(masked)}
              />
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Descrição</label>
            <input
              type="text"
              value={trfDesc}
              onChange={(e) => setTrfDesc(e.target.value)}
              placeholder="Ex.: Reforço de caixa"
              className="h-9 w-full rounded-md border border-input bg-background px-3 text-xs"
            />
          </div>
        </form>
      </Modal>

      {/* Modal Anexos */}
      <Modal
        open={Boolean(attachmentsRow)}
        onClose={() => setAttachmentsRow(null)}
        size="lg"
        title="Anexos do Lançamento"
        subtitle={attachmentsRow?.description || ""}
      >
        {attachmentsRow && (
          <EntityAttachments
            entityType="financas_entry"
            entityId={String(attachmentsRow.entry_id)}
          />
        )}
      </Modal>
    </div>
  );
};

export default FinancasEntriesView;
