import { AXIOS_INSTANCE } from "@/lib/api-client";
import type { DevTask } from "./DevTasksView";
import type {
  DevTaskCurationMetrics,
  DevTaskSelfEvaluation,
  InterviewConversationDetail,
  InterviewConversationSummary,
  InterviewDraftPlanPayload,
  InterviewMessageItem,
} from "./interviewUtils";

export interface CompileInterviewResponse {
  task: DevTask;
  compiled_markdown: string;
  conversation_id?: string | null;
  messages_used: number;
  used_llm: boolean;
  provider?: string | null;
  model?: string | null;
  curation: DevTaskCurationMetrics;
  self_evaluation: DevTaskSelfEvaluation;
}

export interface StreamInterviewMessageDone {
  conversation: InterviewConversationSummary;
  user_message: InterviewMessageItem;
  assistant_message: InterviewMessageItem;
  active_source: string;
  knowledge_sources: string[];
}

export interface StreamInterviewMessageParams {
  workspaceId: string;
  conversationId: string;
  content: string;
  assistantId?: string | null;
  signal?: AbortSignal;
  onUserMessage?: (msg: InterviewMessageItem) => void;
  onDelta?: (deltaText: string) => void;
  onDone?: (done: StreamInterviewMessageDone) => void;
  onError?: (message: string) => void;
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

function dispatchInterviewSseFrame(
  rawFrame: string,
  callbacks: Pick<
    StreamInterviewMessageParams,
    "onUserMessage" | "onDelta" | "onDone" | "onError"
  >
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
  try {
    const parsed = JSON.parse(dataLines.join("\n")) as Record<string, unknown>;
    if (eventName === "meta" && parsed.user_message) {
      callbacks.onUserMessage?.(parsed.user_message as InterviewMessageItem);
    } else if (eventName === "delta" && typeof parsed.text === "string") {
      callbacks.onDelta?.(parsed.text);
    } else if (eventName === "done") {
      callbacks.onDone?.(parsed as unknown as StreamInterviewMessageDone);
    } else if (eventName === "error") {
      const msg =
        (typeof parsed.message === "string" && parsed.message) ||
        "Erro durante geração em streaming.";
      callbacks.onError?.(msg);
    }
  } catch {
    // Ignora chunks JSON parciais
  }
}

export async function listTaskInterviewConversations(
  workspaceId: string,
  taskId: string
): Promise<InterviewConversationSummary[]> {
  const res = await AXIOS_INSTANCE.get<InterviewConversationSummary[]>(
    `/api/v1/workspaces/${workspaceId}/ai-chat/conversations`,
    { params: { dev_task_id: taskId } }
  );
  return Array.isArray(res.data) ? res.data : [];
}

export async function getTaskInterviewConversation(
  workspaceId: string,
  conversationId: string
): Promise<InterviewConversationDetail> {
  const res = await AXIOS_INSTANCE.get<InterviewConversationDetail>(
    `/api/v1/workspaces/${workspaceId}/ai-chat/conversations/${conversationId}`
  );
  return res.data;
}

export async function createTaskInterviewConversation(
  workspaceId: string,
  taskId: string,
  title?: string,
  assistantId?: string | null
): Promise<InterviewConversationDetail> {
  const res = await AXIOS_INSTANCE.post<InterviewConversationDetail>(
    `/api/v1/workspaces/${workspaceId}/ai-chat/conversations`,
    {
      title: title || "Nova Conversa",
      dev_task_id: taskId,
      ...(assistantId ? { assistant_id: assistantId } : {}),
    }
  );
  return res.data;
}

export async function streamTaskInterviewMessage(
  params: StreamInterviewMessageParams
): Promise<void> {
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
      use_knowledge_rag: true,
      ...(params.assistantId ? { assistant_id: params.assistantId } : {}),
    }),
  });

  if (!response.ok) {
    let errDetail = `Falha na requisição (${response.status})`;
    try {
      const errBody = (await response.json()) as { detail?: string; message?: string };
      errDetail = errBody.detail || errBody.message || errDetail;
    } catch {
      // ignora erro ao ler corpo
    }
    throw new Error(errDetail);
  }

  if (!response.body) {
    const syncRes = await AXIOS_INSTANCE.post<StreamInterviewMessageDone>(
      `/api/v1/workspaces/${params.workspaceId}/ai-chat/conversations/${params.conversationId}/messages`,
      {
        content: params.content,
        use_knowledge_rag: true,
        ...(params.assistantId ? { assistant_id: params.assistantId } : {}),
      }
    );
    params.onDone?.(syncRes.data);
    return;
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
          dispatchInterviewSseFrame(frame, params);
        }
        boundary = buffer.indexOf("\n\n");
      }
    }
    const tail = (buffer + decoder.decode()).trim();
    if (tail) {
      dispatchInterviewSseFrame(tail, params);
    }
  } finally {
    reader.releaseLock();
  }
}

export async function compileTaskInterview(
  workspaceId: string,
  taskId: string,
  payload: {
    conversation_id?: string | null;
    terminal_session_id?: string | null;
    additional_notes?: string | null;
    use_ai?: boolean;
    save?: boolean;
  }
): Promise<CompileInterviewResponse> {
  const res = await AXIOS_INSTANCE.post<CompileInterviewResponse>(
    `/api/v1/workspaces/${workspaceId}/dev-tasks/${taskId}/interview/compile`,
    payload
  );
  return res.data;
}

