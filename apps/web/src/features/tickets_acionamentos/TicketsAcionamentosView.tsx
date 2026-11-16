import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconArrowRight,
  IconBoxMultiple,
  IconCheck,
  IconClock,
  IconEdit,
  IconPlus,
  IconRefresh,
  IconTools,
  IconTrash,
  IconTruckDelivery,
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
import { Switch } from "@/components/ui/switch";
import { EntityAttachments } from "@/features/storage/EntityAttachments";
import {
  formatDateTimeBr,
  OCCUR_STAGE_LABELS,
  TICKETS_PRIORITY_LABELS,
  ticketsApi,
  TicketsBootstrapResponse,
  TicketsFieldOccur,
} from "../tickets_chamados/ticketsApi";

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

  const loadData = useCallback(async () => {
    if (!workspaceId) return;
    setLoading(true);
    try {
      const res = await ticketsApi.getBootstrap(workspaceId);
      setData(res);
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
      <DataTableCard>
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
                        <div>{item.protocol}</div>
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
    </div>
  );
}

export default TicketsAcionamentosView;
