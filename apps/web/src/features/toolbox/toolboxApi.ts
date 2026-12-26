import { AXIOS_INSTANCE } from "@/lib/api-client";

export type ToolboxProvider = "gmail_oauth" | "gmail_imap" | "imap";
export type ToolboxJobStatus =
  | "pending"
  | "running"
  | "paused"
  | "completed"
  | "completed_with_errors"
  | "failed"
  | "cancelled"
  | "reverted";

export interface ToolboxFolderInfo {
  id: string;
  name: string;
  role?: string | null;
  messages_total?: number | null;
}

export interface ToolboxGoogleOAuthConfig {
  server_configured: boolean;
  workspace_override_configured: boolean;
  effective_configured: boolean;
  client_id_preview?: string | null;
  has_workspace_secret?: boolean;
  is_enabled: boolean;
  redirect_uri: string;
}

export interface ToolboxOAuthSecretRevealResponse {
  client_secret: string;
}

export interface ToolboxGoogleOAuthConfigUpsert {
  client_id: string;
  client_secret?: string;
  is_enabled: boolean;
}

export interface ToolboxGoogleOAuthAuthorizeResponse {
  authorization_url: string;
  redirect_uri: string;
}

export interface ToolboxMailConnection {
  id: string;
  workspace_id: string;
  name: string;
  provider: ToolboxProvider | string;
  source_email: string;
  imap_host?: string | null;
  imap_port: number;
  imap_security: string;
  has_credentials: boolean;
  status: string;
  last_tested_at?: string | null;
  last_error?: string | null;
  folders: ToolboxFolderInfo[];
  created_at: string;
  updated_at: string;
}

export interface ToolboxImapConnectionCreate {
  name: string;
  provider: "gmail_imap" | "imap";
  source_email: string;
  password: string;
  imap_host: string;
  imap_port: number;
  imap_security: "ssl" | "starttls";
  test_on_create: boolean;
}

export interface ToolboxConnectionTestResponse {
  ok: boolean;
  message: string;
  folders: ToolboxFolderInfo[];
  estimated_messages: number;
}

export interface ToolboxTargetAccount {
  id: string;
  email_address: string;
  display_name: string;
  account_type: string;
  stalwart_account_id: string;
  is_active: boolean;
}

export interface ToolboxMailImportOptions {
  include_trash_spam: boolean;
  selected_labels?: string[] | null;
  since_date?: string | null;
  max_message_mb: number;
  create_missing_folders: boolean;
}

export interface ToolboxMailImportJob {
  id: string;
  workspace_id: string;
  connection_id?: string | null;
  target_webmail_account_id?: string | null;
  target_email: string;
  source_email: string;
  provider: string;
  status: ToolboxJobStatus | string;
  options: ToolboxMailImportOptions;
  total_discovered: number;
  processed_count: number;
  imported_count: number;
  skipped_count: number;
  failed_count: number;
  bytes_imported: number;
  progress_percent: number;
  current_folder?: string | null;
  last_error?: string | null;
  started_at?: string | null;
  finished_at?: string | null;
  heartbeat_at?: string | null;
  runs_count: number;
  created_at: string;
  updated_at: string;
}

export interface ToolboxMailImportItem {
  id: string;
  external_key: string;
  subject?: string | null;
  status: string;
  size_bytes: number;
  error_message?: string | null;
  stalwart_email_id?: string | null;
  created_at: string;
  updated_at?: string | null;
}

export interface ToolboxContaAzulCapabilities {
  import_pessoas: boolean;
  import_accounts: boolean;
  import_categories: boolean;
  import_cost_centers: boolean;
  import_payables: boolean;
  import_receivables: boolean;
  import_transfers: boolean;
  allow_import: boolean;
  allow_delta_sync: boolean;
  allow_reconcile_balances: boolean;
  allow_revert: boolean;
}

export const DEFAULT_CONTA_AZUL_CAPABILITIES: ToolboxContaAzulCapabilities = {
  import_pessoas: true,
  import_accounts: true,
  import_categories: true,
  import_cost_centers: true,
  import_payables: true,
  import_receivables: true,
  import_transfers: true,
  allow_import: true,
  allow_delta_sync: true,
  allow_reconcile_balances: true,
  allow_revert: true,
};

