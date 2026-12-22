import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconArrowDownLeft,
  IconArrowUpRight,
  IconArrowsLeftRight,
  IconChevronDown,
  IconChevronRight,
  IconEye,
  IconFileText,
  IconPlus,
  IconRefresh,
  IconTrash,
  IconX,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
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
import { SearchableSelect } from "@/components/ui/searchable-select";
import { StatusBadge } from "@/components/ui/status-badge";
import { EntityAttachments } from "@/features/storage/EntityAttachments";
import {
  SuprimentosBootstrapResponse,
  SuprimentosOperation,
  brDateToIso,
  fetchSuprimentosBootstrap,
  formatCurrencyBRL,
  formatPhysicalDepotLabel,
  formatQty,
  isoToBrDate,
} from "../suprimentos_saldos/suprimentosApi";

export { FEATURE_META } from "./meta";

interface DraftOpItem {
  material_id: string;
  quantity: string;
  unit_cost: string;
  batch_number: string;
  serials_text: string;
}

export function SuprimentosMovimentacoesView() {
  const { activeWorkspace } = useWorkspaces();

  const [data, setData] = useState<SuprimentosBootstrapResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");
  const [natureFilter, setNatureFilter] = useState<string>("ALL");
  const [feedback, setFeedback] = useState<{ type: "success" | "error"; text: string } | null>(
    null
  );

  // Modal de nova movimentação
  const [modalOpen, setModalOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [nature, setNature] = useState<"ENTRY" | "EXIT" | "TRANSFER" | "ADJUSTMENT">("ENTRY");
  const [operationTypeId, setOperationTypeId] = useState("");
  const [sourceDepotId, setSourceDepotId] = useState("");
  const [targetDepotId, setTargetDepotId] = useState("");
  const [personId, setPersonId] = useState("");
  const [departmentId, setDepartmentId] = useState("");
  const [documentNumber, setDocumentNumber] = useState("");
  const [logisticsOpen, setLogisticsOpen] = useState(true);
  const [nfNumber, setNfNumber] = useState("");
  const [nfDateBr, setNfDateBr] = useState("");
  const [ptrNumber, setPtrNumber] = useState("");
  const [intNumber, setIntNumber] = useState("");
  const [protocolAtrix, setProtocolAtrix] = useState("");
  const [receiptDateBr, setReceiptDateBr] = useState("");
  const [driverPersonId, setDriverPersonId] = useState("");
  const [driverDescription, setDriverDescription] = useState("");
  const [receiverPersonId, setReceiverPersonId] = useState("");
  const [receiverDescription, setReceiverDescription] = useState("");
  const [operationDateBr, setOperationDateBr] = useState(() =>
    isoToBrDate(new Date().toISOString().slice(0, 10))
  );
  const [notes, setNotes] = useState("");
  const [items, setItems] = useState<DraftOpItem[]>([
    { material_id: "", quantity: "1", unit_cost: "0", batch_number: "", serials_text: "" },
  ]);

  // Modal de visualização de detalhes
  const [detailOp, setDetailOp] = useState<SuprimentosOperation | null>(null);

  const loadData = useCallback(async () => {
    if (!activeWorkspace?.id) return;
    setLoading(true);
    try {
      const res = await fetchSuprimentosBootstrap(activeWorkspace.id);
      setData(res);
    } catch {
      setFeedback({ type: "error", text: "Erro ao carregar movimentações de estoque." });
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace?.id]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const operations = data?.operations || [];
  const depots = data?.depots || [];
  const physicalDepots = useMemo(
    () => depots.filter((d) => d.position_level === 3),
    [depots]
  );
  const materials = data?.materials || [];
  const opTypes = data?.operation_types || [];
  const persons = data?.persons || [];
  const departments = data?.departments || [];

  const filteredOps = useMemo(() => {
    const q = search.trim().toLowerCase();
    return operations.filter((op) => {
      if (natureFilter !== "ALL" && op.nature !== natureFilter) return false;
      if (!q) return true;
      return (
        op.protocol.toLowerCase().includes(q) ||
        (op.document_number || "").toLowerCase().includes(q) ||
        (op.nf_number || "").toLowerCase().includes(q) ||
        (op.ptr_number || "").toLowerCase().includes(q) ||
        (op.int_number || "").toLowerCase().includes(q) ||
        (op.protocol_atrix || "").toLowerCase().includes(q) ||
        (op.person_name || "").toLowerCase().includes(q) ||
        (op.driver_person_name || "").toLowerCase().includes(q) ||
        (op.receiver_person_name || "").toLowerCase().includes(q) ||
        (op.source_depot_name || "").toLowerCase().includes(q) ||
        (op.target_depot_name || "").toLowerCase().includes(q) ||
        op.items.some(
          (i) =>
            i.material_name.toLowerCase().includes(q) ||
            i.material_code.toLowerCase().includes(q) ||
            i.serial_numbers.some((sn) => sn.toLowerCase().includes(q))
        )
      );
    });
  }, [operations, natureFilter, search]);

  const counts = useMemo(() => {
    return {
      total: operations.length,
      entries: operations.filter((o) => o.nature === "ENTRY").length,
      exits: operations.filter((o) => o.nature === "EXIT").length,
      transfers: operations.filter((o) => o.nature === "TRANSFER").length,
    };
  }, [operations]);

  const openNewModal = (initialNature: "ENTRY" | "EXIT" | "TRANSFER" | "ADJUSTMENT" = "ENTRY") => {
    setNature(initialNature);
    const matchingType = opTypes.find((t) => t.nature === initialNature);
    setOperationTypeId(matchingType?.id || "");
    setSourceDepotId(physicalDepots[0]?.id || "");
    setTargetDepotId(physicalDepots[1]?.id || physicalDepots[0]?.id || "");
    setPersonId("");
    setDepartmentId(departments[0]?.id || "");
    setDocumentNumber("");
    setLogisticsOpen(true);
    setNfNumber("");
    setNfDateBr("");
    setPtrNumber("");
    setIntNumber("");
    setProtocolAtrix("");
    setReceiptDateBr("");
    setDriverPersonId("");
    setDriverDescription("");
    setReceiverPersonId("");
    setReceiverDescription("");
    setOperationDateBr(isoToBrDate(new Date().toISOString().slice(0, 10)));
    setNotes("");
    setItems([
      {
        material_id: materials[0]?.id || "",
        quantity: "1",
        unit_cost: String(materials[0]?.unit_cost || 0),
        batch_number: "",
        serials_text: "",
      },
    ]);
    setModalOpen(true);
  };

  const handleSaveOperation = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace?.id) return;
    const validItems = items.filter((i) => i.material_id && Number(i.quantity) > 0);
    if (validItems.length === 0) {
      setFeedback({ type: "error", text: "Selecione ao menos 1 material com quantidade válida." });
      return;
    }

    setSaving(true);
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/operations`,
        {
          nature,
          operation_type_id: operationTypeId || null,
          source_depot_id:
            nature === "EXIT" || nature === "TRANSFER" ? sourceDepotId || null : null,
          target_depot_id:
            nature === "ENTRY" || nature === "TRANSFER" || nature === "ADJUSTMENT"
              ? targetDepotId || null
              : null,
          person_id: personId || null,
          department_id: departmentId || null,
          document_number: documentNumber.trim() || null,
          nf_number: nfNumber.trim() || null,
          nf_date: brDateToIso(nfDateBr),
          ptr_number: ptrNumber.trim() || null,
          int_number: intNumber.trim() || null,
          protocol_atrix: protocolAtrix.trim() || null,
          receipt_date: brDateToIso(receiptDateBr),
          driver_person_id: driverPersonId || null,
          driver_description: driverDescription.trim() || null,
          receiver_person_id: receiverPersonId || null,
          receiver_description: receiverDescription.trim() || null,
          operation_date: brDateToIso(operationDateBr) || new Date().toISOString().slice(0, 10),
          notes: notes.trim() || null,
          items: validItems.map((i) => ({
            material_id: i.material_id,
            quantity: Number(i.quantity),
            unit_cost: Number(i.unit_cost || 0),
            batch_number: i.batch_number.trim() || null,
            serial_numbers: i.serials_text
              .split(/[,;\n]+/)
              .map((s) => s.trim())
              .filter(Boolean),
          })),
        }
      );
      setModalOpen(false);
      setFeedback({
        type: "success",
        text: "Movimentação registrada e saldos/seriais recalculados com sucesso.",
      });
      await loadData();
    } catch (err: any) {
      setFeedback({
        type: "error",
        text: err?.response?.data?.detail || "Erro ao registrar movimentação de estoque.",
      });
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteOperation = async (op: SuprimentosOperation) => {
    if (!activeWorkspace?.id) return;
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/operations/${op.id}`
      );
      setFeedback({
        type: "success",
        text: `Movimentação ${op.protocol} estornada com sucesso.`,
      });
      await loadData();
    } catch {
      setFeedback({ type: "error", text: "Erro ao estornar movimentação." });
    }
  };

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Movimentações de Estoque"
        subtitle="Entradas, saídas, transferências entre depósitos e ajustes."
        count={filteredOps.length}
        countLabel="operações"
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
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => openNewModal("EXIT")}
            >
              <IconArrowUpRight size={15} />
              <span>Nova Saída</span>
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => openNewModal("TRANSFER")}
            >
              <IconArrowsLeftRight size={15} />
              <span>Transferir</span>
            </Button>
            <Button type="button" size="sm" onClick={() => openNewModal("ENTRY")}>
              <IconPlus size={15} />
              <span>Nova Entrada</span>
            </Button>
          </div>
        }
      />

      {feedback && (
        <div
          className={`rounded-md border px-3 py-2 text-xs flex items-center justify-between ${
            feedback.type === "success"
              ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
              : "border-destructive/40 bg-destructive/10 text-destructive"
          }`}
        >
          <span>{feedback.text}</span>
          <button type="button" onClick={() => setFeedback(null)}>
            <IconX size={14} />
          </button>
        </div>
      )}

      <KpiGrid cols={4}>
        <KpiCard
          label="Total de Movimentações"
          value={counts.total}
          icon={<IconArrowsLeftRight size={18} />}
          variant="default"
        />
        <KpiCard
          label="Entradas de Estoque"
          value={counts.entries}
          icon={<IconArrowDownLeft size={18} />}
          variant="info"
        />
        <KpiCard
          label="Saídas / Requisições"
          value={counts.exits}
          icon={<IconArrowUpRight size={18} />}
          variant="danger"
        />
        <KpiCard
          label="Transferências Internas"
          value={counts.transfers}
          icon={<IconArrowsLeftRight size={18} />}
          variant="success"
        />
      </KpiGrid>

      <ListingFilters
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Buscar protocolo, NF-e, fornecedor/técnico, material ou serial..."
        onReset={() => {
          setSearch("");
          setNatureFilter("ALL");
        }}
      >
        <div className="inline-flex rounded-md border border-border bg-muted/30 p-0.5 text-xs">
          {[
            { id: "ALL", label: "Todas" },
            { id: "ENTRY", label: "Entradas" },
            { id: "EXIT", label: "Saídas" },
            { id: "TRANSFER", label: "Transferências" },
            { id: "ADJUSTMENT", label: "Ajustes" },
          ].map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setNatureFilter(tab.id)}
              className={`px-2.5 py-1 rounded font-medium transition-colors ${
                natureFilter === tab.id
                  ? "bg-background text-primary shadow-2xs"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </ListingFilters>

      <DataTableCard>
        {filteredOps.length === 0 ? (
          <EmptyState
            icon={<IconArrowsLeftRight size={28} />}
            title="Nenhuma movimentação registrada"
            description="Registre entradas por NF-e, saídas para equipes técnicas ou transferências entre depósitos."
            action={
              <Button type="button" size="sm" onClick={() => openNewModal("ENTRY")}>
                <IconPlus size={15} />
                <span>Nova Movimentação</span>
              </Button>
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left border-collapse">
              <thead className="bg-muted/40 text-muted-foreground font-semibold border-b border-border">
                <tr>
                  <th className="py-2.5 px-3 w-12 text-center">Ações</th>
                  <th className="py-2.5 px-3 w-28">Protocolo</th>
                  <th className="py-2.5 px-3 w-28">Data</th>
                  <th className="py-2.5 px-3 w-36">Natureza</th>
                  <th className="py-2.5 px-3">Depósito Origem / Destino</th>
                  <th className="py-2.5 px-3">Fornecedor / Solicitante</th>
                  <th className="py-2.5 px-3 w-24 text-right">Qtd. Itens</th>
                  <th className="py-2.5 px-3 w-32 text-right">Valor Total</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filteredOps.map((op) => (
                  <tr key={op.id} className="hover:bg-muted/30 transition-colors">
                    <td className="py-2 px-3 text-center">
                      <ActionMenu align="left">
                        <ActionMenuItem
                          icon={<IconEye size={14} />}
                          onClick={() => setDetailOp(op)}
                        >
                          Ver Itens e Seriais
                        </ActionMenuItem>
                        <ActionMenuDivider />
                        <ActionMenuItem
                          icon={<IconTrash size={14} />}
                          variant="danger"
                          onClick={() => handleDeleteOperation(op)}
                        >
                          Estornar Movimentação
                        </ActionMenuItem>
                      </ActionMenu>
                    </td>
                    <td className="py-2 px-3 font-mono font-semibold text-foreground">
                      <div>{op.protocol}</div>
                      {op.document_number && (
                        <div className="text-[10px] text-muted-foreground">
                          Doc: {op.document_number}
                        </div>
                      )}
                      {(op.nf_number || op.ptr_number || op.int_number || op.protocol_atrix) && (
                        <div className="mt-0.5 flex flex-wrap gap-1 font-sans font-normal">
                          {op.nf_number && (
                            <StatusBadge variant="neutral">NF {op.nf_number}</StatusBadge>
                          )}
                          {op.ptr_number && (
                            <StatusBadge variant="info">PTR {op.ptr_number}</StatusBadge>
                          )}
                          {op.int_number && (
                            <StatusBadge variant="info">INT {op.int_number}</StatusBadge>
                          )}
                          {op.protocol_atrix && (
                            <StatusBadge variant="purple">Atrix {op.protocol_atrix}</StatusBadge>
                          )}
                        </div>
                      )}
                    </td>
                    <td className="py-2 px-3 font-mono">{isoToBrDate(op.operation_date)}</td>
                    <td className="py-2 px-3">
                      <span className="inline-flex items-center gap-1.5 font-medium">
                        <span
                          className={`h-2 w-2 rounded-full ${
                            op.nature === "ENTRY"
                              ? "bg-emerald-500"
                              : op.nature === "EXIT"
                                ? "bg-rose-500"
                                : op.nature === "TRANSFER"
                                  ? "bg-sky-500"
                                  : "bg-amber-500"
                          }`}
                        />
                        {op.nature === "ENTRY"
                          ? "Entrada"
                          : op.nature === "EXIT"
                            ? "Saída"
                            : op.nature === "TRANSFER"
                              ? "Transferência"
                              : "Ajuste"}
                      </span>
                      {op.operation_type_name && (
                        <div className="text-[10px] text-muted-foreground truncate max-w-40">
                          {op.operation_type_name}
                        </div>
                      )}
                    </td>
                    <td className="py-2 px-3">
                      {op.nature === "ENTRY" && (
                        <span>Destino: {op.target_depot_name || "—"}</span>
                      )}
                      {op.nature === "EXIT" && (
                        <span>Origem: {op.source_depot_name || "—"}</span>
                      )}
                      {op.nature === "TRANSFER" && (
                        <span>
                          {op.source_depot_name || "—"} → {op.target_depot_name || "—"}
                        </span>
                      )}
                      {op.nature === "ADJUSTMENT" && (
                        <span>Depósito: {op.target_depot_name || op.source_depot_name || "—"}</span>
                      )}
                    </td>
                    <td className="py-2 px-3 text-muted-foreground">
                      <div>{op.person_name || "—"}</div>
                      {op.driver_person_name && (
                        <div className="text-[10px]">Motorista: {op.driver_person_name}</div>
                      )}
                      {op.receiver_person_name && (
                        <div className="text-[10px]">Recebedor: {op.receiver_person_name}</div>
                      )}
                    </td>
                    <td className="py-2 px-3 text-right font-mono">
                      {formatQty(op.total_quantity)} ({op.total_items})
                    </td>
                    <td className="py-2 px-3 text-right font-mono font-semibold">
                      {formatCurrencyBRL(op.total_cost)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </DataTableCard>

      {/* Modal de Nova Movimentação */}
      {modalOpen && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 m-0 z-50 flex items-center justify-center bg-black/50 p-4"
        >
          <form
            onSubmit={handleSaveOperation}
            className="w-full max-w-3xl rounded-xl border border-border bg-card text-card-foreground shadow-xl overflow-hidden"
          >
            <div className="flex items-center justify-between border-b border-border px-5 py-3.5 bg-muted/20">
              <h3 className="text-sm font-bold text-foreground">
                Registrar Movimentação de Estoque
              </h3>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setModalOpen(false)}
                className="h-7 w-7 p-0"
              >
                <IconX size={15} />
              </Button>
            </div>

            <div className="p-5 space-y-4 max-h-[75vh] overflow-y-auto text-xs">
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Natureza da Operação</label>
                  <SearchableSelect
                    value={nature}
                    onChange={(v) =>
                      setNature((v as "ENTRY" | "EXIT" | "TRANSFER" | "ADJUSTMENT") || "ENTRY")
                    }
                    options={[
                      { value: "ENTRY", label: "Entrada de Material" },
                      { value: "EXIT", label: "Saída / Requisição" },
                      { value: "TRANSFER", label: "Transferência entre Depósitos" },
                      { value: "ADJUSTMENT", label: "Ajuste de Saldo" },
                    ]}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Tipo de Movimentação</label>
                  <SearchableSelect
                    value={operationTypeId}
                    onChange={setOperationTypeId}
                    placeholder="Selecione o tipo..."
                    options={opTypes
                      .filter((t) => t.nature === nature)
                      .map((t) => ({ value: t.id, label: t.name }))}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Data (DD/MM/AAAA)</label>
                  <MaskedInput
                    mask="date"
                    value={operationDateBr}
                    onChange={(e) => setOperationDateBr(e.target.value)}
                    placeholder="DD/MM/AAAA"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {(nature === "EXIT" || nature === "TRANSFER") && (
                  <div>
                    <label className="text-xs font-normal text-muted-foreground block mb-1">Depósito Físico de Origem *</label>
                    <SearchableSelect
                      value={sourceDepotId}
                      onChange={setSourceDepotId}
                      placeholder="Selecione o depósito físico de origem..."
                      options={physicalDepots.map((d) => ({
                        value: d.id,
                        label: formatPhysicalDepotLabel(d),
                      }))}
                    />
                  </div>
                )}
                {(nature === "ENTRY" || nature === "TRANSFER" || nature === "ADJUSTMENT") && (
                  <div>
                    <label className="text-xs font-normal text-muted-foreground block mb-1">Depósito Físico de Destino *</label>
                    <SearchableSelect
                      value={targetDepotId}
                      onChange={setTargetDepotId}
                      placeholder="Selecione o depósito físico de destino..."
                      options={physicalDepots.map((d) => ({
                        value: d.id,
                        label: formatPhysicalDepotLabel(d),
                      }))}
                    />
                  </div>
                )}
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Fornecedor / Solicitante / Técnico (App Pessoas)
                  </label>
                  <SearchableSelect
                    value={personId}
                    onChange={setPersonId}
                    placeholder="Opcional..."
                    options={[
                      { value: "", label: "— Nenhum —" },
                      ...persons.map((p) => ({
                        value: p.id,
                        label: `#${p.code} ${p.name}`,
                      })),
                    ]}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Nº Documento / NF-e / OS</label>
                  <ClearableInput
                    value={documentNumber}
                    onChange={(e) => setDocumentNumber(e.target.value)}
                    onClear={() => setDocumentNumber("")}
                    placeholder="Ex.: NF-000123 ou OS-9940"
                  />
                </div>
              </div>

              {/* Logística & Documentos Fiscais */}
              <div className="rounded-lg border border-border bg-muted/10">
                <button
                  type="button"
                  onClick={() => setLogisticsOpen((prev) => !prev)}
                  className="w-full flex items-center justify-between px-3 py-2 text-left text-xs font-semibold text-foreground hover:bg-muted/30 transition-colors rounded-lg"
                >
                  <span className="inline-flex items-center gap-1.5">
                    <IconFileText size={14} className="text-primary" />
                    <span>Logística & Documentos Fiscais</span>
                  </span>
                  {logisticsOpen ? <IconChevronDown size={14} /> : <IconChevronRight size={14} />}
                </button>
                {logisticsOpen && (
                  <div className="px-3 pb-3 pt-2 border-t border-border space-y-3">
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                      <div>
                        <label className="text-xs font-normal text-muted-foreground block mb-1">NF</label>
                        <ClearableInput
                          value={nfNumber}
                          onChange={(e) => setNfNumber(e.target.value)}
                          onClear={() => setNfNumber("")}
                          maxLength={40}
                          placeholder="Número da NF"
                        />
                      </div>
                      <div>
                        <label className="text-xs font-normal text-muted-foreground block mb-1">Data NF</label>
                        <MaskedInput
                          mask="date"
                          value={nfDateBr}
                          onChange={(e) => setNfDateBr(e.target.value)}
                          placeholder="DD/MM/AAAA"
                        />
                      </div>
                      <div>
                        <label className="text-xs font-normal text-muted-foreground block mb-1">Data Recebimento</label>
                        <MaskedInput
                          mask="date"
                          value={receiptDateBr}
                          onChange={(e) => setReceiptDateBr(e.target.value)}
                          placeholder="DD/MM/AAAA"
                        />
                      </div>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                      <div>
                        <label className="text-xs font-normal text-muted-foreground block mb-1">PTR</label>
                        <ClearableInput
                          value={ptrNumber}
                          onChange={(e) => setPtrNumber(e.target.value)}
                          onClear={() => setPtrNumber("")}
                          maxLength={40}
                          placeholder="Código PTR"
                        />
                      </div>
                      <div>
                        <label className="text-xs font-normal text-muted-foreground block mb-1">INT</label>
                        <ClearableInput
                          value={intNumber}
                          onChange={(e) => setIntNumber(e.target.value)}
                          onClear={() => setIntNumber("")}
                          maxLength={50}
                          placeholder="Código INT"
                        />
                      </div>
                      <div>
                        <label className="text-xs font-normal text-muted-foreground block mb-1">Protocolo Atrix</label>
                        <ClearableInput
                          value={protocolAtrix}
                          onChange={(e) => setProtocolAtrix(e.target.value)}
                          onClear={() => setProtocolAtrix("")}
                          maxLength={40}
                          placeholder="Protocolo Atrix"
                        />
                      </div>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                      <div>
                        <label className="text-xs font-normal text-muted-foreground block mb-1">Motorista</label>
                        <SearchableSelect
                          value={driverPersonId}
                          onChange={setDriverPersonId}
                          placeholder="Selecione o motorista..."
                          options={[
                            { value: "", label: "— Nenhum —" },
                            ...persons.map((p) => ({
                              value: p.id,
                              label: `#${p.code} ${p.name}`,
                            })),
                          ]}
                        />
                      </div>
                      <div>
                        <label className="text-xs font-normal text-muted-foreground block mb-1">Obs. Motorista</label>
                        <ClearableInput
                          value={driverDescription}
                          onChange={(e) => setDriverDescription(e.target.value)}
                          onClear={() => setDriverDescription("")}
                          maxLength={120}
                          placeholder="Observação do motorista..."
                        />
                      </div>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                      <div>
                        <label className="text-xs font-normal text-muted-foreground block mb-1">Recebedor</label>
                        <SearchableSelect
                          value={receiverPersonId}
                          onChange={setReceiverPersonId}
                          placeholder="Selecione o recebedor..."
                          options={[
                            { value: "", label: "— Nenhum —" },
                            ...persons.map((p) => ({
                              value: p.id,
                              label: `#${p.code} ${p.name}`,
                            })),
                          ]}
                        />
                      </div>
                      <div>
                        <label className="text-xs font-normal text-muted-foreground block mb-1">Obs. Recebedor</label>
                        <ClearableInput
                          value={receiverDescription}
                          onChange={(e) => setReceiverDescription(e.target.value)}
                          onClear={() => setReceiverDescription("")}
                          maxLength={120}
                          placeholder="Observação do recebedor..."
                        />
                      </div>
                    </div>
                  </div>
                )}
              </div>

              {/* Itens da Movimentação */}
              <div className="space-y-2 pt-2 border-t border-border">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-foreground">Itens da Movimentação</span>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() =>
                      setItems((prev) => [
                        ...prev,
                        {
                          material_id: materials[0]?.id || "",
                          quantity: "1",
                          unit_cost: "0",
                          batch_number: "",
                          serials_text: "",
                        },
                      ])
                    }
                  >
                    <IconPlus size={14} />
                    <span>Adicionar Item</span>
                  </Button>
                </div>

                {items.map((item, idx) => (
                  <div
                    key={idx}
                    className="grid grid-cols-1 sm:grid-cols-12 gap-2 items-end rounded-lg border border-border bg-muted/15 p-2.5"
                  >
                    <div className="sm:col-span-5">
                      <label className="block font-normal text-muted-foreground text-[11px] mb-1">Material</label>
                      <SearchableSelect
                        value={item.material_id}
                        onChange={(val) => {
                          const mat = materials.find((m) => m.id === val);
                          setItems((prev) =>
                            prev.map((row, i) =>
                              i === idx
                                ? {
                                    ...row,
                                    material_id: val,
                                    unit_cost: mat ? String(mat.unit_cost) : row.unit_cost,
                                  }
                                : row
                            )
                          );
                        }}
                        options={materials.map((m) => ({
                          value: m.id,
                          label: `${m.code} — ${m.name} (${m.unit_symbol})`,
                        }))}
                      />
                    </div>
                    <div className="sm:col-span-2">
                      <label className="block font-normal text-muted-foreground text-[11px] mb-1">Qtd.</label>
                      <ClearableInput
                        type="number"
                        step="0.01"
                        value={item.quantity}
                        onChange={(e) =>
                          setItems((prev) =>
                            prev.map((r, i) =>
                              i === idx ? { ...r, quantity: e.target.value } : r
                            )
                          )
                        }
                        onClear={() =>
                          setItems((prev) =>
                            prev.map((r, i) => (i === idx ? { ...r, quantity: "1" } : r))
                          )
                        }
                      />
                    </div>
                    <div className="sm:col-span-2">
                      <label className="block font-normal text-muted-foreground text-[11px] mb-1">Custo Unit. (R$)</label>
                      <ClearableInput
                        type="number"
                        step="0.01"
                        value={item.unit_cost}
                        onChange={(e) =>
                          setItems((prev) =>
                            prev.map((r, i) =>
                              i === idx ? { ...r, unit_cost: e.target.value } : r
                            )
                          )
                        }
                        onClear={() =>
                          setItems((prev) =>
                            prev.map((r, i) => (i === idx ? { ...r, unit_cost: "0" } : r))
                          )
                        }
                      />
                    </div>
                    <div className="sm:col-span-2">
                      <label className="block font-normal text-muted-foreground text-[11px] mb-1">
                        Seriais (sep. vírgula)
                      </label>
                      <ClearableInput
                        value={item.serials_text}
                        onChange={(e) =>
                          setItems((prev) =>
                            prev.map((r, i) =>
                              i === idx ? { ...r, serials_text: e.target.value } : r
                            )
                          )
                        }
                        onClear={() =>
                          setItems((prev) =>
                            prev.map((r, i) => (i === idx ? { ...r, serials_text: "" } : r))
                          )
                        }
                        placeholder="SN01, SN02"
                      />
                    </div>
                    <div className="sm:col-span-1 flex justify-end">
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        disabled={items.length <= 1}
                        onClick={() => setItems((prev) => prev.filter((_, i) => i !== idx))}
                        className="h-8 w-8 p-0 text-destructive"
                      >
                        <IconTrash size={14} />
                      </Button>
                    </div>
                  </div>
                ))}
              </div>

              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">Observações</label>
                <ClearableInput
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  onClear={() => setNotes("")}
                  placeholder="Observações da operação..."
                />
              </div>
            </div>

            <div className="flex items-center justify-end gap-2 border-t border-border px-5 py-3 bg-muted/20">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setModalOpen(false)}
              >
                Cancelar
              </Button>
              <Button type="submit" size="sm" disabled={saving}>
                {saving ? "Processando..." : "Confirmar Movimentação"}
              </Button>
            </div>
          </form>
        </div>
      )}

      {/* Modal de Detalhes da Movimentação */}
      {detailOp && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 m-0 z-50 flex items-center justify-center bg-black/50 p-4"
        >
          <div className="w-full max-w-2xl rounded-xl border border-border bg-card text-card-foreground shadow-xl overflow-hidden">
            <div className="flex items-center justify-between border-b border-border px-5 py-3.5 bg-muted/20">
              <div>
                <h3 className="text-sm font-bold text-foreground">
                  Movimentação {detailOp.protocol}
                </h3>
                <p className="text-[11px] text-muted-foreground">
                  Data: {isoToBrDate(detailOp.operation_date)} •{" "}
                  {detailOp.operation_type_name || detailOp.nature}
                </p>
              </div>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setDetailOp(null)}
                className="h-7 w-7 p-0"
              >
                <IconX size={15} />
              </Button>
            </div>
            <div className="p-5 space-y-4 max-h-[75vh] overflow-y-auto text-xs">
              {(detailOp.document_number ||
                detailOp.nf_number ||
                detailOp.nf_date ||
                detailOp.ptr_number ||
                detailOp.int_number ||
                detailOp.protocol_atrix ||
                detailOp.receipt_date ||
                detailOp.driver_person_name ||
                detailOp.driver_description ||
                detailOp.receiver_person_name ||
                detailOp.receiver_description ||
                detailOp.notes) && (
                <div className="rounded-lg border border-border bg-muted/15 p-3 space-y-2.5">
                  <div className="flex flex-wrap items-center gap-1.5">
                    {detailOp.document_number && (
                      <StatusBadge variant="neutral">
                        Doc: {detailOp.document_number}
                      </StatusBadge>
                    )}
                    {detailOp.nf_number && (
                      <StatusBadge variant="primary">
                        NF: {detailOp.nf_number}
                        {detailOp.nf_date ? ` (${isoToBrDate(detailOp.nf_date)})` : ""}
                      </StatusBadge>
                    )}
                    {!detailOp.nf_number && detailOp.nf_date && (
                      <StatusBadge variant="neutral">
                        Data NF: {isoToBrDate(detailOp.nf_date)}
                      </StatusBadge>
                    )}
                    {detailOp.ptr_number && (
                      <StatusBadge variant="info">PTR: {detailOp.ptr_number}</StatusBadge>
                    )}
                    {detailOp.int_number && (
                      <StatusBadge variant="info">INT: {detailOp.int_number}</StatusBadge>
                    )}
                    {detailOp.protocol_atrix && (
                      <StatusBadge variant="purple">
                        Atrix: {detailOp.protocol_atrix}
                      </StatusBadge>
                    )}
                    {detailOp.receipt_date && (
                      <StatusBadge variant="success">
                        Recebimento: {isoToBrDate(detailOp.receipt_date)}
                      </StatusBadge>
                    )}
                  </div>

                  {(detailOp.driver_person_name ||
                    detailOp.driver_description ||
                    detailOp.receiver_person_name ||
                    detailOp.receiver_description) && (
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-1 border-t border-border/60">
                      {(detailOp.driver_person_name || detailOp.driver_description) && (
                        <div>
                          <span className="text-muted-foreground">Motorista: </span>
                          <span className="font-medium text-foreground">
                            {detailOp.driver_person_name || "—"}
                          </span>
                          {detailOp.driver_description && (
                            <div className="text-[11px] text-muted-foreground">
                              {detailOp.driver_description}
                            </div>
                          )}
                        </div>
                      )}
                      {(detailOp.receiver_person_name || detailOp.receiver_description) && (
                        <div>
                          <span className="text-muted-foreground">Recebedor: </span>
                          <span className="font-medium text-foreground">
                            {detailOp.receiver_person_name || "—"}
                          </span>
                          {detailOp.receiver_description && (
                            <div className="text-[11px] text-muted-foreground">
                              {detailOp.receiver_description}
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                  )}

                  {detailOp.notes && (
                    <div className="pt-1 border-t border-border/60 text-muted-foreground whitespace-pre-wrap break-words">
                      <span className="font-medium text-foreground">Observações: </span>
                      {detailOp.notes}
                    </div>
                  )}
                </div>
              )}
              <table className="w-full text-xs border-collapse">
                <thead className="border-b border-border text-muted-foreground">
                  <tr>
                    <th className="py-2 text-left">Material</th>
                    <th className="py-2 text-right">Qtd.</th>
                    <th className="py-2 text-right">Custo Unit.</th>
                    <th className="py-2 text-left pl-4">Seriais Vinculados</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {detailOp.items.map((it) => (
                    <tr key={it.id}>
                      <td className="py-2 font-medium">
                        {it.material_code} — {it.material_name}
                      </td>
                      <td className="py-2 text-right font-mono">
                        {formatQty(it.quantity)} {it.unit_symbol}
                      </td>
                      <td className="py-2 text-right font-mono">
                        {formatCurrencyBRL(it.unit_cost)}
                      </td>
                      <td className="py-2 pl-4 font-mono text-[11px] text-muted-foreground">
                        {it.serial_numbers.length > 0 ? it.serial_numbers.join(", ") : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <EntityAttachments
                entityType="suprimentos"
                entityId={detailOp.id}
                entityLabel={`Movimentação ${detailOp.protocol}`}
                contextGroup="movimentacoes"
                targetRoute="/sup/mov"
                defaultCategory="comprovante"
                title="Notas Fiscais, Guias e Anexos da Movimentação"
              />
              <div className="flex justify-end pt-2 border-t border-border">
                <Button type="button" size="sm" onClick={() => setDetailOp(null)}>
                  Fechar
                </Button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default SuprimentosMovimentacoesView;
