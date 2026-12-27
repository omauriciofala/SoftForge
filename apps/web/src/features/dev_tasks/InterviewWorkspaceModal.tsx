import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  IconAlertTriangle,
  IconBrandOpenai,
  IconCheck,
  IconCodeAsterisk,
  IconEye,
  IconFileDescription,
  IconListCheck,
  IconMessages,
  IconPencil,
  IconPlayerPlay,
  IconRobot,
  IconSourceCode,
  IconSparkles,
  IconTemplate,
  IconTerminal2,
  IconX,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { ChatComposer, type ChatComposerHandle } from "@/components/ui/chat-composer";
import {
  ChatDateDivider,
  ChatFeed,
  ChatFeedBubble,
  type ChatFeedHandle,
  buildFirstMessageIdByDayMap,
  getMessageLocalDayKey,
} from "@/components/ui/chat-feed";
import { ClearableInput } from "@/components/ui/clearable-input";
import { MarkdownRenderer } from "@/components/ui/markdown-renderer";
import { Modal } from "@/components/ui/modal";
import type {
  EmbeddedTerminalPaneHandle,
  EmbeddedTerminalPaneProps,
  EmbeddedTerminalWsStatus,
} from "@/features/terminal/components/EmbeddedTerminalPane";
import type { DevTask } from "./DevTasksView";
import {
  type InterviewTerminalAgentProfile,
  closeInterviewTerminalSession,
  compileTaskInterview,
  createTaskInterviewConversation,
  draftPlanFromCompilation,
  getDevTaskById,
  getTaskInterviewConversation,
  listTaskInterviewConversations,
  promoteTaskToPlan,
  selfEvaluateTask,
  startTaskInterviewTerminal,
  streamTaskInterviewMessage,
  updateTaskCompilation,
} from "./interviewApi";
import {
  type DevTaskCurationMetrics,
  type DevTaskSelfEvaluation,
  type InterviewMessageItem,
  buildInterviewCompilationTemplate,
  formatLinesList,
  parseLinesList,
} from "./interviewUtils";
import {
  compactPromptForTokenEconomy,
  estimatePromptTokens,
  resolveCurrentDomainTarget,
} from "./promptEditorUtils";

const embeddedTerminalModules = import.meta.glob<{
  EmbeddedTerminalPane: React.ForwardRefExoticComponent<
    EmbeddedTerminalPaneProps & React.RefAttributes<EmbeddedTerminalPaneHandle>
  >;
}>("../terminal/components/EmbeddedTerminalPane.tsx");

const LazyEmbeddedTerminalPane =
  Object.keys(embeddedTerminalModules).length > 0
    ? React.lazy(() =>
        Object.values(embeddedTerminalModules)[0]().then((m) => ({
          default: m.EmbeddedTerminalPane,
        }))
      )
    : null;

export type InterviewTabKey = "terminal" | "chat" | "compilation";

interface InterviewAssistantInfo {
  id: string;
  name: string;
  model_override?: string | null;
  is_default?: boolean;
}

const INTERVIEW_TERMINAL_AGENTS: Array<{
  id: InterviewTerminalAgentProfile;
  label: string;
  description: string;
}> = [
  {
    id: "agy",
    label: "Gemini (Agy)",
    description: "Inicia com /grill-me em modo somente leitura no repositório.",
  },
  {
    id: "claude",
    label: "Claude",
    description: "Claude Code CLI com roteiro estruturado de entrevista.",
  },
  {
    id: "codex",
    label: "Codex",
    description: "OpenAI Codex CLI com exploração prévia em modo somente leitura.",
  },
  {
    id: "opencode",
    label: "OpenCode",
    description: "OpenCode CLI com suporte a AGENTS.md e MCP.",
  },
  {
    id: "hermes",
    label: "Hermes",
    description: "Hermes Agent TUI conectado ao gateway local.",
  },
];

function renderAgentIcon(agent: InterviewTerminalAgentProfile, size = 15) {
  switch (agent) {
    case "agy":
      return <IconSparkles size={size} />;
    case "claude":
      return <IconCodeAsterisk size={size} />;
    case "codex":
      return <IconBrandOpenai size={size} />;
    case "opencode":
      return <IconSourceCode size={size} />;
    default:
      return <IconRobot size={size} />;
  }
}

export interface InterviewWorkspaceModalProps {
  open: boolean;
  workspaceId: string;
  task: DevTask | null;
  initialTab?: InterviewTabKey;
  onClose: () => void;
  onTaskUpdated: (updated: DevTask) => void;
}

const INTERVIEW_SUGGESTIONS: Array<{ label: string; prompt: string }> = [
  {
    label: "Ambiguidades e riscos",
    prompt:
      "Analise esta tarefa e faça perguntas curtas sobre ambiguidades de escopo, riscos de regressão e o que NÃO deve ser incluído.",
  },
  {
    label: "Comparar com o sistema",
    prompt:
      "Confronte esta demanda com os padrões arquiteturais do SoftForge (fatia vertical, RBAC multi-tenant, Alembic e DESIGN.md) e sugira os arquivos-alvo.",
  },
  {
    label: "Aceite e verificação",
    prompt:
      "Ajude a definir critérios de aceite objetivos e o comando de verificação determinística para homologar esta entrega.",
  },
];

function extractErrorMsg(err: unknown, fallback: string): string {
  if (err instanceof Error && err.message.trim()) {
    return err.message.trim();
  }
  if (err && typeof err === "object") {
    const resp = (err as { response?: { data?: { message?: string; detail?: string } } }).response;
    const msg = resp?.data?.message || resp?.data?.detail;
    if (typeof msg === "string" && msg.trim()) {
      return msg.trim();
    }
  }
  return fallback;
}