export function resolveContaAzulCapabilities(
  raw?: Partial<ToolboxContaAzulCapabilities> | null
): ToolboxContaAzulCapabilities {
  return {
    ...DEFAULT_CONTA_AZUL_CAPABILITIES,
    ...(raw || {}),
  };
}

export interface ToolboxContaAzulOAuthConfig {
  server_configured: boolean;
  workspace_override_configured: boolean;
  effective_configured: boolean;
  client_id?: string | null;
  client_id_preview?: string | null;
  has_workspace_secret?: boolean;
  is_enabled: boolean;
  redirect_uri: string;
  capabilities?: ToolboxContaAzulCapabilities;
  financas_entries_count?: number;
  financas_is_empty?: boolean;
}

export interface ToolboxContaAzulOAuthConfigUpsert {
  client_id: string;
  client_secret?: string;
  is_enabled: boolean;
  capabilities?: ToolboxContaAzulCapabilities;
}

export interface ToolboxContaAzulOAuthAuthorizeResponse {
  authorization_url: string;
  redirect_uri: string;
}

export interface ToolboxContaAzulManualTokenCreate {
  name: string;
  access_token: string;
  refresh_token?: string | null;
  expires_in?: number;
}

export interface ToolboxErpConnection {
  id: string;
  workspace_id: string;
  provider: string;
  name: string;
  external_company_id?: string | null;
  company_name?: string | null;
  company_document?: string | null;
  has_credentials: boolean;
  status: string;
  last_tested_at?: string | null;
  last_error?: string | null;
  created_at: string;
  updated_at: string;
}

export interface ToolboxErpConnectionTestResponse {
  ok: boolean;
  message: string;
  accounts_count: number;
}

export interface ToolboxContaAzulImportOptions {
  import_pessoas: boolean;
  import_accounts: boolean;
  import_categories: boolean;
  import_cost_centers: boolean;
  import_payables: boolean;
  import_receivables: boolean;
  import_transfers?: boolean;
  period_mode: "last_year" | "all" | "custom";
  date_from?: string | null;
  date_to?: string | null;
  status_filter: "all" | "open" | "paid";
  conflict_mode: "create_only" | "upsert_imported";
  reconcile_balances: boolean;
  import_cancelled?: boolean;
  replace_seed_catalogs?: boolean;
}

export interface ToolboxContaAzulPreviewResponse {
  counts: Record<string, number>;
  total_estimated: number;
  date_from: string;
  date_to: string;
  samples?: Record<string, Array<Record<string, unknown>>>;
  warnings?: string[];
  effective_reconcile_balances?: boolean;
}

export interface ToolboxContaAzulRevertResponse {
  job_id: string;
  status: string;
  reverted_counts: Record<string, number>;
  total_reverted: number;
  skipped_modified_count: number;
  warnings: string[];
}

export interface ToolboxErpImportJob {
  id: string;
  workspace_id: string;
  connection_id?: string | null;
  connection_name?: string | null;
  provider: string;
  status: ToolboxJobStatus | string;
  options: ToolboxContaAzulImportOptions;
  stats_by_entity: Record<string, Record<string, number>>;
  total_discovered: number;
  processed_count: number;
  created_count: number;
  updated_count: number;
  skipped_count: number;
  failed_count: number;
  progress_percent: number;
  current_stage?: string | null;
  current_page?: number;
  current_window_index?: number;
  total_windows?: number;
  current_window_label?: string | null;
  last_error?: string | null;
  started_at?: string | null;
  finished_at?: string | null;
  heartbeat_at?: string | null;
  runs_count: number;
  created_at: string;
  updated_at: string;
}

export interface ToolboxErpImportItem {
  id: string;
  entity_type: string;
  external_id: string;
  display_label?: string | null;
  local_id?: string | null;
  status: string;
  error_message?: string | null;
  created_at: string;
}

