import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconArrowDownLeft,
  IconArrowUpRight,
  IconCheck,
  IconCoins,
  IconEdit,
  IconHourglass,
  IconPlus,
  IconReceipt,
  IconRefresh,
  IconScale,
  IconTags,
  IconTrash,
  IconX,
} from "@tabler/icons-react";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { ActionMenu, ActionMenuDivider, ActionMenuItem } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard } from "@/components/ui/data-table-card";
import { EmptyState } from "@/components/ui/empty-state";
import { KpiCard, KpiGrid } from "@/components/ui/kpi-card";
import { ListingFilters } from "@/components/ui/listing-filters";
import { ListingHeader } from "@/components/ui/listing-header";
import { MaskedInput } from "@/components/ui/masked-input";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { StatusBadge } from "@/components/ui/status-badge";
import { Switch } from "@/components/ui/switch";
import {
  WorkerInvoice,
  WorkerInvoiceType,
  WorkersBootstrapResponse,
  brDateToIso,
  formatCurrencyBRL,
  getWorkerDisplayName,
  isoToBrDate,
  workersApi,
} from "../pessoas_tecnicos/workersApi";

export { FEATURE_META } from "./meta";

type ApprovalFilter = "ALL" | "1" | "2" | "3";
type PaymentFilter = "ALL" | "-1" | "1";

const OPERATION_OPTIONS = [
  { value: "1", label: "Crédito (+)" },
  { value: "0", label: "Débito (-)" },
];

const APPROVAL_META: Record<
  number,
  { label: string; variant: "warning" | "success" | "danger" | "neutral" }
> = {
  1: { label: "Pendente", variant: "warning" },
  2: { label: "Aprovado", variant: "success" },
  3: { label: "Reprovado", variant: "danger" },
  4: { label: "Excluído", variant: "neutral" },
};

const PAYMENT_META: Record<number, { label: string; variant: "neutral" | "info" }> = {
  [-1]: { label: "Em Aberto", variant: "neutral" },
  1: { label: "Pago", variant: "info" },
};

function todayBrDate(): string {
  return isoToBrDate(new Date().toISOString().slice(0, 10));
}

