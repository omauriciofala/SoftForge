import { AXIOS_INSTANCE } from "@/lib/api-client";

export interface AiPromptTemplateItem {
  id: string;
  workspace_id: string;
  name: string;
  slug: string;
  category: string;
  description?: string | null;
  content: string;
  variables_json: string[];
  tags_json: string[];
  version: number;
  is_active: boolean;
  created_by_user_id?: string | null;
  created_at: string;
  updated_at: string;
}

export interface AiPromptTemplatePayload {
  name: string;
  category: string;
  description?: string | null;
  content: string;
  tags_json?: string[];
  is_active: boolean;
}

export const aiPromptsKeys = {
  all: (wsId: string) => ["ai-prompts", wsId] as const,
};

export async function listAiPrompts(
  wsId: string,
  category?: string,
  activeOnly = false
): Promise<AiPromptTemplateItem[]> {
  const params: Record<string, unknown> = {};
  if (category) params.category = category;
  if (activeOnly) params.active_only = true;
  const { data } = await AXIOS_INSTANCE.get<AiPromptTemplateItem[]>(
    `/api/v1/workspaces/${wsId}/ai-prompts`,
    { params }
  );
  return data;
}

export async function createAiPrompt(
  wsId: string,
  payload: AiPromptTemplatePayload
): Promise<AiPromptTemplateItem> {
  const { data } = await AXIOS_INSTANCE.post<AiPromptTemplateItem>(
    `/api/v1/workspaces/${wsId}/ai-prompts`,
    payload
  );
  return data;
}

export async function updateAiPrompt(
  wsId: string,
  templateId: string,
  payload: Partial<AiPromptTemplatePayload>
): Promise<AiPromptTemplateItem> {
  const { data } = await AXIOS_INSTANCE.patch<AiPromptTemplateItem>(
    `/api/v1/workspaces/${wsId}/ai-prompts/${templateId}`,
    payload
  );
  return data;
}

export async function deleteAiPrompt(wsId: string, templateId: string): Promise<void> {
  await AXIOS_INSTANCE.delete(`/api/v1/workspaces/${wsId}/ai-prompts/${templateId}`);
}

export async function renderAiPrompt(
  wsId: string,
  templateId: string,
  variables: Record<string, string>
): Promise<{ template_id: string; rendered_content: string; missing_variables: string[] }> {
  const { data } = await AXIOS_INSTANCE.post<{
    template_id: string;
    rendered_content: string;
    missing_variables: string[];
  }>(`/api/v1/workspaces/${wsId}/ai-prompts/${templateId}/render`, { variables });
  return data;
}