export type ToolboxErpAttachmentStatus =
  | "pending_file"
  | "linked"
  | "external_link"
  | "download_failed";

export interface ToolboxErpAttachment {
  id: string;
  workspace_id: string;
  connection_id?: string | null;
  provider: string;
  external_attachment_id: string;
  external_reference?: string | null;
  external_parcela_id: string;
  external_baixa_id?: string | null;
  source_scope: string;
  entry_id: string;
  entry_type: string;
  entry_description?: string | null;
  entry_due_date?: string | null;
  person_id?: string | null;
  filename: string;
  attachment_type?: string | null;
  content_kind: string;
  description?: string | null;
  external_url?: string | null;
  status: ToolboxErpAttachmentStatus | string;
  stored_file_id?: string | null;
  last_error?: string | null;
  linked_at?: string | null;
  created_at: string;
  updated_at: string;
}

export interface ToolboxErpAttachmentsSummary {
  total: number;
  linked: number;
  pending_file: number;
  external_link: number;
  download_failed: number;
  entries_with_pending: number;
  active_sync_job_id?: string | null;
}

export interface ToolboxErpAttachmentsListResponse {
  items: ToolboxErpAttachment[];
  total: number;
  summary: ToolboxErpAttachmentsSummary;
}

export interface ToolboxContaAzulAttachmentsUploadItem {
  filename: string;
  matched_count: number;
  stored_file_id?: string | null;
  entry_ids: string[];
}

export interface ToolboxContaAzulAttachmentsUploadResponse {
  processed_files: number;
  matched_files: number;
  linked_attachments_count: number;
  already_linked_count: number;
  unmatched_files: string[];
  errors: string[];
  matches: ToolboxContaAzulAttachmentsUploadItem[];
}

export const toolboxKeys = {
  all: (wsId: string) => ["toolbox", wsId] as const,
  oauthConfig: (wsId: string) => [...toolboxKeys.all(wsId), "oauth-config"] as const,
  connections: (wsId: string) => [...toolboxKeys.all(wsId), "connections"] as const,
  targetAccounts: (wsId: string) => [...toolboxKeys.all(wsId), "target-accounts"] as const,
  jobs: (wsId: string) => [...toolboxKeys.all(wsId), "jobs"] as const,
  jobDetail: (wsId: string, jobId: string) => [...toolboxKeys.jobs(wsId), jobId] as const,
  jobErrors: (wsId: string, jobId: string) => [...toolboxKeys.jobDetail(wsId, jobId), "errors"] as const,
  contaAzulOAuthConfig: (wsId: string) => [...toolboxKeys.all(wsId), "ca-oauth-config"] as const,
  contaAzulConnections: (wsId: string) => [...toolboxKeys.all(wsId), "ca-connections"] as const,
  contaAzulJobs: (wsId: string) => [...toolboxKeys.all(wsId), "ca-jobs"] as const,
  contaAzulJobDetail: (wsId: string, jobId: string) =>
    [...toolboxKeys.contaAzulJobs(wsId), jobId] as const,
  contaAzulJobErrors: (wsId: string, jobId: string) =>
    [...toolboxKeys.contaAzulJobDetail(wsId, jobId), "errors"] as const,
  contaAzulAttachmentsSummary: (wsId: string) =>
    [...toolboxKeys.all(wsId), "ca-attachments-summary"] as const,
  contaAzulAttachments: (wsId: string, params?: string) =>
    [...toolboxKeys.all(wsId), "ca-attachments", params || "all"] as const,
};

const toolboxBase = (wsId: string): string => `/api/v1/workspaces/${wsId}/toolbox`;

export const CONTA_AZUL_STAGE_LABEL: Record<string, string> = {
  pessoas: "Pessoas & Favorecidos",
  accounts: "Contas Financeiras",
  categories: "Categorias / Plano de Contas",
  cost_centers: "Centros de Custo",
  cleanup_seed_catalogs: "Limpeza de Cadastros Padrão",
  payables: "Contas a Pagar & Rateios",
  receivables: "Contas a Receber & Baixas",
  transfers: "Transferências entre Contas",
  reconcile_balances: "Conciliação de Saldos",
  sync_attachments: "Anexos & Comprovantes",
};

