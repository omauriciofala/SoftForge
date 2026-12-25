import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  IconArrowRight,
  IconBoxMultiple,
  IconCheck,
  IconClock,
  IconDownload,
  IconEdit,
  IconFileText,
  IconHistory,
  IconPlus,
  IconRefresh,
  IconTools,
  IconTrash,
  IconTruckDelivery,
  IconUsers,
  IconX,
} from "@tabler/icons-react";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { ListingHeader } from "@/components/ui/listing-header";
import { ListingFilters } from "@/components/ui/listing-filters";
import { DataTableCard } from "@/components/ui/data-table-card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { ActionMenu, ActionMenuDivider, ActionMenuItem } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { StatusBadge } from "@/components/ui/status-badge";
import { Switch } from "@/components/ui/switch";
import { EntityAttachments } from "@/features/storage/EntityAttachments";
import {
  isImageAttachment,
  resolveAttachmentDownloadUrl,
} from "../tickets_chamados/RdoReportDocument";
import {
  formatCurrencyBrl,
  formatDateTimeBr,
  OCCUR_STAGE_LABELS,
  TICKETS_PRIORITY_LABELS,
  ticketsApi,
  TicketsBootstrapResponse,
  TicketsFieldOccur,
  TicketsWorkerAllocation,
} from "../tickets_chamados/ticketsApi";
import { CloudTierIcon, storageThumbUrl } from "@/features/storage/CloudTierIcon";

const STAGE_NEXT_MAP: Record<string, string> = {
  MOBILIZED: "DISPLACED",
  DISPLACED: "RESOLVING",
  RESOLVING: "CLOSED",
};

