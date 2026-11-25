import { AXIOS_INSTANCE } from "@/lib/api-client";

export type AiAssistantScope = "ai_chat" | "dev_tasks";

export interface AiAssistantItem {
  id: string;
  workspace_id: string;
  name: string;
  slug: string;
  description?: string | null;
  icon: string;
  system_prompt: string;
  prompt_template_id?: string | null;
  provider_connection_id?: string | null;
  model_override?: string | null;
  interaction_scopes?: string[];
  temperature: number;
  max_tokens?: number | null;
  rag_enabled: boolean;
  is_default: boolean;
  is_active: boolean;
  created_by_user_id?: string | null;
  created_at: string;
  updated_at: string;
}

export interface AiAssistantPayload {
  name: string;
  description?: string | null;
  icon?: string;
  system_prompt: string;
  prompt_template_id?: string | null;
  provider_connection_id: string;
  model_override: string;
  interaction_scopes: AiAssistantScope[];
  temperature: number;
  max_tokens?: number | null;
  rag_enabled: boolean;
  is_default: boolean;
  is_active: boolean;
}

export const aiAssistantsKeys = {
  all: (wsId: string) => ["ai-assistants", wsId] as const,
};

export async function listAiAssistants(
  wsId: string,
  activeOnly = false,
  scope?: AiAssistantScope
): Promise<AiAssistantItem[]> {
  const params: Record<string, string | boolean> = {};
  if (activeOnly) params.active_only = true;
  if (scope) params.scope = scope;
  const { data } = await AXIOS_INSTANCE.get<AiAssistantItem[]>(
    `/api/v1/workspaces/${wsId}/ai-assistants`,
    { params: Object.keys(params).length > 0 ? params : undefined }
  );
  return data;
}

export async function createAiAssistant(
  wsId: string,
  payload: AiAssistantPayload
): Promise<AiAssistantItem> {
  const { data } = await AXIOS_INSTANCE.post<AiAssistantItem>(
    `/api/v1/workspaces/${wsId}/ai-assistants`,
    payload
  );
  return data;
}

export async function updateAiAssistant(
  wsId: string,
  assistantId: string,
  payload: Partial<AiAssistantPayload>
): Promise<AiAssistantItem> {
  const { data } = await AXIOS_INSTANCE.patch<AiAssistantItem>(
    `/api/v1/workspaces/${wsId}/ai-assistants/${assistantId}`,
    payload
  );
  return data;
}

export async function deleteAiAssistant(wsId: string, assistantId: string): Promise<void> {
  await AXIOS_INSTANCE.delete(
    `/api/v1/workspaces/${wsId}/ai-assistants/${assistantId}`
  );
}
