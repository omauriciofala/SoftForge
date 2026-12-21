import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconArrowDown,
  IconArrowUp,
  IconArrowsUpDown,
  IconCalendar,
  IconCheck,
  IconChevronLeft,
  IconChevronRight,
  IconClock,
  IconDownload,
  IconEdit,
  IconFilter,
  IconPaperclip,
  IconPlus,
  IconPrinter,
  IconRefresh,
  IconTrash,
} from "@tabler/icons-react";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { ColumnSelector } from "@/components/ui/column-selector";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { MaskedInput } from "@/components/ui/masked-input";
import { Modal } from "@/components/ui/modal";
import { ListingHeader } from "@/components/ui/page-header";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import { truncateSummaryText } from "@/features/financas_payables/FinancasEntriesShared";
import { EntityAttachments } from "@/features/storage/EntityAttachments";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { AXIOS_INSTANCE } from "@/lib/api-client";

export { FEATURE_META } from "./meta";

type EntryTab = "all" | "receivable" | "payable" | "transfers" | "recurring";

const ENTRY_TABS: Array<{ id: EntryTab; label: string; icon: React.ElementType }> = [
  { id: "all", label: "Todos", icon: IconCalendar },
  { id: "receivable", label: "Receitas", icon: IconArrowDown },
  { id: "payable", label: "Despesas", icon: IconArrowUp },
  { id: "transfers", label: "Transferências", icon: IconArrowsUpDown },
  { id: "recurring", label: "Recorrentes", icon: IconClock },
];

