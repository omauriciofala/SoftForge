import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  IconAlertTriangle,
  IconBrandOpenai,
  IconCheck,
  IconCodeAsterisk,
  IconCopy,
  IconExternalLink,
  IconFolder,
  IconPencil,
  IconPlayerPlay,
  IconPlus,
  IconRobot,
  IconSourceCode,
  IconSparkles,
  IconTerminal2,
  IconTrash,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import type {
  EmbeddedTerminalPaneHandle,
  EmbeddedTerminalPaneProps,
  EmbeddedTerminalWsStatus,
} from "@/features/terminal/components/EmbeddedTerminalPane";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import {
  type InterviewTerminalAgentProfile,
  startTaskInterviewStage,
  startTaskInterviewTerminal,
} from "./interviewApi";
import {
  PROMPT_STRUCTURE_BLOCKS,
  compactPromptForTokenEconomy,
  deriveTaskTitleFromPrompt,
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

export interface TaskPromptEditable {
  id: string;
  code?: string;
  task_number?: number;
  formatted_number?: string;
  title: string;
  status?: string;
  instruction?: string | null;
  description?: string | null;
  project_id?: string | null;
  execution_mode?: "full" | "express" | string;
  assistant_id?: string | null;
  assistant_name?: string | null;
}

interface TaskProjectOption {
  id: string;
  name: string;
  slug: string;
  domain?: string | null;
}

interface TaskAssistantOption {
  id: string;
  name: string;
  model_override?: string | null;
  is_default?: boolean;
}

interface TerminalCatalogProfileItem {
  id: string;
  label?: string;
  description?: string;
  default_cwd?: string;
  available?: boolean;
  unavailable_reason?: string | null;
}

interface TerminalCatalogPayload {
  profiles?: TerminalCatalogProfileItem[];
  allowed_cwds?: Array<{ path: string; label: string }>;
}

interface ActiveTerminalSessionState {
  task: {
    id: string;
    code?: string;
    formatted_number?: string;
    title?: string;
  };
  sessionId: string;
  agentProfile: InterviewTerminalAgentProfile;
  cwd: string;
}

export interface TaskPromptModalProps {
  open: boolean;
  workspaceId: string;
  editingTask?: TaskPromptEditable | null;
  defaultAgentProfile?: InterviewTerminalAgentProfile;
  defaultCwd?: string;
  onClose: () => void;
  onSaved?: (savedTask: unknown) => void;
  onTerminalStarted?: (info: {
    task: unknown;
    sessionId: string;
    agentProfile: InterviewTerminalAgentProfile;
  }) => void;
  onOpenInAgentView?: (info: {
    sessionId: string;
    agentProfile: InterviewTerminalAgentProfile;
  }) => void;
}

const TERMINAL_AGENT_OPTIONS: Array<{
  id: InterviewTerminalAgentProfile;
  label: string;
  description: string;
}> = [
  {
    id: "agy",
    label: "Gemini (Agy)",
    description: "Agente principal integrado ao workspace.",
  },
  {
    id: "claude",
    label: "Claude",
    description: "Claude Code CLI interativo em DEV.",
  },
  {
    id: "codex",
    label: "Codex",
    description: "OpenAI Codex CLI no repositório.",
  },
  {
    id: "opencode",
    label: "OpenCode",
    description: "OpenCode CLI com AGENTS.md e MCP.",
  },
  {
    id: "hermes",
    label: "Hermes",
    description: "Hermes Agent TUI conectado ao gateway local.",
  },
];

const AGENT_PROFILE_TO_ASSIGNED_AGENT: Record<InterviewTerminalAgentProfile, string> = {
  agy: "antigravity",
  claude: "claude",
  codex: "codex",
  opencode: "opencode",
  hermes: "hermes",
};

function renderAgentIcon(agent: InterviewTerminalAgentProfile, size = 15): React.ReactNode {
  if (agent === "agy") return <IconSparkles size={size} />;
  if (agent === "claude") return <IconCodeAsterisk size={size} />;
  if (agent === "codex") return <IconBrandOpenai size={size} />;
  if (agent === "opencode") return <IconSourceCode size={size} />;
  return <IconRobot size={size} />;
}

function isSafeDevCwd(path?: string | null): boolean {
  const clean = (path || "").trim();
  return /^\/var\/www\/dev2?[-.][^/]+$/.test(clean);
}

function resolveDefaultDevCwd(defaultCwd?: string): string {
  const candidate = (defaultCwd || "").trim();
  if (isSafeDevCwd(candidate)) {
    return candidate;
  }
  const cleanDomain = resolveCurrentDomainTarget().replace(/^dev2?[-.]/, "") || "sf.redepronta.com";
  return `/var/www/dev-${cleanDomain}`;
}

function deriveDomainTargetFromCwd(cwd: string): string {
  const match = cwd.trim().match(/^\/var\/www\/dev2?[-.]([^/]+)$/);
  if (match && match[1]) {
    return match[1];
  }
  return resolveCurrentDomainTarget();
}

function extractApiErrorMessage(err: unknown, fallback: string): string {
  if (err && typeof err === "object") {
    const response = (err as { response?: { data?: { message?: string; detail?: string } } }).response;
    const msg = response?.data?.message || response?.data?.detail;
    if (typeof msg === "string" && msg.trim()) {
      return msg.trim();
    }
  }
  return fallback;
}

export const TaskPromptModal: React.FC<TaskPromptModalProps> = ({
  open,
  workspaceId,
  editingTask = null,
  defaultAgentProfile,
  defaultCwd,
  onClose,
  onSaved,
  onTerminalStarted,
  onOpenInAgentView,
}) => {
  const isEditMode = Boolean(editingTask);
  const [activeTab, setActiveTab] = useState<"prompt" | "terminal">("prompt");
  const [title, setTitle] = useState<string>("");
  const [prompt, setPrompt] = useState<string>("");
  const [tokensSavedTotal, setTokensSavedTotal] = useState<number>(0);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [copiedFeedback, setCopiedFeedback] = useState<boolean>(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState<boolean>(false);
  const [taskAssistants, setTaskAssistants] = useState<TaskAssistantOption[]>([]);
  const [loadingAssistants, setLoadingAssistants] = useState<boolean>(false);
  const [selectedAssistantId, setSelectedAssistantId] = useState<string>("");
  const [taskProjects, setTaskProjects] = useState<TaskProjectOption[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState<string>("");
  const [executionMode, setExecutionMode] = useState<"full" | "express">("full");
  const [solicitationRef, setSolicitationRef] = useState<string>("");

  const [selectedAgent, setSelectedAgent] = useState<InterviewTerminalAgentProfile>(
    defaultAgentProfile || "agy"
  );
  const [selectedCwd, setSelectedCwd] = useState<string>(() => resolveDefaultDevCwd(defaultCwd));
  const [terminalCatalog, setTerminalCatalog] = useState<TerminalCatalogPayload | null>(null);
  const [isStartingTerminal, setIsStartingTerminal] = useState<boolean>(false);
  const [terminalError, setTerminalError] = useState<string | null>(null);
  const [createdViaTerminalTask, setCreatedViaTerminalTask] = useState<{
    id: string;
    code?: string;
    formatted_number?: string;
    status?: string;
  } | null>(null);
  const [terminalSession, setTerminalSession] = useState<ActiveTerminalSessionState | null>(null);
  const [terminalWsStatus, setTerminalWsStatus] =
    useState<EmbeddedTerminalWsStatus>("connecting");

  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const terminalTitleInputRef = useRef<HTMLInputElement | null>(null);
  const terminalPaneRef = useRef<EmbeddedTerminalPaneHandle | null>(null);

  useEffect(() => {
    if (!open) return;
    setActiveTab("prompt");
    if (editingTask) {
      setTitle(editingTask.title || "");
      setPrompt(editingTask.instruction ?? editingTask.description ?? "");
      setSelectedAssistantId(editingTask.assistant_id || "");
      setSelectedProjectId(editingTask.project_id || "");
      setExecutionMode(editingTask.execution_mode === "express" ? "express" : "full");
      setSolicitationRef("");
    } else {
      setTitle("");
      setPrompt("");
      setSelectedAssistantId("");
      setSelectedProjectId("");
      setExecutionMode("full");
      setSolicitationRef("");
    }
    setSelectedAgent(defaultAgentProfile || "agy");
    setSelectedCwd(resolveDefaultDevCwd(defaultCwd));
    setTerminalCatalog(null);
    setIsStartingTerminal(false);
    setTerminalError(null);
    setCreatedViaTerminalTask(null);
    setTerminalSession(null);
    setTerminalWsStatus("connecting");
    setTokensSavedTotal(0);
    setFeedback(null);
    setCopiedFeedback(false);
    setErrorMessage(null);
    window.requestAnimationFrame(() => {
      textareaRef.current?.focus();
    });

    if (!workspaceId) {
      setTaskAssistants([]);
      return;
    }

    let cancelled = false;
    setLoadingAssistants(true);
    void (async () => {
      try {
        const res = await AXIOS_INSTANCE.get<TaskAssistantOption[]>(
          `/api/v1/workspaces/${workspaceId}/ai-assistants`,
          { params: { active_only: true, scope: "dev_tasks" } }
        );
        if (cancelled) return;
        const list = Array.isArray(res?.data) ? res.data : [];
        setTaskAssistants(list);
        const defaultAsst = list.find((a) => a.is_default) || list[0] || null;
        if (!editingTask?.assistant_id && defaultAsst) {
          setSelectedAssistantId(defaultAsst.id);
        }
      } catch {
        if (!cancelled) {
          setTaskAssistants([]);
        }
      } finally {
        if (!cancelled) {
          setLoadingAssistants(false);
        }
      }

      try {
        const projRes = await AXIOS_INSTANCE.get<{ items?: TaskProjectOption[] }>(
          `/api/v1/workspaces/${workspaceId}/projects`,
          { params: { limit: 100 } }
        );
        if (!cancelled) {
          const plist = Array.isArray(projRes?.data?.items) ? projRes.data.items : [];
          setTaskProjects(plist);
          if (!editingTask?.project_id && plist.length > 0) {
            setSelectedProjectId((prev) => prev || plist[0].id);
          }
        }
      } catch {
        if (!cancelled) {
          setTaskProjects([]);
        }
      }

      if (editingTask || cancelled) return;

      try {
        const catRes = await AXIOS_INSTANCE.get<TerminalCatalogPayload>(
          `/api/v1/workspaces/${workspaceId}/terminal/catalog`
        );
        if (cancelled || !catRes?.data) return;
        setTerminalCatalog(catRes.data);
      } catch {
        // Fallback silencioso: catálogo opcional para pré-visualizar disponibilidade e cwds
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [open, editingTask, workspaceId, defaultAgentProfile, defaultCwd]);

  const metrics = useMemo(() => {
    const tokens = estimatePromptTokens(prompt);
    const trimmed = prompt.trim();
    const words = trimmed ? trimmed.split(/\s+/).filter(Boolean).length : 0;
    const chars = prompt.length;
    const lines = prompt ? prompt.replace(/\r\n?/g, "\n").split("\n").length : 0;
    return { tokens, words, chars, lines };
  }, [prompt]);

  const cwdOptions = useMemo<SearchableOption[]>(() => {
    const fallbackCwd = resolveDefaultDevCwd(defaultCwd);
    const seen = new Set<string>();
    const opts: SearchableOption[] = [];

    const addOption = (path: string, label?: string) => {
      const clean = path.trim();
      if (!isSafeDevCwd(clean) || seen.has(clean)) return;
      seen.add(clean);
      opts.push({
        value: clean,
        label: label && label.trim() ? label.trim() : clean,
        subtitle: label && label.trim() !== clean ? clean : undefined,
      });
    };

    addOption(fallbackCwd, `Padrão DEV (${fallbackCwd})`);
    for (const item of terminalCatalog?.allowed_cwds || []) {
      addOption(item.path, item.label);
    }
    if (selectedCwd) {
      addOption(selectedCwd);
    }
    return opts;
  }, [defaultCwd, selectedCwd, terminalCatalog?.allowed_cwds]);

  const selectedAgentCatalogMeta = useMemo(() => {
    return terminalCatalog?.profiles?.find((p) => p.id === selectedAgent) || null;
  }, [terminalCatalog?.profiles, selectedAgent]);

  const handleAppendBlock = useCallback((template: string) => {
    setPrompt((prev) => {
      const cleaned = prev.replace(/[ \t]+$/g, "");
      if (!cleaned) return template;
      const sep = cleaned.endsWith("\n") ? "" : "\n";
      return `${cleaned}${sep}${template}`;
    });
    window.requestAnimationFrame(() => {
      const el = textareaRef.current;
      if (!el) return;
      el.focus();
      el.selectionStart = el.value.length;
      el.selectionEnd = el.value.length;
    });
  }, []);

  const handleCompactPrompt = useCallback(() => {
    const result = compactPromptForTokenEconomy(prompt);
    setPrompt(result.text);
    if (result.savedChars > 0) {
      setTokensSavedTotal((prev) => prev + result.savedTokens);
      setFeedback(
        `Prompt enxugado: -${result.savedTokens} ~tokens (-${result.savedChars} caracteres)`
      );
    } else {
      setFeedback("O prompt já está enxuto e livre de ruídos.");
    }
    window.setTimeout(() => setFeedback(null), 3200);
  }, [prompt]);

  const handleCopyPrompt = useCallback(async () => {
    const cleanPrompt = prompt.trim();
    if (!cleanPrompt) return;
    try {
      await navigator.clipboard.writeText(cleanPrompt);
      setCopiedFeedback(true);
      window.setTimeout(() => setCopiedFeedback(false), 1800);
    } catch {
      setErrorMessage("Não foi possível copiar o prompt para a área de transferência.");
    }
  }, [prompt]);

  const handleClearPrompt = useCallback(() => {
    setPrompt("");
    setFeedback(null);
    setErrorMessage(null);
    window.requestAnimationFrame(() => {
      textareaRef.current?.focus();
    });
  }, []);

  const assistantOptions = useMemo<SearchableOption[]>(() => {
    const opts: SearchableOption[] = taskAssistants.map((a) => ({
      value: a.id,
      label: a.name,
      subtitle: a.model_override || undefined,
    }));
    if (
      editingTask?.assistant_id &&
      !taskAssistants.some((a) => a.id === editingTask.assistant_id)
    ) {
      opts.unshift({
        value: editingTask.assistant_id,
        label: editingTask.assistant_name || "Assistente vinculado",
      });
    }
    return opts;
  }, [taskAssistants, editingTask?.assistant_id, editingTask?.assistant_name]);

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

  const handleSave = useCallback(async () => {
    const cleanPrompt = prompt.trim();
    if (!workspaceId || !cleanPrompt || isSaving) return;

    const resolvedTitle = title.trim() || deriveTaskTitleFromPrompt(cleanPrompt);
    setIsSaving(true);
    setErrorMessage(null);

    try {
      let res;
      if (editingTask) {
        const patchPayload: Record<string, unknown> = {
          title: resolvedTitle,
          instruction: cleanPrompt,
          description: cleanPrompt,
          ...(selectedProjectId ? { project_id: selectedProjectId } : {}),
        };
        if (selectedAssistantId) {
          patchPayload.assistant_id = selectedAssistantId;
        } else if (editingTask.assistant_id) {
          patchPayload.assistant_id = null;
        }
        res = await AXIOS_INSTANCE.patch(
          `/api/v1/workspaces/${workspaceId}/dev-tasks/${editingTask.id}`,
          patchPayload
        );
      } else if (createdViaTerminalTask) {
        const patchPayload: Record<string, unknown> = {
          title: resolvedTitle,
          instruction: cleanPrompt,
          description: cleanPrompt,
          ...(selectedAssistantId ? { assistant_id: selectedAssistantId } : {}),
        };
        res = await AXIOS_INSTANCE.patch(
          `/api/v1/workspaces/${workspaceId}/dev-tasks/${createdViaTerminalTask.id}`,
          patchPayload
        );
      } else {
        const chosenProj = taskProjects.find((p) => p.id === selectedProjectId);
        const solRefs = solicitationRef
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean);
        const postPayload: Record<string, unknown> = {
          title: resolvedTitle,
          instruction: cleanPrompt,
          description: cleanPrompt,
          slice_name: "core",
          task_type: "feature",
          priority: "medium",
          execution_mode: executionMode,
          initial_status: "new",
          domain_target: chosenProj?.domain || resolveCurrentDomainTarget(),
          ...(selectedProjectId ? { project_id: selectedProjectId } : {}),
          ...(solRefs.length > 0 ? { solicitation_refs: solRefs } : {}),
          ...(selectedAssistantId ? { assistant_id: selectedAssistantId } : {}),
          ...(defaultAgentProfile
            ? {
                agent_profile: defaultAgentProfile,
                assigned_agent: AGENT_PROFILE_TO_ASSIGNED_AGENT[defaultAgentProfile],
              }
            : {}),
        };
        res = await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${workspaceId}/dev-tasks`,
          postPayload
        );
      }

      window.dispatchEvent(
        new CustomEvent("softforge:dev-tasks-changed", {
          detail: { workspaceId },
        })
      );
      onSaved?.(res.data);
      onClose();
    } catch (err: unknown) {
      setErrorMessage(
        extractApiErrorMessage(err, "Não foi possível salvar a tarefa em 1. Aberta.")
      );
    } finally {
      setIsSaving(false);
    }
  }, [
    prompt,
    workspaceId,
    isSaving,
    title,
    editingTask,
    createdViaTerminalTask,
    selectedAssistantId,
    selectedProjectId,
    taskProjects,
    executionMode,
    solicitationRef,
    defaultAgentProfile,
    onSaved,
    onClose,
  ]);

  const handleCreateAndOpenTerminal = useCallback(async () => {
    if (!workspaceId || isStartingTerminal || terminalSession) return;
    const cleanTitle = title.trim();
    if (cleanTitle.length < 2) {
      setTerminalError(
        "Informe um título obrigatório (mínimo 2 caracteres) antes de abrir o Terminal."
      );
      window.requestAnimationFrame(() => {
        terminalTitleInputRef.current?.focus();
      });
      return;
    }

    if (selectedAgentCatalogMeta?.available === false) {
      setTerminalError(
        selectedAgentCatalogMeta.unavailable_reason ||
          `Agente '${selectedAgent}' indisponível no host no momento.`
      );
      return;
    }

    const resolvedCwd = resolveDefaultDevCwd(selectedCwd);
    const cleanPrompt = prompt.trim();
    setIsStartingTerminal(true);
    setTerminalError(null);

    try {
      let taskObj = createdViaTerminalTask;
      if (!taskObj) {
        const createRes = await AXIOS_INSTANCE.post<{
          id: string;
          code?: string;
          formatted_number?: string;
          status?: string;
          title?: string;
        }>(`/api/v1/workspaces/${workspaceId}/dev-tasks`, {
          title: cleanTitle,
          ...(cleanPrompt ? { instruction: cleanPrompt, description: cleanPrompt } : {}),
          slice_name: "core",
          task_type: "feature",
          priority: "medium",
          initial_status: "new",
          domain_target: deriveDomainTargetFromCwd(resolvedCwd),
          agent_profile: selectedAgent,
          assigned_agent: AGENT_PROFILE_TO_ASSIGNED_AGENT[selectedAgent],
          ...(selectedAssistantId ? { assistant_id: selectedAssistantId } : {}),
        });
        taskObj = createRes.data;
        setCreatedViaTerminalTask(taskObj);
      }

      if (taskObj.status !== "interview") {
        const moved = await startTaskInterviewStage(workspaceId, taskObj.id);
        taskObj = moved;
        setCreatedViaTerminalTask(moved);
      }

      const started = await startTaskInterviewTerminal(workspaceId, taskObj.id, {
        agent_profile: selectedAgent,
        cols: 120,
        rows: 34,
        resume_conversation: false,
        persistent: true,
        cwd: resolvedCwd,
        send_initial_prompt: Boolean(cleanPrompt),
      });

      setTerminalWsStatus("connecting");
      setTerminalSession({
        task: {
          id: started.task.id,
          code: started.task.code,
          formatted_number: started.task.formatted_number,
          title: started.task.title,
        },
        sessionId: started.session_id,
        agentProfile: started.agent_profile,
        cwd: started.cwd,
      });

      window.dispatchEvent(
        new CustomEvent("softforge:dev-tasks-changed", {
          detail: { workspaceId },
        })
      );
      onSaved?.(started.task);
      onTerminalStarted?.({
        task: started.task,
        sessionId: started.session_id,
        agentProfile: started.agent_profile,
      });
    } catch (err: unknown) {
      setTerminalError(
        extractApiErrorMessage(
          err,
          "Não foi possível criar a tarefa e iniciar o Terminal PTY."
        )
      );
    } finally {
      setIsStartingTerminal(false);
    }
  }, [
    workspaceId,
    isStartingTerminal,
    terminalSession,
    title,
    selectedAgentCatalogMeta,
    selectedAgent,
    selectedCwd,
    prompt,
    createdViaTerminalTask,
    selectedAssistantId,
    onSaved,
    onTerminalStarted,
  ]);

  const handleOpenInAgentViewClick = useCallback(() => {
    if (!terminalSession) return;
    if (onOpenInAgentView) {
      onOpenInAgentView({
        sessionId: terminalSession.sessionId,
        agentProfile: terminalSession.agentProfile,
      });
      return;
    }
    window.history.pushState(
      {},
      "",
      `/ia/${terminalSession.agentProfile}?session=${terminalSession.sessionId}`
    );
    window.dispatchEvent(new PopStateEvent("popstate"));
    onClose();
  }, [terminalSession, onOpenInAgentView, onClose]);

  const handleTextareaKeyDown = useCallback(
    (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
        e.preventDefault();
        void handleSave();
      }
    },
    [handleSave]
  );

  const taskRefLabel =
    editingTask?.formatted_number ||
    editingTask?.code ||
    terminalSession?.task.formatted_number ||
    terminalSession?.task.code ||
    createdViaTerminalTask?.formatted_number ||
    createdViaTerminalTask?.code;
  const isEditingDraft = isEditMode && editingTask?.status === "draft";
  const isInInterviewStage = Boolean(terminalSession || createdViaTerminalTask?.status === "interview");

  const activeAgentLabel =
    TERMINAL_AGENT_OPTIONS.find(
      (a) => a.id === (terminalSession?.agentProfile || selectedAgent)
    )?.label || selectedAgent;

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="xl"
      allowFullscreenToggle
      icon={activeTab === "terminal" && !isEditMode ? <IconTerminal2 size={18} /> : <IconPencil size={18} />}
      title={
        isEditMode
          ? `Editar Tarefa ${taskRefLabel ? `(${taskRefLabel})` : ""} — Editor de Prompt`
          : "Nova Tarefa — Editor de Prompt"
      }
      subtitle={
        isEditingDraft
          ? "Edite o rascunho em 1. Aberta antes de confirmar e iniciar a entrevista."
          : activeTab === "terminal" && !isEditMode
            ? "Registra a tarefa em 2. Entrevista e abre uma sessão PTY persistente vinculada em /ia/<agente>."
            : "Salva em 1. Aberta (confirmada) pronta para iniciar a entrevista com o agente."
      }
      subHeader={
        <div className="flex flex-wrap items-center justify-between gap-2.5">
          <div className="flex flex-wrap items-center gap-2 text-[11px]">
            {!isEditMode && (
              <div
                role="tablist"
                aria-label="Modo de abertura da tarefa"
                className="inline-flex items-center rounded-md border border-border bg-muted/40 p-0.5"
              >
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeTab === "prompt"}
                  data-testid="task-modal-tab-prompt"
                  onClick={() => setActiveTab("prompt")}
                  className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 text-xs font-medium transition-colors ${
                    activeTab === "prompt"
                      ? "bg-background text-foreground shadow-2xs"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  <IconPencil size={13} />
                  <span>Prompt</span>
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeTab === "terminal"}
                  data-testid="task-modal-tab-terminal"
                  onClick={() => setActiveTab("terminal")}
                  className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 text-xs font-medium transition-colors ${
                    activeTab === "terminal"
                      ? "bg-background text-foreground shadow-2xs"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  <IconTerminal2 size={13} />
                  <span>Terminal</span>
                </button>
              </div>
            )}

            <span
              data-testid="task-prompt-stage-pill"
              className="inline-flex items-center gap-1.5 rounded border border-border bg-muted/40 px-2 py-0.5 font-medium text-foreground"
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  isEditingDraft
                    ? "bg-slate-400"
                    : isInInterviewStage
                      ? "bg-amber-500"
                      : "bg-indigo-500"
                }`}
              />
              <span>
                {isEditingDraft
                  ? "1. Aberta · Rascunho"
                  : isInInterviewStage
                    ? `2. Entrevista${taskRefLabel ? ` · ${taskRefLabel}` : ""}`
                    : "1. Aberta"}
              </span>
            </span>

            {(isEditMode || activeTab === "prompt") && (
              <>
                <span
                  data-testid="task-prompt-tokens"
                  className="font-mono font-semibold text-foreground tabular-nums"
                >
                  ~{metrics.tokens} tokens
                </span>
                <span className="text-muted-foreground font-mono tabular-nums">
                  {metrics.words} palavras • {metrics.chars} caracteres • {metrics.lines} linhas
                </span>
                {tokensSavedTotal > 0 && (
                  <span className="font-mono text-emerald-600 dark:text-emerald-400">
                    (-{tokensSavedTotal} ~tokens economizados)
                  </span>
                )}
              </>
            )}
          </div>

          {(isEditMode || activeTab === "prompt") && (
            <div className="flex flex-wrap items-center gap-1.5">
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={!prompt.trim() || isSaving}
                onClick={handleCompactPrompt}
                className="h-7 gap-1 px-2.5 text-[11px]"
                title="Remove espaços redundantes, excesso de quebras e blocos vazios para economizar tokens"
              >
                <IconSparkles size={13} className="text-primary" />
                <span>Enxugar Prompt</span>
              </Button>
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={!prompt.trim() || isSaving}
                onClick={() => void handleCopyPrompt()}
                className="h-7 gap-1 px-2.5 text-[11px]"
                title="Copiar texto do prompt"
              >
                {copiedFeedback ? (
                  <>
                    <IconCheck size={13} className="text-emerald-500" />
                    <span>Copiado</span>
                  </>
                ) : (
                  <>
                    <IconCopy size={13} />
                    <span>Copiar</span>
                  </>
                )}
              </Button>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                disabled={!prompt || isSaving}
                onClick={handleClearPrompt}
                className="h-7 gap-1 px-2 text-[11px] text-muted-foreground hover:text-destructive"
                title="Limpar área do prompt"
              >
                <IconTrash size={13} />
                <span>Limpar</span>
              </Button>
            </div>
          )}
        </div>
      }
      footer={
        isEditMode || activeTab === "prompt" ? (
          <>
            <div className="flex flex-wrap items-center gap-2 text-[11px]">
              <span className="font-mono text-muted-foreground">Ctrl+Enter para salvar</span>
              {feedback && (
                <span className="text-emerald-600 dark:text-emerald-400 font-medium">
                  {feedback}
                </span>
              )}
            </div>
            <div className="flex items-center gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={onClose}
                disabled={isSaving}
                className="h-8 text-xs"
              >
                Cancelar
              </Button>
              <Button
                type="button"
                size="sm"
                disabled={isSaving || !prompt.trim()}
                onClick={() => void handleSave()}
                className="h-8 text-xs gap-1.5"
              >
                <IconPencil size={14} />
                <span>{isSaving ? "Salvando..." : "Salvar"}</span>
              </Button>
            </div>
          </>
        ) : (
          <>
            <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
              {terminalSession ? (
                <span>Sessão PTY persistente ativa — fechar o modal mantém o terminal vivo em /ia/{terminalSession.agentProfile}.</span>
              ) : (
                <span>Registra a tarefa em 2. Entrevista sem liberar escrita no safety-gate.</span>
              )}
            </div>
            <div className="flex items-center gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={onClose}
                disabled={isStartingTerminal}
                className="h-8 text-xs"
              >
                {terminalSession ? "Fechar" : "Cancelar"}
              </Button>
              {terminalSession ? (
                <Button
                  type="button"
                  size="sm"
                  data-testid="task-terminal-footer-open-btn"
                  onClick={handleOpenInAgentViewClick}
                  className="h-8 text-xs gap-1.5"
                >
                  <IconExternalLink size={14} />
                  <span>Abrir em /ia/{terminalSession.agentProfile}</span>
                </Button>
              ) : (
                <Button
                  type="button"
                  size="sm"
                  data-testid="task-terminal-create-start-btn"
                  disabled={isStartingTerminal}
                  onClick={() => void handleCreateAndOpenTerminal()}
                  className="h-8 text-xs gap-1.5"
                >
                  <IconPlayerPlay size={14} />
                  <span>
                    {isStartingTerminal
                      ? "Criando e abrindo Terminal..."
                      : "Criar tarefa e abrir Terminal"}
                  </span>
                </Button>
              )}
            </div>
          </>
        )
      }
    >
      {(isEditMode || activeTab === "prompt") && (
        <div className="space-y-4">
          {errorMessage && (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2.5 text-xs text-destructive"
            >
              <IconAlertTriangle size={15} className="shrink-0 mt-0.5" />
              <span>{errorMessage}</span>
            </div>
          )}

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div className="space-y-1.5" data-testid="task-prompt-project-field">
              <label className="block text-xs font-medium text-foreground">
                Projeto *
              </label>
              <SearchableSelect
                options={taskProjects.map((p) => ({
                  value: p.id,
                  label: p.domain ? `${p.name} (${p.domain})` : p.name,
                }))}
                value={selectedProjectId}
                onChange={setSelectedProjectId}
                placeholder="Selecione o projeto alvo..."
                disabled={isSaving}
              />
            </div>

            {!isEditMode && (
              <div className="space-y-1.5" data-testid="task-prompt-mode-field">
                <label className="block text-xs font-medium text-foreground">
                  Via de Execução
                </label>
                <SearchableSelect
                  options={[
                    { value: "full", label: "Via Completa (Entrevista → Plano → Execução)" },
                    { value: "express", label: "Via Expressa (Execução direta → Homologação)" },
                  ]}
                  value={executionMode}
                  onChange={(val) => setExecutionMode(val === "express" ? "express" : "full")}
                  placeholder="Selecione a via..."
                  disabled={isSaving}
                />
              </div>
            )}
          </div>

          {!isEditMode && (
            <div className="space-y-1.5">
              <label
                htmlFor="task-prompt-solicitation"
                className="block text-xs font-medium text-foreground"
              >
                Solicitação de origem (opcional)
              </label>
              <ClearableInput
                id="task-prompt-solicitation"
                value={solicitationRef}
                onChange={(e) => setSolicitationRef(e.target.value)}
                onClear={() => setSolicitationRef("")}
                disabled={isSaving}
                placeholder="Ex.: SOL-0001 (ou múltiplos separados por vírgula)"
              />
            </div>
          )}

          <div className="space-y-1.5">
            <label
              htmlFor="task-prompt-title"
              className="block text-xs font-medium text-foreground"
            >
              Título (opcional)
            </label>
            <ClearableInput
              id="task-prompt-title"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              onClear={() => setTitle("")}
              disabled={isSaving}
              placeholder="Opcional — se vazio, será derivado automaticamente da 1ª linha do prompt"
            />
            <p className="text-[11px] text-muted-foreground">
              Deixe em branco para gerar um título automático a partir da primeira linha do prompt.
            </p>
          </div>

          {assistantOptions.length > 0 ? (
            <div className="space-y-1.5" data-testid="task-prompt-assistant-field">
              <label className="block text-xs font-medium text-foreground">
                Assistente de Tarefas de IA
              </label>
              <SearchableSelect
                options={assistantOptions}
                value={selectedAssistantId}
                onChange={setSelectedAssistantId}
                placeholder="Selecionar assistente..."
                disabled={isSaving}
              />
            </div>
          ) : (
            !loadingAssistants && (
              <div
                data-testid="task-prompt-no-assistant-notice"
                className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground"
              >
                <span className="flex items-center gap-1.5">
                  <IconRobot size={14} className="shrink-0 text-amber-600 dark:text-amber-400" />
                  <span>
                    Nenhum assistente marcado para <strong>Tarefas de IA</strong>. A tarefa ainda pode ser salva normalmente.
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

          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                Blocos de Estrutura
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              {PROMPT_STRUCTURE_BLOCKS.map((block) => (
                <Button
                  key={block.id}
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={isSaving}
                  onClick={() => handleAppendBlock(block.template)}
                  title={block.description}
                  className="h-7 gap-1 px-2.5 text-[11px]"
                >
                  <IconPlus size={12} className="text-primary" />
                  <span>{block.label.replace(/^\+\s*/, "")}</span>
                </Button>
              ))}
            </div>
          </div>

          <div className="space-y-1.5">
            <label
              htmlFor="task-prompt-textarea"
              className="block text-xs font-medium text-foreground"
            >
              Prompt da Tarefa
            </label>
            <textarea
              id="task-prompt-textarea"
              ref={textareaRef}
              rows={12}
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              onKeyDown={handleTextareaKeyDown}
              disabled={isSaving}
              placeholder="Descreva o objetivo, arquivos/rotas envolvidas, restrições e validação esperada..."
              className="w-full min-h-[260px] rounded-md border border-input bg-background px-3.5 py-2.5 font-mono text-xs leading-relaxed text-foreground placeholder:text-muted-foreground focus:border-primary focus:outline-hidden resize-y"
            />
          </div>
        </div>
      )}

      {!isEditMode && activeTab === "terminal" && !terminalSession && (
        <div data-testid="task-terminal-prestart" className="space-y-4 text-xs">
          {terminalError && (
            <div
              role="alert"
              data-testid="task-terminal-error"
              className="flex items-start gap-2 rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2.5 text-xs text-destructive"
            >
              <IconAlertTriangle size={15} className="shrink-0 mt-0.5" />
              <span>{terminalError}</span>
            </div>
          )}

          <div className="space-y-1.5">
            <label
              htmlFor="task-terminal-title"
              className="block text-xs font-medium text-foreground"
            >
              Título (obrigatório)
            </label>
            <ClearableInput
              id="task-terminal-title"
              ref={terminalTitleInputRef}
              value={title}
              onChange={(e) => {
                setTitle(e.target.value);
                if (terminalError) setTerminalError(null);
              }}
              onClear={() => setTitle("")}
              disabled={isStartingTerminal}
              placeholder="Descreva resumidamente a tarefa antes de abrir o terminal"
            />
          </div>

          <div className="space-y-2">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-medium text-foreground">
                Agente do Terminal
              </span>
              <span className="text-[11px] text-muted-foreground">
                Pré-selecionado da tela atual, editável livremente.
              </span>
            </div>
            <div
              role="radiogroup"
              aria-label="Agente do terminal"
              className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2"
            >
              {TERMINAL_AGENT_OPTIONS.map((ag) => {
                const isSelected = selectedAgent === ag.id;
                const catMeta = terminalCatalog?.profiles?.find((p) => p.id === ag.id);
                const isUnavailable = catMeta?.available === false;
                return (
                  <button
                    key={ag.id}
                    type="button"
                    role="radio"
                    aria-checked={isSelected}
                    data-testid={`task-terminal-agent-${ag.id}`}
                    disabled={isStartingTerminal}
                    onClick={() => {
                      setSelectedAgent(ag.id);
                      if (terminalError) setTerminalError(null);
                    }}
                    className={`rounded-md border p-3 text-left transition-colors space-y-1 ${
                      isSelected
                        ? "border-primary bg-primary/10 text-foreground"
                        : "border-border bg-background text-muted-foreground hover:border-border/80 hover:text-foreground"
                    } ${isUnavailable ? "opacity-65" : ""}`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="flex items-center gap-2 font-semibold text-xs text-foreground">
                        <span className="text-primary">{renderAgentIcon(ag.id, 15)}</span>
                        <span>{ag.label}</span>
                      </span>
                      {isUnavailable && (
                        <span className="text-[10px] font-medium text-destructive">
                          Indisponível
                        </span>
                      )}
                    </div>
                    <p className="text-[11px] text-muted-foreground leading-snug">
                      {catMeta?.unavailable_reason || ag.description}
                    </p>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="space-y-1.5" data-testid="task-terminal-cwd-field">
            <label className="flex items-center gap-1.5 text-xs font-medium text-foreground">
              <IconFolder size={14} className="text-muted-foreground" />
              <span>Diretório DEV (cwd)</span>
            </label>
            <SearchableSelect
              options={cwdOptions}
              value={selectedCwd}
              onChange={(val) => setSelectedCwd(val)}
              placeholder="Selecionar diretório DEV..."
              disabled={isStartingTerminal}
            />
          </div>

          <div
            data-testid="task-terminal-prompt-mode-notice"
            className="rounded-md border border-border bg-muted/35 px-3 py-2.5 text-[11px] text-muted-foreground"
          >
            {prompt.trim() ? (
              <span>
                O conteúdo da aba <strong>Prompt</strong> será enviado como instrução inicial da entrevista ao abrir o Terminal.
              </span>
            ) : (
              <span>
                A aba <strong>Prompt</strong> está vazia — o TUI abrirá limpo em <strong>2. Entrevista</strong> sem prompt automático.
              </span>
            )}
          </div>
        </div>
      )}

      {!isEditMode && terminalSession && (
        <div
          data-testid="task-terminal-active-container"
          className={activeTab === "terminal" ? "space-y-3" : "hidden"}
        >
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-muted/30 px-3 py-2 text-xs">
            <div className="flex flex-wrap items-center gap-2 min-w-0">
              <span className="inline-flex items-center gap-1.5 font-mono font-semibold text-foreground">
                {renderAgentIcon(terminalSession.agentProfile, 14)}
                <span>{terminalSession.task.formatted_number || terminalSession.task.code || "TAREFA"}</span>
              </span>
              <span className="text-muted-foreground">•</span>
              <span className="font-medium text-foreground">{activeAgentLabel}</span>
              <span className="text-muted-foreground">•</span>
              <span className="font-mono text-[11px] text-muted-foreground truncate max-w-[260px]">
                {terminalSession.cwd}
              </span>
              <span className="inline-flex items-center gap-1 text-[11px] text-muted-foreground">
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    terminalWsStatus === "connected"
                      ? "bg-emerald-500"
                      : terminalWsStatus === "connecting"
                        ? "bg-amber-500"
                        : "bg-slate-400"
                  }`}
                />
                <span>
                  {terminalWsStatus === "connected"
                    ? "Conectado"
                    : terminalWsStatus === "connecting"
                      ? "Conectando..."
                      : "Desconectado"}
                </span>
              </span>
            </div>

            <Button
              type="button"
              size="sm"
              variant="outline"
              data-testid="task-terminal-open-agent-view-btn"
              onClick={handleOpenInAgentViewClick}
              className="h-7 gap-1.5 px-2.5 text-[11px]"
            >
              <IconExternalLink size={13} />
              <span>Abrir em /ia/{terminalSession.agentProfile}</span>
            </Button>
          </div>

          {LazyEmbeddedTerminalPane && (
            <div
              data-testid="task-terminal-pane-wrapper"
              className="flex flex-col h-[500px] min-h-[380px] overflow-hidden rounded-md border border-border bg-background"
            >
              <React.Suspense
                fallback={
                  <div className="p-4 text-xs text-muted-foreground">
                    Carregando terminal do agente...
                  </div>
                }
              >
                <LazyEmbeddedTerminalPane
                  ref={terminalPaneRef}
                  workspaceId={workspaceId}
                  sessionId={terminalSession.sessionId}
                  profile={terminalSession.agentProfile}
                  active={open && activeTab === "terminal"}
                  showCompactToolbar
                  agentLabel={activeAgentLabel}
                  agentIcon={renderAgentIcon(terminalSession.agentProfile, 14)}
                  cwd={terminalSession.cwd}
                  onStatusChange={setTerminalWsStatus}
                  containerClassName="bg-card"
                />
              </React.Suspense>
            </div>
          )}
        </div>
      )}
    </Modal>
  );
};
