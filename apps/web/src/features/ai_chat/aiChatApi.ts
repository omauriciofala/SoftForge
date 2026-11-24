export type AiProviderType =
  | "openrouter"
  | "groq"
  | "openai"
  | "gemini"
  | "anthropic"
  | "openai_compatible";

export interface AiSettingsOverview {
  active_source: "catalog" | "user_override" | "workspace_global" | "unconfigured";
  catalog_configured?: boolean;
  active_connection_id?: string | null;
  active_connection_name?: string | null;
  effective_provider?: AiProviderType | null;
  effective_model?: string | null;
}

export interface AiMessageItem {
  id: string;
  conversation_id: string;
  workspace_id: string;
  role: "user" | "assistant" | "system";
  content: string;
  provider?: string | null;
  model?: string | null;
  prompt_tokens?: number | null;
  completion_tokens?: number | null;
  latency_ms?: number | null;
  created_at: string;
}

export interface AiConversationSummary {
  id: string;
  workspace_id: string;
  user_id: string;
  title: string;
  assistant_id?: string | null;
  provider_connection_id?: string | null;
  provider?: string | null;
  model?: string | null;
  created_at: string;
  updated_at: string;
}

export interface AiConversationDetail extends AiConversationSummary {
  messages: AiMessageItem[];
}

export interface AiSendMessageResponse {
  conversation: AiConversationSummary;
  user_message: AiMessageItem;
  assistant_message: AiMessageItem;
  active_source: "catalog" | "user_override" | "workspace_global";
  knowledge_sources: string[];
}

export interface AiAssistantOption {
  id: string;
  name: string;
  slug: string;
  description?: string | null;
  icon: string;
  system_prompt: string;
  prompt_template_id?: string | null;
  provider_connection_id?: string | null;
  model_override?: string | null;
  temperature: number;
  rag_enabled: boolean;
  is_default: boolean;
  is_active: boolean;
}

export interface AiPromptTemplateOption {
  id: string;
  name: string;
  slug: string;
  category: string;
  description?: string | null;
  content: string;
  variables_json: string[];
  is_active: boolean;
}

export interface AiCatalogModelOption {
  connection_id: string;
  connection_name: string;
  provider_slug: string;
  model_id: string;
  display_name: string;
  capabilities: string[];
  context_window?: number | null;
  is_primary_for?: string[];
}

export interface AiCatalogConnectionOverview {
  id: string;
  name: string;
  provider_slug: string;
  is_active: boolean;
}

export interface AiCatalogPublicOverview {
  models: AiCatalogModelOption[];
  connections?: AiCatalogConnectionOverview[];
  capabilities?: Array<{
    capability: string;
    is_configured: boolean;
    primary_provider_slug?: string | null;
    primary_model?: string | null;
  }>;
}

export interface AiStreamMetaEvent {
  conversation_id: string;
  assistant_id?: string | null;
  provider?: string | null;
  model?: string | null;
  active_source: "catalog" | "user_override" | "workspace_global";
  knowledge_sources?: string[];
  user_message: AiMessageItem;
}

export interface AiStreamDeltaEvent {
  text: string;
  provider?: string | null;
  model?: string | null;
}

export interface StreamAiChatParams {
  workspaceId: string;
  conversationId: string;
  content: string;
  useKnowledgeRag: boolean;
  assistantId?: string | null;
  providerConnectionId?: string | null;
  modelOverride?: string | null;
  signal?: AbortSignal;
  onMeta?: (meta: AiStreamMetaEvent) => void;
  onDelta?: (delta: AiStreamDeltaEvent) => void;
  onDone?: (done: AiSendMessageResponse) => void;
  onError?: (message: string) => void;
}

const PROMPT_VAR_PATTERN = /\{\{\s*([a-zA-Z0-9_.-]+)\s*\}\}/g;

export function extractPromptVariables(content: string): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const match of (content || "").matchAll(PROMPT_VAR_PATTERN)) {
    const key = match[1];
    if (key && !seen.has(key)) {
      seen.add(key);
      out.push(key);
    }
  }
  return out;
}