const STATUS_OPTIONS = [
  { value: "all", label: "Todas situações" },
  { value: "open", label: "Em aberto" },
  { value: "overdue", label: "Vencidos" },
  { value: "due_today", label: "Vencem hoje" },
  { value: "partial", label: "Parciais" },
  { value: "paid", label: "Quitados" },
  { value: "cancelled", label: "Cancelados" },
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
  return new Date().toISOString().slice(0, 10);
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
  const clean = String(raw || "").trim();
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

function statusLabel(row: any): { text: string; className: string } {
  if (row.status === "cancelled") {
    return { text: "Cancelado", className: "text-muted-foreground line-through" };
  }
  if (row.status === "paid") {
    return { text: "Quitado", className: "text-emerald-600 dark:text-emerald-400" };
  }
  if (row.is_overdue) {
    return { text: "Vencido", className: "text-rose-600 dark:text-rose-400 font-medium" };
  }
  if (row.is_due_today) {
    return { text: "Vence hoje", className: "text-amber-600 dark:text-amber-400 font-medium" };
  }
  if (row.status === "partial") {
    return { text: "Parcial", className: "text-sky-600 dark:text-sky-400" };
  }
  return { text: "Em aberto", className: "text-muted-foreground" };
}

function csvCell(val: unknown): string {
  const str = String(val ?? "").replace(/"/g, '""');
  return `"${str}"`;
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

  const [activeTab, setActiveTab] = useState<EntryTab>("all");
  const [period, setPeriod] = useState<string>(
    () => initialUrlParams.get("period") || new Date().toISOString().slice(0, 7)
  );
  const [statusTab, setStatusTab] = useState<string>("all");
  const [accountId, setAccountId] = useState<string>("");
  const [categoryId, setCategoryId] = useState<string>("");
  const [costCenterId, setCostCenterId] = useState<string>("");
  const [partyId, setPartyId] = useState<string>(() => initialUrlParams.get("party_id") || "");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [showAdvancedFilters, setShowAdvancedFilters] = useState(false);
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
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Modal Adicionar / Editar Lançamento
  const [entryModalOpen, setEntryModalOpen] = useState(false);
  const [editingEntry, setEditingEntry] = useState<any | null>(null);
  const [formType, setFormType] = useState<"payable" | "receivable">("payable");
  const [formDesc, setFormDesc] = useState("");
  const [formDoc, setFormDoc] = useState("");
  const [formAmount, setFormAmount] = useState("");
  const [formDueDate, setFormDueDate] = useState(todayBr());
  const [formCompetenceDate, setFormCompetenceDate] = useState(todayBr());
  const [formAccountId, setFormAccountId] = useState("");
  const [formCategoryId, setFormCategoryId] = useState("");
  const [formCostCenterId, setFormCostCenterId] = useState("");
  const [formPartyId, setFormPartyId] = useState("");
  const [formRecurrenceType, setFormRecurrenceType] = useState("single");
  const [formRecurrenceFreq, setFormRecurrenceFreq] = useState("monthly");
  const [formInstallmentTotal, setFormInstallmentTotal] = useState("2");
  const [formObs, setFormObs] = useState("");
  const [formSaving, setFormSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  // Modal Baixa
  const [settleEntry, setSettleEntry] = useState<any | null>(null);
  const [settleDate, setSettleDate] = useState(todayBr());
  const [settleAccountId, setSettleAccountId] = useState("");
  const [settleAmount, setSettleAmount] = useState("");
  const [settleInterest, setSettleInterest] = useState("");
  const [settleDiscount, setSettleDiscount] = useState("");
  const [settleFee, setSettleFee] = useState("");
  const [settleObs, setSettleObs] = useState("");
  const [settleSaving, setSettleSaving] = useState(false);
  const [settleError, setSettleError] = useState<string | null>(null);

  // Modal Transferência
  const [transferModalOpen, setTransferModalOpen] = useState(false);
  const [trfFromId, setTrfFromId] = useState("");
  const [trfToId, setTrfToId] = useState("");
  const [trfAmount, setTrfAmount] = useState("");
  const [trfDate, setTrfDate] = useState(todayBr());
  const [trfDesc, setTrfDesc] = useState("");
  const [trfSaving, setTrfSaving] = useState(false);
  const [trfError, setTrfError] = useState<string | null>(null);

  // Modal Anexos
  const [attachmentsEntry, setAttachmentsEntry] = useState<any | null>(null);

  const loadEntries = useCallback(async () => {
    if (!workspaceId) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await AXIOS_INSTANCE.get(
        `/api/v1/workspaces/${workspaceId}/financas/entries`,
        {
          params: {
            entry_type: activeTab,
            period,
            status_tab: statusTab,
            account_id: accountId || undefined,
            category_id: categoryId || undefined,
            cost_center_id: costCenterId || undefined,
            party_id: partyId || undefined,
            q: searchQuery.trim() || undefined,
          },
        }
      );
      setRows(res.data?.rows || []);
      if (res.data?.deps) {
        setDeps(res.data.deps);
      }
    } catch (err: any) {
      setErrorMsg(
        err?.response?.data?.detail ||
          err?.response?.data?.message ||
          "Não foi possível carregar os lançamentos."
      );
    } finally {
      setLoading(false);
    }
  }, [
    workspaceId,
    activeTab,
    period,
    statusTab,
    accountId,
    categoryId,
    costCenterId,
    partyId,
    searchQuery,
  ]);

  useEffect(() => {
    void loadEntries();
  }, [loadEntries]);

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

  const partyOptions: SearchableOption[] = useMemo(
    () =>
      (deps.parties || []).map((p: any) => ({
        value: String(p.id),
        label: p.trade_name || p.name,
      })),
    [deps.parties]
  );

  const resetEntryForm = (nextType: "payable" | "receivable") => {
    setEditingEntry(null);
    setFormType(nextType);
    setFormDesc("");
    setFormDoc("");
    setFormAmount("");
    setFormDueDate(todayBr());
    setFormCompetenceDate(todayBr());
    setFormAccountId(deps.accounts?.[0]?.id ? String(deps.accounts[0].id) : "");
    setFormCategoryId("");
    setFormCostCenterId("");
    setFormPartyId("");
    setFormRecurrenceType("single");
    setFormRecurrenceFreq("monthly");
    setFormInstallmentTotal("2");
    setFormObs("");
    setFormError(null);
  };

  const openNewEntryModal = (nextType: "payable" | "receivable") => {
    resetEntryForm(nextType);
    setEntryModalOpen(true);
  };

  const openEditEntryModal = (row: any) => {
    if (row.entry_type === "transfer_out" || row.entry_type === "transfer_in") return;
    setEditingEntry(row);
    setFormType(row.entry_type === "receivable" ? "receivable" : "payable");
    setFormDesc(row.description || "");
    setFormDoc(row.document_number || "");
    setFormAmount(formatBrl(row.original_amount));
    setFormDueDate(formatDateBr(row.due_date));
    setFormCompetenceDate(formatDateBr(row.competence_date || row.due_date));
    setFormAccountId(row.account_id ? String(row.account_id) : "");
    setFormCategoryId(row.category_id ? String(row.category_id) : "");
    setFormCostCenterId(row.cost_center_id ? String(row.cost_center_id) : "");
    setFormPartyId(row.party_id ? String(row.party_id) : "");
    setFormRecurrenceType(row.recurrence_type || "single");
    setFormRecurrenceFreq(row.recurrence_frequency || "monthly");
    setFormInstallmentTotal(String(row.installment_total || 2));
    setFormObs(row.observations || "");
    setFormError(null);
    setEntryModalOpen(true);
  };

  const handleSaveEntry = async (addAnother = false) => {
    if (!workspaceId) return;
    if (!formDesc.trim()) {
      setFormError("Informe a descrição do lançamento.");
      return;
    }
    const amt = parseBrlNumber(formAmount);
    if (amt <= 0) {
      setFormError("Informe um valor maior que zero.");
      return;
    }
    setFormSaving(true);
    setFormError(null);
    try {
      const payload: Record<string, any> = {
        entry_type: formType,
        description: formDesc.trim(),
        document_number: formDoc.trim() || null,
        original_amount: amt,
        due_date: brToIso(formDueDate),
        competence_date: brToIso(formCompetenceDate),
        account_id: formAccountId || null,
        category_id: formCategoryId || null,
        cost_center_id: formCostCenterId || null,
        party_id: formPartyId || null,
        observations: formObs.trim() || null,
      };

      if (editingEntry) {
        await AXIOS_INSTANCE.patch(
          `/api/v1/workspaces/${workspaceId}/financas/entries/${editingEntry.id}`,
          payload
        );
      } else {
        payload.recurrence_type = formRecurrenceType;
        if (formRecurrenceType !== "single") {
          payload.recurrence_frequency = formRecurrenceFreq;
          payload.installment_total = Math.max(2, Number(formInstallmentTotal) || 2);
        }
        await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${workspaceId}/financas/entries`,
          payload
        );
      }

      await loadEntries();
      if (addAnother && !editingEntry) {
        resetEntryForm(formType);
      } else {
        setEntryModalOpen(false);
      }
    } catch (err: any) {
      setFormError(
        err?.response?.data?.detail ||
          err?.response?.data?.message ||
          "Erro ao salvar lançamento."
      );
    } finally {
      setFormSaving(false);
    }
  };

  const openSettleModal = (row: any) => {
    setSettleEntry(row);
    setSettleDate(todayBr());
    setSettleAccountId(
      row.account_id
        ? String(row.account_id)
        : deps.accounts?.[0]?.id
          ? String(deps.accounts[0].id)
          : ""
    );
    setSettleAmount(formatBrl(row.balance_amount ?? row.original_amount));
    setSettleInterest("");
    setSettleDiscount("");
    setSettleFee("");
    setSettleObs("");
    setSettleError(null);
  };

  const handleSaveSettlement = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !settleEntry) return;
    const principal = parseBrlNumber(settleAmount);
    if (!settleAccountId) {
      setSettleError("Selecione a conta financeira.");
      return;
    }
    if (principal <= 0) {
      setSettleError("Informe um valor de baixa maior que zero.");
      return;
    }
    setSettleSaving(true);
    setSettleError(null);
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${workspaceId}/financas/entries/${settleEntry.id}/settlements`,
        {
          account_id: settleAccountId,
          settlement_date: brToIso(settleDate),
          principal_amount: principal,
          interest_amount: parseBrlNumber(settleInterest),
          discount_amount: parseBrlNumber(settleDiscount),
          fee_amount: parseBrlNumber(settleFee),
          observations: settleObs.trim() || null,
        }
      );
      setSettleEntry(null);
      await loadEntries();
    } catch (err: any) {
      setSettleError(
        err?.response?.data?.detail ||
          err?.response?.data?.message ||
          "Erro ao registrar baixa."
      );
    } finally {
      setSettleSaving(false);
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
    try {
      await AXIOS_INSTANCE.post(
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
      await loadEntries();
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

  const handleDeleteEntry = async (row: any) => {
    if (!workspaceId) return;
    if (!window.confirm(`Deseja excluir o lançamento "${row.description}"?`)) return;
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${workspaceId}/financas/entries/${row.id}`
      );
      await loadEntries();
    } catch (err: any) {
      setErrorMsg(
        err?.response?.data?.detail ||
          err?.response?.data?.message ||
          "Erro ao excluir lançamento."
      );
    }
  };

  const handleExportCsv = () => {
    const headers = [
      "Vencimento",
      "Tipo",
      "Descrição",
      "Cliente/Fornecedor",
      "Conta",
      "Situação",
      "Valor",
      "Categoria",
      "Centro de Custo",
      "Competência",
      "Documento",
      "Pagamento",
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
      lines.push(
        [
          formatDateBr(row.due_date),
          tipoLabel,
          row.description,
          partyOrRoute,
          row.account_name || "",
          statusLabel(row).text,
          formatBrl(row.original_amount),
          row.category_name || "",
          row.cost_center_name || "",
          formatDateBr(row.competence_date),
          row.document_number || row.code || "",
          row.last_settlement_date ? formatDateBr(row.last_settlement_date) : "",
          row.observations || "",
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

  const activeAdvancedCount =
    (categoryId ? 1 : 0) + (costCenterId ? 1 : 0) + (partyId ? 1 : 0);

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
        subtitle="Receitas, despesas, transferências e recorrências."
        sliceId="financas_entries"
      />

      {/* Barra Superior Operacional */}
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
                className="absolute left-0 top-full z-30 mt-1 w-48 rounded-md border border-border bg-card p-1 text-card-foreground shadow-lg"
              >
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setAddMenuOpen(false);
                    openNewEntryModal("payable");
                  }}
                  className="flex w-full items-center gap-2 rounded px-2.5 py-1.5 text-left text-xs font-medium text-foreground hover:bg-muted"
                >
                  <IconArrowUp size={15} className="text-rose-600 dark:text-rose-400" />
                  Nova Despesa
                </button>
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setAddMenuOpen(false);
                    openNewEntryModal("receivable");
                  }}
                  className="flex w-full items-center gap-2 rounded px-2.5 py-1.5 text-left text-xs font-medium text-foreground hover:bg-muted"
                >
                  <IconArrowDown size={15} className="text-emerald-600 dark:text-emerald-400" />
                  Nova Receita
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
              onClick={() => openNewEntryModal("payable")}
              title="Nova Despesa"
              aria-label="Nova Despesa"
              className="flex h-8 w-8 items-center justify-center border-r border-border text-rose-600 hover:bg-muted dark:text-rose-400"
            >
              <IconArrowUp size={15} />
            </button>
            <button
              type="button"
              onClick={() => openNewEntryModal("receivable")}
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
            onClick={() => window.print()}
            title="Imprimir"
            aria-label="Imprimir"
            className="h-8 w-8 p-0"
          >
            <IconPrinter size={15} />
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
          <div className="w-56">
            <ClearableInput
              placeholder="Pesquisar"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              onClear={() => setSearchQuery("")}
            />
          </div>
          <Button
            type="button"
            variant={showAdvancedFilters || activeAdvancedCount > 0 ? "default" : "outline"}
            size="sm"
            onClick={() => setShowAdvancedFilters((prev) => !prev)}
            aria-label="Filtros avançados"
            title="Filtros avançados"
            className="h-8 gap-1.5"
          >
            <IconFilter size={15} />
            {activeAdvancedCount > 0 && (
              <span className="text-[11px] font-mono">({activeAdvancedCount})</span>
            )}
          </Button>
          <ColumnSelector />
        </div>
      </div>

      {showAdvancedFilters && (
        <div className="grid grid-cols-1 md:grid-cols-4 gap-3 rounded-lg border border-border bg-card p-3 print:hidden">
          <SearchableSelect
            options={categoryOptions}
            value={categoryId}
            onChange={setCategoryId}
            placeholder="Todas as categorias"
          />
          <SearchableSelect
            options={costCenterOptions}
            value={costCenterId}
            onChange={setCostCenterId}
            placeholder="Todos centros de custo"
          />
          <SearchableSelect
            options={partyOptions}
            value={partyId}
            onChange={setPartyId}
            placeholder="Todos clientes/fornecedores"
          />
          <div className="flex items-center justify-end gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => {
                setCategoryId("");
                setCostCenterId("");
                setPartyId("");
              }}
            >
              Limpar filtros
            </Button>
          </div>
        </div>
      )}

      {errorMsg && (
        <div className="rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-3 text-xs text-destructive">
          {errorMsg}
        </div>
      )}

      {/* Card Unificado: Barra de Controle + 5 Abas + Tabela Compacta (sem barra de totais) */}
      <DataTableCard>
        {/* Linha 1: Conta ou Cartão, Situação, Seletor de Mês, Switch Detalhar */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-4 py-2.5 print:hidden">
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Conta ou Cartão"
              value={accountId}
              onChange={(e) => setAccountId(e.target.value)}
              className="h-8 rounded-md border border-border bg-background px-2.5 text-xs text-foreground focus:outline-none focus:ring-1 focus:ring-ring"
            >
              <option value="">Conta ou Cartão</option>
              {(deps.accounts || []).map((a: any) => (
                <option key={a.id} value={String(a.id)}>
                  {a.name}
                </option>
              ))}
            </select>

            <select
              aria-label="Situação"
              value={statusTab}
              onChange={(e) => setStatusTab(e.target.value)}
              className="h-8 rounded-md border border-border bg-background px-2.5 text-xs text-foreground focus:outline-none focus:ring-1 focus:ring-ring"
            >
              {STATUS_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setPeriod((p) => shiftMonthPeriod(p, -1))}
              aria-label="Mês anterior"
              className="flex h-7 w-7 items-center justify-center rounded text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              <IconChevronLeft size={16} />
            </button>
            <button
              type="button"
              onClick={() =>
                setPeriod((p) =>
                  p === "all" ? new Date().toISOString().slice(0, 7) : "all"
                )
              }
              title="Alternar entre mês selecionado e todo o período"
              className="min-w-[140px] rounded px-2 py-1 text-center text-xs font-semibold text-primary hover:bg-muted"
            >
              {formatPeriodLabel(period)}
            </button>
            <button
              type="button"
              onClick={() => setPeriod((p) => shiftMonthPeriod(p, 1))}
              aria-label="Próximo mês"
              className="flex h-7 w-7 items-center justify-center rounded text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              <IconChevronRight size={16} />
            </button>
          </div>

          <div className="flex items-center gap-2">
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

        {/* Linha 2: 5 Abas */}
        <div
          role="tablist"
          aria-label="Tipos de lançamentos"
          className="flex items-stretch overflow-x-auto border-b border-border print:hidden"
        >
          {ENTRY_TABS.map((tab) => {
            const Icon = tab.icon;
            const isActive = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                role="tab"
                type="button"
                aria-selected={isActive}
                onClick={() => setActiveTab(tab.id)}
                className={`flex flex-1 min-w-[130px] items-center justify-center gap-2 border-b-2 px-3 py-2.5 text-xs transition-colors whitespace-nowrap ${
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

        {/* Tabela Operacional Compacta */}
        {loading ? (
          <div className="flex items-center justify-center gap-2 py-12 text-xs text-muted-foreground">
            <IconRefresh size={15} className="animate-spin" />
            <span>Carregando lançamentos...</span>
          </div>
        ) : rows.length === 0 ? (
          <EmptyState
            icon={<IconCalendar className="h-5 w-5" />}
            title="Nenhum lançamento encontrado"
            description="Ajuste o período, a aba ou os filtros acima, ou clique em + Adicionar para registrar um lançamento."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border bg-muted/30 text-[11px] uppercase tracking-wider text-muted-foreground">
                <tr>
                  <th className="px-3 py-2.5 font-semibold whitespace-nowrap">Vencimento</th>
                  <th className="px-2 py-2.5 font-semibold whitespace-nowrap text-center">Tipo</th>
                  <th className="px-3 py-2.5 font-semibold whitespace-nowrap">Descrição</th>
                  <th className="px-3 py-2.5 font-semibold whitespace-nowrap">
                    Cliente / Fornecedor
                  </th>
                  <th className="px-3 py-2.5 font-semibold whitespace-nowrap">Conta</th>
                  {detailed && (
                    <th className="px-3 py-2.5 font-semibold whitespace-nowrap">
                      Categoria / Centro de Custo
                    </th>
                  )}
                  {detailed && (
                    <th className="px-3 py-2.5 font-semibold whitespace-nowrap">Competência</th>
                  )}
                  {detailed && (
                    <th className="px-3 py-2.5 font-semibold whitespace-nowrap">Documento</th>
                  )}
                  {detailed && (
                    <th className="px-3 py-2.5 font-semibold whitespace-nowrap">Pagamento</th>
                  )}
                  {detailed && (
                    <th className="px-3 py-2.5 font-semibold whitespace-nowrap">Observações</th>
                  )}
                  <th className="px-3 py-2.5 font-semibold whitespace-nowrap">Situação</th>
                  <th className="px-3 py-2.5 font-semibold whitespace-nowrap text-right">Valor</th>
                  <th className="px-3 py-2.5 font-semibold whitespace-nowrap text-right print:hidden">
                    Ações
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {rows.map((row) => {
                  const isTransfer =
                    row.entry_type === "transfer_out" || row.entry_type === "transfer_in";
                  const isReceivable = row.entry_type === "receivable";
                  const st = statusLabel(row);
                  const recurrenceHint =
                    row.recurrence_type === "installment" && row.installment_total > 1
                      ? ` ${row.installment_number}/${row.installment_total}`
                      : row.recurrence_type === "recurring"
                        ? " Recorrente"
                        : "";
                  const partyOrRoute =
                    row.entry_type === "transfer_out"
                      ? `${row.account_name || "Origem"} → ${row.counterpart_account_name || "Destino"}`
                      : row.entry_type === "transfer_in"
                        ? `${row.counterpart_account_name || "Origem"} → ${row.account_name || "Destino"}`
                        : row.party_name || "Não vinculado";

                  const canSettle =
                    !isTransfer &&
                    (row.status === "pending" || row.status === "partial");

                  return (
                    <tr key={row.id} className="hover:bg-muted/30 transition-colors">
                      <td className="px-3 py-2.5 font-mono whitespace-nowrap">
                        {formatDateBr(row.due_date)}
                      </td>
                      <td className="px-2 py-2.5 text-center whitespace-nowrap">
                        {isTransfer ? (
                          <IconArrowsUpDown
                            size={14}
                            className="inline text-muted-foreground"
                            aria-label="Transferência"
                          />
                        ) : isReceivable ? (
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
                            onClick={() => openEditEntryModal(row)}
                            title={row.description}
                            className="text-left font-medium text-foreground hover:text-primary hover:underline truncate max-w-full block"
                          >
                            {truncateSummaryText(row.description)}
                            {recurrenceHint && (
                              <span className="ml-1 text-[11px] font-normal text-muted-foreground">
                                ({recurrenceHint.trim()})
                              </span>
                            )}
                          </button>
                        )}
                      </td>
                      <td
                        className="px-3 py-2.5 max-w-[220px] truncate text-muted-foreground"
                        title={partyOrRoute}
                      >
                        {partyOrRoute}
                      </td>
                      <td className="px-3 py-2.5 whitespace-nowrap text-muted-foreground">
                        {row.account_name || "—"}
                      </td>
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
                        <td className="px-3 py-2.5 font-mono whitespace-nowrap text-muted-foreground">
                          {formatDateBr(row.competence_date)}
                        </td>
                      )}
                      {detailed && (
                        <td className="px-3 py-2.5 font-mono whitespace-nowrap text-muted-foreground">
                          {row.document_number || row.code || "—"}
                        </td>
                      )}
                      {detailed && (
                        <td className="px-3 py-2.5 font-mono whitespace-nowrap text-muted-foreground">
                          {row.last_settlement_date
                            ? `${formatDateBr(row.last_settlement_date)} · R$ ${formatBrl(row.paid_amount)}`
                            : "—"}
                        </td>
                      )}
                      {detailed && (
                        <td
                          className="px-3 py-2.5 max-w-[220px] truncate text-muted-foreground"
                          title={row.observations || ""}
                        >
                          {row.observations || "—"}
                        </td>
                      )}
                      <td className={`px-3 py-2.5 whitespace-nowrap ${st.className}`}>
                        {st.text}
                      </td>
                      <td
                        className={`px-3 py-2.5 font-mono font-semibold text-right whitespace-nowrap tabular-nums ${
                          isTransfer
                            ? "text-foreground"
                            : isReceivable
                              ? "text-emerald-600 dark:text-emerald-400"
                              : "text-rose-600 dark:text-rose-400"
                        }`}
                      >
                        R$ {formatBrl(row.original_amount)}
                      </td>
                      <td className="px-3 py-2.5 text-right whitespace-nowrap print:hidden">
                        <div className="inline-flex items-center gap-1">
                          {canSettle && (
                            <button
                              type="button"
                              onClick={() => openSettleModal(row)}
                              title="Registrar Baixa"
                              aria-label={`Registrar baixa ${row.description}`}
                              className="flex h-7 w-7 items-center justify-center rounded border border-border text-emerald-600 hover:bg-muted dark:text-emerald-400"
                            >
                              <IconCheck size={14} />
                            </button>
                          )}
                          <ActionMenu>
                            {!isTransfer && (
                              <ActionMenuItem
                                icon={<IconEdit size={14} />}
                                onClick={() => openEditEntryModal(row)}
                              >
                                Editar
                              </ActionMenuItem>
                            )}
                            {canSettle && (
                              <ActionMenuItem
                                icon={<IconCheck size={14} />}
                                onClick={() => openSettleModal(row)}
                              >
                                Registrar Baixa
                              </ActionMenuItem>
                            )}
                            <ActionMenuItem
                              icon={<IconPaperclip size={14} />}
                              onClick={() => setAttachmentsEntry(row)}
                            >
                              Anexos
                            </ActionMenuItem>
                            <ActionMenuSeparator />
                            <ActionMenuItem
                              icon={<IconTrash size={14} />}
                              variant="danger"
                              onClick={() => void handleDeleteEntry(row)}
                            >
                              Excluir
                            </ActionMenuItem>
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

      {/* Modal Novo / Editar Lançamento */}
      <Modal
        open={entryModalOpen}
        onClose={() => setEntryModalOpen(false)}
        closeOnBackdrop={false}
        size="xl"
        title={
          editingEntry
            ? `Editar ${formType === "receivable" ? "Receita" : "Despesa"}`
            : `Nova ${formType === "receivable" ? "Receita" : "Despesa"}`
        }
        subtitle="Preencha os dados financeiros do lançamento."
        footer={
          <div className="flex items-center justify-end gap-2 w-full">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setEntryModalOpen(false)}
            >
              Cancelar
            </Button>
            {!editingEntry && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={formSaving}
                onClick={() => void handleSaveEntry(true)}
              >
                Salvar e adicionar outro
              </Button>
            )}
            <Button
              type="button"
              size="sm"
              disabled={formSaving}
              onClick={() => void handleSaveEntry(false)}
            >
              {formSaving ? "Salvando..." : "Salvar"}
            </Button>
          </div>
        }
      >
        <div className="space-y-4">
          {formError && (
            <div className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive">
              {formError}
            </div>
          )}

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div className="md:col-span-2">
              <label className="block text-xs font-medium mb-1">Descrição</label>
              <input
                type="text"
                value={formDesc}
                onChange={(e) => setFormDesc(e.target.value)}
                placeholder="Ex.: Aluguel da sede, Mensalidade cliente..."
                className="h-9 w-full rounded-md border border-input bg-background px-3 text-xs"
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Valor (R$)</label>
              <MaskedInput
                mask="currency"
                value={formAmount}
                onValueChange={(masked) => setFormAmount(masked)}
              />
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div>
              <label className="block text-xs font-medium mb-1">Vencimento</label>
              <MaskedInput
                mask="date"
                value={formDueDate}
                onValueChange={(masked) => setFormDueDate(masked)}
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Data de Competência</label>
              <MaskedInput
                mask="date"
                value={formCompetenceDate}
                onValueChange={(masked) => setFormCompetenceDate(masked)}
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Documento</label>
              <input
                type="text"
                value={formDoc}
                onChange={(e) => setFormDoc(e.target.value)}
                placeholder="NF / Recibo"
                className="h-9 w-full rounded-md border border-input bg-background px-3 text-xs"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium mb-1">
                {formType === "receivable" ? "Cliente" : "Fornecedor"}
              </label>
              <SearchableSelect
                options={partyOptions}
                value={formPartyId}
                onChange={setFormPartyId}
                placeholder="Selecione..."
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Conta Financeira</label>
              <SearchableSelect
                options={accountOptions}
                value={formAccountId}
                onChange={setFormAccountId}
                placeholder="Selecione a conta..."
              />
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium mb-1">Categoria</label>
              <SearchableSelect
                options={categoryOptions}
                value={formCategoryId}
                onChange={setFormCategoryId}
                placeholder="Selecione a categoria..."
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Centro de Custo</label>
              <SearchableSelect
                options={costCenterOptions}
                value={formCostCenterId}
                onChange={setFormCostCenterId}
                placeholder="Selecione o centro de custo..."
              />
            </div>
          </div>

          {!editingEntry && (
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <div>
                <label className="block text-xs font-medium mb-1">Recorrência</label>
                <SearchableSelect
                  options={RECURRENCE_TYPE_OPTIONS}
                  value={formRecurrenceType}
                  onChange={setFormRecurrenceType}
                  placeholder="Único"
                />
              </div>
              {formRecurrenceType !== "single" && (
                <>
                  <div>
                    <label className="block text-xs font-medium mb-1">Frequência</label>
                    <SearchableSelect
                      options={FREQUENCY_OPTIONS}
                      value={formRecurrenceFreq}
                      onChange={setFormRecurrenceFreq}
                      placeholder="Mensal"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-medium mb-1">
                      Quantidade de Parcelas / Meses
                    </label>
                    <input
                      type="number"
                      min={2}
                      max={60}
                      value={formInstallmentTotal}
                      onChange={(e) => setFormInstallmentTotal(e.target.value)}
                      className="h-9 w-full rounded-md border border-input bg-background px-3 text-xs font-mono"
                    />
                  </div>
                </>
              )}
            </div>
          )}

          <div>
            <label className="block text-xs font-medium mb-1">Observações</label>
            <textarea
              rows={2}
              value={formObs}
              onChange={(e) => setFormObs(e.target.value)}
              placeholder="Anotações internas..."
              className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs"
            />
          </div>
        </div>
      </Modal>

      {/* Modal Registrar Baixa */}
      <Modal
        open={Boolean(settleEntry)}
        onClose={() => setSettleEntry(null)}
        closeOnBackdrop={false}
        size="lg"
        title="Registrar Baixa"
        subtitle={settleEntry?.description || ""}
        footer={
          <div className="flex items-center justify-end gap-2 w-full">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setSettleEntry(null)}
            >
              Cancelar
            </Button>
            <Button
              type="submit"
              form="financas-entries-settle-form"
              size="sm"
              disabled={settleSaving}
            >
              {settleSaving ? "Registrando..." : "Confirmar Baixa"}
            </Button>
          </div>
        }
      >
        <form
          id="financas-entries-settle-form"
          onSubmit={handleSaveSettlement}
          className="space-y-4"
        >
          {settleError && (
            <div className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive">
              {settleError}
            </div>
          )}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium mb-1">Conta Financeira</label>
              <SearchableSelect
                options={accountOptions}
                value={settleAccountId}
                onChange={setSettleAccountId}
                placeholder="Selecione a conta..."
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Data da Baixa</label>
              <MaskedInput
                mask="date"
                value={settleDate}
                onValueChange={(masked) => setSettleDate(masked)}
              />
            </div>
          </div>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            <div>
              <label className="block text-xs font-medium mb-1">Valor Principal</label>
              <MaskedInput
                mask="currency"
                value={settleAmount}
                onValueChange={(masked) => setSettleAmount(masked)}
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Juros / Multa</label>
              <MaskedInput
                mask="currency"
                value={settleInterest}
                onValueChange={(masked) => setSettleInterest(masked)}
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Desconto</label>
              <MaskedInput
                mask="currency"
                value={settleDiscount}
                onValueChange={(masked) => setSettleDiscount(masked)}
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Taxa Bancária</label>
              <MaskedInput
                mask="currency"
                value={settleFee}
                onValueChange={(masked) => setSettleFee(masked)}
              />
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Observações</label>
            <textarea
              rows={2}
              value={settleObs}
              onChange={(e) => setSettleObs(e.target.value)}
              className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs"
            />
          </div>
        </form>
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
        open={Boolean(attachmentsEntry)}
        onClose={() => setAttachmentsEntry(null)}
        size="lg"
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

export default FinancasEntriesView;
