import { AXIOS_INSTANCE } from "@/lib/api-client";

export interface TicketsCategory {
  id: string;
  workspace_id: string;
  code: string;
  name: string;
  is_active: boolean;
  description: string | null;
  created_at: string;
  updated_at: string;
}

export interface TicketsSegment {
  id: string;
  workspace_id: string;
  code: string;
  name: string;
  category_type: string;
  sla_hours: number;
  is_active: boolean;
  description: string | null;
  created_at: string;
  updated_at: string;
}

export interface TicketsChannel {
  id: string;
  workspace_id: string;
  code: string;
  name: string;
  default_sla_hours: number;
  is_active: boolean;
  description: string | null;
  created_at: string;
  updated_at: string;
}

export interface TicketsStatusConfig {
  id: string;
  workspace_id: string;
  scope: "TICKET" | "FIELD_OCCUR" | "TASK";
  code: string;
  name: string;
  stage_key: string;
  color_tone: string;
  is_final: boolean;
  is_active: boolean;
  sort_order: number;
  created_at: string;
  updated_at: string;
}

export interface TicketsTaskTemplate {
  id: string;
  workspace_id: string;
  code: string;
  title: string;
  category: string;
  default_priority: string;
  estimated_minutes: number;
  prompt_instructions: string | null;
  checklist_items: string[];
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface TicketsEvidenceClassification {
  id: string;
  workspace_id: string;
  name: string;
  color: string;
  icon: string | null;
  sort_order: number;
  is_active: boolean;
  legacy_id: number | null;
  created_at: string;
  updated_at: string;
}

export interface TicketsAppliedService {
  id: string;
  workspace_id: string;
  ticket_id: string;
  service_id: string | null;
  service_name: string | null;
  worker_id: string | null;
  worker_name: string | null;
  service_code: string | null;
  service_description: string;
  quantity: number;
  company_price: number;
  worker_price: number;
  total_company: number;
  total_worker: number;
  is_cable_launch: boolean;
  add_worker: boolean;
  legacy_id: number | null;
  created_at: string;
  updated_at: string;
}

export interface TicketsTimelineAttachment {
  id?: string;
  stored_file_id?: string;
  file_id?: string;
  filename?: string;
  name?: string;
  content_type?: string | null;
  file_size_bytes?: number | null;
  url?: string | null;
  caption?: string | null;
}

export interface TicketsTimelineEvent {
  id: string;
  workspace_id: string;
  ticket_id: string | null;
  field_occur_id: string | null;
  task_id: string | null;
  event_type: string;
  author_name: string | null;
  message: string;
  is_internal: boolean;
  evidence_classification_id: string | null;
  evidence_classification_name: string | null;
  evidence_classification_color: string | null;
  attachments: TicketsTimelineAttachment[];
  metadata_json: Record<string, any>;
  created_at: string;
}

export interface TicketsTimelineEventCreatePayload {
  event_type?: string;
  author_name?: string | null;
  message: string;
  is_internal?: boolean;
  evidence_classification_id?: string | null;
  attachments?: TicketsTimelineAttachment[];
  metadata_json?: Record<string, any>;
}

export interface TicketsItem {
  id: string;
  workspace_id: string;
  protocol: string;
  access_code: string | null;
  title: string;
  description: string | null;
  status: string;
  priority: string;
  segment_id: string | null;
  segment_name: string | null;
  channel_id: string | null;
  channel_name: string | null;
  customer_person_id: string | null;
  customer_name: string | null;
  requester_person_id: string | null;
  requester_name: string | null;
  assigned_person_id: string | null;
  assigned_name: string | null;
  pop_a_depot_id: string | null;
  pop_a_name: string | null;
  pop_b_depot_id: string | null;
  pop_b_name: string | null;
  pop_a_point_id: string | null;
  pop_a_point_name: string | null;
  pop_b_point_id: string | null;
  pop_b_point_name: string | null;
  city: string | null;
  state: string | null;
  address: string | null;
  gps_lat: string | null;
  gps_lng: string | null;
  facility_type: string | null;
  equipment_label: string | null;
  interface_label: string | null;
  rfo_reason: string | null;
  rfo_cause: string | null;
  rfo_tasks: string | null;
  rfo_date_start: string | null;
  rfo_date_end: string | null;
  rfo_date_validated: string | null;
  closing_description: string | null;
  external_protocols: Record<string, any>;
  sla_due_at: string | null;
  closed_at: string | null;
  created_by_name: string | null;
  notes: string | null;
  legacy_id: number | null;
  legacy_uuid: string | null;
  occurs_count: number;
  tasks_count: number;
  applied_services_count: number;
  applied_services_total_company: number;
  applied_services_total_worker: number;
  attachments_count: number;
  timeline: TicketsTimelineEvent[];
  created_at: string;
  updated_at: string;
}

export interface TicketsBackofficeTask {
  id: string;
  workspace_id: string;
  protocol: string;
  ticket_id: string | null;
  ticket_protocol: string | null;
  template_id: string | null;
  template_title: string | null;
  title: string;
  description: string | null;
  prompt_text: string | null;
  status: string;
  priority: string;
  assigned_person_id: string | null;
  assigned_name: string | null;
  requester_person_id: string | null;
  requester_name: string | null;
  due_date: string | null;
  completed_at: string | null;
  notes: string | null;
  legacy_id: number | null;
  legacy_uuid: string | null;
  timeline: TicketsTimelineEvent[];
  created_at: string;
  updated_at: string;
}

export interface TicketsWorkerAllocation {
  worker_id?: string | null;
  worker_name?: string | null;
  technician_name?: string | null;
  person_id?: string | null;
  name?: string | null;
  role?: string | null;
  km_start?: number | null;
  start_km?: number | null;
  initial_km?: number | null;
  km_end?: number | null;
  end_km?: number | null;
  final_km?: number | null;
  km_total?: number | null;
  total_km?: number | null;
  value?: number | null;
  total_value?: number | null;
  amount?: number | null;
  cost?: number | null;
  notes?: string | null;
  [key: string]: any;
}

export interface TicketsFieldOccur {
  id: string;
  workspace_id: string;
  protocol: string;
  access_code: string | null;
  ticket_id: string | null;
  ticket_protocol: string | null;
  title: string;
  description: string | null;
  stage: string;
  priority: string;
  technician_person_id: string | null;
  technician_name: string | null;
  depot_id: string | null;
  depot_name: string | null;
  segment_id: string | null;
  segment_name: string | null;
  city: string | null;
  state: string | null;
  address: string | null;
  is_fast_dispatch: boolean;
  mobilized_at: string | null;
  displaced_at: string | null;
  arrived_at: string | null;
  closed_at: string | null;
  cancel_reason: string | null;
  applied_materials: Array<{
    material_id?: string;
    code?: string;
    name: string;
    quantity: number;
    unit?: string;
    serial_number?: string;
    notes?: string;
  }>;
  worker_allocations: TicketsWorkerAllocation[];
  rfo_summary: string | null;
  legacy_id: number | null;
  legacy_uuid: string | null;
  timeline: TicketsTimelineEvent[];
  created_at: string;
  updated_at: string;
}

export interface TicketsRefOption {
  id: string;
  name: string;
  subtitle?: string | null;
  is_customer?: boolean;
  is_requester?: boolean;
  requester_person_id?: string | null;
  extra?: Record<string, any>;
}

export interface TicketsKpisSummary {
  tickets_total: number;
  tickets_open: number;
  tickets_in_progress: number;
  tickets_closed: number;
  tickets_critical: number;
  tasks_total: number;
  tasks_open: number;
  tasks_in_progress: number;
  tasks_completed: number;
  occurs_total: number;
  occurs_mobilized: number;
  occurs_displaced: number;
  occurs_resolving: number;
  occurs_closed: number;
}

export interface TicketsBootstrapResponse {
  kpis: TicketsKpisSummary;
  categories: TicketsCategory[];
  segments: TicketsSegment[];
  channels: TicketsChannel[];
  status_configs: TicketsStatusConfig[];
  task_templates: TicketsTaskTemplate[];
  evidence_classifications?: TicketsEvidenceClassification[];
  tickets: TicketsItem[];
  tasks: TicketsBackofficeTask[];
  field_occurs: TicketsFieldOccur[];
  persons: TicketsRefOption[];
  depots: TicketsRefOption[];
  materials: TicketsRefOption[];
  pop_points?: TicketsRefOption[];
  lpu_services?: TicketsRefOption[];
}

export interface TicketsRdoAttachmentItem {
  id: string;
  filename: string;
  content_type: string | null;
  file_size_bytes: number | null;
  url: string | null;
  source: string;
  caption: string | null;
  sender_name: string | null;
  occurred_at: string | null;
  evidence_classification_name: string | null;
  evidence_classification_color: string | null;
}

export interface TicketsRdoMaterialItem {
  material_id: string | null;
  code: string | null;
  name: string;
  quantity: number;
  serial_number: string | null;
  notes: string | null;
  occur_protocol: string | null;
  applied_at: string | null;
}

export interface TicketsRdoReportResponse {
  ticket: TicketsItem;
  occurs: TicketsFieldOccur[];
  tasks: TicketsBackofficeTask[];
  timeline: TicketsTimelineEvent[];
  applied_services: TicketsAppliedService[];
  materials: TicketsRdoMaterialItem[];
  attachments: TicketsRdoAttachmentItem[];
  total_company_services: number;
  total_worker_services: number;
  is_public_view: boolean;
  generated_at: string;
}

export const TICKETS_PRIORITY_LABELS: Record<string, string> = {
  LOW: "Baixa",
  NORMAL: "Normal",
  HIGH: "Alta",
  CRITICAL: "Crítica",
};

export const TICKETS_STATUS_LABELS: Record<string, string> = {
  OPEN: "Aberto",
  IN_PROGRESS: "Em Atendimento",
  WAITING_FIELD: "Aguardando Campo",
  RESOLVED: "Resolvido",
  CLOSED: "Encerrado",
  CANCELLED: "Cancelado",
};

export const TASK_STATUS_LABELS: Record<string, string> = {
  OPEN: "Pendente",
  IN_PROGRESS: "Em Execução",
  COMPLETED: "Concluída",
  CANCELLED: "Cancelada",
};

export const OCCUR_STAGE_LABELS: Record<string, string> = {
  MOBILIZED: "Mobilizado",
  DISPLACED: "Em Deslocamento",
  RESOLVING: "Em Atuação no Local",
  CLOSED: "Encerrado",
  CANCELLED: "Cancelado",
};

export function formatDateTimeBr(iso: string | null | undefined): string {
  if (!iso) return "—";
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleString("pt-BR", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

export function formatDateBr(iso: string | null | undefined): string {
  if (!iso) return "—";
  try {
    if (/^\d{4}-\d{2}-\d{2}$/.test(iso)) {
      const [y, m, d] = iso.split("-");
      return `${d}/${m}/${y}`;
    }
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleDateString("pt-BR");
  } catch {
    return iso;
  }
}

export function formatCurrencyBrl(value: number | null | undefined): string {
  const num = typeof value === "number" && Number.isFinite(value) ? value : 0;
  return num.toLocaleString("pt-BR", {
    style: "currency",
    currency: "BRL",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

export const ticketsApi = {
  async getBootstrap(workspaceId: string): Promise<TicketsBootstrapResponse> {
    const res = await AXIOS_INSTANCE.get<TicketsBootstrapResponse>(
      `/api/v1/workspaces/${workspaceId}/tickets/bootstrap`
    );
    return res.data;
  },

  async createTicket(workspaceId: string, payload: Record<string, any>): Promise<TicketsItem> {
    const res = await AXIOS_INSTANCE.post<TicketsItem>(
      `/api/v1/workspaces/${workspaceId}/tickets/items`,
      payload
    );
    return res.data;
  },

  async updateTicket(
    workspaceId: string,
    ticketId: string,
    payload: Record<string, any>
  ): Promise<TicketsItem> {
    const res = await AXIOS_INSTANCE.put<TicketsItem>(
      `/api/v1/workspaces/${workspaceId}/tickets/items/${ticketId}`,
      payload
    );
    return res.data;
  },

  async deleteTicket(workspaceId: string, ticketId: string): Promise<void> {
    await AXIOS_INSTANCE.delete(`/api/v1/workspaces/${workspaceId}/tickets/items/${ticketId}`);
  },

  async addTimelineEvent(
    workspaceId: string,
    ticketId: string,
    payload: TicketsTimelineEventCreatePayload
  ): Promise<TicketsTimelineEvent> {
    const res = await AXIOS_INSTANCE.post<TicketsTimelineEvent>(
      `/api/v1/workspaces/${workspaceId}/tickets/items/${ticketId}/timeline`,
      payload
    );
    return res.data;
  },

  async getTicketRdo(workspaceId: string, ticketId: string): Promise<TicketsRdoReportResponse> {
    const res = await AXIOS_INSTANCE.get<TicketsRdoReportResponse>(
      `/api/v1/workspaces/${workspaceId}/tickets/items/${ticketId}/rdo`
    );
    return res.data;
  },

  async getPublicTicketRdo(accessCode: string): Promise<TicketsRdoReportResponse> {
    const res = await AXIOS_INSTANCE.get<TicketsRdoReportResponse>(
      `/api/v1/tickets/public/rdo/${encodeURIComponent(accessCode)}`
    );
    return res.data;
  },

  async listAppliedServices(
    workspaceId: string,
    ticketId: string
  ): Promise<TicketsAppliedService[]> {
    const res = await AXIOS_INSTANCE.get<TicketsAppliedService[]>(
      `/api/v1/workspaces/${workspaceId}/tickets/items/${ticketId}/services`
    );
    return res.data;
  },

  async createAppliedService(
    workspaceId: string,
    ticketId: string,
    payload: {
      service_id?: string | null;
      worker_id?: string | null;
      service_code?: string | null;
      service_description?: string | null;
      quantity: number;
      company_price?: number | null;
      worker_price?: number | null;
      is_cable_launch?: boolean;
      add_worker?: boolean;
    }
  ): Promise<TicketsAppliedService> {
    const res = await AXIOS_INSTANCE.post<TicketsAppliedService>(
      `/api/v1/workspaces/${workspaceId}/tickets/items/${ticketId}/services`,
      payload
    );
    return res.data;
  },

  async updateAppliedService(
    workspaceId: string,
    ticketId: string,
    appliedServiceId: string,
    payload: {
      service_id?: string | null;
      worker_id?: string | null;
      service_code?: string | null;
      service_description?: string | null;
      quantity?: number | null;
      company_price?: number | null;
      worker_price?: number | null;
      is_cable_launch?: boolean | null;
      add_worker?: boolean | null;
    }
  ): Promise<TicketsAppliedService> {
    const res = await AXIOS_INSTANCE.put<TicketsAppliedService>(
      `/api/v1/workspaces/${workspaceId}/tickets/items/${ticketId}/services/${appliedServiceId}`,
      payload
    );
    return res.data;
  },

  async deleteAppliedService(
    workspaceId: string,
    ticketId: string,
    appliedServiceId: string
  ): Promise<void> {
    await AXIOS_INSTANCE.delete(
      `/api/v1/workspaces/${workspaceId}/tickets/items/${ticketId}/services/${appliedServiceId}`
    );
  },

  async listEvidenceClassifications(
    workspaceId: string
  ): Promise<TicketsEvidenceClassification[]> {
    const res = await AXIOS_INSTANCE.get<TicketsEvidenceClassification[]>(
      `/api/v1/workspaces/${workspaceId}/tickets/evidence-classifications`
    );
    return res.data;
  },

  async createEvidenceClassification(
    workspaceId: string,
    payload: {
      name: string;
      color?: string;
      icon?: string | null;
      sort_order?: number;
      is_active?: boolean;
    }
  ): Promise<TicketsEvidenceClassification> {
    const res = await AXIOS_INSTANCE.post<TicketsEvidenceClassification>(
      `/api/v1/workspaces/${workspaceId}/tickets/evidence-classifications`,
      payload
    );
    return res.data;
  },

  async updateEvidenceClassification(
    workspaceId: string,
    classificationId: string,
    payload: {
      name?: string;
      color?: string;
      icon?: string | null;
      sort_order?: number;
      is_active?: boolean;
    }
  ): Promise<TicketsEvidenceClassification> {
    const res = await AXIOS_INSTANCE.put<TicketsEvidenceClassification>(
      `/api/v1/workspaces/${workspaceId}/tickets/evidence-classifications/${classificationId}`,
      payload
    );
    return res.data;
  },

  async deleteEvidenceClassification(
    workspaceId: string,
    classificationId: string
  ): Promise<void> {
    await AXIOS_INSTANCE.delete(
      `/api/v1/workspaces/${workspaceId}/tickets/evidence-classifications/${classificationId}`
    );
  },

  async addOccurTimelineEvent(
    workspaceId: string,
    occurId: string,
    payload: TicketsTimelineEventCreatePayload
  ): Promise<TicketsTimelineEvent> {
    const res = await AXIOS_INSTANCE.post<TicketsTimelineEvent>(
      `/api/v1/workspaces/${workspaceId}/tickets/occurs/${occurId}/timeline`,
      payload
    );
    return res.data;
  },

  async addTaskTimelineEvent(
    workspaceId: string,
    taskId: string,
    payload: TicketsTimelineEventCreatePayload
  ): Promise<TicketsTimelineEvent> {
    const res = await AXIOS_INSTANCE.post<TicketsTimelineEvent>(
      `/api/v1/workspaces/${workspaceId}/tickets/tasks/${taskId}/timeline`,
      payload
    );
    return res.data;
  },

  async createTask(
    workspaceId: string,
    payload: Record<string, any>
  ): Promise<TicketsBackofficeTask> {
    const res = await AXIOS_INSTANCE.post<TicketsBackofficeTask>(
      `/api/v1/workspaces/${workspaceId}/tickets/tasks`,
      payload
    );
    return res.data;
  },

  async updateTask(
    workspaceId: string,
    taskId: string,
    payload: Record<string, any>
  ): Promise<TicketsBackofficeTask> {
    const res = await AXIOS_INSTANCE.put<TicketsBackofficeTask>(
      `/api/v1/workspaces/${workspaceId}/tickets/tasks/${taskId}`,
      payload
    );
    return res.data;
  },

  async deleteTask(workspaceId: string, taskId: string): Promise<void> {
    await AXIOS_INSTANCE.delete(`/api/v1/workspaces/${workspaceId}/tickets/tasks/${taskId}`);
  },

  async createOccur(
    workspaceId: string,
    payload: Record<string, any>
  ): Promise<TicketsFieldOccur> {
    const res = await AXIOS_INSTANCE.post<TicketsFieldOccur>(
      `/api/v1/workspaces/${workspaceId}/tickets/occurs`,
      payload
    );
    return res.data;
  },

  async updateOccur(
    workspaceId: string,
    occurId: string,
    payload: Record<string, any>
  ): Promise<TicketsFieldOccur> {
    const res = await AXIOS_INSTANCE.put<TicketsFieldOccur>(
      `/api/v1/workspaces/${workspaceId}/tickets/occurs/${occurId}`,
      payload
    );
    return res.data;
  },

  async applyMaterialToOccur(
    workspaceId: string,
    occurId: string,
    payload: {
      material_id: string;
      depot_id?: string | null;
      quantity: number;
      serial_number?: string | null;
      notes?: string | null;
    }
  ): Promise<TicketsFieldOccur> {
    const res = await AXIOS_INSTANCE.post<TicketsFieldOccur>(
      `/api/v1/workspaces/${workspaceId}/tickets/occurs/${occurId}/apply-material`,
      payload
    );
    return res.data;
  },

  async deleteOccur(workspaceId: string, occurId: string): Promise<void> {
    await AXIOS_INSTANCE.delete(`/api/v1/workspaces/${workspaceId}/tickets/occurs/${occurId}`);
  },

  async createCategory(workspaceId: string, payload: Record<string, any>): Promise<TicketsCategory> {
    const res = await AXIOS_INSTANCE.post<TicketsCategory>(
      `/api/v1/workspaces/${workspaceId}/tickets/categories`,
      payload
    );
    return res.data;
  },

  async updateCategory(
    workspaceId: string,
    categoryId: string,
    payload: Record<string, any>
  ): Promise<TicketsCategory> {
    const res = await AXIOS_INSTANCE.put<TicketsCategory>(
      `/api/v1/workspaces/${workspaceId}/tickets/categories/${categoryId}`,
      payload
    );
    return res.data;
  },

  async deleteCategory(workspaceId: string, categoryId: string): Promise<void> {
    await AXIOS_INSTANCE.delete(
      `/api/v1/workspaces/${workspaceId}/tickets/categories/${categoryId}`
    );
  },

  async createSegment(workspaceId: string, payload: Record<string, any>): Promise<TicketsSegment> {
    const res = await AXIOS_INSTANCE.post<TicketsSegment>(
      `/api/v1/workspaces/${workspaceId}/tickets/segments`,
      payload
    );
    return res.data;
  },

  async updateSegment(
    workspaceId: string,
    segmentId: string,
    payload: Record<string, any>
  ): Promise<TicketsSegment> {
    const res = await AXIOS_INSTANCE.put<TicketsSegment>(
      `/api/v1/workspaces/${workspaceId}/tickets/segments/${segmentId}`,
      payload
    );
    return res.data;
  },

  async deleteSegment(workspaceId: string, segmentId: string): Promise<void> {
    await AXIOS_INSTANCE.delete(
      `/api/v1/workspaces/${workspaceId}/tickets/segments/${segmentId}`
    );
  },

  async createChannel(workspaceId: string, payload: Record<string, any>): Promise<TicketsChannel> {
    const res = await AXIOS_INSTANCE.post<TicketsChannel>(
      `/api/v1/workspaces/${workspaceId}/tickets/channels`,
      payload
    );
    return res.data;
  },

  async updateChannel(
    workspaceId: string,
    channelId: string,
    payload: Record<string, any>
  ): Promise<TicketsChannel> {
    const res = await AXIOS_INSTANCE.put<TicketsChannel>(
      `/api/v1/workspaces/${workspaceId}/tickets/channels/${channelId}`,
      payload
    );
    return res.data;
  },

  async deleteChannel(workspaceId: string, channelId: string): Promise<void> {
    await AXIOS_INSTANCE.delete(
      `/api/v1/workspaces/${workspaceId}/tickets/channels/${channelId}`
    );
  },

  async createStatusConfig(
    workspaceId: string,
    payload: Record<string, any>
  ): Promise<TicketsStatusConfig> {
    const res = await AXIOS_INSTANCE.post<TicketsStatusConfig>(
      `/api/v1/workspaces/${workspaceId}/tickets/status-configs`,
      payload
    );
    return res.data;
  },

  async updateStatusConfig(
    workspaceId: string,
    statusId: string,
    payload: Record<string, any>
  ): Promise<TicketsStatusConfig> {
    const res = await AXIOS_INSTANCE.put<TicketsStatusConfig>(
      `/api/v1/workspaces/${workspaceId}/tickets/status-configs/${statusId}`,
      payload
    );
    return res.data;
  },

  async deleteStatusConfig(workspaceId: string, statusId: string): Promise<void> {
    await AXIOS_INSTANCE.delete(
      `/api/v1/workspaces/${workspaceId}/tickets/status-configs/${statusId}`
    );
  },

  async createTaskTemplate(
    workspaceId: string,
    payload: Record<string, any>
  ): Promise<TicketsTaskTemplate> {
    const res = await AXIOS_INSTANCE.post<TicketsTaskTemplate>(
      `/api/v1/workspaces/${workspaceId}/tickets/task-templates`,
      payload
    );
    return res.data;
  },

  async updateTaskTemplate(
    workspaceId: string,
    templateId: string,
    payload: Record<string, any>
  ): Promise<TicketsTaskTemplate> {
    const res = await AXIOS_INSTANCE.put<TicketsTaskTemplate>(
      `/api/v1/workspaces/${workspaceId}/tickets/task-templates/${templateId}`,
      payload
    );
    return res.data;
  },

  async deleteTaskTemplate(workspaceId: string, templateId: string): Promise<void> {
    await AXIOS_INSTANCE.delete(
      `/api/v1/workspaces/${workspaceId}/tickets/task-templates/${templateId}`
    );
  },

  async importOfsBatch(
    workspaceId: string,
    items: Array<{
      protocol: string;
      title: string;
      city?: string;
      state?: string;
      priority?: string;
      segment_code?: string;
      dispatch_field_occur?: boolean;
    }>
  ): Promise<{ created_tickets: number; created_occurs: number }> {
    const res = await AXIOS_INSTANCE.post<{ created_tickets: number; created_occurs: number }>(
      `/api/v1/workspaces/${workspaceId}/tickets/import-ofs`,
      { items }
    );
    return res.data;
  },
};
