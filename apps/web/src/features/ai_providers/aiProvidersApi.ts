import { AXIOS_INSTANCE } from "@/lib/api-client";

export type ProviderSlug =
  | "openrouter"
  | "groq"
  | "openai_compatible"
  | "openai"
  | "gemini"
  | "anthropic";

export type AiCapability =
  | "chat"
  | "audio_transcription"
  | "fast_task"
  | "embeddings";

export interface AiDriverInfo {
  slug: ProviderSlug;
  label: string;
  description: string;
  default_base_url?: string | null;
  requires_base_url: boolean;
  supports_model_discovery: boolean;
  supported_capabilities: AiCapability[];
}

export interface AiProviderConnectionItem {
  id: string;
  workspace_id: string;
  name: string;
  provider_slug: ProviderSlug;
  api_key_masked: string;
  api_key_last4?: string | null;
  has_api_key: boolean;
  base_url?: string | null;
  extra_headers_json: Record<string, string>;
  is_active: boolean;
  last_tested_at?: string | null;
  last_test_status?: string | null;
  last_test_error?: string | null;
  models_count: number;
  created_at: string;
  updated_at: string;
}

export interface AiProviderConnectionPayload {
  name: string;
  provider_slug: ProviderSlug;
  api_key?: string;
  base_url?: string | null;
  extra_headers_json?: Record<string, string>;
  is_active: boolean;
}

export interface AiConnectionTestResult {
  ok: boolean;
  connection_id: string;
  provider_slug: string;
  tested_model?: string | null;
  discovered_models_count: number;
  latency_ms: number;
  message: string;
}

export interface AiProviderModelItem {
  id: string;
  workspace_id: string;
  connection_id: string;
  connection_name?: string | null;
  provider_slug?: string | null;
  model_id: string;
  display_name: string;
  capabilities_json: string[];
  context_window?: number | null;
  pricing_json: Record<string, unknown>;
  is_enabled: boolean;
  is_synced: boolean;
  created_at: string;
  updated_at: string;
}

export interface AiSyncModelsResult {
  connection_id: string;
  provider_slug: string;
  total_discovered: number;
  created_count: number;
  updated_count: number;
  models: AiProviderModelItem[];
}

export interface AiCapabilityRouteItem {
  id?: string | null;
  workspace_id: string;
  capability: AiCapability;
  primary_connection_id?: string | null;
  primary_connection_name?: string | null;
  primary_provider_slug?: string | null;
  primary_model?: string | null;
  fallback_connection_id?: string | null;
  fallback_connection_name?: string | null;
  fallback_provider_slug?: string | null;
  fallback_model?: string | null;
  config_json: Record<string, unknown>;
  is_configured: boolean;
  updated_at?: string | null;
}

export interface AiUsageLogItem {
  id: string;
  workspace_id: string;
  user_id?: string | null;
  connection_id?: string | null;
  provider_slug: string;
  model_id: string;
  capability: string;
  source_module: string;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  audio_seconds?: number | null;
  estimated_cost_usd?: number | null;
  latency_ms: number;
  status: string;
  error_message?: string | null;
  created_at: string;
}

export interface AiUsageSummary {
  total_calls: number;
  success_calls: number;
  error_calls: number;
  total_tokens: number;
  total_audio_seconds: number;
  total_estimated_cost_usd: number;
  avg_latency_ms: number;
  recent_logs: AiUsageLogItem[];
}

export interface AiCatalogModelItem {
  connection_id: string;
  connection_name: string;
  provider_slug: string;
  model_id: string;
  display_name: string;
  capabilities: string[];
  context_window?: number | null;
  is_primary_for: string[];
}

export interface AiCapabilityStatusItem {
  capability: AiCapability;
  is_configured: boolean;
  primary_connection_id?: string | null;
  primary_connection_name?: string | null;
  primary_provider_slug?: string | null;
  primary_model?: string | null;
  has_fallback: boolean;
}

export interface AiCatalogConnectionItem {
  id: string;
  name: string;
  provider_slug: string;
  is_active: boolean;
}

export interface AiCatalogResponse {
  workspace_id: string;
  capabilities: AiCapabilityStatusItem[];
  connections?: AiCatalogConnectionItem[];
  models: AiCatalogModelItem[];
}

export const aiProvidersKeys = {
  all: (wsId: string) => ["ai-providers", wsId] as const,
  drivers: (wsId: string) => ["ai-providers", wsId, "drivers"] as const,
  connections: (wsId: string) => ["ai-providers", wsId, "connections"] as const,
  models: (wsId: string) => ["ai-providers", wsId, "models"] as const,
  routes: (wsId: string) => ["ai-providers", wsId, "routes"] as const,
  usage: (wsId: string) => ["ai-providers", wsId, "usage"] as const,
  catalog: (wsId: string) => ["ai-providers", wsId, "catalog"] as const,
};