export type InterviewTerminalAgentProfile =
  | "agy"
  | "claude"
  | "codex"
  | "opencode"
  | "hermes";

export interface StartInterviewTerminalResponse {
  task: DevTask;
  session_id: string;
  agent_profile: InterviewTerminalAgentProfile;
  cwd: string;
  prompt_preview: string;
}

export interface ResumeTaskConversationResponse {
  task: DevTask;
  session_id: string;
  agent_profile: InterviewTerminalAgentProfile;
  agent_conversation_id: string;
  cwd: string;
  prompt_preview: string;
}

export async function startTaskInterviewStage(
  workspaceId: string,
  taskId: string
): Promise<DevTask> {
  const res = await AXIOS_INSTANCE.post<DevTask>(
    `/api/v1/workspaces/${workspaceId}/dev-tasks/${taskId}/interview`
  );
  return res.data;
}

export async function startTaskInterviewTerminal(
  workspaceId: string,
  taskId: string,
  payload: {
    agent_profile: InterviewTerminalAgentProfile;
    cols?: number;
    rows?: number;
    resume_conversation?: boolean;
    persistent?: boolean;
    cwd?: string;
    send_initial_prompt?: boolean;
  }
): Promise<StartInterviewTerminalResponse> {
  const res = await AXIOS_INSTANCE.post<StartInterviewTerminalResponse>(
    `/api/v1/workspaces/${workspaceId}/dev-tasks/${taskId}/interview/terminal`,
    payload
  );
  return res.data;
}

export async function resumeTaskConversation(
  workspaceId: string,
  taskId: string,
  payload?: {
    agent_profile?: InterviewTerminalAgentProfile;
    cwd?: string;
    skip_permissions?: boolean;
    extra_instruction?: string | null;
    cols?: number;
    rows?: number;
  }
): Promise<ResumeTaskConversationResponse> {
  const res = await AXIOS_INSTANCE.post<ResumeTaskConversationResponse>(
    `/api/v1/workspaces/${workspaceId}/dev-tasks/${taskId}/resume-conversation`,
    payload || {}
  );
  return res.data;
}

export async function closeInterviewTerminalSession(
  workspaceId: string,
  sessionId: string
): Promise<void> {
  await AXIOS_INSTANCE.delete(
    `/api/v1/workspaces/${workspaceId}/terminal/sessions/${sessionId}`
  );
}

export async function getDevTaskById(
  workspaceId: string,
  taskId: string
): Promise<DevTask> {
  const res = await AXIOS_INSTANCE.get<DevTask>(
    `/api/v1/workspaces/${workspaceId}/dev-tasks/${taskId}`
  );
  return res.data;
}

export async function updateTaskCompilation(
  workspaceId: string,
  taskId: string,
  interviewSummary: string
): Promise<DevTask> {
  const res = await AXIOS_INSTANCE.patch<DevTask>(
    `/api/v1/workspaces/${workspaceId}/dev-tasks/${taskId}`,
    { interview_summary: interviewSummary }
  );
  return res.data;
}

export async function draftPlanFromCompilation(
  workspaceId: string,
  taskId: string,
  payload: { interview_summary?: string | null; use_ai?: boolean }
): Promise<InterviewDraftPlanPayload> {
  const res = await AXIOS_INSTANCE.post<InterviewDraftPlanPayload>(
    `/api/v1/workspaces/${workspaceId}/dev-tasks/${taskId}/interview/draft-plan`,
    payload
  );
  return res.data;
}

export async function selfEvaluateTask(
  workspaceId: string,
  taskId: string,
  payload: {
    interview_summary?: string | null;
    plan_markdown?: string | null;
    target_files?: string[] | null;
    acceptance_criteria?: string[] | null;
    verification_command?: string | null;
    execution_prompt?: string | null;
    persist?: boolean;
  }
): Promise<DevTaskSelfEvaluation> {
  const res = await AXIOS_INSTANCE.post<DevTaskSelfEvaluation>(
    `/api/v1/workspaces/${workspaceId}/dev-tasks/${taskId}/self-evaluate`,
    payload
  );
  return res.data;
}

export async function promoteTaskToPlan(
  workspaceId: string,
  taskId: string,
  payload: {
    plan_markdown: string;
    target_files: string[];
    acceptance_criteria: string[];
    verification_command: string;
    interview_summary?: string | null;
    execution_prompt?: string | null;
    author?: string;
  }
): Promise<DevTask> {
  const res = await AXIOS_INSTANCE.post<DevTask>(
    `/api/v1/workspaces/${workspaceId}/dev-tasks/${taskId}/plan`,
    payload
  );
  return res.data;
}

export interface AnswerQuestionPayload {
  question: string;
  answer: string;
  author?: string;
}

export interface AnswerQuestionResponse {
  task: DevTask;
  compilation_markdown: string;
  self_evaluation: DevTaskSelfEvaluation;
  answered_question: string;
}

export async function answerQuestion(
  workspaceId: string,
  taskId: string,
  payload: AnswerQuestionPayload
): Promise<AnswerQuestionResponse> {
  const res = await AXIOS_INSTANCE.post<AnswerQuestionResponse>(
    `/api/v1/workspaces/${workspaceId}/dev-tasks/${taskId}/interview/answer-question`,
    payload
  );
  return res.data;
}