export function renderPromptTemplateLocally(
  content: string,
  variables: Record<string, string>
): string {
  return (content || "").replace(PROMPT_VAR_PATTERN, (full, rawKey: string) => {
    const val = variables[rawKey];
    return val !== undefined && val !== "" ? val : full;
  });
}

export function providerDisplayName(provider?: string | null): string {
  switch (provider) {
    case "openrouter":
      return "OpenRouter";
    case "groq":
      return "Groq";
    case "openai":
      return "OpenAI";
    case "gemini":
      return "Google Gemini";
    case "anthropic":
      return "Anthropic Claude";
    case "openai_compatible":
      return "Compatível OpenAI";
    default:
      return provider || "IA";
  }
}

function resolveApiBase(): string {
  const isProd = typeof import.meta !== "undefined" && Boolean(import.meta.env?.PROD);
  const rawBase =
    typeof import.meta !== "undefined" ? import.meta.env?.VITE_API_BASE_URL || "" : "";
  if (isProd && rawBase.startsWith("http://")) {
    return "";
  }
  return rawBase.replace(/\/$/, "");
}

function dispatchSseFrame(
  rawFrame: string,
  callbacks: Pick<StreamAiChatParams, "onMeta" | "onDelta" | "onDone" | "onError">
): void {
  const lines = rawFrame.split("\n");
  let eventName = "message";
  const dataLines: string[] = [];

  for (const line of lines) {
    if (line.startsWith("event:")) {
      eventName = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      dataLines.push(line.slice(5).trimStart());
    }
  }

  if (dataLines.length === 0) return;
  const rawData = dataLines.join("\n");
  try {
    const parsed = JSON.parse(rawData) as Record<string, unknown>;
    if (eventName === "meta") {
      callbacks.onMeta?.(parsed as unknown as AiStreamMetaEvent);
    } else if (eventName === "delta") {
      callbacks.onDelta?.(parsed as unknown as AiStreamDeltaEvent);
    } else if (eventName === "done") {
      callbacks.onDone?.(parsed as unknown as AiSendMessageResponse);
    } else if (eventName === "error") {
      const msg =
        (typeof parsed.message === "string" && parsed.message) ||
        "Erro durante geração em streaming.";
      callbacks.onError?.(msg);
    }
  } catch {
    // Ignora chunks JSON malformados parciais
  }
}

export async function streamAiChatMessage(params: StreamAiChatParams): Promise<void> {
  const apiBase = resolveApiBase();
  const token =
    typeof window !== "undefined" ? window.localStorage.getItem("softforge_access_token") : null;
  const url = `${apiBase}/api/v1/workspaces/${params.workspaceId}/ai-chat/conversations/${params.conversationId}/messages/stream`;

  const response = await fetch(url, {
    method: "POST",
    credentials: "include",
    signal: params.signal,
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({
      content: params.content,
      use_knowledge_rag: params.useKnowledgeRag,
      assistant_id: params.assistantId || null,
      provider_connection_id: params.providerConnectionId || null,
      model_override: params.modelOverride || null,
    }),
  });

  if (!response.ok) {
    let errDetail = `Falha na requisição (${response.status})`;
    try {
      const errBody = (await response.json()) as { detail?: string; message?: string };
      errDetail = errBody.detail || errBody.message || errDetail;
    } catch {
      // ignora erro ao ler JSON
    }
    throw new Error(errDetail);
  }

  if (!response.body) {
    throw new Error("Navegador não retornou ReadableStream para SSE.");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  try {
    let reading = true;
    while (reading) {
      const { value, done } = await reader.read();
      if (done) {
        reading = false;
        break;
      }
      buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");

      let boundary = buffer.indexOf("\n\n");
      while (boundary !== -1) {
        const frame = buffer.slice(0, boundary).trim();
        buffer = buffer.slice(boundary + 2);
        if (frame) {
          dispatchSseFrame(frame, params);
        }
        boundary = buffer.indexOf("\n\n");
      }
    }

    const tail = (buffer + decoder.decode()).trim();
    if (tail) {
      dispatchSseFrame(tail, params);
    }
  } finally {
    reader.releaseLock();
  }
}
