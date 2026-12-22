import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  IconAlertTriangle,
  IconCheck,
  IconClock,
  IconCopy,
  IconDownload,
  IconEdit,
  IconExternalLink,
  IconFileCheck,
  IconFileText,
  IconHistory,
  IconListCheck,
  IconLoader2,
  IconPlus,
  IconPrinter,
  IconRefresh,
  IconTicket,
  IconTool,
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
import { Modal } from "@/components/ui/modal";
import { StatusBadge } from "@/components/ui/status-badge";
import { Switch } from "@/components/ui/switch";
import { EntityAttachments } from "@/features/storage/EntityAttachments";
import {
  isImageAttachment,
  RdoReportDocument,
  resolveAttachmentDownloadUrl,
} from "./RdoReportDocument";
import {
  formatCurrencyBrl,
  formatDateTimeBr,
  TICKETS_PRIORITY_LABELS,
  TICKETS_STATUS_LABELS,
  TicketsAppliedService,
  ticketsApi,
  TicketsBootstrapResponse,
  TicketsItem,
  TicketsRdoReportResponse,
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
  const [popAPointId, setPopAPointId] = useState("");
  const [popBPointId, setPopBPointId] = useState("");
  const [city, setCity] = useState("");
  const [stateUf, setStateUf] = useState("MG");
  const [address, setAddress] = useState("");
  const [facilityType, setFacilityType] = useState("");
  const [equipmentLabel, setEquipmentLabel] = useState("");
  const [interfaceLabel, setInterfaceLabel] = useState("");
  const [ofsProtocol, setOfsProtocol] = useState("");
  const [clientProtocol, setClientProtocol] = useState("");
  const [rfoReason, setRfoReason] = useState("");
  const [rfoCause, setRfoCause] = useState("");
  const [rfoTasks, setRfoTasks] = useState("");
  const [closingDescription, setClosingDescription] = useState("");
  const [notes, setNotes] = useState("");
  const [dispatchFieldOccur, setDispatchFieldOccur] = useState(false);
  const [createBackofficeTask, setCreateBackofficeTask] = useState(false);

  // Modal de Detalhes do Chamado (Abas: TIMELINE | SERVICOS | RDO)
  const [timelineTicket, setTimelineTicket] = useState<TicketsItem | null>(null);
  const [detailTab, setDetailTab] = useState<"TIMELINE" | "SERVICOS" | "RDO">("TIMELINE");
  const [newTimelineComment, setNewTimelineComment] = useState("");
  const [timelineIsInternal, setTimelineIsInternal] = useState(false);
  const [timelineClassificationId, setTimelineClassificationId] = useState("");
  const [postingComment, setPostingComment] = useState(false);

  // Serviços Aplicados (LPU)
  const [appliedServices, setAppliedServices] = useState<TicketsAppliedService[]>([]);
  const [loadingServices, setLoadingServices] = useState(false);
  const [serviceModalOpen, setServiceModalOpen] = useState(false);
  const [editingService, setEditingService] = useState<TicketsAppliedService | null>(null);
  const [svcLpuId, setSvcLpuId] = useState("");
  const [svcCode, setSvcCode] = useState("");
  const [svcDescription, setSvcDescription] = useState("");
  const [svcQuantity, setSvcQuantity] = useState("1");
  const [svcCompanyPrice, setSvcCompanyPrice] = useState("0");
  const [svcWorkerPrice, setSvcWorkerPrice] = useState("0");
  const [svcIsCableLaunch, setSvcIsCableLaunch] = useState(false);
  const [svcAddWorker, setSvcAddWorker] = useState(true);
  const [savingService, setSavingService] = useState(false);
  const [serviceFormError, setServiceFormError] = useState<string | null>(null);

  // Relatório RDO
  const [rdoReport, setRdoReport] = useState<TicketsRdoReportResponse | null>(null);
  const [loadingRdo, setLoadingRdo] = useState(false);
  const [copiedRdoLink, setCopiedRdoLink] = useState(false);

  const timelineTicketIdRef = useRef<string | null>(null);
  timelineTicketIdRef.current = timelineTicket?.id ?? null;

  const loadData = useCallback(async () => {
    if (!workspaceId) return;
    setLoading(true);
    try {
      const res = await ticketsApi.getBootstrap(workspaceId);
      setData(res);
      if (timelineTicketIdRef.current) {
        const updated = res.tickets.find((t) => t.id === timelineTicketIdRef.current);
        if (updated) setTimelineTicket(updated);
      }
    } finally {
      setLoading(false);
    }
  }, [workspaceId]);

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

  const availablePopPoints = useMemo(() => {
    const allPoints = data?.pop_points || [];
    if (!requesterPersonId) {
      return allPoints;
    }
    return allPoints.filter(
      (p) =>
        p.requester_person_id === requesterPersonId ||
        !p.requester_person_id ||
        p.id === popAPointId ||
        p.id === popBPointId
    );
  }, [data?.pop_points, requesterPersonId, popAPointId, popBPointId]);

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
    setPopAPointId("");
    setPopBPointId("");
    setCity("Belo Horizonte");
    setStateUf("MG");
    setAddress("");
    setFacilityType("FIBRA");
    setEquipmentLabel("");
    setInterfaceLabel("");
    setOfsProtocol("");
    setClientProtocol("");
    setRfoReason("");
    setRfoCause("");
    setRfoTasks("");
    setClosingDescription("");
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
    setPopAPointId(item.pop_a_point_id || "");
    setPopBPointId(item.pop_b_point_id || "");
    setCity(item.city || "");
    setStateUf(item.state || "MG");
    setAddress(item.address || "");
    setFacilityType(item.facility_type || "");
    setEquipmentLabel(item.equipment_label || "");
    setInterfaceLabel(item.interface_label || "");
    setOfsProtocol(item.external_protocols?.ofs_id || item.external_protocols?.algar_id || "");
    setClientProtocol(item.external_protocols?.client_ref || "");
    setRfoReason(item.rfo_reason || "");
    setRfoCause(item.rfo_cause || "");
    setRfoTasks(item.rfo_tasks || "");
    setClosingDescription(item.closing_description || "");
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
        pop_a_point_id: popAPointId || null,
        pop_b_point_id: popBPointId || null,
        city: city.trim() || null,
        state: stateUf.trim() || null,
        address: address.trim() || null,
        facility_type: facilityType.trim() || null,
        equipment_label: equipmentLabel.trim() || null,
        interface_label: interfaceLabel.trim() || null,
        rfo_reason: rfoReason.trim() || null,
        rfo_cause: rfoCause.trim() || null,
        rfo_tasks: rfoTasks.trim() || null,
        closing_description: closingDescription.trim() || null,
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

  const fetchTicketServices = useCallback(
    async (ticketId: string) => {
      if (!workspaceId) return;
      setLoadingServices(true);
      try {
        const list = await ticketsApi.listAppliedServices(workspaceId, ticketId);
        setAppliedServices(list);
      } finally {
        setLoadingServices(false);
      }
    },
    [workspaceId]
  );

  const fetchTicketRdo = useCallback(
    async (ticketId: string) => {
      if (!workspaceId) return;
      setLoadingRdo(true);
      try {
        const res = await ticketsApi.getTicketRdo(workspaceId, ticketId);
        setRdoReport(res);
      } finally {
        setLoadingRdo(false);
      }
    },
    [workspaceId]
  );

  const openDetailModal = (item: TicketsItem, initialTab: "TIMELINE" | "SERVICOS" | "RDO" = "TIMELINE") => {
    setTimelineTicket(item);
    setDetailTab(initialTab);
    setNewTimelineComment("");
    setTimelineIsInternal(false);
    setTimelineClassificationId("");
    setAppliedServices([]);
    setRdoReport(null);
    setCopiedRdoLink(false);
    if (initialTab === "SERVICOS") {
      void fetchTicketServices(item.id);
    } else if (initialTab === "RDO") {
      void fetchTicketRdo(item.id);
    }
  };

  const handleDetailTabChange = (nextTab: "TIMELINE" | "SERVICOS" | "RDO") => {
    setDetailTab(nextTab);
    if (!timelineTicket) return;
    if (nextTab === "SERVICOS") {
      void fetchTicketServices(timelineTicket.id);
    } else if (nextTab === "RDO") {
      void fetchTicketRdo(timelineTicket.id);
    }
  };

  const handleAddTimelineComment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !timelineTicket || !newTimelineComment.trim()) return;
    setPostingComment(true);
    try {
      await ticketsApi.addTimelineEvent(workspaceId, timelineTicket.id, {
        event_type: "COMMENT",
        message: newTimelineComment.trim(),
        is_internal: timelineIsInternal,
        evidence_classification_id: timelineClassificationId || null,
      });
      setNewTimelineComment("");
      setTimelineIsInternal(false);
      setTimelineClassificationId("");
      await loadData();
      if (rdoReport?.ticket.id === timelineTicket.id) {
        void fetchTicketRdo(timelineTicket.id);
      }
    } finally {
      setPostingComment(false);
    }
  };

  const openAddServiceModal = () => {
    setEditingService(null);
    setSvcLpuId("");
    setSvcCode("");
    setSvcDescription("");
    setSvcQuantity("1");
    setSvcCompanyPrice("0");
    setSvcWorkerPrice("0");
    setSvcIsCableLaunch(false);
    setSvcAddWorker(true);
    setServiceFormError(null);
    setServiceModalOpen(true);
  };

  const openEditServiceModal = (srv: TicketsAppliedService) => {
    setEditingService(srv);
    setSvcLpuId(srv.service_id || "");
    setSvcCode(srv.service_code || "");
    setSvcDescription(srv.service_description);
    setSvcQuantity(String(srv.quantity));
    setSvcCompanyPrice(String(srv.company_price));
    setSvcWorkerPrice(String(srv.worker_price));
    setSvcIsCableLaunch(srv.is_cable_launch);
    setSvcAddWorker(srv.add_worker);
    setServiceFormError(null);
    setServiceModalOpen(true);
  };

  const handleLpuServiceSelect = (nextLpuId: string) => {
    setSvcLpuId(nextLpuId);
    if (!nextLpuId) return;
    const found = (data?.lpu_services || []).find((s) => s.id === nextLpuId);
    if (!found) return;
    const extra = found.extra || {};
    const code = typeof extra.code === "string" ? extra.code : "";
    const unitPrice = typeof extra.unit_price === "number" ? extra.unit_price : 0;
    const workerPrice = typeof extra.worker_price === "number" ? extra.worker_price : 0;
    const cleanDesc =
      code && found.name.startsWith(`${code} — `)
        ? found.name.slice(`${code} — `.length)
        : found.name;
    setSvcCode(code);
    setSvcDescription(cleanDesc);
    setSvcCompanyPrice(String(unitPrice));
    setSvcWorkerPrice(String(workerPrice));
    setServiceFormError(null);
  };

  const handleSaveAppliedService = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !timelineTicket) return;
    const qty = Number(svcQuantity);
    if (!Number.isFinite(qty) || qty <= 0) {
      setServiceFormError("Informe uma quantidade maior que zero.");
      return;
    }
    if (!svcLpuId && !svcDescription.trim()) {
      setServiceFormError("Selecione um serviço LPU ou informe a descrição.");
      return;
    }
    setServiceFormError(null);
    setSavingService(true);
    try {
      const payload = {
        service_id: svcLpuId || null,
        service_code: svcCode.trim() || null,
        service_description: svcDescription.trim() || null,
        quantity: qty,
        company_price: Number(svcCompanyPrice) || 0,
        worker_price: Number(svcWorkerPrice) || 0,
        is_cable_launch: svcIsCableLaunch,
        add_worker: svcAddWorker,
      };
      if (editingService) {
        await ticketsApi.updateAppliedService(
          workspaceId,
          timelineTicket.id,
          editingService.id,
          payload
        );
      } else {
        await ticketsApi.createAppliedService(workspaceId, timelineTicket.id, payload);
      }
      setServiceModalOpen(false);
      await fetchTicketServices(timelineTicket.id);
      await loadData();
    } finally {
      setSavingService(false);
    }
  };

  const handleDeleteAppliedService = async (srv: TicketsAppliedService) => {
    if (!workspaceId || !timelineTicket) return;
    await ticketsApi.deleteAppliedService(workspaceId, timelineTicket.id, srv.id);
    await fetchTicketServices(timelineTicket.id);
    await loadData();
  };

  const handleCopyPublicRdoLink = async (accessCode: string | null | undefined) => {
    if (!accessCode || typeof window === "undefined") return;
    const url = `${window.location.origin}/rdo/${encodeURIComponent(accessCode)}`;
    try {
      await navigator.clipboard.writeText(url);
      setCopiedRdoLink(true);
      window.setTimeout(() => setCopiedRdoLink(false), 2000);
    } catch {
      // ignore clipboard errors
    }
  };

  const serviceTotals = useMemo(() => {
    const totalCompany = appliedServices.reduce((acc, s) => acc + (s.total_company || 0), 0);
    const totalWorker = appliedServices.reduce((acc, s) => acc + (s.total_worker || 0), 0);
    return {
      totalCompany: Math.round(totalCompany * 100) / 100,
      totalWorker: Math.round(totalWorker * 100) / 100,
    };
  }, [appliedServices]);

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
      <DataTableCard tableKey="tickets_chamados_list">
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
                          onClick={() => openDetailModal(item, "TIMELINE")}
                        >
                          Linha do Tempo & Eventos
                        </ActionMenuItem>
                        <ActionMenuItem
                          icon={<IconTool size={14} />}
                          onClick={() => openDetailModal(item, "SERVICOS")}
                        >
                          Serviços LPU
                        </ActionMenuItem>
                        <ActionMenuItem
                          icon={<IconFileCheck size={14} />}
                          onClick={() => openDetailModal(item, "RDO")}
                        >
                          RDO / RFO & Anexos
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
                        onClick={() => openDetailModal(item, "TIMELINE")}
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
                      {item.applied_services_count > 0 && (
                        <div>{item.applied_services_count} serviço(s) LPU</div>
                      )}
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

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                      <div>
                        <label className="text-xs font-normal text-muted-foreground block mb-1">
                          POP Point Ponta A
                        </label>
                        <SearchableSelect
                          value={popAPointId}
                          onChange={(v) => setPopAPointId(v)}
                          options={[
                            { value: "", label: "Nenhum ponto selecionado" },
                            ...availablePopPoints.map((pt) => ({
                              value: pt.id,
                              label: pt.name,
                              subtitle: pt.subtitle || undefined,
                            })),
                          ]}
                          placeholder="Selecione o POP Point A..."
                        />
                      </div>
                      <div>
                        <label className="text-xs font-normal text-muted-foreground block mb-1">
                          POP Point Ponta B
                        </label>
                        <SearchableSelect
                          value={popBPointId}
                          onChange={(v) => setPopBPointId(v)}
                          options={[
                            { value: "", label: "Nenhum ponto selecionado" },
                            ...availablePopPoints.map((pt) => ({
                              value: pt.id,
                              label: pt.name,
                              subtitle: pt.subtitle || undefined,
                            })),
                          ]}
                          placeholder="Selecione o POP Point B..."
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

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                      <div>
                        <label className="text-xs font-normal text-muted-foreground block mb-1">
                          Motivo RFO
                        </label>
                        <ClearableInput
                          value={rfoReason}
                          onChange={(e) => setRfoReason(e.target.value)}
                          onClear={() => setRfoReason("")}
                          placeholder="Ex: Atenuação elevada / Rompimento"
                        />
                      </div>
                      <div>
                        <label className="text-xs font-normal text-muted-foreground block mb-1">
                          Causa Raiz RFO
                        </label>
                        <ClearableInput
                          value={rfoCause}
                          onChange={(e) => setRfoCause(e.target.value)}
                          onClear={() => setRfoCause("")}
                          placeholder="Ex: Descarga atmosférica / Terceiros"
                        />
                      </div>
                    </div>

                    <div>
                      <label className="text-xs font-normal text-muted-foreground block mb-1">
                        Atividades Executadas (RFO)
                      </label>
                      <textarea
                        rows={2}
                        value={rfoTasks}
                        onChange={(e) => setRfoTasks(e.target.value)}
                        className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs"
                        placeholder="Descreva lançamentos, fusões e testes realizados..."
                      />
                    </div>

                    <div>
                      <label className="text-xs font-normal text-muted-foreground block mb-1">
                        Parecer de Fechamento (RDO)
                      </label>
                      <textarea
                        rows={2}
                        value={closingDescription}
                        onChange={(e) => setClosingDescription(e.target.value)}
                        className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs"
                        placeholder="Conclusão técnica exibida no RDO..."
                      />
                    </div>

                    <div>
                      <label className="text-xs font-normal text-muted-foreground block mb-1">
                        Observações Internas
                      </label>
                      <textarea
                        rows={2}
                        value={notes}
                        onChange={(e) => setNotes(e.target.value)}
                        className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs"
                        placeholder="Anotações complementares de SLA ou observações..."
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

      {/* MODAL 2: DETALHES DO CHAMADO (TIMELINE, SERVIÇOS LPU, RDO / RFO) */}
      <Modal
        open={Boolean(timelineTicket)}
        onClose={() => setTimelineTicket(null)}
        size="xl"
        icon={<IconTicket size={18} />}
        title={timelineTicket ? `${timelineTicket.protocol} — ${timelineTicket.title}` : ""}
        subtitle={
          timelineTicket
            ? [
                timelineTicket.requester_name || timelineTicket.customer_name || "Rede Interna",
                TICKETS_STATUS_LABELS[timelineTicket.status] || timelineTicket.status,
                timelineTicket.access_code ? `Cód. RDO: ${timelineTicket.access_code}` : null,
              ]
                .filter(Boolean)
                .join(" · ")
            : undefined
        }
        subHeader={
          timelineTicket ? (
            <div className="flex items-center gap-2 overflow-x-auto print:hidden">
              {(
                [
                  {
                    id: "TIMELINE",
                    label: `Chat / Timeline & Evidências (${timelineTicket.timeline?.length || 0})`,
                  },
                  {
                    id: "SERVICOS",
                    label: `Serviços LPU (${
                      detailTab === "SERVICOS"
                        ? appliedServices.length
                        : timelineTicket.applied_services_count || 0
                    })`,
                  },
                  { id: "RDO", label: "RDO / RFO & Anexos" },
                ] as const
              ).map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => handleDetailTabChange(tab.id)}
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
        {timelineTicket && detailTab === "TIMELINE" && (
          <div className="space-y-4">
            <div className="space-y-3">
              {(timelineTicket.timeline || []).length === 0 ? (
                <p className="text-muted-foreground text-center py-6">
                  Nenhum evento registrado na linha do tempo deste chamado.
                </p>
              ) : (
                timelineTicket.timeline.map((ev) => (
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
                                    src={attUrl}
                                    alt={attName}
                                    className="h-full w-full object-cover"
                                  />
                                </a>
                              ) : (
                                <div className="h-10 w-10 rounded border border-border shrink-0 bg-muted/40 flex items-center justify-center">
                                  <IconFileText size={16} className="text-muted-foreground" />
                                </div>
                              )}
                              <div className="min-w-0 flex-1">
                                <div className="font-medium text-foreground truncate" title={attName}>
                                  {attName}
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

            <EntityAttachments
              entityType="tickets"
              entityId={timelineTicket.id}
              entityLabel={`${timelineTicket.protocol} — ${timelineTicket.title}`}
              contextGroup="chamados"
              targetRoute="/tkt/chamados"
              title="Fotos & Documentos do Chamado"
              compact={true}
            />

            <form
              onSubmit={handleAddTimelineComment}
              className="rounded-lg border border-border bg-muted/15 p-3.5 space-y-3"
            >
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 items-center">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Classificação de Evidência (Opcional)
                  </label>
                  <SearchableSelect
                    value={timelineClassificationId}
                    onChange={(v) => setTimelineClassificationId(v)}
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
                    checked={timelineIsInternal}
                    onCheckedChange={setTimelineIsInternal}
                  />
                </div>
              </div>

              <div className="flex items-center gap-2">
                <div className="flex-1">
                  <ClearableInput
                    value={newTimelineComment}
                    onChange={(e) => setNewTimelineComment(e.target.value)}
                    onClear={() => setNewTimelineComment("")}
                    placeholder="Adicionar apontamento técnico na linha do tempo..."
                  />
                </div>
                <Button type="submit" size="sm" disabled={postingComment || !newTimelineComment.trim()}>
                  {postingComment ? "Registrando..." : "Registrar"}
                </Button>
              </div>
            </form>
          </div>
        )}

        {timelineTicket && detailTab === "SERVICOS" && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-3">
                <div className="rounded-lg border border-border bg-muted/20 px-3.5 py-2">
                  <div className="text-[11px] text-muted-foreground">Total Empresa</div>
                  <div className="font-mono text-sm font-bold text-foreground">
                    {formatCurrencyBrl(serviceTotals.totalCompany)}
                  </div>
                </div>
                <div className="rounded-lg border border-border bg-muted/20 px-3.5 py-2">
                  <div className="text-[11px] text-muted-foreground">Total Técnico</div>
                  <div className="font-mono text-sm font-bold text-primary">
                    {formatCurrencyBrl(serviceTotals.totalWorker)}
                  </div>
                </div>
              </div>

              <Button type="button" size="sm" onClick={openAddServiceModal} className="gap-1.5">
                <IconPlus size={15} />
                <span>Adicionar Serviço</span>
              </Button>
            </div>

            {loadingServices ? (
              <div className="py-8 flex items-center justify-center gap-2 text-muted-foreground">
                <IconLoader2 size={18} className="animate-spin text-primary" />
                <span>Carregando serviços LPU...</span>
              </div>
            ) : (
              <DataTableCard tableKey="tickets_chamados_applied_services">
                <div className="overflow-x-auto">
                  <table className="w-full text-left border-collapse text-xs">
                    <thead>
                      <tr className="border-b border-border bg-muted/30 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                        <th className="w-12 px-3 py-2 text-center">Ações</th>
                        <th className="px-3 py-2">Código</th>
                        <th className="px-3 py-2">Descrição do Serviço</th>
                        <th className="px-3 py-2 text-right">Qtd</th>
                        <th className="px-3 py-2 text-right">Empresa</th>
                        <th className="px-3 py-2 text-right">Total Empresa</th>
                        <th className="px-3 py-2 text-right">Técnico</th>
                        <th className="px-3 py-2 text-right">Total Técnico</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border/60">
                      {appliedServices.length === 0 ? (
                        <tr>
                          <td colSpan={8} className="px-4 py-6 text-center text-muted-foreground">
                            Nenhum serviço LPU aplicado neste chamado.
                          </td>
                        </tr>
                      ) : (
                        appliedServices.map((srv) => (
                          <tr key={srv.id} className="hover:bg-muted/20">
                            <td className="w-12 px-3 py-2 text-center">
                              <ActionMenu align="left">
                                <ActionMenuItem
                                  icon={<IconEdit size={14} />}
                                  onClick={() => openEditServiceModal(srv)}
                                >
                                  Editar
                                </ActionMenuItem>
                                <ActionMenuDivider />
                                <ActionMenuItem
                                  icon={<IconTrash size={14} />}
                                  variant="danger"
                                  onClick={() => void handleDeleteAppliedService(srv)}
                                >
                                  Excluir
                                </ActionMenuItem>
                              </ActionMenu>
                            </td>
                            <td className="px-3 py-2 font-mono text-muted-foreground whitespace-nowrap">
                              {srv.service_code || "—"}
                            </td>
                            <td className="px-3 py-2">
                              <div className="font-medium text-foreground">
                                {srv.service_description}
                              </div>
                              <div className="flex flex-wrap gap-1.5 mt-0.5">
                                {srv.is_cable_launch && (
                                  <StatusBadge variant="info">Lançamento de Cabo</StatusBadge>
                                )}
                                {!srv.add_worker && (
                                  <StatusBadge variant="neutral">Sem repasse</StatusBadge>
                                )}
                              </div>
                            </td>
                            <td className="px-3 py-2 text-right font-mono">{srv.quantity}</td>
                            <td className="px-3 py-2 text-right font-mono">
                              {formatCurrencyBrl(srv.company_price)}
                            </td>
                            <td className="px-3 py-2 text-right font-mono font-semibold">
                              {formatCurrencyBrl(srv.total_company)}
                            </td>
                            <td className="px-3 py-2 text-right font-mono">
                              {formatCurrencyBrl(srv.worker_price)}
                            </td>
                            <td className="px-3 py-2 text-right font-mono font-semibold">
                              {srv.add_worker ? formatCurrencyBrl(srv.total_worker) : "—"}
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
              </DataTableCard>
            )}
          </div>
        )}

        {timelineTicket && detailTab === "RDO" && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-muted/20 p-3 print:hidden">
              <div className="text-xs text-muted-foreground">
                Código Público:{" "}
                <span className="font-mono font-bold text-foreground">
                  {rdoReport?.ticket.access_code || timelineTicket.access_code || "—"}
                </span>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() =>
                    void handleCopyPublicRdoLink(
                      rdoReport?.ticket.access_code || timelineTicket.access_code
                    )
                  }
                  disabled={!(rdoReport?.ticket.access_code || timelineTicket.access_code)}
                  className="gap-1.5"
                >
                  {copiedRdoLink ? <IconCheck size={15} /> : <IconCopy size={15} />}
                  <span>{copiedRdoLink ? "Copiado" : "Copiar Link Público RDO"}</span>
                </Button>
                {(rdoReport?.ticket.access_code || timelineTicket.access_code) && (
                  <a
                    href={`/rdo/${encodeURIComponent(
                      rdoReport?.ticket.access_code || timelineTicket.access_code || ""
                    )}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1.5 rounded-md border border-input bg-background px-3 h-8 text-xs font-medium hover:bg-accent"
                  >
                    <IconExternalLink size={14} />
                    <span>Abrir</span>
                  </a>
                )}
                <Button
                  type="button"
                  size="sm"
                  onClick={() => window.print()}
                  className="gap-1.5"
                >
                  <IconPrinter size={15} />
                  <span>Imprimir / Salvar PDF</span>
                </Button>
              </div>
            </div>

            {loadingRdo ? (
              <div className="py-10 flex items-center justify-center gap-2 text-muted-foreground">
                <IconLoader2 size={20} className="animate-spin text-primary" />
                <span>Gerando relatório RDO / RFO...</span>
              </div>
            ) : rdoReport ? (
              <RdoReportDocument rdo={rdoReport} />
            ) : (
              <div className="py-6 text-center text-muted-foreground">
                Não foi possível carregar o RDO deste chamado.
              </div>
            )}
          </div>
        )}
      </Modal>

      {/* MODAL 3: ADICIONAR / EDITAR SERVIÇO LPU */}
      <Modal
        open={serviceModalOpen}
        onClose={() => setServiceModalOpen(false)}
        size="md"
        icon={<IconTool size={18} />}
        title={editingService ? "Editar Serviço Aplicado" : "Adicionar Serviço LPU"}
        subtitle="Selecione um item LPU ou preencha os valores manualmente."
      >
        <form onSubmit={handleSaveAppliedService} noValidate className="space-y-4">
          {serviceFormError && (
            <div
              role="alert"
              className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive"
            >
              {serviceFormError}
            </div>
          )}

          <div>
            <label className="text-xs font-normal text-muted-foreground block mb-1">
              Serviço LPU (Catálogo)
            </label>
            <SearchableSelect
              value={svcLpuId}
              onChange={handleLpuServiceSelect}
              options={[
                { value: "", label: "Digitação livre (sem vínculo LPU)" },
                ...(data?.lpu_services || []).map((s) => ({
                  value: s.id,
                  label: s.name,
                  subtitle: s.subtitle || undefined,
                })),
              ]}
              placeholder="Selecione um serviço LPU..."
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Código
              </label>
              <ClearableInput
                value={svcCode}
                onChange={(e) => setSvcCode(e.target.value)}
                onClear={() => setSvcCode("")}
                placeholder="Ex: LPU-01"
              />
            </div>
            <div className="sm:col-span-2">
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Descrição do Serviço *
              </label>
              <ClearableInput
                value={svcDescription}
                onChange={(e) => setSvcDescription(e.target.value)}
                onClear={() => setSvcDescription("")}
                placeholder="Ex: Fusão de Fibra Óptica"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Quantidade *
              </label>
              <ClearableInput
                type="number"
                min={0}
                value={svcQuantity}
                onChange={(e) => setSvcQuantity(e.target.value)}
                onClear={() => setSvcQuantity("1")}
              />
            </div>
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Preço Empresa (R$)
              </label>
              <ClearableInput
                type="number"
                min={0}
                value={svcCompanyPrice}
                onChange={(e) => setSvcCompanyPrice(e.target.value)}
                onClear={() => setSvcCompanyPrice("0")}
              />
            </div>
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Preço Técnico (R$)
              </label>
              <ClearableInput
                type="number"
                min={0}
                value={svcWorkerPrice}
                onChange={(e) => setSvcWorkerPrice(e.target.value)}
                onClear={() => setSvcWorkerPrice("0")}
              />
            </div>
          </div>

          <div className="space-y-2.5 rounded-lg border border-border bg-muted/20 p-3">
            <div className="flex items-center justify-between gap-3">
              <span className="text-xs font-normal text-muted-foreground">
                Lançamento de Cabo
              </span>
              <Switch
                aria-label="Lançamento de Cabo"
                checked={svcIsCableLaunch}
                onCheckedChange={setSvcIsCableLaunch}
              />
            </div>
            <div className="flex items-center justify-between gap-3 pt-2 border-t border-border/60">
              <span className="text-xs font-normal text-muted-foreground">
                Repassar ao Técnico
              </span>
              <Switch
                aria-label="Repassar ao Técnico"
                checked={svcAddWorker}
                onCheckedChange={setSvcAddWorker}
              />
            </div>
          </div>

          <div className="flex items-center justify-end gap-2 pt-3 border-t border-border">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setServiceModalOpen(false)}
            >
              Cancelar
            </Button>
            <Button type="submit" size="sm" disabled={savingService}>
              {savingService ? "Salvando..." : "Salvar"}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}

export default TicketsChamadosView;