export function TicketsAcionamentosView() {
  const { activeWorkspace } = useWorkspaces();
  const workspaceId = activeWorkspace?.id;

  const [data, setData] = useState<TicketsBootstrapResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");
  const [stageFilter, setStageFilter] = useState<
    "ALL" | "MOBILIZED" | "DISPLACED" | "RESOLVING" | "CLOSED"
  >("ALL");

  // Modal Criar / Editar Acionamento
  const [modalOpen, setModalOpen] = useState(false);
  const [editingItem, setEditingItem] = useState<TicketsFieldOccur | null>(null);
  const [saving, setSaving] = useState(false);

  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [ticketId, setTicketId] = useState("");
  const [stage, setStage] = useState("MOBILIZED");
  const [priority, setPriority] = useState("NORMAL");
  const [technicianPersonId, setTechnicianPersonId] = useState("");
  const [depotId, setDepotId] = useState("");
  const [segmentId, setSegmentId] = useState("");
  const [city, setCity] = useState("Belo Horizonte");
  const [stateUf, setStateUf] = useState("MG");
  const [address, setAddress] = useState("");
  const [isFastDispatch, setIsFastDispatch] = useState(false);
  const [rfoSummary, setRfoSummary] = useState("");

  // Modal de Aplicação de Material (Integração 360° Suprimentos RFO)
  const [materialOccur, setMaterialOccur] = useState<TicketsFieldOccur | null>(null);
  const [selectedMaterialId, setSelectedMaterialId] = useState("");
  const [materialQty, setMaterialQty] = useState("1");
  const [materialSerial, setMaterialSerial] = useState("");
  const [materialNotes, setMaterialNotes] = useState("");
  const [applyingMaterial, setApplyingMaterial] = useState(false);

  // Modal de Detalhes do Acionamento (Equipe / Alocações + Timeline)
  const [detailOccur, setDetailOccur] = useState<TicketsFieldOccur | null>(null);
  const [detailTab, setDetailTab] = useState<"TIMELINE" | "EQUIPE">("TIMELINE");
  const [newOccurComment, setNewOccurComment] = useState("");
  const [occurCommentInternal, setOccurCommentInternal] = useState(false);
  const [occurClassificationId, setOccurClassificationId] = useState("");
  const [postingOccurComment, setPostingOccurComment] = useState(false);

  // Formulário rápido de alocação de técnico / KM
  const [allocPersonId, setAllocPersonId] = useState("");
  const [allocKmStart, setAllocKmStart] = useState("");
  const [allocKmEnd, setAllocKmEnd] = useState("");
  const [allocValue, setAllocValue] = useState("");
  const [savingAlloc, setSavingAlloc] = useState(false);

  const detailOccurIdRef = useRef<string | null>(null);
  detailOccurIdRef.current = detailOccur?.id ?? null;

  const loadData = useCallback(async () => {
    if (!workspaceId) return;
    setLoading(true);
    try {
      const res = await ticketsApi.getBootstrap(workspaceId);
      setData(res);
      if (detailOccurIdRef.current) {
        const updated = res.field_occurs.find((o) => o.id === detailOccurIdRef.current);
        if (updated) setDetailOccur(updated);
      }
    } finally {
      setLoading(false);
    }
  }, [workspaceId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const filteredOccurs = useMemo(() => {
    const list = data?.field_occurs || [];
    const q = search.trim().toLowerCase();
    return list.filter((item) => {
      if (stageFilter !== "ALL" && item.stage !== stageFilter) return false;
      if (!q) return true;
      return (
        item.protocol.toLowerCase().includes(q) ||
        item.title.toLowerCase().includes(q) ||
        (item.ticket_protocol || "").toLowerCase().includes(q) ||
        (item.technician_name || "").toLowerCase().includes(q) ||
        (item.city || "").toLowerCase().includes(q)
      );
    });
  }, [data?.field_occurs, search, stageFilter]);

  const openCreateModal = () => {
    setEditingItem(null);
    setTitle("");
    setDescription("");
    setTicketId("");
    setStage("MOBILIZED");
    setPriority("NORMAL");
    setTechnicianPersonId("");
    setDepotId("");
    setSegmentId(data?.segments[0]?.id || "");
    setCity("Belo Horizonte");
    setStateUf("MG");
    setAddress("");
    setIsFastDispatch(false);
    setRfoSummary("");
    setModalOpen(true);
  };

  const openEditModal = (item: TicketsFieldOccur) => {
    setEditingItem(item);
    setTitle(item.title);
    setDescription(item.description || "");
    setTicketId(item.ticket_id || "");
    setStage(item.stage);
    setPriority(item.priority);
    setTechnicianPersonId(item.technician_person_id || "");
    setDepotId(item.depot_id || "");
    setSegmentId(item.segment_id || "");
    setCity(item.city || "");
    setStateUf(item.state || "MG");
    setAddress(item.address || "");
    setIsFastDispatch(item.is_fast_dispatch);
    setRfoSummary(item.rfo_summary || "");
    setModalOpen(true);
  };

  const handleSaveOccur = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !title.trim()) return;
    setSaving(true);
    try {
      const payload = {
        title: title.trim(),
        description: description.trim() || null,
        ticket_id: ticketId || null,
        stage,
        priority,
        technician_person_id: technicianPersonId || null,
        depot_id: depotId || null,
        segment_id: segmentId || null,
        city: city.trim() || null,
        state: stateUf.trim() || null,
        address: address.trim() || null,
        is_fast_dispatch: isFastDispatch,
        rfo_summary: rfoSummary.trim() || null,
      };
      if (editingItem) {
        await ticketsApi.updateOccur(workspaceId, editingItem.id, payload);
      } else {
        await ticketsApi.createOccur(workspaceId, payload);
      }
      setModalOpen(false);
      await loadData();
    } finally {
      setSaving(false);
    }
  };

  const handleAdvanceStage = async (item: TicketsFieldOccur) => {
    if (!workspaceId) return;
    const nextStage = STAGE_NEXT_MAP[item.stage];
    if (!nextStage) return;
    await ticketsApi.updateOccur(workspaceId, item.id, { stage: nextStage });
    await loadData();
  };

  const openApplyMaterialModal = (item: TicketsFieldOccur) => {
    setMaterialOccur(item);
    setSelectedMaterialId(data?.materials[0]?.id || "");
    setMaterialQty("1");
    setMaterialSerial("");
    setMaterialNotes("");
  };

  const handleApplyMaterial = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !materialOccur || !selectedMaterialId) return;
    setApplyingMaterial(true);
    try {
      await ticketsApi.applyMaterialToOccur(workspaceId, materialOccur.id, {
        material_id: selectedMaterialId,
        depot_id: materialOccur.depot_id,
        quantity: Number(materialQty) || 1,
        serial_number: materialSerial.trim() || null,
        notes: materialNotes.trim() || null,
      });
      setMaterialOccur(null);
      await loadData();
    } finally {
      setApplyingMaterial(false);
    }
  };

  const handleDeleteOccur = async (item: TicketsFieldOccur) => {
    if (!workspaceId) return;
    await ticketsApi.deleteOccur(workspaceId, item.id);
    await loadData();
  };

  const openDetailModal = (item: TicketsFieldOccur, initialTab: "TIMELINE" | "EQUIPE" = "TIMELINE") => {
    setDetailOccur(item);
    setDetailTab(initialTab);
    setNewOccurComment("");
    setOccurCommentInternal(false);
    setOccurClassificationId("");
    setAllocPersonId("");
    setAllocKmStart("");
    setAllocKmEnd("");
    setAllocValue("");
  };

  const handleAddOccurTimelineComment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !detailOccur || !newOccurComment.trim()) return;
    setPostingOccurComment(true);
    try {
      await ticketsApi.addOccurTimelineEvent(workspaceId, detailOccur.id, {
        event_type: "COMMENT",
        message: newOccurComment.trim(),
        is_internal: occurCommentInternal,
        evidence_classification_id: occurClassificationId || null,
      });
      setNewOccurComment("");
      setOccurCommentInternal(false);
      setOccurClassificationId("");
      await loadData();
    } finally {
      setPostingOccurComment(false);
    }
  };

  const handleAddWorkerAllocation = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !detailOccur || !allocPersonId) return;
    const person = (data?.persons || []).find((p) => p.id === allocPersonId);
    const kmStartNum = allocKmStart.trim() !== "" ? Number(allocKmStart) : null;
    const kmEndNum = allocKmEnd.trim() !== "" ? Number(allocKmEnd) : null;
    const kmTotalNum =
      kmStartNum !== null && kmEndNum !== null && !Number.isNaN(kmStartNum) && !Number.isNaN(kmEndNum)
        ? Math.max(0, Math.round((kmEndNum - kmStartNum) * 100) / 100)
        : null;
    const valueNum = allocValue.trim() !== "" ? Number(allocValue) : 0;

    const newEntry: TicketsWorkerAllocation = {
      person_id: allocPersonId,
      worker_name: person?.name || "Técnico",
      km_start: kmStartNum,
      km_end: kmEndNum,
      km_total: kmTotalNum,
      value: Number.isFinite(valueNum) ? valueNum : 0,
    };

    setSavingAlloc(true);
    try {
      const nextAllocations = [...(detailOccur.worker_allocations || []), newEntry];
      await ticketsApi.updateOccur(workspaceId, detailOccur.id, {
        worker_allocations: nextAllocations,
      });
      setAllocPersonId("");
      setAllocKmStart("");
      setAllocKmEnd("");
      setAllocValue("");
      await loadData();
    } finally {
      setSavingAlloc(false);
    }
  };

  const handleRemoveWorkerAllocation = async (index: number) => {
    if (!workspaceId || !detailOccur) return;
    const nextAllocations = (detailOccur.worker_allocations || []).filter((_, i) => i !== index);
    await ticketsApi.updateOccur(workspaceId, detailOccur.id, {
      worker_allocations: nextAllocations,
    });
    await loadData();
  };

  const kpis = data?.kpis;

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Acionamentos de Campo (FSM)"
        subtitle="Despacho de técnicos, máquina FSM e consumo de materiais RFO."
        actions={
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void loadData()}
              disabled={loading}
              className="h-9 gap-1.5"
            >
              <IconRefresh size={16} className={loading ? "animate-spin" : ""} />
              <span>Atualizar</span>
            </Button>
            <Button type="button" size="sm" onClick={openCreateModal} className="h-9 gap-1.5">
              <IconPlus size={16} />
              <span>Novo Acionamento</span>
            </Button>
          </div>
        }
      />

      {/* KPIs */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="rounded-xl border border-border bg-card p-4 shadow-2xs">
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>Mobilizados</span>
            <IconClock size={16} className="text-sky-500" />
          </div>
          <div className="mt-2 text-2xl font-bold text-foreground">
            {kpis?.occurs_mobilized ?? 0}
          </div>
          <p className="mt-1 text-[11px] text-muted-foreground">Aguardando partida do técnico</p>
        </div>

        <div className="rounded-xl border border-border bg-card p-4 shadow-2xs">
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>Em Deslocamento</span>
            <IconTruckDelivery size={16} className="text-indigo-500" />
          </div>
          <div className="mt-2 text-2xl font-bold text-foreground">
            {kpis?.occurs_displaced ?? 0}
          </div>
          <p className="mt-1 text-[11px] text-muted-foreground">Equipe em rota para o local</p>
        </div>

        <div className="rounded-xl border border-border bg-card p-4 shadow-2xs">
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>Em Atuação no Local</span>
            <IconTools size={16} className="text-amber-500" />
          </div>
          <div className="mt-2 text-2xl font-bold text-foreground">
            {kpis?.occurs_resolving ?? 0}
          </div>
          <p className="mt-1 text-[11px] text-muted-foreground">Fusão, medição ou reparo ativo</p>
        </div>

        <div className="rounded-xl border border-border bg-card p-4 shadow-2xs">
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>Encerrados em Campo</span>
            <IconCheck size={16} className="text-emerald-500" />
          </div>
          <div className="mt-2 text-2xl font-bold text-emerald-600 dark:text-emerald-400">
            {kpis?.occurs_closed ?? 0}
          </div>
          <p className="mt-1 text-[11px] text-muted-foreground">Baixa técnica e RFO registrados</p>
        </div>
      </div>

      {/* Filtros */}
      <ListingFilters>
        <div className="flex flex-col lg:flex-row items-stretch lg:items-center justify-between gap-3 w-full">
          <div className="w-full sm:w-80">
            <ClearableInput
              placeholder="Buscar protocolo, técnico, chamado, cidade..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onClear={() => setSearch("")}
            />
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {(
              [
                { id: "ALL", label: "Todos" },
                { id: "MOBILIZED", label: "Mobilizados" },
                { id: "DISPLACED", label: "Em Deslocamento" },
                { id: "RESOLVING", label: "Em Atuação" },
                { id: "CLOSED", label: "Encerrados" },
              ] as const
            ).map((tab) => (
              <Button
                key={tab.id}
                type="button"
                size="sm"
                variant={stageFilter === tab.id ? "default" : "outline"}
                onClick={() => setStageFilter(tab.id)}
                className="h-8 text-xs"
              >
                {tab.label}
              </Button>
            ))}
          </div>
        </div>
      </ListingFilters>

      {/* Tabela */}
      <DataTableCard tableKey="tickets_acionamentos_list">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-border bg-muted/30 text-muted-foreground font-semibold">
                <th className="w-12 px-3 py-2.5 text-center">Ações</th>
                <th className="px-3 py-2.5">Protocolo</th>
                <th className="px-3 py-2.5">Acionamento & RFO</th>
                <th className="px-3 py-2.5">Chamado</th>
                <th className="px-3 py-2.5">Técnico & Localidade</th>
                <th className="px-3 py-2.5">Etapa FSM</th>
                <th className="px-3 py-2.5">Materiais Aplicados</th>
                <th className="px-3 py-2.5">Mobilizado em</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/60">
              {filteredOccurs.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-4 py-8 text-center text-muted-foreground">
                    Nenhum acionamento encontrado.
                  </td>
                </tr>
              ) : (
                filteredOccurs.map((item) => {
                  const nextStage = STAGE_NEXT_MAP[item.stage];
                  return (
                    <tr key={item.id} className="hover:bg-muted/20 transition-colors">
                      <td className="w-12 px-3 py-2.5 text-center">
                        <ActionMenu align="left">
                          <ActionMenuItem
                            icon={<IconHistory size={14} />}
                            onClick={() => openDetailModal(item, "TIMELINE")}
                          >
                            Detalhes, Equipe & Timeline
                          </ActionMenuItem>
                          <ActionMenuItem
                            icon={<IconUsers size={14} />}
                            onClick={() => openDetailModal(item, "EQUIPE")}
                          >
                            Equipe / Alocações
                          </ActionMenuItem>
                          {nextStage && (
                            <ActionMenuItem
                              icon={<IconArrowRight size={14} />}
                              onClick={() => void handleAdvanceStage(item)}
                            >
                              {`Avançar para: ${OCCUR_STAGE_LABELS[nextStage]}`}
                            </ActionMenuItem>
                          )}
                          <ActionMenuItem
                            icon={<IconBoxMultiple size={14} />}
                            onClick={() => openApplyMaterialModal(item)}
                          >
                            Aplicar Material (Suprimentos RFO)
                          </ActionMenuItem>
                          <ActionMenuItem
                            icon={<IconEdit size={14} />}
                            onClick={() => openEditModal(item)}
                          >
                            Editar Acionamento & RFO
                          </ActionMenuItem>
                          <ActionMenuDivider />
                          <ActionMenuItem
                            icon={<IconTrash size={14} />}
                            variant="danger"
                            onClick={() => void handleDeleteOccur(item)}
                          >
                            Excluir Acionamento
                          </ActionMenuItem>
                        </ActionMenu>
                      </td>
                      <td className="px-3 py-2.5 font-mono font-semibold text-foreground whitespace-nowrap">
                        <button
                          type="button"
                          onClick={() => openDetailModal(item, "TIMELINE")}
                          className="hover:text-primary underline-offset-2 hover:underline text-left"
                        >
                          {item.protocol}
                        </button>
                        {item.is_fast_dispatch && (
                          <div className="text-[10px] font-bold text-rose-600 dark:text-rose-400">
                            VIA RÁPIDA
                          </div>
                        )}
                      </td>
                      <td className="px-3 py-2.5 max-w-xs">
                        <div className="font-semibold text-foreground truncate">{item.title}</div>
                        <div className="text-[11px] text-muted-foreground truncate">
                          {item.rfo_summary || item.description || "—"}
                        </div>
                      </td>
                      <td className="px-3 py-2.5 font-mono text-foreground whitespace-nowrap">
                        {item.ticket_protocol || "Avulso"}
                      </td>
                      <td className="px-3 py-2.5">
                        <div className="font-medium text-foreground">
                          {item.technician_name || "Equipe de Plantão"}
                        </div>
                        <div className="text-[11px] text-muted-foreground">
                          {[item.city, item.state].filter(Boolean).join("/") || "—"}
                        </div>
                      </td>
                      <td className="px-3 py-2.5 whitespace-nowrap">
                        <div className="flex items-center gap-1.5">
                          <span
                            className={`h-2 w-2 rounded-full ${
                              item.stage === "CLOSED"
                                ? "bg-emerald-500"
                                : item.stage === "RESOLVING"
                                  ? "bg-amber-500"
                                  : item.stage === "DISPLACED"
                                    ? "bg-indigo-500"
                                    : "bg-sky-500"
                            }`}
                          />
                          <span className="font-medium text-foreground">
                            {OCCUR_STAGE_LABELS[item.stage] || item.stage}
                          </span>
                        </div>
                      </td>
                      <td className="px-3 py-2.5 text-[11px] text-muted-foreground">
                        {(item.applied_materials || []).length === 0 ? (
                          <span>Nenhum item</span>
                        ) : (
                          <div>
                            <span className="font-semibold text-foreground">
                              {item.applied_materials.length} item(ns)
                            </span>
                            <div className="truncate max-w-[180px]">
                              {item.applied_materials
                                .map((m) => `${m.quantity}x ${m.name}`)
                                .join(", ")}
                            </div>
                          </div>
                        )}
                      </td>
                      <td className="px-3 py-2.5 font-mono text-[11px] text-muted-foreground whitespace-nowrap">
                        {formatDateTimeBr(item.mobilized_at)}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </DataTableCard>

      {/* MODAL 1: CRIAR / EDITAR ACIONAMENTO */}
      {modalOpen && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 m-0 z-50 flex items-center justify-center p-4"
        >
          <div
            className="fixed inset-0 m-0 bg-black/60 backdrop-blur-xs"
            onClick={() => setModalOpen(false)}
          />
          <div className="relative z-10 w-full max-w-2xl rounded-xl border border-border bg-card text-card-foreground shadow-2xl overflow-hidden flex flex-col max-h-[90vh]">
            <div className="p-4 border-b border-border bg-muted/20 flex items-center justify-between">
              <div>
                <h3 className="text-base font-bold text-foreground">
                  {editingItem
                    ? `Editar Acionamento ${editingItem.protocol}`
                    : "Novo Acionamento de Campo (FSM)"}
                </h3>
                <p className="text-xs text-muted-foreground">
                  Despacho de técnico, etapa operacional de campo e relatório RFO.
                </p>
              </div>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setModalOpen(false)}
                className="h-8 w-8 p-0"
              >
                <IconX size={16} />
              </Button>
            </div>

            <form onSubmit={handleSaveOccur} className="p-5 space-y-4 overflow-y-auto text-xs">
              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">
                  Título do Acionamento *
                </label>
                <ClearableInput
                  required
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  onClear={() => setTitle("")}
                  placeholder="Ex: Reparo Emergencial de Cabo 72FO — BR-040"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Chamado Vinculado (Opcional)
                  </label>
                  <SearchableSelect
                    value={ticketId}
                    onChange={(v) => setTicketId(v)}
                    options={[
                      { value: "", label: "Acionamento avulso / Via Rápida" },
                      ...(data?.tickets || []).map((t) => ({
                        value: t.id,
                        label: `${t.protocol} — ${t.title}`,
                      })),
                    ]}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Técnico / Equipe de Campo (Pessoas)
                  </label>
                  <SearchableSelect
                    value={technicianPersonId}
                    onChange={(v) => setTechnicianPersonId(v)}
                    options={[
                      { value: "", label: "Equipe de Plantão" },
                      ...(data?.persons || []).map((p) => ({
                        value: p.id,
                        label: p.name,
                      })),
                    ]}
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Etapa FSM</label>
                  <SearchableSelect
                    value={stage}
                    onChange={(v) => setStage(v || "MOBILIZED")}
                    options={Object.entries(OCCUR_STAGE_LABELS).map(([k, v]) => ({
                      value: k,
                      label: v,
                    }))}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Prioridade</label>
                  <SearchableSelect
                    value={priority}
                    onChange={(v) => setPriority(v || "NORMAL")}
                    options={Object.entries(TICKETS_PRIORITY_LABELS).map(([k, v]) => ({
                      value: k,
                      label: v,
                    }))}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Depósito / Almoxarifado Técnico
                  </label>
                  <SearchableSelect
                    value={depotId}
                    onChange={(v) => setDepotId(v)}
                    options={[
                      { value: "", label: "Padrão" },
                      ...(data?.depots || []).map((d) => ({
                        value: d.id,
                        label: d.name,
                      })),
                    ]}
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div className="sm:col-span-2">
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Município</label>
                  <ClearableInput
                    value={city}
                    onChange={(e) => setCity(e.target.value)}
                    onClear={() => setCity("")}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">UF</label>
                  <ClearableInput
                    value={stateUf}
                    onChange={(e) => setStateUf(e.target.value)}
                    onClear={() => setStateUf("")}
                  />
                </div>
              </div>

              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">
                  Endereço / Coordenada de Atuação
                </label>
                <ClearableInput
                  value={address}
                  onChange={(e) => setAddress(e.target.value)}
                  onClear={() => setAddress("")}
                />
              </div>

              <div className="flex items-center justify-between rounded-lg border border-border bg-muted/20 p-3">
                <div>
                  <div className="font-semibold text-foreground">
                    Acionamento Via Rápida (Fast Dispatch)
                  </div>
                  <div className="text-[11px] text-muted-foreground">
                    Prioriza despacho imediato da equipe mais próxima sem triagem intermediária.
                  </div>
                </div>
                <Switch checked={isFastDispatch} onCheckedChange={setIsFastDispatch} />
              </div>

              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">
                  Relatório RFO / Causa Raiz e Solução Adotada em Campo
                </label>
                <textarea
                  rows={3}
                  value={rfoSummary}
                  onChange={(e) => setRfoSummary(e.target.value)}
                  className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs"
                  placeholder="Descreva a causa encontrada e a manobra/fusão realizada..."
                />
              </div>

              {editingItem && (
                <EntityAttachments
                  entityType="tickets"
                  entityId={editingItem.id}
                  entityLabel={`${editingItem.protocol} — ${editingItem.title}`}
                  contextGroup="acionamentos"
                  targetRoute="/tkt/acionamentos"
                  defaultCategory="evidencia"
                  title="Fotos, OTDR e Evidências do RFO"
                />
              )}

              <div className="flex items-center justify-end gap-2 pt-3 border-t border-border">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setModalOpen(false)}
                >
                  Cancelar
                </Button>
                <Button type="submit" size="sm" disabled={saving}>
                  {saving ? "Salvando..." : "Salvar"}
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* MODAL 2: APLICAR MATERIAL SINCRONIZADO COM SUPRIMENTOS RFO */}
      {materialOccur && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 m-0 z-50 flex items-center justify-center p-4"
        >
          <div
            className="fixed inset-0 m-0 bg-black/60 backdrop-blur-xs"
            onClick={() => setMaterialOccur(null)}
          />
          <div className="relative z-10 w-full max-w-md rounded-xl border border-border bg-card text-card-foreground shadow-2xl overflow-hidden">
            <div className="p-4 border-b border-border bg-muted/20 flex items-center justify-between">
              <div>
                <div className="text-[11px] font-mono font-bold text-primary uppercase">
                  Integração Suprimentos RFO · {materialOccur.protocol}
                </div>
                <h3 className="text-sm font-bold text-foreground mt-0.5">
                  Aplicar Material em Campo
                </h3>
              </div>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setMaterialOccur(null)}
                className="h-8 w-8 p-0"
              >
                <IconX size={16} />
              </Button>
            </div>

            <form onSubmit={handleApplyMaterial} className="p-5 space-y-4 text-xs">
              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">
                  Material do Catálogo (App Suprimentos) *
                </label>
                <SearchableSelect
                  value={selectedMaterialId}
                  onChange={(v) => setSelectedMaterialId(v)}
                  options={(data?.materials || []).map((m) => ({
                    value: m.id,
                    label: m.name,
                  }))}
                  placeholder="Selecione o material..."
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Quantidade *</label>
                  <ClearableInput
                    type="number"
                    required
                    value={materialQty}
                    onChange={(e) => setMaterialQty(e.target.value)}
                    onClear={() => setMaterialQty("1")}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Nº de Série (Opcional)
                  </label>
                  <ClearableInput
                    value={materialSerial}
                    onChange={(e) => setMaterialSerial(e.target.value)}
                    onClear={() => setMaterialSerial("")}
                    placeholder="Ex: SN-994120"
                  />
                </div>
              </div>

              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">
                  Observação de Aplicação / RFO
                </label>
                <ClearableInput
                  value={materialNotes}
                  onChange={(e) => setMaterialNotes(e.target.value)}
                  onClear={() => setMaterialNotes("")}
                  placeholder="Ex: Aplicado na caixa CEO-04"
                />
              </div>

              <div className="flex items-center justify-end gap-2 pt-3 border-t border-border">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setMaterialOccur(null)}
                >
                  Cancelar
                </Button>
                <Button type="submit" size="sm" disabled={applyingMaterial || !selectedMaterialId}>
                  {applyingMaterial ? "Registrando..." : "Confirmar Aplicação"}
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* MODAL 3: DETALHES DO ACIONAMENTO (TIMELINE + EQUIPE / ALOCAÇÕES) */}
      <Modal
        open={Boolean(detailOccur)}
        onClose={() => setDetailOccur(null)}
        size="xl"
        icon={<IconTruckDelivery size={18} />}
        title={detailOccur ? `${detailOccur.protocol} — ${detailOccur.title}` : ""}
        subtitle={
          detailOccur
            ? [
                OCCUR_STAGE_LABELS[detailOccur.stage] || detailOccur.stage,
                detailOccur.technician_name || "Equipe de Plantão",
                detailOccur.ticket_protocol ? `Chamado: ${detailOccur.ticket_protocol}` : null,
              ]
                .filter(Boolean)
                .join(" · ")
            : undefined
        }
        subHeader={
          detailOccur ? (
            <div className="flex items-center gap-2 overflow-x-auto">
              {(
                [
                  {
                    id: "TIMELINE",
                    label: `Timeline do Acionamento (${detailOccur.timeline?.length || 0})`,
                  },
                  {
                    id: "EQUIPE",
                    label: `Equipe / Alocações (${detailOccur.worker_allocations?.length || 0})`,
                  },
                ] as const
              ).map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setDetailTab(tab.id)}
                  className={`py-1.5 px-3 text-xs font-semibold border-b-2 transition-colors whitespace-nowrap ${
                    detailTab === tab.id
                      ? "border-primary text-primary"
                      : "border-transparent text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>
          ) : undefined
        }
      >
        {detailOccur && detailTab === "TIMELINE" && (
          <div className="space-y-4">
            <div className="space-y-3">
              {(detailOccur.timeline || []).length === 0 ? (
                <p className="text-muted-foreground text-center py-6">
                  Nenhum evento registrado na timeline deste acionamento.
                </p>
              ) : (
                detailOccur.timeline.map((ev) => (
                  <div
                    key={ev.id}
                    className="rounded-lg border border-border bg-muted/15 p-3 space-y-2"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-muted-foreground">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="font-semibold text-foreground">
                          {ev.author_name || "Sistema"} · {ev.event_type}
                        </span>
                        {ev.is_internal && (
                          <StatusBadge variant="warning" dot>
                            Interno
                          </StatusBadge>
                        )}
                        {ev.evidence_classification_name && (
                          <StatusBadge variant="neutral">
                            {ev.evidence_classification_color && (
                              <span
                                className="h-2 w-2 rounded-full inline-block"
                                style={{ backgroundColor: ev.evidence_classification_color }}
                              />
                            )}
                            {ev.evidence_classification_name}
                          </StatusBadge>
                        )}
                      </div>
                      <span className="font-mono">{formatDateTimeBr(ev.created_at)}</span>
                    </div>

                    <p className="text-foreground whitespace-pre-wrap break-words leading-relaxed">
                      {ev.message}
                    </p>

                    {Array.isArray(ev.attachments) && ev.attachments.length > 0 && (
                      <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-2 pt-1">
                        {ev.attachments.map((att, idx) => {
                          const attName = att.filename || att.name || `anexo-${idx + 1}`;
                          const attUrl = resolveAttachmentDownloadUrl(att, false);
                          const isImg = isImageAttachment(attName, att.content_type);
                          return (
                            <div
                              key={att.id || att.stored_file_id || att.file_id || `${ev.id}-${idx}`}
                              className="rounded-md border border-border bg-background p-2 flex items-center gap-2.5"
                            >
                              {isImg && attUrl ? (
                                <a
                                  href={attUrl}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="h-10 w-10 rounded overflow-hidden border border-border shrink-0 bg-muted"
                                >
                                  <img
                                    src={storageThumbUrl(attUrl) ?? attUrl}
                                    alt={attName}
                                    loading="lazy"
                                    className="h-full w-full object-cover"
                                  />
                                </a>
                              ) : (
                                <div className="h-10 w-10 rounded border border-border shrink-0 bg-muted/40 flex items-center justify-center">
                                  <IconFileText size={16} className="text-muted-foreground" />
                                </div>
                              )}
                              <div className="min-w-0 flex-1">
                                <div className="flex items-center gap-1 font-medium text-foreground" title={attName}>
                                  <span className="truncate">{attName}</span>
                                  <CloudTierIcon tier={att.storage_tier} />
                                </div>
                                {attUrl && (
                                  <a
                                    href={attUrl}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    download={attName}
                                    className="inline-flex items-center gap-1 text-[11px] font-semibold text-primary hover:underline"
                                  >
                                    <IconDownload size={12} />
                                    <span>Baixar</span>
                                  </a>
                                )}
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                ))
              )}
            </div>

            <form
              onSubmit={handleAddOccurTimelineComment}
              className="rounded-lg border border-border bg-muted/15 p-3.5 space-y-3"
            >
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 items-center">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Classificação de Evidência (Opcional)
                  </label>
                  <SearchableSelect
                    value={occurClassificationId}
                    onChange={(v) => setOccurClassificationId(v)}
                    options={[
                      { value: "", label: "Sem classificação" },
                      ...(data?.evidence_classifications || [])
                        .filter((ec) => ec.is_active)
                        .map((ec) => ({
                          value: ec.id,
                          label: ec.name,
                        })),
                    ]}
                    placeholder="Selecione a classificação..."
                  />
                </div>

                <div className="flex items-center justify-between gap-3 rounded-md border border-border bg-background px-3 py-2 sm:mt-5">
                  <span className="text-xs font-normal text-muted-foreground">
                    Nota Interna (não aparece no RDO público)
                  </span>
                  <Switch
                    aria-label="Nota Interna (não aparece no RDO público)"
                    checked={occurCommentInternal}
                    onCheckedChange={setOccurCommentInternal}
                  />
                </div>
              </div>

              <div className="flex items-center gap-2">
                <div className="flex-1">
                  <ClearableInput
                    value={newOccurComment}
                    onChange={(e) => setNewOccurComment(e.target.value)}
                    onClear={() => setNewOccurComment("")}
                    placeholder="Registrar apontamento de campo na timeline do acionamento..."
                  />
                </div>
                <Button
                  type="submit"
                  size="sm"
                  disabled={postingOccurComment || !newOccurComment.trim()}
                >
                  {postingOccurComment ? "Registrando..." : "Registrar"}
                </Button>
              </div>
            </form>
          </div>
        )}

        {detailOccur && detailTab === "EQUIPE" && (
          <div className="space-y-4">
            <DataTableCard tableKey="tickets_acionamentos_allocations">
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr className="border-b border-border bg-muted/30 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                      <th className="w-12 px-3 py-2 text-center">Ações</th>
                      <th className="px-3 py-2">Técnico / Equipe</th>
                      <th className="px-3 py-2 text-right">KM Inicial</th>
                      <th className="px-3 py-2 text-right">KM Final</th>
                      <th className="px-3 py-2 text-right">KM Total</th>
                      <th className="px-3 py-2 text-right">Valor</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/60">
                    {(detailOccur.worker_allocations || []).length === 0 ? (
                      <tr>
                        <td colSpan={6} className="px-4 py-6 text-center text-muted-foreground">
                          Nenhum técnico alocado neste acionamento.
                        </td>
                      </tr>
                    ) : (
                      detailOccur.worker_allocations.map((alloc, idx) => {
                        const techName =
                          alloc.worker_name ||
                          alloc.technician_name ||
                          alloc.name ||
                          "Técnico";
                        const kmStart = alloc.km_start ?? alloc.start_km ?? alloc.initial_km;
                        const kmEnd = alloc.km_end ?? alloc.end_km ?? alloc.final_km;
                        const kmTotal =
                          alloc.km_total ??
                          alloc.total_km ??
                          (kmStart != null && kmEnd != null
                            ? Math.max(0, Number(kmEnd) - Number(kmStart))
                            : null);
                        const val = alloc.value ?? alloc.total_value ?? alloc.amount ?? alloc.cost;
                        return (
                          <tr key={`${alloc.person_id || techName}-${idx}`}>
                            <td className="w-12 px-3 py-2 text-center">
                              <ActionMenu align="left">
                                <ActionMenuItem
                                  icon={<IconTrash size={14} />}
                                  variant="danger"
                                  onClick={() => void handleRemoveWorkerAllocation(idx)}
                                >
                                  Remover
                                </ActionMenuItem>
                              </ActionMenu>
                            </td>
                            <td className="px-3 py-2">
                              <div className="font-medium text-foreground">{techName}</div>
                              {alloc.role && (
                                <div className="text-[11px] text-muted-foreground">{alloc.role}</div>
                              )}
                            </td>
                            <td className="px-3 py-2 text-right font-mono">
                              {kmStart != null ? kmStart : "—"}
                            </td>
                            <td className="px-3 py-2 text-right font-mono">
                              {kmEnd != null ? kmEnd : "—"}
                            </td>
                            <td className="px-3 py-2 text-right font-mono font-semibold">
                              {kmTotal != null ? `${kmTotal} km` : "—"}
                            </td>
                            <td className="px-3 py-2 text-right font-mono font-semibold">
                              {val != null ? formatCurrencyBrl(Number(val)) : "—"}
                            </td>
                          </tr>
                        );
                      })
                    )}
                  </tbody>
                </table>
              </div>
            </DataTableCard>

            <form
              onSubmit={handleAddWorkerAllocation}
              className="rounded-lg border border-border bg-muted/15 p-3.5 space-y-3"
            >
              <div className="text-xs font-bold text-foreground">Adicionar Técnico / KM</div>
              <div className="grid grid-cols-1 sm:grid-cols-5 gap-3 items-end">
                <div className="sm:col-span-2">
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Técnico *
                  </label>
                  <SearchableSelect
                    value={allocPersonId}
                    onChange={(v) => setAllocPersonId(v)}
                    options={(data?.persons || []).map((p) => ({
                      value: p.id,
                      label: p.name,
                      subtitle: p.subtitle || undefined,
                    }))}
                    placeholder="Selecione o técnico..."
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    KM Inicial
                  </label>
                  <ClearableInput
                    type="number"
                    min={0}
                    value={allocKmStart}
                    onChange={(e) => setAllocKmStart(e.target.value)}
                    onClear={() => setAllocKmStart("")}
                    placeholder="0"
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    KM Final
                  </label>
                  <ClearableInput
                    type="number"
                    min={0}
                    value={allocKmEnd}
                    onChange={(e) => setAllocKmEnd(e.target.value)}
                    onClear={() => setAllocKmEnd("")}
                    placeholder="0"
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Valor (R$)
                  </label>
                  <ClearableInput
                    type="number"
                    min={0}
                    value={allocValue}
                    onChange={(e) => setAllocValue(e.target.value)}
                    onClear={() => setAllocValue("")}
                    placeholder="0.00"
                  />
                </div>
              </div>
              <div className="flex justify-end">
                <Button type="submit" size="sm" disabled={savingAlloc || !allocPersonId}>
                  {savingAlloc ? "Salvando..." : "Salvar"}
                </Button>
              </div>
            </form>
          </div>
        )}
      </Modal>
    </div>
  );
}

export default TicketsAcionamentosView;