const PAGINATED_CONTA_AZUL_STAGES = new Set([
  "pessoas",
  "accounts",
  "cost_centers",
  "payables",
  "receivables",
  "transfers",
  "sync_attachments",
]);

export function formatContaAzulJobProgressContext(job: ToolboxErpImportJob): string {
  const parts: string[] = [];
  if (job.current_stage) {
    parts.push(CONTA_AZUL_STAGE_LABEL[job.current_stage] || job.current_stage);
    if (
      PAGINATED_CONTA_AZUL_STAGES.has(job.current_stage) &&
      typeof job.current_page === "number" &&
      job.current_page > 0
    ) {
      parts.push(`pág. ${job.current_page}`);
    }
    if (
      typeof job.total_windows === "number" &&
      job.total_windows > 0 &&
      job.current_window_label
    ) {
      const winNum = (job.current_window_index ?? 0) + 1;
      parts.push(`janela ${winNum}/${job.total_windows} (${job.current_window_label})`);
    }
  }
  return parts.join(" · ");
}

export function getToolboxErrorMessage(error: unknown, fallback: string): string {
  const err = error as {
    response?: { status?: number; data?: { detail?: unknown; message?: unknown } };
    message?: unknown;
  };
  const status = err?.response?.status;
  if (status === 403) {
    return "Acesso restrito a administradores do workspace. Solicite permissão de Administrador para gerenciar migrações no ToolBox.";
  }
  const detail = err?.response?.data?.detail;
  if (typeof detail === "string" && detail.trim()) return detail.trim();
  const message = err?.response?.data?.message;
  if (typeof message === "string" && message.trim()) return message.trim();
  return fallback;
}

