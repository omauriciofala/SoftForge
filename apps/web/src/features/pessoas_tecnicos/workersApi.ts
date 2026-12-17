import { AXIOS_INSTANCE } from "@/lib/api-client";

export interface WorkerTeam {
  id: string;
  workspace_id: string;
  code: number | null;
  name: string;
  phone_whatsapp: string | null;
  phone_telegram: string | null;
  cnl: string | null;
  is_active: boolean;
  workers_count: number;
  created_at: string;
  updated_at: string;
}

export interface FieldWorker {
  id: string;
  workspace_id: string;
  person_id: string | null;
  person_name: string | null;
  team_id: string | null;
  team_name: string | null;
  requester_exclusive_person_id: string | null;
  requester_exclusive_person_name: string | null;
  code: number | null;
  name: string;
  cpf: string | null;
  rg: string | null;
  mother_name: string | null;
  cnpj: string | null;
  company_name: string | null;
  phone: string | null;
  phone_group: string | null;
  email: string | null;
  pix: string | null;
  city: string | null;
  contract_type: number; // 0=CLT / Padrão, 1=PJ / Terceiro, 2=Diarista/Avulso
  has_ot: boolean;
  odometer_start: number | null;
  balance_start_amount: number;
  balance_km_start_amount: number | null;
  attendance_status: boolean;
  attendance_date: string | null;
  day_off_status: boolean;
  day_off_return_date: string | null;
  inter_journey_status: boolean;
  is_active: boolean;
  attendances_count: number;
  invoices_pending_count: number;
  balance_current_amount: number;
  created_at: string;
  updated_at: string;
}

export interface WorkerAttendance {
  id: string;
  workspace_id: string;
  worker_id: string;
  worker_name: string | null;
  checked_at: string;
  external_date: string | null;
  notes: string | null;
  legacy_id?: number | null;
  created_at: string;
  updated_at: string;
}

export interface WorkerInvoiceType {
  id: string;
  workspace_id: string;
  name: string;
  operation_type: number; // 1=Crédito, 0=Débito
  is_active: boolean;
  invoices_count: number;
  created_at: string;
  updated_at: string;
}

export interface WorkerInvoice {
  id: string;
  workspace_id: string;
  worker_id: string;
  worker_name: string | null;
  invoice_type_id: string | null;
  invoice_type_name: string | null;
  operation_id: number; // 1=Crédito, 0=Débito
  description: string | null;
  amount: number;
  amount_km: number | null;
  transaction_date: string;
  reference_code: string | null;
  paid_status: number; // -1=Em aberto, 1=Pago
  paid_status_label: string;
  approval_status: number; // 1=Pendente, 2=Aprovado, 3=Reprovado, 4=Excluído
  approval_status_label: string;
  approval_date: string | null;
  approval_note: string | null;
  created_at: string;
  updated_at: string;
}

export interface WorkerPersonOption {
  id: string;
  name: string;
  profile_name?: string | null;
  subtitle?: string | null;
  is_employee?: boolean;
  is_outsourced?: boolean;
  is_driver?: boolean;
  is_requester?: boolean;
  is_customer?: boolean;
}

export interface WorkersKpis {
  teams_total: number;
  workers_total: number;
  workers_active: number;
  workers_present_today: number;
  attendances_total: number;
  invoices_total: number;
  invoices_pending_count: number;
  invoices_approved_unpaid_amount: number;
  invoices_paid_amount: number;
}

export interface WorkersBootstrapResponse {
  kpis: WorkersKpis;
  teams: WorkerTeam[];
  workers: FieldWorker[];
  attendances: WorkerAttendance[];
  invoice_types: WorkerInvoiceType[];
  invoices: WorkerInvoice[];
  persons: WorkerPersonOption[];
  requesters: WorkerPersonOption[];
}

export const CONTRACT_TYPE_LABELS: Record<number, string> = {
  0: "CLT / Padrão",
  1: "PJ / Terceiro",
  2: "Diarista / Avulso",
};

