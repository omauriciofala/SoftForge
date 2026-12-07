import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconAlertTriangle,
  IconCheck,
  IconClock,
  IconEdit,
  IconHistory,
  IconListCheck,
  IconPlus,
  IconRefresh,
  IconTicket,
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
  TICKETS_PRIORITY_LABELS,
  TICKETS_STATUS_LABELS,
  ticketsApi,
  TicketsBootstrapResponse,
  TicketsItem,
} from "./ticketsApi";

export function TicketsChamadosView() {
  const { activeWorkspace } = useWorkspaces();
  const workspaceId = activeWorkspace?.id;

  const [data, setData] = useState<TicketsBootstrapResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<"ALL" | "ACTIVE" | "CRITICAL" | "CLOSED">(
    "ALL"
  );
  const [segmentFilter, setSegmentFilter] = useState<string>("ALL");

  // Modal de Criação / Edição de Chamado (4 abas)
  const [modalOpen, setModalOpen] = useState(false);
  const [editingItem, setEditingItem] = useState<TicketsItem | null>(null);
  const [activeTab, setActiveTab] = useState<"GERAL" | "CLIENTE" | "FACILIDADES" | "EXTERNO">(
    "GERAL"
  );
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  // Campos do Formulário
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [status, setStatus] = useState("OPEN");
  const [priority, setPriority] = useState("NORMAL");
  const [segmentId, setSegmentId] = useState("");
  const [channelId, setChannelId] = useState("");
  const [customerPersonId, setCustomerPersonId] = useState("");
  const [requesterPersonId, setRequesterPersonId] = useState("");
  const [assignedPersonId, setAssignedPersonId] = useState("");
  const [popADepotId, setPopADepotId] = useState("");
  const [popBDepotId, setPopBDepotId] = useState("");
  const [city, setCity] = useState("");
  const [stateUf, setStateUf] = useState("MG");
  const [address, setAddress] = useState("");
  const [facilityType, setFacilityType] = useState("");
  const [equipmentLabel, setEquipmentLabel] = useState("");
  const [interfaceLabel, setInterfaceLabel] = useState("");
  const [ofsProtocol, setOfsProtocol] = useState("");
  const [clientProtocol, setClientProtocol] = useState("");
  const [notes, setNotes] = useState("");
  const [dispatchFieldOccur, setDispatchFieldOccur] = useState(false);
  const [createBackofficeTask, setCreateBackofficeTask] = useState(false);

  // Modal de Linha do Tempo (Timeline)
  const [timelineTicket, setTimelineTicket] = useState<TicketsItem | null>(null);
  const [newTimelineComment, setNewTimelineComment] = useState("");
  const [postingComment, setPostingComment] = useState(false);

  const loadData = useCallback(async () => {
    if (!workspaceId) return;
    setLoading(true);
    try {
      const res = await ticketsApi.getBootstrap(workspaceId);
      setData(res);
      if (timelineTicket) {
        const updated = res.tickets.find((t) => t.id === timelineTicket.id);
        if (updated) setTimelineTicket(updated);
      }
    } finally {
      setLoading(false);
    }
  }, [workspaceId, timelineTicket?.id]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const filteredTickets = useMemo(() => {
    const list = data?.tickets || [];
    const q = search.trim().toLowerCase();
    return list.filter((item) => {
      if (statusFilter === "ACTIVE" && ["RESOLVED", "CLOSED", "CANCELLED"].includes(item.status)) {
        return false;
      }
      if (
        statusFilter === "CLOSED" &&
        !["RESOLVED", "CLOSED", "CANCELLED"].includes(item.status)
      ) {
        return false;
      }
      if (statusFilter === "CRITICAL" && item.priority !== "CRITICAL") {
        return false;
      }
      if (segmentFilter !== "ALL" && item.segment_id !== segmentFilter) {
        return false;
      }
      if (!q) return true;
      return (
        item.protocol.toLowerCase().includes(q) ||
        item.title.toLowerCase().includes(q) ||
        (item.requester_name || "").toLowerCase().includes(q) ||
        (item.customer_name || "").toLowerCase().includes(q) ||
        (item.city || "").toLowerCase().includes(q) ||
        (item.equipment_label || "").toLowerCase().includes(q)
      );
    });
  }, [data?.tickets, search, statusFilter, segmentFilter]);

  const requesterOptions = useMemo(() => {
    const persons = data?.persons || [];
    const requesters = persons.filter((p) => p.is_requester);
    const list = [...requesters];
    if (requesterPersonId && !list.some((p) => p.id === requesterPersonId)) {
      const fallbackPerson = persons.find((p) => p.id === requesterPersonId);
      if (fallbackPerson) {
        list.unshift(fallbackPerson);
      }
    }
    return list.map((p) => ({
      value: p.id,
      label: p.name,
      subtitle: p.subtitle || undefined,
    }));
  }, [data?.persons, requesterPersonId]);

  const { availableDepots, isDepotsFilteredByRequester } = useMemo(() => {
    const allDepots = data?.depots || [];
    if (!requesterPersonId) {
      return { availableDepots: allDepots, isDepotsFilteredByRequester: false };
    }
    const allowed = allDepots.filter(
      (d) => d.requester_person_id === requesterPersonId || !d.requester_person_id
    );
    return { availableDepots: allowed, isDepotsFilteredByRequester: true };
  }, [data?.depots, requesterPersonId]);

  const handleRequesterChange = (nextRequesterId: string) => {
    setRequesterPersonId(nextRequesterId);
    setFormError(null);
    const allDepots = data?.depots || [];
    const nextValidDepots = nextRequesterId
      ? allDepots.filter(
          (d) => d.requester_person_id === nextRequesterId || !d.requester_person_id
        )
      : allDepots;
    const validIds = new Set(nextValidDepots.map((d) => d.id));
    if (popADepotId && !validIds.has(popADepotId)) {
      setPopADepotId("");
    }
    if (popBDepotId && !validIds.has(popBDepotId)) {
      setPopBDepotId("");
    }
  };

  const openCreateModal = () => {
    setEditingItem(null);
    setActiveTab("GERAL");
    setFormError(null);
    setTitle("");
    setDescription("");
    setStatus("OPEN");
    setPriority("NORMAL");
    setSegmentId(data?.segments[0]?.id || "");
    setChannelId(data?.channels[0]?.id || "");
    setCustomerPersonId("");
    setRequesterPersonId("");
    setAssignedPersonId("");
    setPopADepotId("");
    setPopBDepotId("");
    setCity("Belo Horizonte");
    setStateUf("MG");
    setAddress("");
    setFacilityType("FIBRA");
    setEquipmentLabel("");
    setInterfaceLabel("");
    setOfsProtocol("");
    setClientProtocol("");
    setNotes("");
    setDispatchFieldOccur(false);
    setCreateBackofficeTask(false);
    setModalOpen(true);
  };

  const openEditModal = (item: TicketsItem) => {
    setEditingItem(item);
    setActiveTab("GERAL");
    setFormError(null);
    setTitle(item.title);
    setDescription(item.description || "");
    setStatus(item.status);
    setPriority(item.priority);
    setSegmentId(item.segment_id || "");
    setChannelId(item.channel_id || "");
    setCustomerPersonId(item.customer_person_id || "");
    setRequesterPersonId(item.requester_person_id || "");
    setAssignedPersonId(item.assigned_person_id || "");
    setPopADepotId(item.pop_a_depot_id || "");
    setPopBDepotId(item.pop_b_depot_id || "");
    setCity(item.city || "");
    setStateUf(item.state || "MG");
    setAddress(item.address || "");
    setFacilityType(item.facility_type || "");
    setEquipmentLabel(item.equipment_label || "");
    setInterfaceLabel(item.interface_label || "");
    setOfsProtocol(item.external_protocols?.ofs_id || item.external_protocols?.algar_id || "");
    setClientProtocol(item.external_protocols?.client_ref || "");
    setNotes(item.notes || "");
    setDispatchFieldOccur(false);
    setCreateBackofficeTask(false);
    setModalOpen(true);
  };

  const handleSaveTicket = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId) return;
    if (!requesterPersonId) {
      setActiveTab("GERAL");
      setFormError("Selecione o Solicitante para salvar o chamado.");
      return;
    }
    if (!title.trim()) {
      setActiveTab("GERAL");
      setFormError("Informe o Título do chamado.");
      return;
    }
    setFormError(null);
    setSaving(true);
    try {
      const payload = {
        title: title.trim(),
        description: description.trim() || null,
        status,
        priority,
        segment_id: segmentId || null,
        channel_id: channelId || null,
        customer_person_id: customerPersonId || null,
        requester_person_id: requesterPersonId || null,
        assigned_person_id: assignedPersonId || null,
        pop_a_depot_id: popADepotId || null,
        pop_b_depot_id: popBDepotId || null,
        city: city.trim() || null,
        state: stateUf.trim() || null,
        address: address.trim() || null,
        facility_type: facilityType.trim() || null,
        equipment_label: equipmentLabel.trim() || null,
        interface_label: interfaceLabel.trim() || null,
        external_protocols: {
          ...(ofsProtocol.trim() ? { ofs_id: ofsProtocol.trim() } : {}),
          ...(clientProtocol.trim() ? { client_ref: clientProtocol.trim() } : {}),
        },
        notes: notes.trim() || null,
        dispatch_field_occur: dispatchFieldOccur,
        create_backoffice_task: createBackofficeTask,
      };
      if (editingItem) {
        await ticketsApi.updateTicket(workspaceId, editingItem.id, payload);
      } else {
        await ticketsApi.createTicket(workspaceId, payload);
      }
      setModalOpen(false);
      await loadData();
    } finally {
      setSaving(false);
    }
  };

  const handleQuickResolve = async (item: TicketsItem) => {
    if (!workspaceId) return;
    await ticketsApi.updateTicket(workspaceId, item.id, { status: "RESOLVED" });
    await loadData();
  };

  const handleQuickDispatchOccur = async (item: TicketsItem) => {
    if (!workspaceId) return;
    await ticketsApi.createOccur(workspaceId, {
      ticket_id: item.id,
      title: `[Campo] ${item.title}`,
      description: item.description,
      priority: item.priority,
      technician_person_id: item.assigned_person_id,
      depot_id: item.pop_a_depot_id,
      segment_id: item.segment_id,
      city: item.city,
      state: item.state,
      address: item.address,
      is_fast_dispatch: item.priority === "CRITICAL",
    });
    await loadData();
  };

  const handleQuickCreateTask = async (item: TicketsItem) => {
    if (!workspaceId) return;
    await ticketsApi.createTask(workspaceId, {
      ticket_id: item.id,
      title: `[BackOffice] ${item.title}`,
      description: item.description,
      priority: item.priority,
      assigned_person_id: item.assigned_person_id,
      requester_person_id: item.requester_person_id,
    });
    await loadData();
  };

  const handleDeleteTicket = async (item: TicketsItem) => {
    if (!workspaceId) return;
    await ticketsApi.deleteTicket(workspaceId, item.id);
    await loadData();
  };

  const handleAddTimelineComment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !timelineTicket || !newTimelineComment.trim()) return;
    setPostingComment(true);
    try {
      await ticketsApi.addTimelineEvent(workspaceId, timelineTicket.id, {
        event_type: "COMMENT",
        message: newTimelineComment.trim(),
      });
      setNewTimelineComment("");
      await loadData();
    } finally {
      setPostingComment(false);
    }
  };

  const kpis = data?.kpis;

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Chamados Operacionais (OM)"
        subtitle="Gestão de incidentes, solicitações, enlaces e despacho 360°."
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
              <span>Novo Chamado</span>
            </Button>
          </div>
        }
      />

      {/* KPIs */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="rounded-xl border border-border bg-card p-4 shadow-2xs">
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>Total de Chamados</span>
            <IconTicket size={16} className="text-primary" />
          </div>
          <div className="mt-2 text-2xl font-bold text-foreground">
            {kpis?.tickets_total ?? 0}
          </div>
          <p className="mt-1 text-[11px] text-muted-foreground">
            {kpis?.tickets_open ?? 0} em fila de abertura
          </p>
        </div>

        <div className="rounded-xl border border-border bg-card p-4 shadow-2xs">
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>Em Atendimento / Campo</span>
            <IconClock size={16} className="text-amber-500" />
          </div>
          <div className="mt-2 text-2xl font-bold text-foreground">
            {kpis?.tickets_in_progress ?? 0}
          </div>
          <p className="mt-1 text-[11px] text-muted-foreground">
            Atuação NOC, CGR ou Equipe de Campo
          </p>
        </div>

        <div className="rounded-xl border border-border bg-card p-4 shadow-2xs">
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>Incidentes Críticos Ativos</span>
            <IconAlertTriangle size={16} className="text-rose-500" />
          </div>
          <div className="mt-2 text-2xl font-bold text-rose-600 dark:text-rose-400">
            {kpis?.tickets_critical ?? 0}
          </div>
          <p className="mt-1 text-[11px] text-muted-foreground">
            Prioridade máxima de SLA (Backbone / POP)
          </p>
        </div>

        <div className="rounded-xl border border-border bg-card p-4 shadow-2xs">
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>Resolvidos & Encerrados</span>
            <IconCheck size={16} className="text-emerald-500" />
          </div>
          <div className="mt-2 text-2xl font-bold text-emerald-600 dark:text-emerald-400">
            {kpis?.tickets_closed ?? 0}
          </div>
          <p className="mt-1 text-[11px] text-muted-foreground">
            RFO validado e ciclo operacional concluído
          </p>
        </div>
      </div>

      {/* Filtros */}
      <ListingFilters>
        <div className="flex flex-col lg:flex-row items-stretch lg:items-center justify-between gap-3 w-full">
          <div className="flex flex-wrap items-center gap-2 flex-1">
            <div className="w-full sm:w-72">
              <ClearableInput
                placeholder="Buscar protocolo, título, solicitante, cliente, cidade..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                onClear={() => setSearch("")}
              />
            </div>
            <div className="w-full sm:w-56">
              <SearchableSelect
                value={segmentFilter}
                onChange={(val) => setSegmentFilter(val || "ALL")}
                options={[
                  { value: "ALL", label: "Todos os Segmentos" },
                  ...(data?.segments || []).map((s) => ({
                    value: s.id,
                    label: `${s.code} — ${s.name}`,
                  })),
                ]}
                placeholder="Segmento"
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {(
              [
                { id: "ALL", label: "Todos" },
                { id: "ACTIVE", label: "Em Curso" },
                { id: "CRITICAL", label: "Críticos" },
                { id: "CLOSED", label: "Encerrados" },
              ] as const
            ).map((tab) => (
              <Button
                key={tab.id}
                type="button"
                size="sm"
                variant={statusFilter === tab.id ? "default" : "outline"}
                onClick={() => setStatusFilter(tab.id)}
                className="h-8 text-xs"
              >
                {tab.label}
              </Button>
            ))}
          </div>
        </div>
      </ListingFilters>

      {/* Tabela Principal (Table-only view conforme especificação) */}
      <DataTableCard>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-border bg-muted/30 text-muted-foreground font-semibold">
                <th className="w-12 px-3 py-2.5 text-center">Ações</th>
                <th className="px-3 py-2.5">Protocolo</th>
                <th className="px-3 py-2.5">Chamado & Facilidade</th>
                <th className="px-3 py-2.5">Segmento / Canal</th>
                <th className="px-3 py-2.5">Solicitante / Cliente & Localidade</th>
                <th className="px-3 py-2.5">Prioridade</th>
                <th className="px-3 py-2.5">Status</th>
                <th className="px-3 py-2.5">Vínculos 360°</th>
                <th className="px-3 py-2.5">Prazo SLA</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/60">
              {filteredTickets.length === 0 ? (
                <tr>
                  <td colSpan={9} className="px-4 py-8 text-center text-muted-foreground">
                    Nenhum chamado encontrado para os filtros selecionados.
                  </td>
                </tr>
              ) : (
                filteredTickets.map((item) => (
                  <tr key={item.id} className="hover:bg-muted/20 transition-colors">
                    <td className="w-12 px-3 py-2.5 text-center">
                      <ActionMenu align="left">
                        <ActionMenuItem
                          icon={<IconHistory size={14} />}
                          onClick={() => setTimelineTicket(item)}
                        >
                          Linha do Tempo & Eventos
                        </ActionMenuItem>
                        <ActionMenuItem
                          icon={<IconEdit size={14} />}
                          onClick={() => openEditModal(item)}
                        >
                          Editar Chamado
                        </ActionMenuItem>
                        <ActionMenuItem
                          icon={<IconTruckDelivery size={14} />}
                          onClick={() => void handleQuickDispatchOccur(item)}
                        >
                          Despachar Acionamento de Campo
                        </ActionMenuItem>
                        <ActionMenuItem
                          icon={<IconListCheck size={14} />}
                          onClick={() => void handleQuickCreateTask(item)}
                        >
                          Criar Tarefa de BackOffice
                        </ActionMenuItem>
                        <ActionMenuItem
                          icon={<IconCheck size={14} />}
                          onClick={() => void handleQuickResolve(item)}
                        >
                          Marcar como Resolvido
                        </ActionMenuItem>
                        <ActionMenuDivider />
                        <ActionMenuItem
                          icon={<IconTrash size={14} />}
                          variant="danger"
                          onClick={() => void handleDeleteTicket(item)}
                        >
                          Excluir Chamado
                        </ActionMenuItem>
                      </ActionMenu>
                    </td>
                    <td className="px-3 py-2.5 font-mono font-semibold text-foreground whitespace-nowrap">
                      <button
                        type="button"
                        onClick={() => setTimelineTicket(item)}
                        className="hover:text-primary underline-offset-2 hover:underline text-left"
                      >
                        {item.protocol}
                      </button>
                      <div className="text-[10px] font-normal text-muted-foreground">
                        {formatDateTimeBr(item.created_at)}
                      </div>
                    </td>
                    <td className="px-3 py-2.5 max-w-xs">
                      <div className="font-semibold text-foreground truncate">{item.title}</div>
                      <div className="text-[11px] text-muted-foreground truncate">
                        {[item.facility_type, item.equipment_label, item.interface_label]
                          .filter(Boolean)
                          .join(" · ") ||
                          item.description ||
                          "—"}
                      </div>
                    </td>
                    <td className="px-3 py-2.5 whitespace-nowrap">
                      <div className="font-medium text-foreground">
                        {item.segment_name || "Geral"}
                      </div>
                      <div className="text-[11px] text-muted-foreground">
                        {item.channel_name || "Portal"}
                      </div>
                    </td>
                    <td className="px-3 py-2.5">
                      <div className="font-medium text-foreground truncate max-w-[190px]">
                        {item.requester_name || item.customer_name || item.assigned_name || "Rede Interna"}
                      </div>
                      {item.requester_name &&
                        item.customer_name &&
                        item.customer_name !== item.requester_name && (
                          <div className="text-[11px] text-muted-foreground truncate max-w-[190px]">
                            Cliente: {item.customer_name}
                          </div>
                        )}
                      <div className="text-[11px] text-muted-foreground">
                        {[item.city, item.state].filter(Boolean).join("/") || "—"}
                      </div>
                    </td>
                    <td className="px-3 py-2.5 whitespace-nowrap">
                      <span
                        className={`font-semibold ${
                          item.priority === "CRITICAL"
                            ? "text-rose-600 dark:text-rose-400"
                            : item.priority === "HIGH"
                              ? "text-amber-600 dark:text-amber-400"
                              : "text-foreground"
                        }`}
                      >
                        {TICKETS_PRIORITY_LABELS[item.priority] || item.priority}
                      </span>
                    </td>
                    <td className="px-3 py-2.5 whitespace-nowrap">
                      <div className="flex items-center gap-1.5">
                        <span
                          className={`h-2 w-2 rounded-full ${
                            item.status === "RESOLVED" || item.status === "CLOSED"
                              ? "bg-emerald-500"
                              : item.status === "WAITING_FIELD"
                                ? "bg-indigo-500"
                                : item.status === "IN_PROGRESS"
                                  ? "bg-amber-500"
                                  : "bg-sky-500"
                          }`}
                        />
                        <span className="font-medium text-foreground">
                          {TICKETS_STATUS_LABELS[item.status] || item.status}
                        </span>
                      </div>
                    </td>
                    <td className="px-3 py-2.5 whitespace-nowrap text-[11px] text-muted-foreground">
                      <div>{item.occurs_count} acionamento(s)</div>
                      <div>{item.tasks_count} tarefa(s)</div>
                    </td>
                    <td className="px-3 py-2.5 whitespace-nowrap text-[11px] font-mono text-muted-foreground">
                      {formatDateTimeBr(item.sla_due_at)}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </DataTableCard>

      {/* MODAL 1: CRIAR / EDITAR CHAMADO (4 ABAS) */}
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
          <div className="relative z-10 w-full max-w-3xl rounded-xl border border-border bg-card text-card-foreground shadow-2xl overflow-hidden flex flex-col max-h-[90vh]">
            <div className="p-4 border-b border-border bg-muted/20 flex items-center justify-between">
              <div>
                <h3 className="text-base font-bold text-foreground">
                  {editingItem ? `Editar Chamado ${editingItem.protocol}` : "Novo Chamado Operacional"}
                </h3>
                <p className="text-xs text-muted-foreground">
                  Preencha os detalhes, vínculos com Pessoas, facilidades de POPs e protocolos externos.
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

            {/* Abas do Modal */}
            <div className="flex border-b border-border bg-muted/10 px-4 gap-2 overflow-x-auto">
              {(
                [
                  { id: "GERAL", label: "1. Dados do Chamado" },
                  { id: "CLIENTE", label: "2. Cliente & Responsáveis" },
                  { id: "FACILIDADES", label: "3. Facilidades & POPs" },
                  { id: "EXTERNO", label: "4. Protocolos Externos" },
                ] as const
              ).map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setActiveTab(tab.id)}
                  className={`py-2.5 px-3 text-xs font-semibold border-b-2 transition-colors whitespace-nowrap ${
                    activeTab === tab.id
                      ? "border-primary text-primary"
                      : "border-transparent text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            <form onSubmit={handleSaveTicket} noValidate className="flex flex-col flex-1 min-h-0">
              <div className="p-5 overflow-y-auto flex-1 text-xs">
                {formError && (
                  <div className="mb-3 rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive">
                    {formError}
                  </div>
                )}

                <div className="grid">
                  <div
                    aria-hidden={activeTab !== "GERAL"}
                    {...(activeTab !== "GERAL" ? ({ inert: "" } as Record<string, unknown>) : {})}
                    className={`col-start-1 row-start-1 space-y-4 ${
                      activeTab === "GERAL" ? "" : "invisible pointer-events-none select-none"
                    }`}
                  >
                    <div>
                      <label className="text-xs font-normal text-muted-foreground block mb-1">
                        Solicitante *
                      </label>
                      <SearchableSelect
                        value={requesterPersonId}
                        onChange={handleRequesterChange}
                        options={requesterOptions}
                        placeholder="Selecione o solicitante..."
                        clearable={false}
                        triggerClassName={formError && !requesterPersonId ? "border-destructive" : undefined}
                      />
                    </div>

                    <div>
                      <label className="text-xs font-normal text-muted-foreground block mb-1">
                        Título *
                      </label>
                      <ClearableInput
                        value={title}
                        onChange={(e) => {
                          setTitle(e.target.value);
                          if (formError) setFormError(null);
                        }}
                        onClear={() => setTitle("")}
                        placeholder="Ex: Rompimento de Fibra Backbone 72FO — Trecho Norte"
                        className={formError && !title.trim() ? "border-destructive" : undefined}
                      />
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                      <div>
                        <label className="text-xs font-normal text-muted-foreground block mb-1">
                          Segmento
                        </label>
                        <SearchableSelect
                          value={segmentId}
                          onChange={(v) => setSegmentId(v)}
                          options={(data?.segments || []).map((s) => ({
                            value: s.id,
                            label: `${s.code} — ${s.name} (SLA ${s.sla_hours}h)`,
                          }))}
                          placeholder="Selecione o segmento..."
                        />
                      </div>
                      <div>
                        <label className="text-xs font-normal text-muted-foreground block mb-1">
                          Canal de Entrada
                        </label>
                        <SearchableSelect
                          value={channelId}
                          onChange={(v) => setChannelId(v)}
                          options={(data?.channels || []).map((c) => ({
                            value: c.id,
                            label: `${c.code} — ${c.name}`,
                          }))}
                          placeholder="Selecione o canal..."
                        />
                      </div>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                      <div>
                        <label className="text-xs font-normal text-muted-foreground block mb-1">Prioridade</label>
                        <SearchableSelect
                          value={priority}
                          onChange={(v) => setPriority(v || "NORMAL")}
                          options={[
                            { value: "LOW", label: "Baixa" },
                            { value: "NORMAL", label: "Normal" },
                            { value: "HIGH", label: "Alta" },
                            { value: "CRITICAL", label: "Crítica" },
                          ]}
                        />
                      </div>
                      <div>
                        <label className="text-xs font-normal text-muted-foreground block mb-1">Status</label>
                        <SearchableSelect
                          value={status}
                          onChange={(v) => setStatus(v || "OPEN")}
                          options={Object.entries(TICKETS_STATUS_LABELS).map(([k, v]) => ({
                            value: k,
                            label: v,
                          }))}
                        />
                      </div>
                    </div>

                    <div>
                      <label className="text-xs font-normal text-muted-foreground block mb-1">
                        Mensagem de abertura
                      </label>
                      <textarea
                        rows={3}
                        value={description}
                        onChange={(e) => setDescription(e.target.value)}
                        className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs"
                        placeholder="Detalhe alarmes, medições OTDR, sintomas relatados..."
                      />
                    </div>

                    {!editingItem && (
                      <div className="rounded-lg border border-border bg-muted/20 p-3 space-y-2.5">
                        <div className="font-semibold text-foreground">
                          Automação de Despacho 360° na Abertura
                        </div>
                        <div className="flex items-center justify-between gap-3">
                          <div>
                            <div className="font-medium text-foreground">
                              Despachar Acionamento de Campo (FSM) automaticamente
                            </div>
                            <div className="text-[11px] text-muted-foreground">
                              Gera ocorrência imediata em /app/tickets/acionamentos e muda status para Aguardando Campo.
                            </div>
                          </div>
                          <Switch
                            checked={dispatchFieldOccur}
                            onCheckedChange={setDispatchFieldOccur}
                          />
                        </div>
                        <div className="flex items-center justify-between gap-3 pt-2 border-t border-border/60">
                          <div>
                            <div className="font-medium text-foreground">
                              Criar Tarefa de BackOffice automaticamente
                            </div>
                            <div className="text-[11px] text-muted-foreground">
                              Gera atividade vinculada na fila de Engenharia/CGR em /app/tickets/tarefas.
                            </div>
                          </div>
                          <Switch
                            checked={createBackofficeTask}
                            onCheckedChange={setCreateBackofficeTask}
                          />
                        </div>
                      </div>
                    )}
                  </div>

                  <div
                    aria-hidden={activeTab !== "CLIENTE"}
                    {...(activeTab !== "CLIENTE" ? ({ inert: "" } as Record<string, unknown>) : {})}
                    className={`col-start-1 row-start-1 space-y-4 ${
                      activeTab === "CLIENTE" ? "" : "invisible pointer-events-none select-none"
                    }`}
                  >
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                      <div>
                        <label className="text-xs font-normal text-muted-foreground block mb-1">
                          Cliente (App Pessoas)
                        </label>
                        <SearchableSelect
                          value={customerPersonId}
                          onChange={(v) => setCustomerPersonId(v)}
                          options={[
                            { value: "", label: "Sem cliente específico (Rede Interna)" },
                            ...(data?.persons || []).map((p) => ({
                              value: p.id,
                              label: p.name,
                              subtitle: p.subtitle || undefined,
                            })),
                          ]}
                          placeholder="Selecione o cliente..."
                        />
                      </div>
                      <div>
                        <label className="text-xs font-normal text-muted-foreground block mb-1">
                          Responsável / Técnico Designado
                        </label>
                        <SearchableSelect
                          value={assignedPersonId}
                          onChange={(v) => setAssignedPersonId(v)}
                          options={[
                            { value: "", label: "Fila Geral NOC" },
                            ...(data?.persons || []).map((p) => ({
                              value: p.id,
                              label: p.name,
                              subtitle: p.subtitle || undefined,
                            })),
                          ]}
                          placeholder="Selecione o responsável..."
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
                          placeholder="Ex: Belo Horizonte"
                        />
                      </div>
                      <div>
                        <label className="text-xs font-normal text-muted-foreground block mb-1">UF</label>
                        <ClearableInput
                          value={stateUf}
                          onChange={(e) => setStateUf(e.target.value)}
                          onClear={() => setStateUf("")}
                          placeholder="MG"
                        />
                      </div>
                    </div>

                    <div>
                      <label className="text-xs font-normal text-muted-foreground block mb-1">
                        Endereço / Coordenada / Referência de Campo
                      </label>
                      <ClearableInput
                        value={address}
                        onChange={(e) => setAddress(e.target.value)}
                        onClear={() => setAddress("")}
                        placeholder="Ex: Rodovia BR-040 KM 512 — Caixa CEO-04"
                      />
                    </div>
                  </div>

                  <div
                    aria-hidden={activeTab !== "FACILIDADES"}
                    {...(activeTab !== "FACILIDADES" ? ({ inert: "" } as Record<string, unknown>) : {})}
                    className={`col-start-1 row-start-1 space-y-4 ${
                      activeTab === "FACILIDADES" ? "" : "invisible pointer-events-none select-none"
                    }`}
                  >
                    {isDepotsFilteredByRequester && (
                      <div className="text-[11px] text-muted-foreground rounded-md border border-border/70 bg-muted/20 px-3 py-1.5">
                        Exibindo depósitos/POPs vinculados ao Solicitante selecionado e depósitos globais.
                      </div>
                    )}

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                      <div>
                        <label className="text-xs font-normal text-muted-foreground block mb-1">
                          Site / POP Ponta A (Suprimentos)
                        </label>
                        <SearchableSelect
                          value={popADepotId}
                          onChange={(v) => setPopADepotId(v)}
                          options={[
                            { value: "", label: "Nenhum POP selecionado" },
                            ...availableDepots.map((d) => ({
                              value: d.id,
                              label: d.name,
                              subtitle: d.subtitle || undefined,
                            })),
                          ]}
                          placeholder="Selecione o POP Ponta A..."
                        />
                      </div>
                      <div>
                        <label className="text-xs font-normal text-muted-foreground block mb-1">
                          Site / POP Ponta B (Suprimentos)
                        </label>
                        <SearchableSelect
                          value={popBDepotId}
                          onChange={(v) => setPopBDepotId(v)}
                          options={[
                            { value: "", label: "Nenhum POP selecionado" },
                            ...availableDepots.map((d) => ({
                              value: d.id,
                              label: d.name,
                              subtitle: d.subtitle || undefined,
                            })),
                          ]}
                          placeholder="Selecione o POP Ponta B..."
                        />
                      </div>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                      <div>
                        <label className="text-xs font-normal text-muted-foreground block mb-1">
                          Tipo de Facilidade
                        </label>
                        <SearchableSelect
                          value={facilityType}
                          onChange={(v) => setFacilityType(v)}
                          options={[
                            { value: "FIBRA", label: "Fibra Óptica / Cabo" },
                            { value: "OLT_CTO", label: "OLT / Splitter / CTO" },
                            { value: "ROTEADOR", label: "Roteador / Switch MPLS" },
                            { value: "RADIO", label: "Enlace Rádio Digital" },
                            { value: "ENERGIA", label: "Retificadora / Banco Baterias / GMG" },
                          ]}
                        />
                      </div>
                      <div>
                        <label className="text-xs font-normal text-muted-foreground block mb-1">
                          Equipamento / Elemento de Rede
                        </label>
                        <ClearableInput
                          value={equipmentLabel}
                          onChange={(e) => setEquipmentLabel(e.target.value)}
                          onClear={() => setEquipmentLabel("")}
                          placeholder="Ex: OLT-BHZ-01 / CEO-04"
                        />
                      </div>
                      <div>
                        <label className="text-xs font-normal text-muted-foreground block mb-1">
                          Porta / Fibra / Interface
                        </label>
                        <ClearableInput
                          value={interfaceLabel}
                          onChange={(e) => setInterfaceLabel(e.target.value)}
                          onClear={() => setInterfaceLabel("")}
                          placeholder="Ex: Tubo Verde FO 01-12 / PON 0/2/4"
                        />
                      </div>
                    </div>
                  </div>

                  <div
                    aria-hidden={activeTab !== "EXTERNO"}
                    {...(activeTab !== "EXTERNO" ? ({ inert: "" } as Record<string, unknown>) : {})}
                    className={`col-start-1 row-start-1 space-y-4 ${
                      activeTab === "EXTERNO" ? "" : "invisible pointer-events-none select-none"
                    }`}
                  >
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                      <div>
                        <label className="text-xs font-normal text-muted-foreground block mb-1">
                          Protocolo OFS / Operadora Parceira
                        </label>
                        <ClearableInput
                          value={ofsProtocol}
                          onChange={(e) => setOfsProtocol(e.target.value)}
                          onClear={() => setOfsProtocol("")}
                          placeholder="Ex: OFS-998120"
                        />
                      </div>
                      <div>
                        <label className="text-xs font-normal text-muted-foreground block mb-1">
                          Protocolo Interno do Cliente
                        </label>
                        <ClearableInput
                          value={clientProtocol}
                          onChange={(e) => setClientProtocol(e.target.value)}
                          onClear={() => setClientProtocol("")}
                          placeholder="Ex: INC-CLIENTE-4021"
                        />
                      </div>
                    </div>

                    <div>
                      <label className="text-xs font-normal text-muted-foreground block mb-1">
                        Observações & Parecer de Fechamento
                      </label>
                      <textarea
                        rows={3}
                        value={notes}
                        onChange={(e) => setNotes(e.target.value)}
                        className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs"
                        placeholder="Anotações complementares de SLA ou causa raiz (RFO)..."
                      />
                    </div>

                    {editingItem && (
                      <EntityAttachments
                        entityType="tickets"
                        entityId={editingItem.id}
                        entityLabel={`${editingItem.protocol} — ${editingItem.title}`}
                        contextGroup="chamados"
                        targetRoute="/tkt/chamados"
                        title="Evidências & Laudos do Chamado"
                        compact={true}
                      />
                    )}
                  </div>
                </div>
              </div>

              <div className="px-5 py-3 border-t border-border bg-muted/10 flex items-center justify-end gap-2 shrink-0">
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

      {/* MODAL 2: LINHA DO TEMPO (TIMELINE) DO CHAMADO */}
      {timelineTicket && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 m-0 z-50 flex items-center justify-center p-4"
        >
          <div
            className="fixed inset-0 m-0 bg-black/60 backdrop-blur-xs"
            onClick={() => setTimelineTicket(null)}
          />
          <div className="relative z-10 w-full max-w-2xl rounded-xl border border-border bg-card text-card-foreground shadow-2xl overflow-hidden flex flex-col max-h-[88vh]">
            <div className="p-4 border-b border-border bg-muted/20 flex items-center justify-between">
              <div>
                <div className="text-[11px] font-mono font-bold text-primary uppercase">
                  Linha do Tempo · {timelineTicket.protocol}
                </div>
                <h3 className="text-sm font-bold text-foreground mt-0.5">
                  {timelineTicket.title}
                </h3>
              </div>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setTimelineTicket(null)}
                className="h-8 w-8 p-0"
              >
                <IconX size={16} />
              </Button>
            </div>

            <div className="p-4 space-y-3 overflow-y-auto flex-1 text-xs">
              {(timelineTicket.timeline || []).length === 0 ? (
                <p className="text-muted-foreground text-center py-6">
                  Nenhum evento registrado na linha do tempo deste chamado.
                </p>
              ) : (
                timelineTicket.timeline.map((ev) => (
                  <div
                    key={ev.id}
                    className="rounded-lg border border-border bg-muted/15 p-3 space-y-1"
                  >
                    <div className="flex items-center justify-between text-[11px] text-muted-foreground">
                      <span className="font-semibold text-foreground">
                        {ev.author_name || "Sistema"} · {ev.event_type}
                      </span>
                      <span className="font-mono">{formatDateTimeBr(ev.created_at)}</span>
                    </div>
                    <p className="text-foreground leading-relaxed">{ev.message}</p>
                  </div>
                ))
              )}

              <div className="pt-2">
                <EntityAttachments
                  entityType="tickets"
                  entityId={timelineTicket.id}
                  entityLabel={`${timelineTicket.protocol} — ${timelineTicket.title}`}
                  contextGroup="chamados"
                  targetRoute="/tkt/chamados"
                  title="Fotos & Documentos do Chamado"
                  compact={true}
                />
              </div>
            </div>

            <form
              onSubmit={handleAddTimelineComment}
              className="p-4 border-t border-border bg-muted/10 flex items-center gap-2"
            >
              <div className="flex-1">
                <ClearableInput
                  value={newTimelineComment}
                  onChange={(e) => setNewTimelineComment(e.target.value)}
                  onClear={() => setNewTimelineComment("")}
                  placeholder="Adicionar apontamento técnico na linha do tempo..."
                />
              </div>
              <Button type="submit" size="sm" disabled={postingComment}>
                {postingComment ? "Registrando..." : "Registrar"}
              </Button>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}

export default TicketsChamadosView;