export const toolboxApi = {
  async getGoogleOAuthConfig(wsId: string): Promise<ToolboxGoogleOAuthConfig> {
    const res = await AXIOS_INSTANCE.get<ToolboxGoogleOAuthConfig>(
      `${toolboxBase(wsId)}/oauth/google/config`
    );
    return res.data;
  },

  async updateGoogleOAuthConfig(
    wsId: string,
    payload: ToolboxGoogleOAuthConfigUpsert
  ): Promise<ToolboxGoogleOAuthConfig> {
    const res = await AXIOS_INSTANCE.put<ToolboxGoogleOAuthConfig>(
      `${toolboxBase(wsId)}/oauth/google/config`,
      payload
    );
    return res.data;
  },

  async revealGoogleOAuthSecret(wsId: string): Promise<ToolboxOAuthSecretRevealResponse> {
    const res = await AXIOS_INSTANCE.post<ToolboxOAuthSecretRevealResponse>(
      `${toolboxBase(wsId)}/oauth/google/secret/reveal`
    );
    return res.data;
  },

  async authorizeGoogleOAuth(
    wsId: string,
    payload: { connection_name?: string; return_path?: string }
  ): Promise<ToolboxGoogleOAuthAuthorizeResponse> {
    const res = await AXIOS_INSTANCE.post<ToolboxGoogleOAuthAuthorizeResponse>(
      `${toolboxBase(wsId)}/oauth/google/authorize`,
      payload
    );
    return res.data;
  },

  async listConnections(wsId: string): Promise<ToolboxMailConnection[]> {
    const res = await AXIOS_INSTANCE.get<ToolboxMailConnection[]>(
      `${toolboxBase(wsId)}/connections`
    );
    return res.data;
  },

  async createImapConnection(
    wsId: string,
    payload: ToolboxImapConnectionCreate
  ): Promise<ToolboxMailConnection> {
    const res = await AXIOS_INSTANCE.post<ToolboxMailConnection>(
      `${toolboxBase(wsId)}/connections/imap`,
      payload
    );
    return res.data;
  },

  async deleteConnection(wsId: string, connectionId: string): Promise<void> {
    await AXIOS_INSTANCE.delete(`${toolboxBase(wsId)}/connections/${connectionId}`);
  },

  async testConnection(
    wsId: string,
    connectionId: string
  ): Promise<ToolboxConnectionTestResponse> {
    const res = await AXIOS_INSTANCE.post<ToolboxConnectionTestResponse>(
      `${toolboxBase(wsId)}/connections/${connectionId}/test`
    );
    return res.data;
  },

  async listTargetAccounts(wsId: string): Promise<ToolboxTargetAccount[]> {
    const res = await AXIOS_INSTANCE.get<ToolboxTargetAccount[]>(
      `${toolboxBase(wsId)}/target-accounts`
    );
    return res.data;
  },

  async listJobs(wsId: string): Promise<ToolboxMailImportJob[]> {
    const res = await AXIOS_INSTANCE.get<ToolboxMailImportJob[]>(
      `${toolboxBase(wsId)}/jobs`
    );
    return res.data;
  },

  async getJob(wsId: string, jobId: string): Promise<ToolboxMailImportJob> {
    const res = await AXIOS_INSTANCE.get<ToolboxMailImportJob>(
      `${toolboxBase(wsId)}/jobs/${jobId}`
    );
    return res.data;
  },

  async listJobErrors(
    wsId: string,
    jobId: string,
    limit?: number
  ): Promise<ToolboxMailImportItem[]> {
    const qs = typeof limit === "number" ? `?limit=${limit}` : "";
    const res = await AXIOS_INSTANCE.get<ToolboxMailImportItem[]>(
      `${toolboxBase(wsId)}/jobs/${jobId}/errors${qs}`
    );
    return res.data;
  },

  async createJob(
    wsId: string,
    payload: {
      connection_id: string;
      target_webmail_account_id: string;
      options: ToolboxMailImportOptions;
    }
  ): Promise<ToolboxMailImportJob> {
    const res = await AXIOS_INSTANCE.post<ToolboxMailImportJob>(
      `${toolboxBase(wsId)}/jobs`,
      payload
    );
    return res.data;
  },

  async pauseJob(wsId: string, jobId: string): Promise<ToolboxMailImportJob> {
    const res = await AXIOS_INSTANCE.post<ToolboxMailImportJob>(
      `${toolboxBase(wsId)}/jobs/${jobId}/pause`
    );
    return res.data;
  },

  async resumeJob(wsId: string, jobId: string): Promise<ToolboxMailImportJob> {
    const res = await AXIOS_INSTANCE.post<ToolboxMailImportJob>(
      `${toolboxBase(wsId)}/jobs/${jobId}/resume`
    );
    return res.data;
  },

  async cancelJob(wsId: string, jobId: string): Promise<ToolboxMailImportJob> {
    const res = await AXIOS_INSTANCE.post<ToolboxMailImportJob>(
      `${toolboxBase(wsId)}/jobs/${jobId}/cancel`
    );
    return res.data;
  },

  async deltaSyncJob(wsId: string, jobId: string): Promise<ToolboxMailImportJob> {
    const res = await AXIOS_INSTANCE.post<ToolboxMailImportJob>(
      `${toolboxBase(wsId)}/jobs/${jobId}/delta`
    );
    return res.data;
  },

  async getContaAzulOAuthConfig(wsId: string): Promise<ToolboxContaAzulOAuthConfig> {
    const res = await AXIOS_INSTANCE.get<ToolboxContaAzulOAuthConfig>(
      `${toolboxBase(wsId)}/oauth/conta-azul/config`
    );
    return res.data;
  },

  async updateContaAzulOAuthConfig(
    wsId: string,
    payload: ToolboxContaAzulOAuthConfigUpsert
  ): Promise<ToolboxContaAzulOAuthConfig> {
    const res = await AXIOS_INSTANCE.put<ToolboxContaAzulOAuthConfig>(
      `${toolboxBase(wsId)}/oauth/conta-azul/config`,
      payload
    );
    return res.data;
  },

  async revealContaAzulOAuthSecret(wsId: string): Promise<ToolboxOAuthSecretRevealResponse> {
    const res = await AXIOS_INSTANCE.post<ToolboxOAuthSecretRevealResponse>(
      `${toolboxBase(wsId)}/oauth/conta-azul/secret/reveal`
    );
    return res.data;
  },

  async authorizeContaAzulOAuth(
    wsId: string,
    payload: { connection_name?: string; return_path?: string; reconnect_connection_id?: string }
  ): Promise<ToolboxContaAzulOAuthAuthorizeResponse> {
    const res = await AXIOS_INSTANCE.post<ToolboxContaAzulOAuthAuthorizeResponse>(
      `${toolboxBase(wsId)}/oauth/conta-azul/authorize`,
      {
        ...payload,
        return_path: payload?.return_path || "/tools/conexoes/conta-azul",
      }
    );
    return res.data;
  },

  async createContaAzulManualTokenConnection(
    wsId: string,
    payload: ToolboxContaAzulManualTokenCreate
  ): Promise<ToolboxErpConnection> {
    const res = await AXIOS_INSTANCE.post<ToolboxErpConnection>(
      `${toolboxBase(wsId)}/conta-azul/connections/manual-token`,
      payload
    );
    return res.data;
  },

  async listContaAzulConnections(wsId: string): Promise<ToolboxErpConnection[]> {
    const res = await AXIOS_INSTANCE.get<ToolboxErpConnection[]>(
      `${toolboxBase(wsId)}/conta-azul/connections`
    );
    return res.data;
  },

  async testContaAzulConnection(
    wsId: string,
    connectionId: string
  ): Promise<ToolboxErpConnectionTestResponse> {
    const res = await AXIOS_INSTANCE.post<ToolboxErpConnectionTestResponse>(
      `${toolboxBase(wsId)}/conta-azul/connections/${connectionId}/test`
    );
    return res.data;
  },

  async deleteContaAzulConnection(wsId: string, connectionId: string): Promise<void> {
    await AXIOS_INSTANCE.delete(
      `${toolboxBase(wsId)}/conta-azul/connections/${connectionId}`
    );
  },

  async previewContaAzulImport(
    wsId: string,
    connectionId: string,
    options: ToolboxContaAzulImportOptions
  ): Promise<ToolboxContaAzulPreviewResponse> {
    const res = await AXIOS_INSTANCE.post<ToolboxContaAzulPreviewResponse>(
      `${toolboxBase(wsId)}/conta-azul/connections/${connectionId}/preview`,
      { options }
    );
    return res.data;
  },

  async listContaAzulJobs(wsId: string): Promise<ToolboxErpImportJob[]> {
    const res = await AXIOS_INSTANCE.get<ToolboxErpImportJob[]>(
      `${toolboxBase(wsId)}/conta-azul/jobs`
    );
    return res.data;
  },

  async getContaAzulJob(wsId: string, jobId: string): Promise<ToolboxErpImportJob> {
    const res = await AXIOS_INSTANCE.get<ToolboxErpImportJob>(
      `${toolboxBase(wsId)}/conta-azul/jobs/${jobId}`
    );
    return res.data;
  },

  async listContaAzulJobErrors(wsId: string, jobId: string): Promise<ToolboxErpImportItem[]> {
    const res = await AXIOS_INSTANCE.get<ToolboxErpImportItem[]>(
      `${toolboxBase(wsId)}/conta-azul/jobs/${jobId}/errors`
    );
    return res.data;
  },

  async createContaAzulJob(
    wsId: string,
    payload: { connection_id: string; options: ToolboxContaAzulImportOptions }
  ): Promise<ToolboxErpImportJob> {
    const res = await AXIOS_INSTANCE.post<ToolboxErpImportJob>(
      `${toolboxBase(wsId)}/conta-azul/jobs`,
      payload
    );
    return res.data;
  },

  async pauseContaAzulJob(wsId: string, jobId: string): Promise<ToolboxErpImportJob> {
    const res = await AXIOS_INSTANCE.post<ToolboxErpImportJob>(
      `${toolboxBase(wsId)}/conta-azul/jobs/${jobId}/pause`
    );
    return res.data;
  },

  async resumeContaAzulJob(wsId: string, jobId: string): Promise<ToolboxErpImportJob> {
    const res = await AXIOS_INSTANCE.post<ToolboxErpImportJob>(
      `${toolboxBase(wsId)}/conta-azul/jobs/${jobId}/resume`
    );
    return res.data;
  },

  async cancelContaAzulJob(wsId: string, jobId: string): Promise<ToolboxErpImportJob> {
    const res = await AXIOS_INSTANCE.post<ToolboxErpImportJob>(
      `${toolboxBase(wsId)}/conta-azul/jobs/${jobId}/cancel`
    );
    return res.data;
  },

  async deltaSyncContaAzulJob(wsId: string, jobId: string): Promise<ToolboxErpImportJob> {
    const res = await AXIOS_INSTANCE.post<ToolboxErpImportJob>(
      `${toolboxBase(wsId)}/conta-azul/jobs/${jobId}/delta`
    );
    return res.data;
  },

  async revertContaAzulJob(wsId: string, jobId: string): Promise<ToolboxContaAzulRevertResponse> {
    const res = await AXIOS_INSTANCE.post<ToolboxContaAzulRevertResponse>(
      `${toolboxBase(wsId)}/conta-azul/jobs/${jobId}/revert`
    );
    return res.data;
  },

  async getContaAzulAttachmentsSummary(wsId: string): Promise<ToolboxErpAttachmentsSummary> {
    const res = await AXIOS_INSTANCE.get<ToolboxErpAttachmentsSummary>(
      `${toolboxBase(wsId)}/conta-azul/attachments/summary`
    );
    return res.data;
  },

  async listContaAzulAttachments(
    wsId: string,
    params?: { status?: string; q?: string; limit?: number; offset?: number }
  ): Promise<ToolboxErpAttachmentsListResponse> {
    const res = await AXIOS_INSTANCE.get<ToolboxErpAttachmentsListResponse>(
      `${toolboxBase(wsId)}/conta-azul/attachments`,
      { params }
    );
    return res.data;
  },

  async syncContaAzulAttachments(
    wsId: string,
    payload: { connection_id: string; date_from?: string; date_to?: string }
  ): Promise<ToolboxErpImportJob> {
    const res = await AXIOS_INSTANCE.post<ToolboxErpImportJob>(
      `${toolboxBase(wsId)}/conta-azul/attachments/sync`,
      payload
    );
    return res.data;
  },

  async uploadContaAzulAttachmentsArchive(
    wsId: string,
    files: File[]
  ): Promise<ToolboxContaAzulAttachmentsUploadResponse> {
    const formData = new FormData();
    for (const file of files) {
      formData.append("files", file);
    }
    const res = await AXIOS_INSTANCE.post<ToolboxContaAzulAttachmentsUploadResponse>(
      `${toolboxBase(wsId)}/conta-azul/attachments/upload-archive`,
      formData
    );
    return res.data;
  },

  async uploadSingleContaAzulAttachment(
    wsId: string,
    attachmentId: string,
    file: File
  ): Promise<ToolboxErpAttachment> {
    const formData = new FormData();
    formData.append("file", file);
    const res = await AXIOS_INSTANCE.post<ToolboxErpAttachment>(
      `${toolboxBase(wsId)}/conta-azul/attachments/${attachmentId}/upload`,
      formData
    );
    return res.data;
  },
};

export function formatBytesCompact(bytes: number): string {
  if (!bytes || bytes <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  let val = bytes;
  let idx = 0;
  while (val >= 1024 && idx < units.length - 1) {
    val /= 1024;
    idx += 1;
  }
  return `${val >= 10 || idx === 0 ? val.toFixed(0) : val.toFixed(1)} ${units[idx]}`;
}

export function formatProviderLabel(provider: string): string {
  switch (provider) {
    case "gmail_oauth":
      return "Google OAuth 2.0";
    case "gmail_imap":
      return "Gmail / Workspace IMAP";
    case "imap":
      return "IMAP Padrão";
    case "conta_azul":
      return "Conta Azul (API v2)";
    default:
      return provider;
  }
}