export function getWorkerDisplayName(w: {
  person_name?: string | null;
  name?: string | null;
}): string {
  return (w.person_name && w.person_name.trim()) || (w.name && w.name.trim()) || "—";
}

export function getPersonOptionLabel(p: {
  profile_name?: string | null;
  name?: string | null;
}): string {
  return (p.profile_name && p.profile_name.trim()) || (p.name && p.name.trim()) || "—";
}

export function formatCurrencyBRL(value: number): string {
  return new Intl.NumberFormat("pt-BR", {
    style: "currency",
    currency: "BRL",
  }).format(Number(value || 0));
}

export function isoToBrDate(iso?: string | null): string {
  if (!iso) return "";
  const clean = iso.slice(0, 10);
  const parts = clean.split("-");
  if (parts.length !== 3) return iso;
  return `${parts[2]}/${parts[1]}/${parts[0]}`;
}

export function brDateToIso(br?: string | null): string | null {
  if (!br) return null;
  const clean = br.trim();
  if (/^\d{4}-\d{2}-\d{2}$/.test(clean)) return clean;
  const parts = clean.split("/");
  if (parts.length !== 3) return null;
  const [dd, mm, yyyy] = parts;
  if (!dd || !mm || !yyyy || yyyy.length !== 4) return null;
  return `${yyyy}-${mm.padStart(2, "0")}-${dd.padStart(2, "0")}`;
}

export function isoToBrDateTime(iso?: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const dd = String(d.getDate()).padStart(2, "0");
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  const yyyy = d.getFullYear();
  const hh = String(d.getHours()).padStart(2, "0");
  const mi = String(d.getMinutes()).padStart(2, "0");
  return `${dd}/${mm}/${yyyy} ${hh}:${mi}`;
}

export function brDateTimeToIso(br?: string | null): string | null {
  if (!br) return null;
  const clean = br.trim();
  if (/^\d{4}-\d{2}-\d{2}T/.test(clean)) return clean;
  const [datePart, timePart = "08:00"] = clean.split(" ");
  const isoDate = brDateToIso(datePart);
  if (!isoDate) return null;
  const [hh = "08", mi = "00"] = timePart.split(":");
  return `${isoDate}T${hh.padStart(2, "0")}:${mi.padStart(2, "0")}:00`;
}

