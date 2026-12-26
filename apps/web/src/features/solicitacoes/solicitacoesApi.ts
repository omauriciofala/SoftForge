import { AXIOS_INSTANCE } from "@/lib/api-client";

export type SolicitationStatus = "aberta" | "em_discussao" | "convertida" | "fechada";

export interface SolicitationLabel {
  id: string;
  workspace_id: string;
  name: string;
  slug: string;
  color: string;
  created_at: string;
}

export interface SolicitationMessage {
  id: string;
  solicitation_id: string;
  author_type: "human" | "agent" | "system";
  author_name: string;
  user_id?: string | null;
  assistant_id?: string | null;
  event_type?: string | null;
  content: string;
  attachments: Array<{ code: string; filename?: string | null; url?: string | null }>;
  created_at: string;
}

export interface SolicitationLinkedTask {
  id: string;
  code: string;
  title: string;
  status: string;
  execution_mode: "express" | "full" | string;
  priority: string;
  task_type: string;
  slice_name: string;
  created_at: string;
}

export interface SolicitationItem {
  id: string;
  workspace_id: string;
  project_id: string;
  project_name?: string | null;
  project_slug?: string | null;
  project_domain?: string | null;
  sequence_number: number;
  code: string;
  title: string;
  body?: string | null;
  status: SolicitationStatus;
  attachments: Array<{ code: string; filename?: string | null; url?: string | null }>;
  created_by_id?: string | null;
  created_by_name?: string | null;
  closed_at?: string | null;
  created_at: string;
  updated_at: string;
  labels: SolicitationLabel[];
  messages_count: number;
  linked_tasks_count: number;
  linked_tasks: SolicitationLinkedTask[];
}

export interface SolicitationDetail extends SolicitationItem {
  messages: SolicitationMessage[];
}

export interface SolicitationListResponse {
  items: SolicitationItem[];
  total: number;
}

export interface SolicitationProjectOption {
  id: string;
  name: string;
  slug: string;
  domain?: string | null;
}

export const solicitacoesKeys = {
  all: (wsId: string) => ["solicitacoes", wsId] as const,
  list: (wsId: string, filters: Record<string, unknown>) =>
    ["solicitacoes", wsId, "list", filters] as const,
  detail: (wsId: string, ref: string) => ["solicitacoes", wsId, "detail", ref] as const,
  labels: (wsId: string) => ["solicitacoes", wsId, "labels"] as const,
  projects: (wsId: string) => ["solicitacoes", wsId, "projects"] as const,
  defaultProject: (wsId: string) => ["solicitacoes", wsId, "default-project"] as const,
};

export async function fetchSolicitations(
  workspaceId: string,
  params: {
    status?: string;
    project_id?: string;
    label?: string;
    search?: string;
    limit?: number;
  }
): Promise<SolicitationListResponse> {
  const { data } = await AXIOS_INSTANCE.get<SolicitationListResponse>(
    `/api/v1/workspaces/${workspaceId}/solicitations`,
    { params }
  );
  return data;
}

export async function fetchSolicitationDetail(
  workspaceId: string,
  ref: string
): Promise<SolicitationDetail> {
  const { data } = await AXIOS_INSTANCE.get<SolicitationDetail>(
    `/api/v1/workspaces/${workspaceId}/solicitations/${encodeURIComponent(ref)}`
  );
  return data;
}

export async function fetchSolicitationLabels(workspaceId: string): Promise<SolicitationLabel[]> {
  const { data } = await AXIOS_INSTANCE.get<SolicitationLabel[]>(
    `/api/v1/workspaces/${workspaceId}/solicitations/labels`
  );
  return data;
}

export async function createSolicitationLabel(
  workspaceId: string,
  payload: { name: string; color: string }
): Promise<SolicitationLabel> {
  const { data } = await AXIOS_INSTANCE.post<SolicitationLabel>(
    `/api/v1/workspaces/${workspaceId}/solicitations/labels`,
    payload
  );
  return data;
}

export async function createSolicitation(
  workspaceId: string,
  payload: {
    title: string;
    body?: string;
    project_id: string;
    label_ids?: string[];
  }
): Promise<SolicitationDetail> {
  const { data } = await AXIOS_INSTANCE.post<SolicitationDetail>(
    `/api/v1/workspaces/${workspaceId}/solicitations`,
    payload
  );
  return data;
}

export async function updateSolicitation(
  workspaceId: string,
  ref: string,
  payload: {
    title?: string;
    body?: string;
    project_id?: string;
    status?: SolicitationStatus;
    label_ids?: string[];
  }
): Promise<SolicitationDetail> {
  const { data } = await AXIOS_INSTANCE.patch<SolicitationDetail>(
    `/api/v1/workspaces/${workspaceId}/solicitations/${encodeURIComponent(ref)}`,
    payload
  );
  return data;
}

export async function postSolicitationMessage(
  workspaceId: string,
  ref: string,
  payload: { content: string }
): Promise<SolicitationMessage> {
  const { data } = await AXIOS_INSTANCE.post<SolicitationMessage>(
    `/api/v1/workspaces/${workspaceId}/solicitations/${encodeURIComponent(ref)}/messages`,
    payload
  );
  return data;
}

export async function convertSolicitationToTask(
  workspaceId: string,
  ref: string,
  payload: {
    execution_mode: "express" | "full";
    title?: string;
    instruction?: string;
    slice_name?: string;
    task_type?: string;
    priority?: string;
  }
): Promise<{ id: string; code: string; title: string; execution_mode: string }> {
  const { data } = await AXIOS_INSTANCE.post(
    `/api/v1/workspaces/${workspaceId}/solicitations/${encodeURIComponent(ref)}/convert-to-task`,
    payload
  );
  return data;
}

export async function fetchWorkspaceProjects(
  workspaceId: string
): Promise<SolicitationProjectOption[]> {
  const { data } = await AXIOS_INSTANCE.get<{ items?: SolicitationProjectOption[] }>(
    `/api/v1/workspaces/${workspaceId}/projects?limit=100`
  );
  return (data.items ?? []).sort((a, b) =>
    a.name.localeCompare(b.name, "pt-BR", { sensitivity: "base" })
  );
}

export async function fetchDefaultProjectId(workspaceId: string): Promise<string | null> {
  const { data } = await AXIOS_INSTANCE.get<{ custom_params?: Record<string, unknown> }>(
    `/api/v1/workspaces/${workspaceId}/slices/solicitacoes/settings`
  );
  const value = data.custom_params?.default_project_id;
  return typeof value === "string" && value ? value : null;
}
