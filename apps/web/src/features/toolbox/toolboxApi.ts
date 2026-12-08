import { AXIOS_INSTANCE } from "@/lib/api-client";

export type ToolboxProvider = "gmail_oauth" | "gmail_imap" | "imap";
export type ToolboxJobStatus =
  | "pending"
  | "running"
  | "paused"
  | "completed"
  | "completed_with_errors"
  | "failed"
  | "cancelled";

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
  is_enabled: boolean;
  redirect_uri: string;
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
}

export const toolboxKeys = {
  all: (wsId: string) => ["toolbox", wsId] as const,
  oauthConfig: (wsId: string) => [...toolboxKeys.all(wsId), "oauth-config"] as const,
  connections: (wsId: string) => [...toolboxKeys.all(wsId), "connections"] as const,
  targetAccounts: (wsId: string) => [...toolboxKeys.all(wsId), "target-accounts"] as const,
  jobs: (wsId: string) => [...toolboxKeys.all(wsId), "jobs"] as const,
  jobDetail: (wsId: string, jobId: string) => [...toolboxKeys.jobs(wsId), jobId] as const,
  jobErrors: (wsId: string, jobId: string) => [...toolboxKeys.jobDetail(wsId, jobId), "errors"] as const,
};

export const toolboxApi = {
  async getGoogleOAuthConfig(wsId: string): Promise<ToolboxGoogleOAuthConfig> {
    const res = await AXIOS_INSTANCE.get<ToolboxGoogleOAuthConfig>(
      `/workspaces/${wsId}/toolbox/oauth/google/config`
    );
    return res.data;
  },

  async updateGoogleOAuthConfig(
    wsId: string,
    payload: ToolboxGoogleOAuthConfigUpsert
  ): Promise<ToolboxGoogleOAuthConfig> {
    const res = await AXIOS_INSTANCE.put<ToolboxGoogleOAuthConfig>(
      `/workspaces/${wsId}/toolbox/oauth/google/config`,
      payload
    );
    return res.data;
  },

  async authorizeGoogleOAuth(
    wsId: string,
    payload: { connection_name?: string; return_path?: string }
  ): Promise<ToolboxGoogleOAuthAuthorizeResponse> {
    const res = await AXIOS_INSTANCE.post<ToolboxGoogleOAuthAuthorizeResponse>(
      `/workspaces/${wsId}/toolbox/oauth/google/authorize`,
      payload
    );
    return res.data;
  },

  async listConnections(wsId: string): Promise<ToolboxMailConnection[]> {
    const res = await AXIOS_INSTANCE.get<ToolboxMailConnection[]>(
      `/workspaces/${wsId}/toolbox/connections`
    );
    return res.data;
  },

  async createImapConnection(
    wsId: string,
    payload: ToolboxImapConnectionCreate
  ): Promise<ToolboxMailConnection> {
    const res = await AXIOS_INSTANCE.post<ToolboxMailConnection>(
      `/workspaces/${wsId}/toolbox/connections/imap`,
      payload
    );
    return res.data;
  },

  async deleteConnection(wsId: string, connectionId: string): Promise<void> {
    await AXIOS_INSTANCE.delete(`/workspaces/${wsId}/toolbox/connections/${connectionId}`);
  },

  async testConnection(
    wsId: string,
    connectionId: string
  ): Promise<ToolboxConnectionTestResponse> {
    const res = await AXIOS_INSTANCE.post<ToolboxConnectionTestResponse>(
      `/workspaces/${wsId}/toolbox/connections/${connectionId}/test`
    );
    return res.data;
  },

  async listTargetAccounts(wsId: string): Promise<ToolboxTargetAccount[]> {
    const res = await AXIOS_INSTANCE.get<ToolboxTargetAccount[]>(
      `/workspaces/${wsId}/toolbox/target-accounts`
    );
    return res.data;
  },

  async listJobs(wsId: string): Promise<ToolboxMailImportJob[]> {
    const res = await AXIOS_INSTANCE.get<ToolboxMailImportJob[]>(
      `/workspaces/${wsId}/toolbox/jobs`
    );
    return res.data;
  },

  async getJob(wsId: string, jobId: string): Promise<ToolboxMailImportJob> {
    const res = await AXIOS_INSTANCE.get<ToolboxMailImportJob>(
      `/workspaces/${wsId}/toolbox/jobs/${jobId}`
    );
    return res.data;
  },

  async listJobErrors(wsId: string, jobId: string): Promise<ToolboxMailImportItem[]> {
    const res = await AXIOS_INSTANCE.get<ToolboxMailImportItem[]>(
      `/workspaces/${wsId}/toolbox/jobs/${jobId}/errors`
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
      `/workspaces/${wsId}/toolbox/jobs`,
      payload
    );
    return res.data;
  },

  async pauseJob(wsId: string, jobId: string): Promise<ToolboxMailImportJob> {
    const res = await AXIOS_INSTANCE.post<ToolboxMailImportJob>(
      `/workspaces/${wsId}/toolbox/jobs/${jobId}/pause`
    );
    return res.data;
  },

  async resumeJob(wsId: string, jobId: string): Promise<ToolboxMailImportJob> {
    const res = await AXIOS_INSTANCE.post<ToolboxMailImportJob>(
      `/workspaces/${wsId}/toolbox/jobs/${jobId}/resume`
    );
    return res.data;
  },

  async cancelJob(wsId: string, jobId: string): Promise<ToolboxMailImportJob> {
    const res = await AXIOS_INSTANCE.post<ToolboxMailImportJob>(
      `/workspaces/${wsId}/toolbox/jobs/${jobId}/cancel`
    );
    return res.data;
  },

  async deltaSyncJob(wsId: string, jobId: string): Promise<ToolboxMailImportJob> {
    const res = await AXIOS_INSTANCE.post<ToolboxMailImportJob>(
      `/workspaces/${wsId}/toolbox/jobs/${jobId}/delta`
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
    default:
      return provider;
  }
}