export const workersApi = {
  async getBootstrap(wsId: string): Promise<WorkersBootstrapResponse> {
    const res = await AXIOS_INSTANCE.get<WorkersBootstrapResponse>(
      `/api/v1/workspaces/${wsId}/pessoas/workers/bootstrap`
    );
    return res.data;
  },

  // Equipes
  async createTeam(wsId: string, payload: Record<string, unknown>): Promise<WorkerTeam> {
    const res = await AXIOS_INSTANCE.post<WorkerTeam>(
      `/api/v1/workspaces/${wsId}/pessoas/teams`,
      payload
    );
    return res.data;
  },
  async updateTeam(
    wsId: string,
    id: string,
    payload: Record<string, unknown>
  ): Promise<WorkerTeam> {
    const res = await AXIOS_INSTANCE.put<WorkerTeam>(
      `/api/v1/workspaces/${wsId}/pessoas/teams/${id}`,
      payload
    );
    return res.data;
  },
  async deleteTeam(wsId: string, id: string): Promise<void> {
    await AXIOS_INSTANCE.delete(`/api/v1/workspaces/${wsId}/pessoas/teams/${id}`);
  },

  // Técnicos de Campo
  async createWorker(wsId: string, payload: Record<string, unknown>): Promise<FieldWorker> {
    const res = await AXIOS_INSTANCE.post<FieldWorker>(
      `/api/v1/workspaces/${wsId}/pessoas/workers`,
      payload
    );
    return res.data;
  },
  async updateWorker(
    wsId: string,
    id: string,
    payload: Record<string, unknown>
  ): Promise<FieldWorker> {
    const res = await AXIOS_INSTANCE.put<FieldWorker>(
      `/api/v1/workspaces/${wsId}/pessoas/workers/${id}`,
      payload
    );
    return res.data;
  },
  async deleteWorker(wsId: string, id: string): Promise<void> {
    await AXIOS_INSTANCE.delete(`/api/v1/workspaces/${wsId}/pessoas/workers/${id}`);
  },

  // Ponto / Presença
  async createAttendance(
    wsId: string,
    payload: Record<string, unknown>
  ): Promise<WorkerAttendance> {
    const res = await AXIOS_INSTANCE.post<WorkerAttendance>(
      `/api/v1/workspaces/${wsId}/pessoas/worker-attendances`,
      payload
    );
    return res.data;
  },
  async deleteAttendance(wsId: string, id: string): Promise<void> {
    await AXIOS_INSTANCE.delete(
      `/api/v1/workspaces/${wsId}/pessoas/worker-attendances/${id}`
    );
  },

  // Tipos de Lançamento (Faturas)
  async createInvoiceType(
    wsId: string,
    payload: Record<string, unknown>
  ): Promise<WorkerInvoiceType> {
    const res = await AXIOS_INSTANCE.post<WorkerInvoiceType>(
      `/api/v1/workspaces/${wsId}/pessoas/worker-invoice-types`,
      payload
    );
    return res.data;
  },
  async updateInvoiceType(
    wsId: string,
    id: string,
    payload: Record<string, unknown>
  ): Promise<WorkerInvoiceType> {
    const res = await AXIOS_INSTANCE.put<WorkerInvoiceType>(
      `/api/v1/workspaces/${wsId}/pessoas/worker-invoice-types/${id}`,
      payload
    );
    return res.data;
  },
  async deleteInvoiceType(wsId: string, id: string): Promise<void> {
    await AXIOS_INSTANCE.delete(
      `/api/v1/workspaces/${wsId}/pessoas/worker-invoice-types/${id}`
    );
  },

  // Faturas / Lançamentos
  async createInvoice(
    wsId: string,
    payload: Record<string, unknown>
  ): Promise<WorkerInvoice> {
    const res = await AXIOS_INSTANCE.post<WorkerInvoice>(
      `/api/v1/workspaces/${wsId}/pessoas/worker-invoices`,
      payload
    );
    return res.data;
  },
  async updateInvoice(
    wsId: string,
    id: string,
    payload: Record<string, unknown>
  ): Promise<WorkerInvoice> {
    const res = await AXIOS_INSTANCE.put<WorkerInvoice>(
      `/api/v1/workspaces/${wsId}/pessoas/worker-invoices/${id}`,
      payload
    );
    return res.data;
  },
  async deleteInvoice(wsId: string, id: string): Promise<void> {
    await AXIOS_INSTANCE.delete(
      `/api/v1/workspaces/${wsId}/pessoas/worker-invoices/${id}`
    );
  },
  async approveInvoice(
    wsId: string,
    id: string,
    approvalStatus: 1 | 2 | 3,
    approvalNote?: string | null
  ): Promise<WorkerInvoice> {
    const res = await AXIOS_INSTANCE.post<WorkerInvoice>(
      `/api/v1/workspaces/${wsId}/pessoas/worker-invoices/${id}/approve`,
      {
        approval_status: approvalStatus,
        approval_note: approvalNote ?? null,
      }
    );
    return res.data;
  },
  async payInvoice(
    wsId: string,
    id: string,
    paidStatus: 1 | -1,
    referenceCode?: string | null
  ): Promise<WorkerInvoice> {
    const res = await AXIOS_INSTANCE.post<WorkerInvoice>(
      `/api/v1/workspaces/${wsId}/pessoas/worker-invoices/${id}/pay`,
      {
        paid_status: paidStatus,
        reference_code: referenceCode ?? null,
      }
    );
    return res.data;
  },
};