export function PessoasFaturasView() {
  const { activeWorkspace } = useWorkspaces();
  const workspaceId = activeWorkspace?.id;

  const [data, setData] = useState<WorkersBootstrapResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const [workerFilter, setWorkerFilter] = useState("");
  const [approvalFilter, setApprovalFilter] = useState<ApprovalFilter>("ALL");
  const [paymentFilter, setPaymentFilter] = useState<PaymentFilter>("ALL");

  // Modal Lançamento
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<WorkerInvoice | null>(null);
  const [workerId, setWorkerId] = useState("");
  const [invoiceTypeId, setInvoiceTypeId] = useState("");
  const [operationId, setOperationId] = useState<"1" | "0">("1");
  const [transactionDateBr, setTransactionDateBr] = useState(todayBrDate);
  const [description, setDescription] = useState("");
  const [amount, setAmount] = useState("0");
  const [amountKm, setAmountKm] = useState("");
  const [referenceCode, setReferenceCode] = useState("");
  const [approvalNote, setApprovalNote] = useState("");
  const [saving, setSaving] = useState(false);

  // Modal Tipos de Lançamento
  const [typesModalOpen, setTypesModalOpen] = useState(false);
  const [editingType, setEditingType] = useState<WorkerInvoiceType | null>(null);
  const [typeName, setTypeName] = useState("");
  const [typeOperation, setTypeOperation] = useState<"1" | "0">("1");
  const [typeActive, setTypeActive] = useState(true);
  const [savingType, setSavingType] = useState(false);

  const loadData = useCallback(async () => {
    if (!workspaceId) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await workersApi.getBootstrap(workspaceId);
      setData(res);
    } catch {
      setErrorMsg("Não foi possível carregar as faturas e lançamentos dos técnicos.");
    } finally {
      setLoading(false);
    }
  }, [workspaceId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const invoices = data?.invoices || [];
  const invoiceTypes = data?.invoice_types || [];
  const workers = data?.workers || [];

  const workerMap = useMemo(() => {
    const map = new Map<string, (typeof workers)[number]>();
    for (const w of workers) {
      map.set(w.id, w);
    }
    return map;
  }, [workers]);

  const workerOptions = useMemo(
    () =>
      workers.map((w) => ({
        value: w.id,
        label: getWorkerDisplayName(w),
        subtitle: w.team_name || undefined,
      })),
    [workers]
  );

  const filteredInvoices = useMemo(() => {
    const q = search.trim().toLowerCase();
    return invoices.filter((inv) => {
      if (workerFilter && inv.worker_id !== workerFilter) return false;
      if (approvalFilter !== "ALL" && String(inv.approval_status) !== approvalFilter) {
        return false;
      }
      if (paymentFilter !== "ALL" && String(inv.paid_status) !== paymentFilter) {
        return false;
      }
      if (!q) return true;
      const worker = workerMap.get(inv.worker_id);
      const workerLabel = (
        (worker ? getWorkerDisplayName(worker) : inv.worker_name) ||
        inv.worker_name ||
        ""
      ).toLowerCase();
      return (
        workerLabel.includes(q) ||
        (inv.description || "").toLowerCase().includes(q) ||
        (inv.invoice_type_name || "").toLowerCase().includes(q) ||
        (inv.reference_code || "").toLowerCase().includes(q) ||
        (inv.approval_note || "").toLowerCase().includes(q)
      );
    });
  }, [invoices, search, workerFilter, approvalFilter, paymentFilter, workerMap]);

  const kpis = useMemo(() => {
    let credits = 0;
    let debits = 0;
    let pendingCount = 0;
    for (const inv of filteredInvoices) {
      const val = Number(inv.amount || 0);
      if (inv.operation_id === 0) debits += val;
      else credits += val;
      if (inv.approval_status === 1) pendingCount += 1;
    }
    return {
      credits,
      debits,
      net: credits - debits,
      pendingCount,
    };
  }, [filteredInvoices]);

  const handleInvoiceTypeSelect = (nextTypeId: string) => {
    setInvoiceTypeId(nextTypeId);
    const found = invoiceTypes.find((t) => t.id === nextTypeId);
    if (found) {
      setOperationId(found.operation_type === 0 ? "0" : "1");
      if (!description.trim()) {
        setDescription(found.name);
      }
    }
  };

  const openModal = (inv?: WorkerInvoice) => {
    setErrorMsg(null);
    if (inv) {
      setEditing(inv);
      setWorkerId(inv.worker_id);
      setInvoiceTypeId(inv.invoice_type_id || "");
      setOperationId(inv.operation_id === 0 ? "0" : "1");
      setTransactionDateBr(isoToBrDate(inv.transaction_date) || todayBrDate());
      setDescription(inv.description || "");
      setAmount(String(inv.amount ?? 0));
      setAmountKm(
        inv.amount_km !== null && inv.amount_km !== undefined ? String(inv.amount_km) : ""
      );
      setReferenceCode(inv.reference_code || "");
      setApprovalNote(inv.approval_note || "");
    } else {
      setEditing(null);
      setWorkerId(workerFilter || workers[0]?.id || "");
      const firstType = invoiceTypes.find((t) => t.is_active) || invoiceTypes[0];
      setInvoiceTypeId(firstType?.id || "");
      setOperationId(firstType?.operation_type === 0 ? "0" : "1");
      setTransactionDateBr(todayBrDate());
      setDescription("");
      setAmount("0");
      setAmountKm("");
      setReferenceCode("");
      setApprovalNote("");
    }
    setModalOpen(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !workerId || !description.trim()) return;
    const isoDate = brDateToIso(transactionDateBr);
    if (!isoDate) {
      setErrorMsg("Informe uma data de transação válida (DD/MM/AAAA).");
      return;
    }
    setSaving(true);
    setErrorMsg(null);
    try {
      const payload = {
        worker_id: workerId,
        invoice_type_id: invoiceTypeId || null,
        operation_id: Number(operationId),
        transaction_date: isoDate,
        description: description.trim(),
        amount: Number(amount || 0),
        amount_km: amountKm.trim() ? Number(amountKm) : null,
        reference_code: referenceCode.trim() || null,
        approval_note: approvalNote.trim() || null,
      };
      if (editing) {
        await workersApi.updateInvoice(workspaceId, editing.id, payload);
      } else {
        await workersApi.createInvoice(workspaceId, payload);
      }
      setModalOpen(false);
      await loadData();
    } catch {
      setErrorMsg("Erro ao salvar lançamento na fatura do técnico.");
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (inv: WorkerInvoice) => {
    if (!workspaceId) return;
    setErrorMsg(null);
    try {
      await workersApi.deleteInvoice(workspaceId, inv.id);
      await loadData();
    } catch {
      setErrorMsg("Não foi possível excluir o lançamento.");
    }
  };

  const handleApprove = async (inv: WorkerInvoice, approvalStatus: 1 | 2 | 3) => {
    if (!workspaceId) return;
    setErrorMsg(null);
    try {
      await workersApi.approveInvoice(workspaceId, inv.id, approvalStatus, inv.approval_note);
      await loadData();
    } catch {
      setErrorMsg("Erro ao atualizar aprovação do lançamento.");
    }
  };

  const handleTogglePay = async (inv: WorkerInvoice) => {
    if (!workspaceId) return;
    setErrorMsg(null);
    const nextPaidStatus: 1 | -1 = inv.paid_status === 1 ? -1 : 1;
    try {
      await workersApi.payInvoice(workspaceId, inv.id, nextPaidStatus, inv.reference_code);
      await loadData();
    } catch {
      setErrorMsg("Erro ao atualizar status de pagamento.");
    }
  };

  // Tipos de lançamento CRUD
  const resetTypeForm = () => {
    setEditingType(null);
    setTypeName("");
    setTypeOperation("1");
    setTypeActive(true);
  };

  const openTypesManager = () => {
    resetTypeForm();
    setTypesModalOpen(true);
  };

  const startEditType = (t: WorkerInvoiceType) => {
    setEditingType(t);
    setTypeName(t.name);
    setTypeOperation(t.operation_type === 0 ? "0" : "1");
    setTypeActive(t.is_active);
  };

  const handleSaveType = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !typeName.trim()) return;
    setSavingType(true);
    setErrorMsg(null);
    try {
      const payload = {
        name: typeName.trim(),
        operation_type: Number(typeOperation),
        is_active: typeActive,
      };
      if (editingType) {
        await workersApi.updateInvoiceType(workspaceId, editingType.id, payload);
      } else {
        await workersApi.createInvoiceType(workspaceId, payload);
      }
      resetTypeForm();
      await loadData();
    } catch {
      setErrorMsg("Erro ao salvar tipo de lançamento.");
    } finally {
      setSavingType(false);
    }
  };

  const handleDeleteType = async (t: WorkerInvoiceType) => {
    if (!workspaceId) return;
    setErrorMsg(null);
    try {
      await workersApi.deleteInvoiceType(workspaceId, t.id);
      await loadData();
    } catch {
      setErrorMsg("Não foi possível excluir o tipo de lançamento.");
    }
  };

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Faturas de Técnicos"
        subtitle="Créditos, débitos, aprovações e controle de pagamentos."
        actions={
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={loadData}
              disabled={loading}
            >
              <IconRefresh size={15} className={loading ? "animate-spin" : ""} />
              <span>Atualizar</span>
            </Button>
            <Button type="button" variant="outline" size="sm" onClick={openTypesManager}>
              <IconTags size={15} />
              <span>Tipos</span>
            </Button>
            <Button type="button" size="sm" onClick={() => openModal()}>
              <IconPlus size={15} />
              <span>Novo Lançamento</span>
            </Button>
          </div>
        }
      />

      {errorMsg && (
        <div className="rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-2.5 text-xs text-destructive">
          {errorMsg}
        </div>
      )}

      <KpiGrid cols={4}>
        <KpiCard
          label="Total Créditos"
          value={formatCurrencyBRL(kpis.credits)}
          icon={<IconArrowUpRight size={18} />}
          variant="success"
        />
        <KpiCard
          label="Total Débitos"
          value={formatCurrencyBRL(kpis.debits)}
          icon={<IconArrowDownLeft size={18} />}
          variant="danger"
        />
        <KpiCard
          label="Saldo Líquido"
          value={formatCurrencyBRL(kpis.net)}
          icon={<IconScale size={18} />}
          variant="info"
        />
        <KpiCard
          label="Pendentes de Aprovação"
          value={kpis.pendingCount}
          icon={<IconHourglass size={18} />}
          variant="warning"
        />
      </KpiGrid>

      <ListingFilters
        tabs={[
          { id: "ALL", label: "Todos", count: invoices.length },
          {
            id: "1",
            label: "Pendentes",
            count: invoices.filter((i) => i.approval_status === 1).length,
          },
          {
            id: "2",
            label: "Aprovados",
            count: invoices.filter((i) => i.approval_status === 2).length,
          },
          {
            id: "3",
            label: "Reprovados",
            count: invoices.filter((i) => i.approval_status === 3).length,
          },
        ]}
        activeTab={approvalFilter}
        onTabChange={(id) => setApprovalFilter(id as ApprovalFilter)}
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Buscar por técnico, descrição, tipo ou referência..."
        tableKey="pessoas_faturas"
        rightSlot={
          <div className="flex items-center gap-2 flex-wrap sm:flex-nowrap">
            <div className="w-48">
              <SearchableSelect
                value={workerFilter}
                onChange={setWorkerFilter}
                placeholder="Técnico..."
                triggerClassName="h-8 text-xs"
                options={[{ value: "", label: "Todos os Técnicos" }, ...workerOptions]}
              />
            </div>
            <div className="w-36">
              <SearchableSelect
                value={paymentFilter}
                onChange={(val) => setPaymentFilter((val || "ALL") as PaymentFilter)}
                clearable={false}
                triggerClassName="h-8 text-xs"
                options={[
                  { value: "ALL", label: "Pagto: Todos" },
                  { value: "-1", label: "Em Aberto" },
                  { value: "1", label: "Pagos" },
                ]}
              />
            </div>
          </div>
        }
      />

      <DataTableCard tableKey="pessoas_faturas">
        {filteredInvoices.length === 0 ? (
          <EmptyState
            icon={<IconReceipt size={28} />}
            title="Nenhum lançamento encontrado"
            description="Cadastre créditos de produção, reembolsos ou débitos de materiais e adiantamentos."
            action={
              <Button type="button" size="sm" onClick={() => openModal()}>
                <IconPlus size={15} />
                <span>Novo Lançamento</span>
              </Button>
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left border-collapse">
              <thead className="bg-muted/40 text-muted-foreground font-semibold border-b border-border">
                <tr>
                  <th className="py-2.5 px-3 w-12 text-center">Ações</th>
                  <th className="py-2.5 px-3 w-28">Data</th>
                  <th className="py-2.5 px-3 w-48">Técnico</th>
                  <th className="py-2.5 px-3">Tipo / Descrição</th>
                  <th className="py-2.5 px-3 w-28">Natureza</th>
                  <th className="py-2.5 px-3 w-32 text-right">Valor</th>
                  <th className="py-2.5 px-3 w-28">Aprovação</th>
                  <th className="py-2.5 px-3 w-28">Pagamento</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filteredInvoices.map((inv) => {
                  const worker = workerMap.get(inv.worker_id);
                  const displayName =
                    (worker ? getWorkerDisplayName(worker) : inv.worker_name) ||
                    inv.worker_name ||
                    "—";
                  const appMeta = APPROVAL_META[inv.approval_status] || APPROVAL_META[1];
                  const payMeta = PAYMENT_META[inv.paid_status] || PAYMENT_META[-1];
                  const isDebit = inv.operation_id === 0;
                  return (
                    <tr key={inv.id} className="hover:bg-muted/30 transition-colors">
                      <td className="py-2 px-3 text-center">
                        <ActionMenu align="left">
                          {inv.approval_status !== 2 && (
                            <ActionMenuItem
                              icon={<IconCheck size={14} />}
                              onClick={() => handleApprove(inv, 2)}
                            >
                              Aprovar
                            </ActionMenuItem>
                          )}
                          {inv.approval_status !== 3 && (
                            <ActionMenuItem
                              icon={<IconX size={14} />}
                              onClick={() => handleApprove(inv, 3)}
                            >
                              Reprovar
                            </ActionMenuItem>
                          )}
                          <ActionMenuItem
                            icon={<IconCoins size={14} />}
                            onClick={() => handleTogglePay(inv)}
                          >
                            {inv.paid_status === 1 ? "Marcar Aberto" : "Marcar Pago"}
                          </ActionMenuItem>
                          <ActionMenuDivider />
                          <ActionMenuItem
                            icon={<IconEdit size={14} />}
                            onClick={() => openModal(inv)}
                          >
                            Editar
                          </ActionMenuItem>
                          <ActionMenuItem
                            icon={<IconTrash size={14} />}
                            variant="danger"
                            onClick={() => handleDelete(inv)}
                          >
                            Excluir
                          </ActionMenuItem>
                        </ActionMenu>
                      </td>
                      <td className="py-2 px-3 font-mono text-muted-foreground">
                        {isoToBrDate(inv.transaction_date) || "—"}
                      </td>
                      <td className="py-2 px-3 font-semibold text-foreground">{displayName}</td>
                      <td className="py-2 px-3">
                        <div className="font-medium text-foreground">
                          {inv.description || inv.invoice_type_name || "Lançamento"}
                        </div>
                        <div className="text-[11px] text-muted-foreground">
                          {[inv.invoice_type_name, inv.reference_code]
                            .filter(Boolean)
                            .join(" • ") || "—"}
                        </div>
                      </td>
                      <td className="py-2 px-3">
                        <StatusBadge variant={isDebit ? "danger" : "success"}>
                          {isDebit ? "Débito" : "Crédito"}
                        </StatusBadge>
                      </td>
                      <td className="py-2 px-3 text-right font-mono font-semibold">
                        <div>
                          {isDebit ? "- " : ""}
                          {formatCurrencyBRL(inv.amount)}
                        </div>
                        {inv.amount_km !== null && inv.amount_km !== undefined && (
                          <div className="text-[10px] font-normal text-muted-foreground">
                            {inv.amount_km} km
                          </div>
                        )}
                      </td>
                      <td className="py-2 px-3">
                        <StatusBadge variant={appMeta.variant} dot>
                          {inv.approval_status_label || appMeta.label}
                        </StatusBadge>
                      </td>
                      <td className="py-2 px-3">
                        <StatusBadge variant={payMeta.variant} dot>
                          {inv.paid_status_label || payMeta.label}
                        </StatusBadge>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </DataTableCard>

      {/* Modal CRUD de Lançamento */}
      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={editing ? "Editar Lançamento" : "Novo Lançamento de Fatura"}
        subtitle="Registre créditos ou débitos para fechamento de repasse técnico."
        icon={<IconReceipt size={18} />}
        size="lg"
        footer={
          <>
            <div />
            <div className="flex items-center gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setModalOpen(false)}
              >
                Cancelar
              </Button>
              <Button type="submit" form="worker-invoice-form" size="sm" disabled={saving}>
                {saving ? "Salvando..." : "Salvar"}
              </Button>
            </div>
          </>
        }
      >
        <form id="worker-invoice-form" onSubmit={handleSave} className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Técnico de Campo *
              </label>
              <SearchableSelect
                value={workerId}
                onChange={setWorkerId}
                clearable={false}
                placeholder="Selecione o técnico..."
                options={workerOptions}
              />
            </div>
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Tipo de Lançamento
              </label>
              <SearchableSelect
                value={invoiceTypeId}
                onChange={handleInvoiceTypeSelect}
                placeholder="Selecione o tipo..."
                options={[
                  { value: "", label: "— Avulso —" },
                  ...invoiceTypes.map((t) => ({
                    value: t.id,
                    label: t.name,
                    subtitle: t.operation_type === 0 ? "Débito" : "Crédito",
                  })),
                ]}
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Natureza
              </label>
              <SearchableSelect
                value={operationId}
                onChange={(val) => setOperationId((val === "0" ? "0" : "1") as "1" | "0")}
                clearable={false}
                options={OPERATION_OPTIONS}
              />
            </div>
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Data Referência *
              </label>
              <MaskedInput
                mask="date"
                value={transactionDateBr}
                onChange={(e) => setTransactionDateBr(e.target.value)}
                required
              />
            </div>
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Valor (R$) *
              </label>
              <ClearableInput
                type="number"
                step="0.01"
                min="0"
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
                onClear={() => setAmount("0")}
                required
              />
            </div>
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                KM (Opcional)
              </label>
              <ClearableInput
                type="number"
                step="0.1"
                min="0"
                value={amountKm}
                onChange={(e) => setAmountKm(e.target.value)}
                onClear={() => setAmountKm("")}
                placeholder="0"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className="sm:col-span-2">
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Descrição *
              </label>
              <ClearableInput
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                onClear={() => setDescription("")}
                placeholder="Ex.: Produção LPU Quinzena 1 / Reembolso Combustível"
                required
              />
            </div>
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Referência / OS
              </label>
              <ClearableInput
                value={referenceCode}
                onChange={(e) => setReferenceCode(e.target.value)}
                onClear={() => setReferenceCode("")}
                placeholder="Ex.: AC2609..."
                className="font-mono"
              />
            </div>
          </div>

          <div>
            <label className="text-xs font-normal text-muted-foreground block mb-1">
              Nota de Aprovação / Conferência
            </label>
            <ClearableInput
              value={approvalNote}
              onChange={(e) => setApprovalNote(e.target.value)}
              onClear={() => setApprovalNote("")}
              placeholder="Detalhes adicionais para conferência..."
            />
          </div>
        </form>
      </Modal>

      {/* Modal Gerenciador de Tipos de Lançamento */}
      <Modal
        open={typesModalOpen}
        onClose={() => setTypesModalOpen(false)}
        title="Tipos de Lançamento (Faturas)"
        subtitle="Gerencie as categorias de créditos e débitos dos técnicos."
        icon={<IconTags size={18} />}
        size="xl"
        footer={
          <>
            <div />
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setTypesModalOpen(false)}
            >
              Fechar
            </Button>
          </>
        }
      >
        <div className="space-y-5">
          <form
            onSubmit={handleSaveType}
            className="rounded-lg border border-border bg-muted/20 p-4 space-y-3"
          >
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-foreground">
                {editingType ? `Editando: ${editingType.name}` : "Novo Tipo de Lançamento"}
              </span>
              {editingType && (
                <Button type="button" variant="ghost" size="sm" onClick={resetTypeForm}>
                  Cancelar Edição
                </Button>
              )}
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-4 gap-3 items-end">
              <div className="sm:col-span-2">
                <label className="text-xs font-normal text-muted-foreground block mb-1">
                  Nome do Tipo *
                </label>
                <ClearableInput
                  value={typeName}
                  onChange={(e) => setTypeName(e.target.value)}
                  onClear={() => setTypeName("")}
                  placeholder="Ex.: Produção LPU, Ajuda de Custo, Desconto Material"
                  required
                />
              </div>
              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">
                  Natureza
                </label>
                <SearchableSelect
                  value={typeOperation}
                  onChange={(val) => setTypeOperation((val === "0" ? "0" : "1") as "1" | "0")}
                  clearable={false}
                  options={OPERATION_OPTIONS}
                />
              </div>
              <div className="flex items-center justify-between gap-3">
                <div className="flex items-center gap-2">
                  <Switch checked={typeActive} onCheckedChange={setTypeActive} />
                  <span className="text-xs text-foreground">Ativo</span>
                </div>
                <Button type="submit" size="sm" disabled={savingType}>
                  {savingType ? "Salvando..." : "Salvar"}
                </Button>
              </div>
            </div>
          </form>

          <DataTableCard tableKey="pessoas_faturas_tipos">
            {invoiceTypes.length === 0 ? (
              <EmptyState
                icon={<IconTags size={24} />}
                title="Nenhum tipo cadastrado"
                description="Crie tipos de crédito e débito acima."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs text-left border-collapse">
                  <thead className="bg-muted/40 text-muted-foreground font-semibold border-b border-border">
                    <tr>
                      <th className="py-2.5 px-3 w-12 text-center">Ações</th>
                      <th className="py-2.5 px-3">Nome</th>
                      <th className="py-2.5 px-3 w-28">Natureza</th>
                      <th className="py-2.5 px-3 w-28 text-center">Lançamentos</th>
                      <th className="py-2.5 px-3 w-24">Situação</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {invoiceTypes.map((t) => (
                      <tr key={t.id} className="hover:bg-muted/30 transition-colors">
                        <td className="py-2 px-3 text-center">
                          <ActionMenu align="left">
                            <ActionMenuItem
                              icon={<IconEdit size={14} />}
                              onClick={() => startEditType(t)}
                            >
                              Editar
                            </ActionMenuItem>
                            <ActionMenuDivider />
                            <ActionMenuItem
                              icon={<IconTrash size={14} />}
                              variant="danger"
                              onClick={() => handleDeleteType(t)}
                            >
                              Excluir
                            </ActionMenuItem>
                          </ActionMenu>
                        </td>
                        <td className="py-2 px-3 font-medium text-foreground">{t.name}</td>
                        <td className="py-2 px-3">
                          <StatusBadge
                            variant={t.operation_type === 0 ? "danger" : "success"}
                          >
                            {t.operation_type === 0 ? "Débito" : "Crédito"}
                          </StatusBadge>
                        </td>
                        <td className="py-2 px-3 text-center font-mono">
                          {t.invoices_count}
                        </td>
                        <td className="py-2 px-3">
                          <StatusBadge variant={t.is_active ? "success" : "neutral"} dot>
                            {t.is_active ? "Ativo" : "Inativo"}
                          </StatusBadge>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </DataTableCard>
        </div>
      </Modal>
    </div>
  );
}

export default PessoasFaturasView;