export const InterviewWorkspaceModal: React.FC<InterviewWorkspaceModalProps> = ({
  open,
  workspaceId,
  task,
  initialTab = "terminal",
  onClose,
  onTaskUpdated,
}) => {
  const [activeTab, setActiveTab] = useState<InterviewTabKey>(initialTab);

  // Estado da aba 1: Terminal TUI Embutido (efêmero, sem safety-gate)
  const [selectedAgent, setSelectedAgent] = useState<InterviewTerminalAgentProfile>("agy");
  const [resumeConversation, setResumeConversation] = useState<boolean>(true);
  const [tuiSession, setTuiSession] = useState<{
    sessionId: string;
    agentProfile: InterviewTerminalAgentProfile;
    cwd: string;
  } | null>(null);
  const [isStartingTui, setIsStartingTui] = useState(false);
  const [tuiError, setTuiError] = useState<string | null>(null);
  const [tuiWsStatus, setTuiWsStatus] = useState<EmbeddedTerminalWsStatus>("disconnected");
  const [tuiActivityState, setTuiActivityState] = useState<
    "idle" | "working" | "waiting_input"
  >("idle");
  const [pendingTuiAction, setPendingTuiAction] = useState<
    "close_modal" | "change_agent" | "promote_plan" | null
  >(null);
  const [isStoppingTui, setIsStoppingTui] = useState(false);

  // Estado da aba 2: Chat vinculado à DevTask + assistente capturado
  const [devTaskAssistants, setDevTaskAssistants] = useState<InterviewAssistantInfo[]>([]);
  const [loadingAssistants, setLoadingAssistants] = useState(false);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<InterviewMessageItem[]>([]);
  const [loadingChat, setLoadingChat] = useState(false);
  const [streamingContent, setStreamingContent] = useState("");
  const [isSendingMsg, setIsSendingMsg] = useState(false);
  const [chatInput, setChatInput] = useState("");
  const [chatError, setChatError] = useState<string | null>(null);

  // Estado da aba 2: Compilação + Plano revisável + Autoavaliação
  const [compilationText, setCompilationText] = useState("");
  const [compilationPreviewMode, setCompilationPreviewMode] = useState(false);
  const [isCompiling, setIsCompiling] = useState(false);
  const [isSavingCompilation, setIsSavingCompilation] = useState(false);
  const [curationMetrics, setCurationMetrics] = useState<DevTaskCurationMetrics | null>(null);
  const [feedbackMsg, setFeedbackMsg] = useState<string | null>(null);
  const [compilationError, setCompilationError] = useState<string | null>(null);

  // Rascunho revisável do contrato 3. Plano
  const [showPlanSection, setShowPlanSection] = useState(false);
  const [isDraftingPlan, setIsDraftingPlan] = useState(false);
  const [isEvaluating, setIsEvaluating] = useState(false);
  const [isPromotingPlan, setIsPromotingPlan] = useState(false);
  const [planMarkdown, setPlanMarkdown] = useState("");
  const [targetFilesText, setTargetFilesText] = useState("");
  const [acceptanceCriteriaText, setAcceptanceCriteriaText] = useState("");
  const [verificationCommand, setVerificationCommand] = useState("");
  const [executionPrompt, setExecutionPrompt] = useState("");
  const [selfEvaluation, setSelfEvaluation] = useState<DevTaskSelfEvaluation | null>(null);

  const chatAbortRef = useRef<AbortController | null>(null);
  const chatInputRef = useRef<ChatComposerHandle | null>(null);
  const interviewFeedRef = useRef<ChatFeedHandle | null>(null);
  const tuiPaneRef = useRef<EmbeddedTerminalPaneHandle | null>(null);
  const tuiSessionRef = useRef<{
    sessionId: string;
    agentProfile: InterviewTerminalAgentProfile;
    cwd: string;
  } | null>(null);
  tuiSessionRef.current = tuiSession;
  const tuiActivityRef = useRef<"idle" | "working" | "waiting_input">("idle");
  tuiActivityRef.current = tuiActivityState;
  const workspaceIdRef = useRef(workspaceId);
  workspaceIdRef.current = workspaceId;
  const compilationDirtyRef = useRef(false);
  const lastSyncedSummaryRef = useRef("");

  useEffect(() => {
    if (!open || !task) {
      chatAbortRef.current?.abort();
      chatAbortRef.current = null;
      setTuiSession(null);
      setTuiError(null);
      setTuiActivityState("idle");
      setTuiWsStatus("disconnected");
      setPendingTuiAction(null);
      compilationDirtyRef.current = false;
      return;
    }

    setActiveTab(initialTab);
    const savedAgent = (task.agent_profile || "").trim().toLowerCase() as InterviewTerminalAgentProfile;
    const validSavedAgent = INTERVIEW_TERMINAL_AGENTS.some((a) => a.id === savedAgent)
      ? savedAgent
      : "agy";
    setSelectedAgent(validSavedAgent);
    setResumeConversation(Boolean(task.agent_conversation_id));
    setTuiSession(null);
    setTuiError(null);
    setTuiActivityState("idle");
    setTuiWsStatus("disconnected");
    setPendingTuiAction(null);
    setChatInput("");
    setStreamingContent("");
    setChatError(null);
    setCompilationError(null);
    setFeedbackMsg(null);
    setCurationMetrics(null);
    setCompilationPreviewMode(false);

    const summary = task.interview_summary || "";
    compilationDirtyRef.current = false;
    lastSyncedSummaryRef.current = summary;
    setCompilationText(summary);
    setPlanMarkdown(task.plan_markdown || "");
    setTargetFilesText(formatLinesList(task.target_files));
    setAcceptanceCriteriaText(formatLinesList(task.acceptance_criteria));
    setVerificationCommand(task.verification_command || "");
    setExecutionPrompt(task.execution_prompt || "");
    setSelfEvaluation(task.self_evaluation || null);
    setShowPlanSection(
      Boolean(
        task.plan_markdown ||
          task.execution_prompt ||
          (task.target_files && task.target_files.length > 0)
      )
    );

    if (!workspaceId) return;
    let cancelled = false;
    setLoadingChat(true);
    setLoadingAssistants(true);
    void (async () => {
      try {
        const [convRes, asstRes] = await Promise.allSettled([
          listTaskInterviewConversations(workspaceId, task.id),
          AXIOS_INSTANCE.get<InterviewAssistantInfo[]>(
            `/api/v1/workspaces/${workspaceId}/ai-assistants`,
            { params: { active_only: true, scope: "dev_tasks" } }
          ),
        ]);
        if (cancelled) return;
        if (convRes.status === "fulfilled" && convRes.value.length > 0) {
          const detail = await getTaskInterviewConversation(workspaceId, convRes.value[0].id);
          if (cancelled) return;
          setConversationId(detail.id);
          setMessages(detail.messages || []);
        } else {
          setConversationId(null);
          setMessages([]);
        }
        if (asstRes.status === "fulfilled" && Array.isArray(asstRes.value?.data)) {
          setDevTaskAssistants(asstRes.value.data);
        } else {
          setDevTaskAssistants([]);
        }
      } catch {
        if (!cancelled) {
          setConversationId(null);
          setMessages([]);
          setDevTaskAssistants([]);
        }
      } finally {
        if (!cancelled) {
          setLoadingChat(false);
          setLoadingAssistants(false);
        }
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [open, task?.id, workspaceId, initialTab]);

  // Cleanup best-effort se o modal for desmontado bruscamente com sessão TUI ativa
  useEffect(() => {
    return () => {
      const activeTui = tuiSessionRef.current;
      const wsId = workspaceIdRef.current;
      if (!activeTui || !wsId) return;
      const token =
        typeof window !== "undefined"
          ? window.localStorage.getItem("softforge_access_token") || ""
          : "";
      try {
        if (typeof fetch !== "undefined") {
          const origin =
            typeof window !== "undefined" &&
            window.location?.origin &&
            window.location.origin !== "null"
              ? window.location.origin
              : "http://localhost";
          const url = new URL(
            `/api/v1/workspaces/${wsId}/terminal/sessions/${activeTui.sessionId}`,
            origin
          ).toString();
          void Promise.resolve(
            fetch(url, {
              method: "DELETE",
              keepalive: true,
              headers: token ? { Authorization: `Bearer ${token}` } : undefined,
            })
          ).catch(() => undefined);
        }
      } catch {
        // Ignora erro na desmontagem
      }
    };
  }, []);

  // Polling leve enquanto sessão TUI está aberta para refletir consolidação híbrida via CLI/MCP
  useEffect(() => {
    if (!open || !tuiSession || !workspaceId || !task?.id) return;
    let stopped = false;

    const timer = window.setInterval(() => {
      if (stopped) return;
      void (async () => {
        try {
          const polled = await getDevTaskById(workspaceId, task.id);
          if (stopped) return;

          const nextSummary = polled.interview_summary || "";
          if (
            !compilationDirtyRef.current &&
            nextSummary &&
            nextSummary !== lastSyncedSummaryRef.current
          ) {
            lastSyncedSummaryRef.current = nextSummary;
            setCompilationText(nextSummary);
            if (polled.self_evaluation) {
              setSelfEvaluation(polled.self_evaluation);
            }
            if (polled.plan_markdown) setPlanMarkdown(polled.plan_markdown);
            if (polled.target_files) setTargetFilesText(formatLinesList(polled.target_files));
            if (polled.acceptance_criteria) {
              setAcceptanceCriteriaText(formatLinesList(polled.acceptance_criteria));
            }
            if (polled.verification_command) {
              setVerificationCommand(polled.verification_command);
            }
            if (polled.execution_prompt) setExecutionPrompt(polled.execution_prompt);
            onTaskUpdated(polled);
          }

          if (polled.status === "planned") {
            const sidToClose = tuiSessionRef.current?.sessionId;
            if (sidToClose) {
              tuiSessionRef.current = null;
              setTuiSession(null);
              try {
                await closeInterviewTerminalSession(workspaceId, sidToClose);
              } catch {
                // Ignora se sessão já foi encerrada
              }
            }
            onTaskUpdated(polled);
            onClose();
          }
        } catch {
          // Ignora falha transitória de polling
        }
      })();
    }, 4000);

    return () => {
      stopped = true;
      window.clearInterval(timer);
    };
  }, [open, tuiSession, workspaceId, task?.id, onTaskUpdated, onClose]);

  const compilationTokens = useMemo(
    () => estimatePromptTokens(compilationText),
    [compilationText]
  );
  const executionPromptTokens = useMemo(
    () => estimatePromptTokens(executionPrompt),
    [executionPrompt]
  );

  const parsedTargetFiles = useMemo(() => parseLinesList(targetFilesText), [targetFilesText]);
  const parsedCriteria = useMemo(
    () => parseLinesList(acceptanceCriteriaText),
    [acceptanceCriteriaText]
  );
  const interviewFirstMessageByDay = useMemo(
    () => buildFirstMessageIdByDayMap(messages),
    [messages]
  );

  const canClosePlan = Boolean(
    planMarkdown.trim().length >= 2 &&
      parsedTargetFiles.length > 0 &&
      parsedCriteria.length > 0 &&
      verificationCommand.trim().length >= 2
  );

  const activeInterviewAssistant = useMemo<InterviewAssistantInfo | null>(() => {
    if (task?.assistant_id) {
      const matched = devTaskAssistants.find((a) => a.id === task.assistant_id);
      if (matched) return matched;
      return {
        id: task.assistant_id,
        name: task.assistant_name || "Assistente vinculado",
        model_override: null,
      };
    }
    return devTaskAssistants.find((a) => a.is_default) || devTaskAssistants[0] || null;
  }, [task?.assistant_id, task?.assistant_name, devTaskAssistants]);

  const effectiveAssistantId = activeInterviewAssistant?.id || task?.assistant_id || null;

  const handleGoToAssistants = useCallback(
    (e: React.MouseEvent<HTMLAnchorElement>) => {
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      e.preventDefault();
      window.history.pushState({}, "", "/ia/assistentes");
      window.dispatchEvent(new PopStateEvent("popstate"));
      onClose();
    },
    [onClose]
  );

  const showTempFeedback = useCallback((msg: string) => {
    setFeedbackMsg(msg);
    window.setTimeout(() => {
      setFeedbackMsg((prev) => (prev === msg ? null : prev));
    }, 3500);
  }, []);

  const handleSendChatMessage = useCallback(
    async (overridePrompt?: string, clearComposer = false) => {
      if (!task || !workspaceId || isSendingMsg) return;
      const cleanContent = (overridePrompt ?? chatInput).trim();
      if (!cleanContent) return;

      setChatError(null);
      setIsSendingMsg(true);
      if (!overridePrompt || clearComposer) {
        setChatInput("");
      }

      const tempUserMsg: InterviewMessageItem = {
        id: `temp-${Date.now()}`,
        conversation_id: conversationId || "pending",
        workspace_id: workspaceId,
        role: "user",
        content: cleanContent,
        created_at: new Date().toISOString(),
      };
      setMessages((prev) => [...prev, tempUserMsg]);
      setStreamingContent("");

      const controller = new AbortController();
      chatAbortRef.current = controller;

      try {
        let targetConvId = conversationId;
        if (!targetConvId) {
          const created = await createTaskInterviewConversation(
            workspaceId,
            task.id,
            `Entrevista ${task.code || task.formatted_number} — ${task.title}`,
            effectiveAssistantId
          );
          targetConvId = created.id;
          setConversationId(created.id);
        }

        let gotDone = false;
        await streamTaskInterviewMessage({
          workspaceId,
          conversationId: targetConvId,
          content: cleanContent,
          assistantId: effectiveAssistantId,
          signal: controller.signal,
          onUserMessage: (persistedUserMsg) => {
            setMessages((prev) =>
              prev.map((m) => (m.id === tempUserMsg.id ? persistedUserMsg : m))
            );
          },
          onDelta: (delta) => {
            setStreamingContent((prev) => prev + delta);
          },
          onDone: (done) => {
            gotDone = true;
            setStreamingContent("");
            setMessages((prev) => {
              const filtered = prev.filter(
                (m) => m.id !== tempUserMsg.id && m.id !== done.user_message.id && m.id !== done.assistant_message.id
              );
              return [...filtered, done.user_message, done.assistant_message];
            });
          },
          onError: (errMsg) => {
            setChatError(errMsg);
          },
        });

        if (!gotDone) {
          const refreshed = await getTaskInterviewConversation(workspaceId, targetConvId);
          setMessages(refreshed.messages || []);
          setStreamingContent("");
        }
      } catch (err: unknown) {
        if ((err as { name?: string })?.name === "AbortError") {
          return;
        }
        setStreamingContent("");
        setMessages((prev) => prev.filter((m) => m.id !== tempUserMsg.id));
        if (!overridePrompt || clearComposer) {
          setChatInput(cleanContent);
        }
        setChatError(
          extractErrorMsg(
            err,
            "Não foi possível enviar a mensagem. Verifique o Assistente em /ia/assistentes ou preencha diretamente a aba Compilação."
          )
        );
      } finally {
        chatAbortRef.current = null;
        setIsSendingMsg(false);
        window.requestAnimationFrame(() => chatInputRef.current?.focus());
      }
    },
    [task, workspaceId, isSendingMsg, chatInput, conversationId, effectiveAssistantId]
  );

  const handleStartInterviewTerminal = useCallback(async () => {
    if (!task || !workspaceId || isStartingTui) return;
    setIsStartingTui(true);
    setTuiError(null);
    try {
      const dims = tuiPaneRef.current?.getDimensions();
      const canResume = Boolean(
        task.agent_conversation_id &&
          (!task.agent_profile || task.agent_profile === selectedAgent)
      );
      const res = await startTaskInterviewTerminal(workspaceId, task.id, {
        agent_profile: selectedAgent,
        cols: dims?.cols || 120,
        rows: dims?.rows || 34,
        resume_conversation: canResume ? resumeConversation : false,
      });
      setTuiActivityState("idle");
      setTuiSession({
        sessionId: res.session_id,
        agentProfile: res.agent_profile,
        cwd: res.cwd,
      });
      onTaskUpdated(res.task);
    } catch (err: unknown) {
      const statusCode = (err as { response?: { status?: number } })?.response?.status;
      if (statusCode === 403) {
        setTuiError(
          "Iniciar o terminal TUI requer papel Admin ou Owner neste workspace. Você pode conduzir a entrevista pelas abas Chat ou Compilação."
        );
      } else {
        setTuiError(
          extractErrorMsg(
            err,
            "Ponte PTY do host indisponível no momento. Utilize as abas Chat ou Compilação."
          )
        );
      }
    } finally {
      setIsStartingTui(false);
    }
  }, [task, workspaceId, isStartingTui, selectedAgent, resumeConversation, onTaskUpdated]);

  const handleCompileInterview = useCallback(async () => {
    if (!task || !workspaceId || isCompiling) return;
    setIsCompiling(true);
    setCompilationError(null);
    setChatError(null);
    try {
      const res = await compileTaskInterview(workspaceId, task.id, {
        conversation_id: conversationId,
        terminal_session_id: tuiSessionRef.current?.sessionId || null,
        additional_notes: compilationText.trim() || null,
        use_ai: true,
        save: true,
      });
      compilationDirtyRef.current = false;
      lastSyncedSummaryRef.current = res.compiled_markdown;
      setCompilationText(res.compiled_markdown);
      setCurationMetrics(res.curation);
      setSelfEvaluation(res.self_evaluation);
      if (res.conversation_id) {
        setConversationId(res.conversation_id);
      }
      onTaskUpdated(res.task);
      setActiveTab("compilation");
      showTempFeedback(
        res.curation.tokens_saved > 0
          ? `Entrevista compilada (-${res.curation.tokens_saved} ~tokens).`
          : "Entrevista compilada e salva."
      );
    } catch (err: unknown) {
      const msg = extractErrorMsg(err, "Não foi possível compilar a entrevista.");
      setCompilationError(msg);
      setChatError(msg);
    } finally {
      setIsCompiling(false);
    }
  }, [
    task,
    workspaceId,
    isCompiling,
    conversationId,
    compilationText,
    onTaskUpdated,
    showTempFeedback,
  ]);

  const handleApplyTemplate = useCallback(() => {
    if (!task) return;
    const tpl = buildInterviewCompilationTemplate(task);
    setCompilationText((prev) => (prev.trim() ? `${prev.trim()}\n\n${tpl}` : tpl));
    setCompilationPreviewMode(false);
  }, [task]);

  const handleCompactCompilation = useCallback(() => {
    const compacted = compactPromptForTokenEconomy(compilationText);
    setCompilationText(compacted.text);
    if (compacted.savedTokens > 0) {
      showTempFeedback(`Compilação enxugada: -${compacted.savedTokens} ~tokens.`);
    } else {
      showTempFeedback("Compilação já está enxuta.");
    }
  }, [compilationText, showTempFeedback]);

  const handleCompactExecPrompt = useCallback(() => {
    const compacted = compactPromptForTokenEconomy(executionPrompt);
    setExecutionPrompt(compacted.text);
    if (compacted.savedTokens > 0) {
      showTempFeedback(`Prompt de execução enxugado: -${compacted.savedTokens} ~tokens.`);
    }
  }, [executionPrompt, showTempFeedback]);

  const handleSaveCompilation = useCallback(async () => {
    if (!task || !workspaceId || isSavingCompilation) return;
    setIsSavingCompilation(true);
    setCompilationError(null);
    try {
      const updated = await updateTaskCompilation(workspaceId, task.id, compilationText);
      compilationDirtyRef.current = false;
      lastSyncedSummaryRef.current = compilationText;
      const evaluated = await selfEvaluateTask(workspaceId, task.id, {
        interview_summary: compilationText,
        plan_markdown: planMarkdown || updated.plan_markdown || null,
        target_files:
          parsedTargetFiles.length > 0 ? parsedTargetFiles : updated.target_files,
        acceptance_criteria:
          parsedCriteria.length > 0 ? parsedCriteria : updated.acceptance_criteria,
        verification_command:
          verificationCommand.trim() || updated.verification_command || null,
        execution_prompt: executionPrompt.trim() || updated.execution_prompt || null,
        persist: true,
      });
      setSelfEvaluation(evaluated);
      onTaskUpdated({ ...updated, self_evaluation: evaluated });
      showTempFeedback("Compilação salva.");
    } catch (err: unknown) {
      setCompilationError(extractErrorMsg(err, "Não foi possível salvar a compilação."));
    } finally {
      setIsSavingCompilation(false);
    }
  }, [
    task,
    workspaceId,
    isSavingCompilation,
    compilationText,
    planMarkdown,
    parsedTargetFiles,
    parsedCriteria,
    verificationCommand,
    executionPrompt,
    onTaskUpdated,
    showTempFeedback,
  ]);

  const handleDraftPlanFromCompilation = useCallback(async () => {
    if (!task || !workspaceId || isDraftingPlan) return;
    if (compilationText.trim().length < 10) {
      setCompilationError("Preencha ou compile a aba Compilação antes de gerar o plano.");
      return;
    }
    setIsDraftingPlan(true);
    setCompilationError(null);
    try {
      const res = await draftPlanFromCompilation(workspaceId, task.id, {
        interview_summary: compilationText,
        use_ai: true,
      });
      setPlanMarkdown(res.plan_markdown);
      setTargetFilesText(formatLinesList(res.target_files));
      setAcceptanceCriteriaText(formatLinesList(res.acceptance_criteria));
      setVerificationCommand(res.verification_command);
      setExecutionPrompt(res.execution_prompt);
      setCurationMetrics(res.curation);
      setSelfEvaluation(res.self_evaluation);
      setShowPlanSection(true);
      showTempFeedback("Rascunho de plano gerado exclusivamente a partir da Compilação.");
    } catch (err: unknown) {
      setCompilationError(
        extractErrorMsg(err, "Não foi possível gerar o rascunho de plano a partir da compilação.")
      );
    } finally {
      setIsDraftingPlan(false);
    }
  }, [task, workspaceId, isDraftingPlan, compilationText, showTempFeedback]);

  const handleReevaluate = useCallback(async () => {
    if (!task || !workspaceId || isEvaluating) return;
    setIsEvaluating(true);
    setCompilationError(null);
    try {
      const res = await selfEvaluateTask(workspaceId, task.id, {
        interview_summary: compilationText,
        plan_markdown: planMarkdown,
        target_files: parsedTargetFiles,
        acceptance_criteria: parsedCriteria,
        verification_command: verificationCommand,
        execution_prompt: executionPrompt,
        persist: true,
      });
      setSelfEvaluation(res);
      onTaskUpdated({ ...task, self_evaluation: res });
      showTempFeedback(`Autoavaliação atualizada: ${res.score}/100.`);
    } catch (err: unknown) {
      setCompilationError(extractErrorMsg(err, "Erro ao executar autoavaliação."));
    } finally {
      setIsEvaluating(false);
    }
  }, [
    task,
    workspaceId,
    isEvaluating,
    compilationText,
    planMarkdown,
    parsedTargetFiles,
    parsedCriteria,
    verificationCommand,
    executionPrompt,
    onTaskUpdated,
    showTempFeedback,
  ]);

  const executePromoteToPlan = useCallback(async () => {
    if (!task || !workspaceId || isPromotingPlan || !canClosePlan) return;
    setIsPromotingPlan(true);
    setCompilationError(null);
    try {
      const updated = await promoteTaskToPlan(workspaceId, task.id, {
        plan_markdown: planMarkdown.trim(),
        target_files: parsedTargetFiles,
        acceptance_criteria: parsedCriteria,
        verification_command: verificationCommand.trim(),
        interview_summary: compilationText.trim() || null,
        execution_prompt: executionPrompt.trim() || null,
        author: "Operador",
      });
      onTaskUpdated(updated);
      onClose();
    } catch (err: unknown) {
      setCompilationError(
        extractErrorMsg(err, "Não foi possível fechar o contrato em 3. Plano.")
      );
    } finally {
      setIsPromotingPlan(false);
    }
  }, [
    task,
    workspaceId,
    isPromotingPlan,
    canClosePlan,
    planMarkdown,
    parsedTargetFiles,
    parsedCriteria,
    verificationCommand,
    compilationText,
    executionPrompt,
    onTaskUpdated,
    onClose,
  ]);

  const stopActiveTuiSession = useCallback(async () => {
    const cur = tuiSessionRef.current;
    if (!cur || !workspaceId) return;
    setIsStoppingTui(true);
    tuiSessionRef.current = null;
    setTuiSession(null);
    setTuiActivityState("idle");
    setTuiWsStatus("disconnected");
    try {
      await closeInterviewTerminalSession(workspaceId, cur.sessionId);
    } catch {
      // Ignora caso sessão já encerrada
    } finally {
      setIsStoppingTui(false);
    }
  }, [workspaceId]);

  const runTuiGuardedAction = useCallback(
    async (
      action: "close_modal" | "change_agent" | "promote_plan",
      force = false
    ) => {
      if (tuiSessionRef.current) {
        if (!force && tuiActivityRef.current === "working") {
          setPendingTuiAction(action);
          return;
        }
        setPendingTuiAction(null);
        await stopActiveTuiSession();
      } else {
        setPendingTuiAction(null);
      }

      if (action === "close_modal") {
        onClose();
      } else if (action === "change_agent") {
        setTuiError(null);
        setActiveTab("terminal");
      } else if (action === "promote_plan") {
        await executePromoteToPlan();
      }
    },
    [stopActiveTuiSession, onClose, executePromoteToPlan]
  );

  const handleRequestCloseModal = useCallback(() => {
    void runTuiGuardedAction("close_modal");
  }, [runTuiGuardedAction]);

  const handleRequestChangeAgent = useCallback(() => {
    void runTuiGuardedAction("change_agent");
  }, [runTuiGuardedAction]);

  const handlePromoteToPlan = useCallback(() => {
    void runTuiGuardedAction("promote_plan");
  }, [runTuiGuardedAction]);

  if (!task) return null;

  const taskCode = task.code || task.formatted_number || `#${task.task_number}`;

  const tuiDotClass =
    tuiActivityState === "working"
      ? "bg-amber-500 animate-pulse"
      : tuiActivityState === "waiting_input"
        ? "bg-red-500 animate-pulse"
        : tuiWsStatus === "connected"
          ? "bg-emerald-500"
          : "bg-amber-500";

  return (
    <Modal
      open={open}
      onClose={handleRequestCloseModal}
      size="xl"
      allowFullscreenToggle
      closeOnEsc={!tuiSession}
      icon={<IconMessages size={18} className="text-primary" />}
      title={`Entrevista — ${taskCode}`}
      subtitle={task.title}
      subHeader={
        <div className="flex flex-wrap items-center justify-between gap-2.5">
          <div role="tablist" aria-label="Etapas da Entrevista" className="flex items-center gap-1.5">
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "terminal"}
              data-testid="interview-tab-terminal"
              onClick={() => setActiveTab("terminal")}
              className={`inline-flex items-center gap-1.5 rounded-md border px-3 py-1 text-xs font-medium transition-colors ${
                activeTab === "terminal"
                  ? "border-primary bg-primary/10 text-primary"
                  : "border-border bg-card text-muted-foreground hover:text-foreground"
              }`}
            >
              <IconTerminal2 size={14} />
              <span>Terminal TUI</span>
              {tuiSession && (
                <span className={`h-2 w-2 rounded-full ${tuiDotClass}`} />
              )}
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "chat"}
              data-testid="interview-tab-chat"
              onClick={() => setActiveTab("chat")}
              className={`inline-flex items-center gap-1.5 rounded-md border px-3 py-1 text-xs font-medium transition-colors ${
                activeTab === "chat"
                  ? "border-primary bg-primary/10 text-primary"
                  : "border-border bg-card text-muted-foreground hover:text-foreground"
              }`}
            >
              <IconMessages size={14} />
              <span>Chat{messages.length > 0 ? ` (${messages.length})` : ""}</span>
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "compilation"}
              data-testid="interview-tab-compilation"
              onClick={() => setActiveTab("compilation")}
              className={`inline-flex items-center gap-1.5 rounded-md border px-3 py-1 text-xs font-medium transition-colors ${
                activeTab === "compilation"
                  ? "border-primary bg-primary/10 text-primary"
                  : "border-border bg-card text-muted-foreground hover:text-foreground"
              }`}
            >
              <IconFileDescription size={14} />
              <span>Compilação</span>
              <span className="font-mono text-[10px] text-muted-foreground tabular-nums">
                ~{compilationTokens}t
              </span>
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-[11px]">
            <span className="inline-flex items-center gap-1.5 rounded border border-border bg-muted/40 px-2 py-0.5 font-mono text-foreground">
              <span>{task.slice_name || "core"}</span>
            </span>
            {selfEvaluation && (
              <span
                data-testid="interview-score-indicator"
                className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 font-mono font-semibold tabular-nums ${
                  selfEvaluation.readiness === "ready"
                    ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                    : selfEvaluation.readiness === "needs_attention"
                      ? "border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300"
                      : "border-border bg-muted/40 text-muted-foreground"
                }`}
              >
                Prontidão: {selfEvaluation.score}/100
              </span>
            )}
          </div>
        </div>
      }
      footer={
        <>
          <div className="flex flex-wrap items-center gap-2 text-[11px]">
            {feedbackMsg && (
              <span className="font-medium text-emerald-600 dark:text-emerald-400">
                {feedbackMsg}
              </span>
            )}
            {curationMetrics && curationMetrics.tokens_saved > 0 && (
              <span className="font-mono text-muted-foreground">
                Curadoria: -{curationMetrics.tokens_saved} tokens ({curationMetrics.reduction_pct}%)
              </span>
            )}
          </div>
          <div className="flex items-center gap-2 flex-wrap">
            <Button
              type="button"
              size="sm"
              variant="outline"
              data-testid="interview-modal-close-btn"
              onClick={handleRequestCloseModal}
              disabled={isPromotingPlan || isCompiling || isDraftingPlan || isStoppingTui}
              className="h-8 text-xs"
            >
              Fechar
            </Button>
            {activeTab === "terminal" || activeTab === "chat" ? (
              <Button
                type="button"
                size="sm"
                variant="default"
                data-testid="interview-compile-btn"
                disabled={
                  isCompiling ||
                  isSendingMsg ||
                  (activeTab === "terminal" && !tuiSession)
                }
                onClick={() => void handleCompileInterview()}
                className="h-8 text-xs gap-1.5"
              >
                <IconSparkles size={14} />
                <span>{isCompiling ? "Compilando..." : "Compilar"}</span>
              </Button>
            ) : (
              <>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={isSavingCompilation || isPromotingPlan}
                  onClick={() => void handleSaveCompilation()}
                  className="h-8 text-xs gap-1.5"
                >
                  <IconCheck size={14} />
                  <span>{isSavingCompilation ? "Salvando..." : "Salvar"}</span>
                </Button>
                {showPlanSection && (
                  <Button
                    type="button"
                    size="sm"
                    variant="default"
                    data-testid="interview-promote-plan-btn"
                    disabled={!canClosePlan || isPromotingPlan}
                    onClick={() => void handlePromoteToPlan()}
                    className="h-8 text-xs gap-1.5"
                    title="Promover tarefa de 2. Entrevista para 3. Plano após revisão humana"
                  >
                    <IconListCheck size={14} />
                    <span>{isPromotingPlan ? "Fechando..." : "Fechar Plano"}</span>
                  </Button>
                )}
              </>
            )}
          </div>
        </>
      }
    >
      {pendingTuiAction && (
        <div
          data-testid="interview-tui-working-confirm"
          role="alert"
          className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-md border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-foreground"
        >
          <div className="flex items-start gap-2 min-w-0">
            <IconAlertTriangle size={15} className="shrink-0 mt-0.5 text-amber-600 dark:text-amber-400" />
            <span>
              O agente está trabalhando nesta sessão TUI. Confirma encerrar a sessão efêmera agora?
            </span>
          </div>
          <div className="flex items-center gap-1.5">
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() => setPendingTuiAction(null)}
              className="h-7 text-[11px]"
            >
              Continuar na Entrevista
            </Button>
            <Button
              type="button"
              size="sm"
              variant="destructive"
              data-testid="interview-tui-confirm-stop-btn"
              disabled={isStoppingTui}
              onClick={() => void runTuiGuardedAction(pendingTuiAction, true)}
              className="h-7 text-[11px]"
            >
              {isStoppingTui ? "Encerrando..." : "Encerrar sessão"}
            </Button>
          </div>
        </div>
      )}

      {/* Aba Terminal TUI: Pré-início enxuto ou EmbeddedTerminalPane vivo mesmo ao alternar abas */}
      {activeTab === "terminal" && !tuiSession && (
        <div data-testid="interview-tui-prestart" className="space-y-4 text-xs">
          <div className="rounded-md border border-border bg-muted/25 p-3 space-y-1">
            <div className="flex items-center justify-between gap-2 flex-wrap">
              <span className="font-semibold text-foreground">Instrução inicial da tarefa</span>
              <span className="font-mono text-[11px] text-muted-foreground">
                Domínio: {task.domain_target || resolveCurrentDomainTarget()}
              </span>
            </div>
            <p className="text-xs text-muted-foreground whitespace-pre-wrap break-words leading-relaxed">
              {(task.instruction || task.description || "").trim() || "Sem instrução detalhada inicial."}
            </p>
          </div>

          {tuiError && (
            <div
              data-testid="interview-tui-error"
              role="alert"
              className="rounded-md border border-destructive/30 bg-destructive/10 p-3 flex flex-wrap items-center justify-between gap-2 text-destructive"
            >
              <div className="flex items-start gap-2 min-w-0">
                <IconAlertTriangle size={15} className="shrink-0 mt-0.5" />
                <span>{tuiError}</span>
              </div>
              <div className="flex items-center gap-1.5">
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => setActiveTab("chat")}
                  className="h-7 text-[11px]"
                >
                  Usar Chat
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => setActiveTab("compilation")}
                  className="h-7 text-[11px]"
                >
                  Ir para Compilação
                </Button>
              </div>
            </div>
          )}

          <div className="rounded-md border border-border bg-card p-4 space-y-3">
            <div className="space-y-0.5">
              <h3 className="text-xs font-semibold text-foreground">
                Escolha o Agente para conduzir a entrevista TUI
              </h3>
              <p className="text-[11px] text-muted-foreground">
                Sessão efêmera isolada, somente leitura (sem safety-gate), herdando automaticamente o diretório DEV do projeto.
              </p>
            </div>

            <div
              role="radiogroup"
              aria-label="Agente de entrevista"
              className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2"
            >
              {INTERVIEW_TERMINAL_AGENTS.map((ag) => {
                const isSelected = selectedAgent === ag.id;
                return (
                  <button
                    key={ag.id}
                    type="button"
                    role="radio"
                    aria-checked={isSelected}
                    data-testid={`interview-agent-option-${ag.id}`}
                    onClick={() => setSelectedAgent(ag.id)}
                    className={`rounded-md border p-3 text-left transition-colors space-y-1 ${
                      isSelected
                        ? "border-primary bg-primary/10 text-foreground"
                        : "border-border bg-background text-muted-foreground hover:border-border/80 hover:text-foreground"
                    }`}
                  >
                    <div className="flex items-center gap-2 font-semibold text-xs text-foreground">
                      <span className="text-primary">{renderAgentIcon(ag.id, 15)}</span>
                      <span>{ag.label}</span>
                    </div>
                    <p className="text-[11px] text-muted-foreground leading-snug">
                      {ag.description}
                    </p>
                  </button>
                );
              })}
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
              {task.agent_conversation_id &&
              (!task.agent_profile || task.agent_profile === selectedAgent) ? (
                <label className="flex items-center gap-2 cursor-pointer select-none text-xs text-foreground">
                  <input
                    type="checkbox"
                    data-testid="interview-tui-resume-checkbox"
                    checked={resumeConversation}
                    onChange={(e) => setResumeConversation(e.target.checked)}
                    className="h-4 w-4 rounded border-input text-primary focus:ring-primary"
                  />
                  <span>
                    Retomar conversa anterior ({selectedAgent} ·{" "}
                    <span className="font-mono text-muted-foreground">
                      {task.agent_conversation_id.slice(0, 8)}
                    </span>
                    )
                  </span>
                </label>
              ) : (
                <span />
              )}
              <Button
                type="button"
                size="sm"
                variant="default"
                data-testid="interview-tui-start-btn"
                disabled={isStartingTui}
                onClick={() => void handleStartInterviewTerminal()}
                className="h-8 px-4 text-xs gap-1.5"
              >
                <IconPlayerPlay size={14} />
                <span>{isStartingTui ? "Iniciando..." : "Iniciar"}</span>
              </Button>
            </div>
          </div>
        </div>
      )}

      {tuiSession && LazyEmbeddedTerminalPane && (
        <div
          data-testid="interview-tui-pane-wrapper"
          className={
            activeTab === "terminal"
              ? "flex flex-col h-[520px] min-h-[420px] flex-1 overflow-hidden rounded-md border border-border bg-background"
              : "hidden"
          }
        >
          <React.Suspense fallback={<div className="p-4 text-xs text-muted-foreground">Carregando emulador TUI...</div>}>
            <LazyEmbeddedTerminalPane
              ref={tuiPaneRef}
              workspaceId={workspaceId}
              sessionId={tuiSession.sessionId}
              profile={tuiSession.agentProfile}
              active={open && activeTab === "terminal"}
              showCompactToolbar
              agentLabel={
                INTERVIEW_TERMINAL_AGENTS.find((a) => a.id === tuiSession.agentProfile)?.label ||
                tuiSession.agentProfile
              }
              agentIcon={renderAgentIcon(tuiSession.agentProfile, 14)}
              cwd={tuiSession.cwd}
              onChangeAgent={handleRequestChangeAgent}
              onStatusChange={setTuiWsStatus}
              onActivityChange={(_sid, st) => setTuiActivityState(st)}
              containerClassName="bg-card"
            />
          </React.Suspense>
        </div>
      )}

      {activeTab === "chat" && (
        <div className="space-y-4 text-xs">
          {/* Contexto curado resumido da tarefa */}
          <div className="rounded-md border border-border bg-muted/25 p-3 space-y-1">
            <div className="flex items-center justify-between gap-2 flex-wrap">
              <span className="font-semibold text-foreground">Instrução inicial da tarefa</span>
              <span className="font-mono text-[11px] text-muted-foreground">
                Domínio: {task.domain_target || resolveCurrentDomainTarget()}
              </span>
            </div>
            <p className="text-xs text-muted-foreground whitespace-pre-wrap break-words leading-relaxed">
              {(task.instruction || task.description || "").trim() || "Sem instrução detalhada inicial."}
            </p>
          </div>

          {activeInterviewAssistant ? (
            <div
              data-testid="interview-active-assistant-banner"
              className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-card px-3 py-2 text-xs"
            >
              <span className="flex items-center gap-2 text-foreground">
                <IconRobot size={14} className="text-primary shrink-0" />
                <span>
                  Assistente ativo: <strong>{activeInterviewAssistant.name}</strong>
                </span>
              </span>
              {activeInterviewAssistant.model_override && (
                <span className="font-mono text-[11px] text-muted-foreground">
                  {activeInterviewAssistant.model_override}
                </span>
              )}
            </div>
          ) : (
            !loadingAssistants && (
              <div
                data-testid="interview-no-assistant-notice"
                className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground"
              >
                <span className="flex items-center gap-1.5">
                  <IconRobot size={14} className="text-amber-600 dark:text-amber-400 shrink-0" />
                  <span>
                    Nenhum assistente configurado para <strong>Tarefas de IA</strong>. Configure em Assistentes caso queira usar chat ou compilação por IA.
                  </span>
                </span>
                <a
                  href="/ia/assistentes"
                  onClick={handleGoToAssistants}
                  className="font-medium text-primary hover:underline"
                >
                  Configurar em /ia/assistentes
                </a>
              </div>
            )
          )}

          {chatError && (
            <div
              role="alert"
              className="rounded-md border border-destructive/30 bg-destructive/10 p-3 flex items-start justify-between gap-2 text-destructive"
            >
              <div className="flex items-start gap-2">
                <IconAlertTriangle size={15} className="shrink-0 mt-0.5" />
                <span>{chatError}</span>
              </div>
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => setActiveTab("compilation")}
                className="h-7 text-[11px] shrink-0"
              >
                Ir para Compilação
              </Button>
            </div>
          )}

          <div className="flex flex-col h-[460px] min-h-[360px] overflow-hidden rounded-lg border border-border bg-background">
            <ChatFeed
              ref={interviewFeedRef}
              scrollKey={`interview-${task.id}`}
              followTrigger={`${messages.length}:${streamingContent.length}:${isSendingMsg ? 1 : 0}`}
              isLoading={loadingChat}
              loadingState={
                <div className="p-4 text-xs text-muted-foreground">
                  Carregando histórico da entrevista...
                </div>
              }
              isEmpty={messages.length === 0 && !streamingContent}
              emptyState={
                <div className="rounded-md border border-border bg-card p-4 space-y-3">
                  <div className="flex items-center gap-2 font-semibold text-foreground">
                    <IconRobot size={15} className="text-primary" />
                    <span>Inicie a entrevista antes de gerar o plano</span>
                  </div>
                  <p className="text-muted-foreground leading-relaxed">
                    O chat fica vinculado ao código <strong className="font-mono">{taskCode}</strong> e
                    injeta apenas o contexto curado da tarefa para economizar tokens. Quando terminar,
                    clique em <strong>Compilar</strong> para estruturar as decisões na aba Compilação.
                  </p>
                  <div className="flex flex-wrap gap-1.5">
                    {INTERVIEW_SUGGESTIONS.map((sug) => (
                      <Button
                        key={sug.label}
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={isSendingMsg}
                        onClick={() => void handleSendChatMessage(sug.prompt)}
                        className="h-7 text-[11px]"
                      >
                        {sug.label}
                      </Button>
                    ))}
                  </div>
                </div>
              }
            >
              <div className="space-y-3" data-testid="interview-chat-messages">
                {messages.map((m, idx) => {
                  const isUser = m.role === "user";
                  const dayKey = getMessageLocalDayKey(m.created_at);
                  const prevDayKey =
                    idx > 0 ? getMessageLocalDayKey(messages[idx - 1].created_at) : "";
                  const showDateDivider = Boolean(dayKey && dayKey !== prevDayKey);

                  return (
                    <React.Fragment key={m.id}>
                      {showDateDivider && <ChatDateDivider isoDate={m.created_at} />}
                      <ChatFeedBubble
                        messageId={m.id}
                        surface={isUser ? "outbound" : "inbound"}
                        timestamp={m.created_at}
                        firstDayMessageId={
                          dayKey ? interviewFirstMessageByDay.get(dayKey) : undefined
                        }
                        onJumpToFirstOfDay={(id) => interviewFeedRef.current?.jumpToMessage(id)}
                        footerLeft={
                          <span className="font-mono font-semibold text-foreground">
                            {isUser
                              ? "Operador"
                              : `Assistente${m.model ? ` · ${m.model}` : ""}`}
                          </span>
                        }
                      >
                        <MarkdownRenderer size="sm" variant="default" content={m.content} />
                      </ChatFeedBubble>
                    </React.Fragment>
                  );
                })}
                {streamingContent && (
                  <ChatFeedBubble
                    surface="inbound"
                    footerLeft={
                      <span className="font-mono font-semibold text-primary">
                        Assistente (respondendo...)
                      </span>
                    }
                  >
                    <MarkdownRenderer size="sm" variant="default" content={streamingContent} />
                  </ChatFeedBubble>
                )}
              </div>
            </ChatFeed>

            <ChatComposer
              ref={chatInputRef}
              entityKey={`interview-${task.id}`}
              inputId="interview-chat-input"
              label="Responder ou questionar o assistente"
              value={chatInput}
              onChange={setChatInput}
              onSend={(text) => handleSendChatMessage(text, true)}
              isSending={isSendingMsg}
              disabled={isSendingMsg || isCompiling}
              sendLabel={isSendingMsg ? "Enviando..." : "Enviar"}
              hintText="Enter envia · Shift+Enter quebra linha"
              placeholder="Responda às perguntas do assistente, delimite o que fica fora de escopo ou informe arquivos afetados..."
            />
          </div>
        </div>
      )}

      {activeTab === "compilation" && (
        <div className="space-y-4 text-xs">
          {compilationError && (
            <div
              role="alert"
              className="rounded-md border border-destructive/30 bg-destructive/10 p-3 flex items-start gap-2 text-destructive"
            >
              <IconAlertTriangle size={15} className="shrink-0 mt-0.5" />
              <span>{compilationError}</span>
            </div>
          )}

          {/* Barra de ferramentas da Compilação */}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-muted/25 p-2.5">
            <div className="flex items-center gap-2 flex-wrap">
              <span
                data-testid="compilation-tokens"
                className="font-mono font-semibold text-foreground tabular-nums"
              >
                ~{compilationTokens} tokens
              </span>
              <span className="text-[11px] text-muted-foreground">
                O plano será gerado a partir deste documento (não do chat bruto).
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={handleApplyTemplate}
                className="h-7 px-2.5 text-[11px] gap-1"
                title="Inserir estrutura das 12 seções da entrevista"
              >
                <IconTemplate size={13} />
                <span>Modelo</span>
              </Button>
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={!compilationText.trim()}
                onClick={handleCompactCompilation}
                className="h-7 px-2.5 text-[11px] gap-1"
                title="Enxugar espaços e quebras excedentes"
              >
                <IconSparkles size={13} className="text-primary" />
                <span>Enxugar</span>
              </Button>
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => setCompilationPreviewMode((prev) => !prev)}
                className="h-7 px-2.5 text-[11px] gap-1"
              >
                {compilationPreviewMode ? (
                  <>
                    <IconPencil size={13} />
                    <span>Editar</span>
                  </>
                ) : (
                  <>
                    <IconEye size={13} />
                    <span>Visualizar</span>
                  </>
                )}
              </Button>
              <Button
                type="button"
                size="sm"
                variant="default"
                data-testid="interview-draft-plan-btn"
                disabled={isDraftingPlan || compilationText.trim().length < 10}
                onClick={() => void handleDraftPlanFromCompilation()}
                className="h-7 px-2.5 text-[11px] gap-1"
              >
                <IconListCheck size={13} />
                <span>{isDraftingPlan ? "Gerando..." : "Gerar Plano"}</span>
              </Button>
            </div>
          </div>

          <div className="space-y-1.5">
            <label
              htmlFor="interview-compilation-editor"
              className="block text-xs font-normal text-muted-foreground"
            >
              Compilação estruturada da entrevista (interview_summary)
            </label>
            {compilationPreviewMode ? (
              <div className="rounded-md border border-border bg-card p-3.5 whitespace-pre-wrap break-words">
                <MarkdownRenderer
                  size="sm"
                  content={compilationText || "_Compilação vazia._"}
                />
              </div>
            ) : (
              <textarea
                id="interview-compilation-editor"
                rows={12}
                value={compilationText}
                onChange={(e) => {
                  compilationDirtyRef.current = true;
                  setCompilationText(e.target.value);
                }}
                disabled={isCompiling || isSavingCompilation}
                placeholder="Clique em 'Compilar' na aba Chat ou em 'Modelo' para estruturar Objetivo, Contexto, Escopo (Inclui / Não inclui), Decisões, Premissas, Perguntas em Aberto, Riscos, Arquivos, Critérios de Aceite, Verificação e Parking Lot..."
                className="w-full rounded-md border border-input bg-background px-3.5 py-2.5 font-mono text-xs leading-relaxed text-foreground placeholder:text-muted-foreground focus:border-primary focus:outline-hidden resize-y"
              />
            )}
          </div>

          {!showPlanSection && (
            <div className="flex items-center justify-end">
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => setShowPlanSection(true)}
                className="h-7 text-[11px]"
              >
                Revisar Contrato de Plano
              </Button>
            </div>
          )}

          {showPlanSection && (
            <div className="space-y-4 pt-3 border-t border-border">
              {/* Scorecard de Autoavaliação */}
              <div
                data-testid="interview-self-eval-card"
                className="rounded-md border border-border bg-muted/20 p-3.5 space-y-3"
              >
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <div className="flex items-center gap-2">
                    <span className="font-semibold text-foreground">
                      Autoavaliação e Curadoria
                    </span>
                    {selfEvaluation && (
                      <span className="font-mono text-[11px] font-bold text-primary tabular-nums">
                        {selfEvaluation.score}/100
                      </span>
                    )}
                  </div>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={isEvaluating}
                    onClick={() => void handleReevaluate()}
                    className="h-7 px-2.5 text-[11px]"
                  >
                    {isEvaluating ? "Avaliando..." : "Reavaliar"}
                  </Button>
                </div>

                {selfEvaluation ? (
                  <>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                      {selfEvaluation.checks.map((chk) => (
                        <div
                          key={chk.id}
                          className="rounded border border-border bg-card px-2.5 py-1.5 flex items-start gap-2"
                        >
                          {chk.status === "pass" ? (
                            <IconCheck size={14} className="text-emerald-500 shrink-0 mt-0.5" />
                          ) : chk.status === "warn" ? (
                            <IconAlertTriangle size={14} className="text-amber-500 shrink-0 mt-0.5" />
                          ) : (
                            <IconX size={14} className="text-destructive shrink-0 mt-0.5" />
                          )}
                          <div className="min-w-0">
                            <div className="font-medium text-foreground">{chk.label}</div>
                            <div className="text-[11px] text-muted-foreground break-words">
                              {chk.detail}
                            </div>
                          </div>
                        </div>
                      ))}
                    </div>
                    {selfEvaluation.open_questions.length > 0 && (
                      <div className="rounded border border-amber-500/30 bg-amber-500/10 p-2.5 space-y-1 text-amber-800 dark:text-amber-200">
                        <div className="font-semibold">Perguntas em aberto detectadas:</div>
                        <ul className="list-disc pl-4 space-y-0.5 text-[11px]">
                          {selfEvaluation.open_questions.map((q, idx) => (
                            <li key={idx}>{q}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </>
                ) : (
                  <p className="text-[11px] text-muted-foreground">
                    Clique em Reavaliar para verificar a prontidão do plano e economia de tokens.
                  </p>
                )}
              </div>

              {/* Contrato revisável de 3. Plano */}
              <div className="grid grid-cols-1 gap-3">
                <div className="space-y-1">
                  <label
                    htmlFor="interview-plan-markdown"
                    className="block text-xs font-normal text-muted-foreground"
                  >
                    Plano Técnico (Markdown)
                  </label>
                  <textarea
                    id="interview-plan-markdown"
                    rows={7}
                    value={planMarkdown}
                    onChange={(e) => setPlanMarkdown(e.target.value)}
                    placeholder="# Plano Técnico..."
                    className="w-full rounded-md border border-input bg-background px-3 py-2 font-mono text-xs leading-relaxed text-foreground focus:border-primary focus:outline-hidden resize-y"
                  />
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  <div className="space-y-1">
                    <label
                      htmlFor="interview-target-files"
                      className="block text-xs font-normal text-muted-foreground"
                    >
                      Arquivos-Alvo (1 por linha)
                    </label>
                    <textarea
                      id="interview-target-files"
                      rows={5}
                      value={targetFilesText}
                      onChange={(e) => setTargetFilesText(e.target.value)}
                      placeholder="apps/api/src/slices/..."
                      className="w-full rounded-md border border-input bg-background px-3 py-2 font-mono text-xs text-foreground focus:border-primary focus:outline-hidden resize-y"
                    />
                  </div>
                  <div className="space-y-1">
                    <label
                      htmlFor="interview-acceptance-criteria"
                      className="block text-xs font-normal text-muted-foreground"
                    >
                      Critérios de Aceite (1 por linha)
                    </label>
                    <textarea
                      id="interview-acceptance-criteria"
                      rows={5}
                      value={acceptanceCriteriaText}
                      onChange={(e) => setAcceptanceCriteriaText(e.target.value)}
                      placeholder="Garantir persistência de..."
                      className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs text-foreground focus:border-primary focus:outline-hidden resize-y"
                    />
                  </div>
                </div>

                <div className="space-y-1">
                  <label
                    htmlFor="interview-verification-cmd"
                    className="block text-xs font-normal text-muted-foreground"
                  >
                    Comando de Verificação (Guardrail)
                  </label>
                  <ClearableInput
                    id="interview-verification-cmd"
                    value={verificationCommand}
                    onChange={(e) => setVerificationCommand(e.target.value)}
                    onClear={() => setVerificationCommand("")}
                    placeholder="python3 tools/scripts/verify.py"
                    className="font-mono text-xs"
                  />
                </div>

                <div className="space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <label
                      htmlFor="interview-execution-prompt"
                      className="block text-xs font-normal text-muted-foreground"
                    >
                      Prompt de Execução Curado (~{executionPromptTokens} tokens)
                    </label>
                    <Button
                      type="button"
                      size="sm"
                      variant="ghost"
                      disabled={!executionPrompt.trim()}
                      onClick={handleCompactExecPrompt}
                      className="h-6 px-2 text-[11px] gap-1"
                    >
                      <IconSparkles size={12} className="text-primary" />
                      <span>Enxugar</span>
                    </Button>
                  </div>
                  <textarea
                    id="interview-execution-prompt"
                    rows={5}
                    value={executionPrompt}
                    onChange={(e) => setExecutionPrompt(e.target.value)}
                    placeholder="Prompt enxuto de execução que será repassado ao agente após aprovação humana..."
                    className="w-full rounded-md border border-input bg-background px-3 py-2 font-mono text-xs text-foreground focus:border-primary focus:outline-hidden resize-y"
                  />
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </Modal>
  );
};

export default InterviewWorkspaceModal;