export async function listAiDrivers(wsId: string): Promise<AiDriverInfo[]> {
  const { data } = await AXIOS_INSTANCE.get<AiDriverInfo[]>(
    `/api/v1/workspaces/${wsId}/ai-providers/drivers`
  );
  return data;
}

export async function listAiConnections(wsId: string): Promise<AiProviderConnectionItem[]> {
  const { data } = await AXIOS_INSTANCE.get<AiProviderConnectionItem[]>(
    `/api/v1/workspaces/${wsId}/ai-providers/connections`
  );
  return data;
}

export async function createAiConnection(
  wsId: string,
  payload: AiProviderConnectionPayload
): Promise<AiProviderConnectionItem> {
  const { data } = await AXIOS_INSTANCE.post<AiProviderConnectionItem>(
    `/api/v1/workspaces/${wsId}/ai-providers/connections`,
    payload
  );
  return data;
}

export async function updateAiConnection(
  wsId: string,
  connectionId: string,
  payload: Partial<AiProviderConnectionPayload>
): Promise<AiProviderConnectionItem> {
  const { data } = await AXIOS_INSTANCE.patch<AiProviderConnectionItem>(
    `/api/v1/workspaces/${wsId}/ai-providers/connections/${connectionId}`,
    payload
  );
  return data;
}

export async function deleteAiConnection(wsId: string, connectionId: string): Promise<void> {
  await AXIOS_INSTANCE.delete(
    `/api/v1/workspaces/${wsId}/ai-providers/connections/${connectionId}`
  );
}

export async function testAiConnection(
  wsId: string,
  connectionId: string
): Promise<AiConnectionTestResult> {
  const { data } = await AXIOS_INSTANCE.post<AiConnectionTestResult>(
    `/api/v1/workspaces/${wsId}/ai-providers/connections/${connectionId}/test`
  );
  return data;
}

export async function syncAiConnectionModels(
  wsId: string,
  connectionId: string
): Promise<AiSyncModelsResult> {
  const { data } = await AXIOS_INSTANCE.post<AiSyncModelsResult>(
    `/api/v1/workspaces/${wsId}/ai-providers/connections/${connectionId}/sync-models`
  );
  return data;
}

export async function listAiModels(wsId: string): Promise<AiProviderModelItem[]> {
  const { data } = await AXIOS_INSTANCE.get<AiProviderModelItem[]>(
    `/api/v1/workspaces/${wsId}/ai-providers/models`
  );
  return data;
}

export async function createAiManualModel(
  wsId: string,
  payload: {
    connection_id: string;
    model_id: string;
    display_name?: string;
    capabilities_json: AiCapability[];
    is_enabled?: boolean;
  }
): Promise<AiProviderModelItem> {
  const { data } = await AXIOS_INSTANCE.post<AiProviderModelItem>(
    `/api/v1/workspaces/${wsId}/ai-providers/models`,
    payload
  );
  return data;
}

export async function updateAiModel(
  wsId: string,
  modelRecordId: string,
  payload: { is_enabled?: boolean; display_name?: string; capabilities_json?: AiCapability[] }
): Promise<AiProviderModelItem> {
  const { data } = await AXIOS_INSTANCE.patch<AiProviderModelItem>(
    `/api/v1/workspaces/${wsId}/ai-providers/models/${modelRecordId}`,
    payload
  );
  return data;
}

export async function deleteAiModel(wsId: string, modelRecordId: string): Promise<void> {
  await AXIOS_INSTANCE.delete(
    `/api/v1/workspaces/${wsId}/ai-providers/models/${modelRecordId}`
  );
}

export async function listAiCapabilityRoutes(wsId: string): Promise<AiCapabilityRouteItem[]> {
  const { data } = await AXIOS_INSTANCE.get<AiCapabilityRouteItem[]>(
    `/api/v1/workspaces/${wsId}/ai-providers/routes`
  );
  return data;
}

export async function upsertAiCapabilityRoute(
  wsId: string,
  capability: AiCapability,
  payload: {
    primary_connection_id: string | null;
    primary_model: string | null;
    fallback_connection_id: string | null;
    fallback_model: string | null;
    config_json?: Record<string, unknown>;
  }
): Promise<AiCapabilityRouteItem> {
  const { data } = await AXIOS_INSTANCE.put<AiCapabilityRouteItem>(
    `/api/v1/workspaces/${wsId}/ai-providers/routes/${capability}`,
    payload
  );
  return data;
}

export async function getAiUsageSummary(wsId: string): Promise<AiUsageSummary> {
  const { data } = await AXIOS_INSTANCE.get<AiUsageSummary>(
    `/api/v1/workspaces/${wsId}/ai-providers/usage`
  );
  return data;
}

export async function getAiCatalog(
  wsId: string,
  capability?: AiCapability
): Promise<AiCatalogResponse> {
  const { data } = await AXIOS_INSTANCE.get<AiCatalogResponse>(
    `/api/v1/workspaces/${wsId}/ai-providers/catalog`,
    capability ? { params: { capability } } : undefined
  );
  return data;
}
