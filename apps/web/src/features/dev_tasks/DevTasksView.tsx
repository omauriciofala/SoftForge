import React, { useEffect, useMemo, useState } from "react";
import {
  IconAlertTriangle,
  IconCheck,
  IconCopy,
  IconEye,
  IconFileCode,
  IconFileDescription,
  IconFolders,
  IconGitCommit,
  IconHistory,
  IconListDetails,
  IconMessages,
  IconPencil,
  IconPlayerPause,
  IconPlayerPlay,
  IconRefresh,
  IconRobot,
  IconRotate2,
  IconTerminal2,
  IconTrash,
  IconX,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { useIsMobile } from "@/core/mobile/useIsMobile";
import { useRouter } from "@/core/router";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import {
  DataTableCard,
  EmptyState,
  type DataTableSortState,
  parseDateSortTimestamp,
} from "@/components/ui/data-table-card";
import { MarkdownRenderer } from "@/components/ui/markdown-renderer";
import { Modal } from "@/components/ui/modal";
import { ListingFilters, ListingHeader } from "@/components/ui/page-header";
import {
  PeriodListingFilters,
  formatDateBrShort,
  matchesIsoDatePeriod,
  type PeriodFilterChip,
} from "@/components/ui/period-listing-filters";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { parseAppRouteSegments } from "@/features/registry";
import { EntityAttachments } from "@/features/storage/EntityAttachments";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import {
  type DevTaskExecuteResponse,
  ExecuteTaskModal,
  resolveDefaultAgentProfile,
} from "./ExecuteTaskModal";
import { describeRemoteState } from "./remoteExecution";
import {
  type InterviewTabKey,
  InterviewWorkspaceModal,
} from "./InterviewWorkspaceModal";
import { AnswerQuestionModal } from "./AnswerQuestionModal";
import { type AnswerQuestionResponse, resumeTaskConversation } from "./interviewApi";
import { TaskPromptModal } from "./TaskPromptModal";
import type { DevTaskSelfEvaluation } from "./interviewUtils";
import { estimatePromptTokens } from "./promptEditorUtils";
import {
  getSliceRouteForProfile,
  type TerminalSessionItem,
} from "@/features/terminal/terminalUtils";

export { DEV_TASKS_SUB_NAV, FEATURE_META } from "./meta";

export function resolveLiveExecutionSession(
  task: Pick<DevTask, "id" | "code" | "terminal_session_id">,
  sessions: TerminalSessionItem[]
): TerminalSessionItem | null {
  const alive = sessions.filter((s) => s.is_alive === true);
  if (alive.length === 0) return null;

  const sid = (task.terminal_session_id || "").trim();
  if (sid) {
    const byId = alive.find((s) => s.id === sid);
    if (byId) return byId;
  }

  const byTaskId = alive.find((s) => s.task_id === task.id);
  if (byTaskId) return byTaskId;

  const cleanCode = (task.code || "").trim().toUpperCase();
  if (cleanCode) {
    const byCode = alive.find(
      (s) => (s.task_code || "").trim().toUpperCase() === cleanCode
    );
    if (byCode) return byCode;
  }

  return null;
}

const DEV_TASKS_TABLE_KEY = "dev-tasks";

type StatusFilterKey =
  | "all"
  | "new"
  | "draft"
  | "interview"
  | "planned"
  | "in_progress"
  | "review"
  | "completed"
  | "blocked";

const SUB_ROUTE_TO_STATUS: Record<string, StatusFilterKey> = {
  todas: "all",
  all: "all",
  abertas: "new",
  aberta: "new",
  nova: "new",
  new: "new",
  rascunho: "draft",
  draft: "draft",
  entrevista: "interview",
  interview: "interview",
  plano: "planned",
  planned: "planned",
  pendentes: "planned",
  todo: "planned",
  execucao: "in_progress",
  "em-execucao": "in_progress",
  in_progress: "in_progress",
  homologacao: "review",
  review: "review",
  concluidas: "completed",
  completed: "completed",
  bloqueadas: "blocked",
  blocked: "blocked",
};

export interface DevTaskNote {
  id: string;
  task_id: string;
  author: string;
  note_type: "progress" | "decision" | "blocker" | "verification" | "homologation";
  content: string;
  created_at: string;
}

export interface DevTaskSubtask {
  id: string;
  task_number: number;
  code?: string;
  formatted_number: string;
  parent_task_id?: string | null;
  slice_name: string;
  title: string;
  instruction: string | null;
  status: string;
  priority: string;
  task_type: string;
  assigned_agent: string | null;
  verification_command: string | null;
  delivery_summary?: string | null;
  dev_commit_sha?: string | null;
  created_at: string;
  updated_at: string;
}

export interface DevTask {
  id: string;
  task_number: number;
  code?: string;
  formatted_number: string;
  terminal_session_id?: string | null;
  agent_conversation_id?: string | null;
  agent_profile?: string | null;
  parent_task_id?: string | null;
  slice_name: string;
  workspace_id: string;
  project_id: string | null;
  project_name?: string | null;
  project_slug?: string | null;
  project_dev_path?: string | null;
  project_execution_host?: string | null;
  execution_host?: string | null;
  remote_state?: "queued" | "running" | "cancelling" | null;
  executor_online?: boolean | null;
  assistant_id?: string | null;
  assistant_name?: string | null;
  title: string;
  instruction: string | null;
  description: string | null;
  interview_summary?: string | null;
  plan_markdown?: string | null;
  execution_prompt?: string | null;
  self_evaluation?: DevTaskSelfEvaluation | null;
  delivery_summary?: string | null;
  dev_commit_sha?: string | null;
  prod_version?: string | null;
  domain_target?: string;
  task_type: "feature" | "bugfix" | "refactor" | "test" | "doc" | "chore";
  priority: "low" | "medium" | "high" | "urgent";
  execution_mode?: "full" | "express" | string;
  solicitation_codes?: string[];
  status:
    | "new"
    | "draft"
    | "interview"
    | "planned"
    | "todo"
    | "in_progress"
    | "review"
    | "completed"
    | "failed"
    | "blocked"
    | "cancelled";
  target_files: string[];
  acceptance_criteria: string[];
  verification_command: string | null;
  verification_output: string | null;
  git_branch: string | null;
  assigned_agent: string | null;
  auto_execute?: boolean;
  auto_execute_timeout_minutes?: number | null;
  dispatch_status?: string | null;
  dispatched_at?: string | null;
  dispatch_error?: string | null;
  created_by_actor?: string | null;
  dispatched_by_actor?: string | null;
  verification_status?: string | null;
  created_by_id: string | null;
  created_at: string;
  updated_at: string;
  subtasks_total?: number;
  subtasks_completed?: number;
  subtasks?: DevTaskSubtask[];
  notes: DevTaskNote[];
}

const REMOTE_REFRESH_MS = 10_000;

const TASK_TYPE_LABELS: Record<string, string> = {
  feature: "Feature",
  bugfix: "Bugfix",
  refactor: "Refactor",
  test: "Test",
  doc: "Doc",
  chore: "Chore",
};

const PRIORITY_META: Record<string, { label: string; className: string }> = {
  urgent: { label: "Urgente", className: "font-bold text-red-600 dark:text-red-400" },
  high: { label: "Alta", className: "font-semibold text-amber-600 dark:text-amber-400" },
  medium: { label: "Média", className: "font-medium text-primary" },
  low: { label: "Baixa", className: "text-muted-foreground" },
};

const STATUS_META: Record<string, { label: string; dotClass: string; textClass: string }> = {
  new: {
    label: "1. Aberta",
    dotClass: "bg-indigo-500",
    textClass: "font-medium text-indigo-600 dark:text-indigo-400",
  },
  draft: {
    label: "1. Aberta · Rascunho",
    dotClass: "bg-slate-400",
    textClass: "text-muted-foreground",
  },
  interview: {
    label: "2. Entrevista",
    dotClass: "bg-sky-500",
    textClass: "font-medium text-sky-600 dark:text-sky-400",
  },
  planned: {
    label: "3. Plano",
    dotClass: "bg-zinc-400",
    textClass: "text-muted-foreground",
  },
  todo: {
    label: "3. Plano",
    dotClass: "bg-zinc-400",
    textClass: "text-muted-foreground",
  },
  in_progress: {
    label: "4. Em Execução",
    dotClass: "bg-blue-500 animate-pulse",
    textClass: "font-semibold text-blue-600 dark:text-blue-400",
  },
  review: {
    label: "5. Homologação",
    dotClass: "bg-amber-500",
    textClass: "font-semibold text-amber-600 dark:text-amber-400",
  },
  completed: {
    label: "6. Concluída",
    dotClass: "bg-emerald-500",
    textClass: "font-semibold text-emerald-600 dark:text-emerald-400",
  },
  blocked: {
    label: "Bloqueada",
    dotClass: "bg-red-500",
    textClass: "font-semibold text-red-600 dark:text-red-400",
  },
  failed: {
    label: "Falhou",
    dotClass: "bg-red-600",
    textClass: "font-semibold text-red-600 dark:text-red-400",
  },
  cancelled: {
    label: "Cancelada",
    dotClass: "bg-zinc-400",
    textClass: "line-through text-muted-foreground",
  },
};

const PIPELINE_STAGES: { key: string; label: string }[] = [
  { key: "new", label: "1. Aberta" },
  { key: "interview", label: "2. Entrevista" },
  { key: "planned", label: "3. Plano" },
  { key: "in_progress", label: "4. Em Execução" },
  { key: "review", label: "5. Homologação" },
  { key: "completed", label: "6. Concluída" },
];

function formatTaskNumber(task: { code?: string; formatted_number?: string; task_number?: number }): string {
  if (task.code) return task.code;
  if (task.formatted_number) return task.formatted_number;
  const num = task.task_number || 1;
  return `#${String(num).padStart(3, "0")}`;
}

function getTaskInstruction(task: DevTask): string {
  return (task.instruction || task.description || "").trim();
}

function normalizeStatusKey(status: string): string {
  if (status === "abertas" || status === "aberta" || status === "nova") return "new";
  if (status === "rascunho") return "draft";
  if (status === "todo") return "planned";
  if (status === "homologation") return "review";
  return status;
}

export function canDeleteDevTask(task: DevTask, workspaceRole?: string | null): boolean {
  const status = normalizeStatusKey(task.status);
  const role = (workspaceRole || "").trim().toLowerCase();
  if (!role || role === "viewer") return false;
  if (status === "draft" || status === "new") {
    return role === "owner" || role === "admin" || role === "member";
  }
  if (status === "interview" || status === "planned") {
    return role === "owner" || role === "admin";
  }
  return false;
}

function getDeleteModalMeta(task: DevTask | null): { title: string; description: string } {
  const status = task ? normalizeStatusKey(task.status) : "draft";
  if (status === "draft") {
    return {
      title: "Excluir Rascunho",
      description:
        "Deseja realmente excluir permanentemente este rascunho da fila de tarefas? Esta ação não pode ser desfeita.",
    };
  }
  if (status === "interview") {
    return {
      title: "Excluir Tarefa",
      description:
        "Deseja realmente excluir permanentemente esta tarefa no estágio 2. Entrevista? O histórico de entrevista vinculado também será removido e esta ação não pode ser desfeita.",
    };
  }
  if (status === "planned") {
    return {
      title: "Excluir Tarefa",
      description:
        "Deseja realmente excluir permanentemente esta tarefa no estágio 3. Plano? O plano vinculado na fila será removido permanentemente e esta ação não pode ser desfeita.",
    };
  }
  return {
    title: "Excluir Tarefa",
    description:
      "Deseja realmente excluir permanentemente esta tarefa no estágio 1. Aberta da fila? Esta ação não pode ser desfeita.",
  };
}

export const DevTasksView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const { pathname, segments, search, navigate } = useRouter();
  const isMobile = useIsMobile();
  const [tasks, setTasks] = useState<DevTask[]>([]);
  const [projectsList, setProjectsList] = useState<
    Array<{ id: string; name: string; slug: string; domain?: string | null }>
  >([]);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const activeSubRoute = parseAppRouteSegments(segments).subSegment || "todas";
  const statusTab: StatusFilterKey = SUB_ROUTE_TO_STATUS[activeSubRoute] || "all";

  const [projectFilter, setProjectFilter] = useState<string>(
    () => new URLSearchParams(search).get("project") || ""
  );
  const [sliceFilter, setSliceFilter] = useState<string>("");
  const [typeFilter, setTypeFilter] = useState<string>("");
  const [priorityFilter, setPriorityFilter] = useState<string>("");
  const [periodFilter, setPeriodFilter] = useState<string>("all");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [page, setPage] = useState<number>(1);
  const [dateSort, setDateSort] = useState<DataTableSortState | null>(null);
  const pageSize = 15;

  useEffect(() => {
    const paramProj = new URLSearchParams(search).get("project") || "";
    setProjectFilter((prev) => (prev === paramProj ? prev : paramProj));
  }, [search]);

  // Normaliza URL legada ?project=<uuid> (ou slug com capitalização divergente) para ?project=<slug>
  useEffect(() => {
    const cleanFilter = projectFilter.trim();
    if (!cleanFilter) return;
    const fromProjects = projectsList.find(
      (p) => p.id === cleanFilter || p.slug.toLowerCase() === cleanFilter.toLowerCase()
    );
    const fallbackSlug =
      fromProjects?.slug ||
      tasks.find((t) => t.project_id === cleanFilter && Boolean(t.project_slug))?.project_slug ||
      "";
    if (!fallbackSlug || fallbackSlug === cleanFilter) return;
    const params = new URLSearchParams(search);
    params.set("project", fallbackSlug);
    const qs = params.toString();
    setProjectFilter(fallbackSlug);
    navigate(qs ? `${pathname}?${qs}` : pathname, { replace: true });
  }, [projectFilter, projectsList, tasks, search, pathname, navigate]);

  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(null);
  const [selectedTaskDetail, setSelectedTaskDetail] = useState<DevTask | null>(null);
  const [copiedRef, setCopiedRef] = useState<string | null>(null);
  const [copiedExecRef, setCopiedExecRef] = useState<string | null>(null);
  const [copiedConversationRef, setCopiedConversationRef] = useState<string | null>(null);
  const [resumingTaskId, setResumingTaskId] = useState<string | null>(null);
  const [openingExecutionTaskId, setOpeningExecutionTaskId] = useState<string | null>(null);
  const [noActiveSessionNotice, setNoActiveSessionNotice] = useState<{
    taskId: string;
    message: string;
  } | null>(null);

  useEffect(() => {
    if (noActiveSessionNotice && selectedTaskId !== noActiveSessionNotice.taskId) {
      setNoActiveSessionNotice(null);
    }
  }, [selectedTaskId, noActiveSessionNotice]);

  // Estado de homologação (Concluir / Devolver) e disparo PTY (ExecuteTaskModal)
  const [isApproving, setIsApproving] = useState(false);
  const [showReturnForm, setShowReturnForm] = useState(false);
  const [returnReason, setReturnReason] = useState("");
  const [isReturning, setIsReturning] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [executeModalTask, setExecuteModalTask] = useState<DevTask | null>(null);
  const [isPromptModalOpen, setIsPromptModalOpen] = useState(false);
  const [editingDraftTask, setEditingDraftTask] = useState<DevTask | null>(null);
  const [deletingDraftTask, setDeletingDraftTask] = useState<DevTask | null>(null);
  const [isDeletingDraft, setIsDeletingDraft] = useState(false);
  const [isTransitioningTask, setIsTransitioningTask] = useState(false);
  const [copiedPromptRef, setCopiedPromptRef] = useState<string | null>(null);
  const [copiedExecPromptRef, setCopiedExecPromptRef] = useState<string | null>(null);
  const [interviewModalTask, setInterviewModalTask] = useState<DevTask | null>(null);
  const [interviewInitialTab, setInterviewInitialTab] = useState<InterviewTabKey>("terminal");
  const [showReopenForm, setShowReopenForm] = useState(false);
  const [reopenReason, setReopenReason] = useState("");
  const [isReopening, setIsReopening] = useState(false);
  const [answeringQuestion, setAnsweringQuestion] = useState<string | null>(null);
  const [answerFeedback, setAnswerFeedback] = useState<string | null>(null);
  const [executionBanner, setExecutionBanner] = useState<{
    taskCode: string;
    agentRoute: string | null;
    agentProfile: string;
    executionHost?: string | null;
  } | null>(null);
  const [cancellingTask, setCancellingTask] = useState<DevTask | null>(null);
  const [isCancellingExecution, setIsCancellingExecution] = useState(false);
  const [autoDispatchSettings, setAutoDispatchSettings] = useState<{
    enabled: boolean;
    default_timeout_minutes: number;
    global_env_enabled: boolean;
    effective_enabled: boolean;
  } | null>(null);
  const [togglingAutoDispatch, setTogglingAutoDispatch] = useState(false);

  const fetchTasks = async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await AXIOS_INSTANCE.get<{ items: DevTask[]; total: number }>(
        `/api/v1/workspaces/${activeWorkspace.id}/dev-tasks?limit=100&root_only=true`
      );
      const items = res.data.items || [];
      setTasks(items);
      window.dispatchEvent(
        new CustomEvent("softforge:dev-tasks-changed", {
          detail: { workspaceId: activeWorkspace.id },
        })
      );
    } catch (err: unknown) {
      console.error("Erro ao listar tarefas autônomas do agente:", err);
      setErrorMsg("Não foi possível carregar a fila de tarefas.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void fetchTasks();
  }, [activeWorkspace?.id]);

  // Com tarefa na fila remota, atualiza sozinho: quem muda a situação é o outro servidor.
  const hasRemoteActivity = tasks.some((t) => Boolean(t.remote_state));
  useEffect(() => {
    const workspaceId = activeWorkspace?.id;
    if (!workspaceId || !hasRemoteActivity) return;
    let cancelled = false;
    const timer = window.setInterval(() => {
      if (document.hidden) return;
      void (async () => {
        const base = `/api/v1/workspaces/${workspaceId}/dev-tasks`;
        try {
          const [list, detail] = await Promise.all([
            AXIOS_INSTANCE.get<{ items: DevTask[] }>(`${base}?limit=100&root_only=true`),
            selectedTaskId ? AXIOS_INSTANCE.get<DevTask>(`${base}/${selectedTaskId}`) : null,
          ]);
          if (cancelled) return;
          setTasks(list.data.items || []);
          if (detail) setSelectedTaskDetail(detail.data);
        } catch {
          // Mantém o que está na tela e tenta de novo no próximo ciclo
        }
      })();
    }, REMOTE_REFRESH_MS);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [activeWorkspace?.id, hasRemoteActivity, selectedTaskId]);

  useEffect(() => {
    const role = (activeWorkspace?.role || "").trim().toLowerCase();
    if (!activeWorkspace?.id || (role !== "owner" && role !== "admin")) {
      setAutoDispatchSettings(null);
      return;
    }
    let cancelled = false;
    void (async () => {
      try {
        const res = await AXIOS_INSTANCE.get<{
          enabled: boolean;
          default_timeout_minutes: number;
          global_env_enabled: boolean;
          effective_enabled: boolean;
        }>(`/api/v1/workspaces/${activeWorkspace.id}/dev-tasks/auto-dispatch-settings`);
        if (!cancelled && res.data && typeof res.data.enabled === "boolean") {
          setAutoDispatchSettings(res.data);
        }
      } catch {
        if (!cancelled) {
          setAutoDispatchSettings(null);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [activeWorkspace?.id, activeWorkspace?.role]);

  const handleToggleAutoDispatch = async () => {
    if (!activeWorkspace?.id || !autoDispatchSettings || togglingAutoDispatch) return;
    setTogglingAutoDispatch(true);
    try {
      const res = await AXIOS_INSTANCE.put<{
        enabled: boolean;
        default_timeout_minutes: number;
        global_env_enabled: boolean;
        effective_enabled: boolean;
      }>(`/api/v1/workspaces/${activeWorkspace.id}/dev-tasks/auto-dispatch-settings`, {
        enabled: !autoDispatchSettings.enabled,
      });
      setAutoDispatchSettings(res.data);
      if (res.data.enabled) {
        void fetchTasks();
      }
    } catch (err) {
      console.error("Erro ao alternar despacho automático:", err);
      setErrorMsg("Não foi possível atualizar o kill switch de auto-execução.");
    } finally {
      setTogglingAutoDispatch(false);
    }
  };

  useEffect(() => {
    if (!activeWorkspace?.id) {
      setProjectsList([]);
      return;
    }
    let cancelled = false;
    void (async () => {
      try {
        const res = await AXIOS_INSTANCE.get<{
          items?: Array<{ id: string; name: string; slug: string; domain?: string | null }>;
        }>(`/api/v1/workspaces/${activeWorkspace.id}/projects?limit=100&include_archived=true`);
        if (cancelled) return;
        const rawItems = (
          res.data as {
            items?: Array<{ id: string; name: string; slug: string; domain?: string | null }>;
          } | null
        )?.items;
        setProjectsList(Array.isArray(rawItems) ? rawItems : []);
      } catch {
        if (!cancelled) {
          setProjectsList([]);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [activeWorkspace?.id]);

  // Carrega detalhes completos (incluindo subtasks[] e notes[]) ao abrir o Drawer
  useEffect(() => {
    if (!activeWorkspace || !selectedTaskId) {
      setSelectedTaskDetail(null);
      setShowReturnForm(false);
      setReturnReason("");
      setShowReopenForm(false);
      setReopenReason("");
      setAnsweringQuestion(null);
      setAnswerFeedback(null);
      setActionError(null);
      return;
    }
    let cancelled = false;
    void (async () => {
      try {
        const res = await AXIOS_INSTANCE.get<DevTask>(
          `/api/v1/workspaces/${activeWorkspace.id}/dev-tasks/${selectedTaskId}`
        );
        if (!cancelled) {
          setSelectedTaskDetail(res.data);
        }
      } catch {
        // Mantém os dados já carregados na listagem como fallback
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [activeWorkspace?.id, selectedTaskId]);

  const sliceOptions: SearchableOption[] = useMemo(() => {
    const knownSlices = new Set<string>([
      "core",
      "auth",
      "workspaces",
      "members",
      "storage",
      "themes",
      "design_system",
      "dev_tasks",
      "projects",
      "knowledge",
      "whatsapp",
      "webmail",
      "billing",
      "audit",
      "webhooks",
      "apikeys",
      "notifications",
    ]);
    tasks.forEach((t) => {
      if (t.slice_name) knownSlices.add(t.slice_name);
    });
    return Array.from(knownSlices)
      .sort()
      .map((s) => ({
        value: s,
        label: `Slice: ${s}`,
      }));
  }, [tasks]);

  const projectOptions: SearchableOption[] = useMemo(() => {
    const map = new Map<string, SearchableOption>();
    for (const p of projectsList) {
      map.set(p.id, {
        value: p.slug || p.id,
        label: p.name,
        subtitle: p.domain || p.slug,
      });
    }
    for (const t of tasks) {
      if (t.project_id && t.project_name && !map.has(t.project_id)) {
        map.set(t.project_id, {
          value: t.project_slug || t.project_id,
          label: t.project_name,
          subtitle: t.project_slug || t.domain_target,
        });
      }
    }
    return Array.from(map.values()).sort((a, b) => a.label.localeCompare(b.label));
  }, [projectsList, tasks]);

  const handleProjectFilterChange = (nextProject: string) => {
    const cleanNext = nextProject.trim();
    const matched = cleanNext
      ? projectsList.find(
          (p) => p.id === cleanNext || p.slug.toLowerCase() === cleanNext.toLowerCase()
        )
      : undefined;
    const canonicalProject = matched ? matched.slug || matched.id : nextProject;
    setProjectFilter(canonicalProject);
    const params = new URLSearchParams(search);
    if (canonicalProject) {
      params.set("project", canonicalProject);
    } else {
      params.delete("project");
    }
    const qs = params.toString();
    const target = qs ? `${pathname}?${qs}` : pathname;
    navigate(target, { replace: true });
  };

  const typeOptions: SearchableOption[] = useMemo(
    () =>
      Object.entries(TASK_TYPE_LABELS).map(([val, label]) => ({
        value: val,
        label: `Tipo: ${label}`,
      })),
    []
  );

  const periodAndAttributeFilteredTasks = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    const selectedProj = projectFilter
      ? projectsList.find(
          (p) =>
            p.id === projectFilter ||
            p.slug.toLowerCase() === projectFilter.toLowerCase()
        )
      : undefined;
    return tasks.filter((t) => {
      if (statusTab === "all" && periodFilter !== "all" && !matchesIsoDatePeriod(t.created_at, periodFilter)) {
        return false;
      }
      if (projectFilter) {
        const matchesId = t.project_id === projectFilter;
        const matchesSlug = (t.project_slug || "").toLowerCase() === projectFilter.toLowerCase();
        const matchesSelected = selectedProj
          ? t.project_id === selectedProj.id ||
            (!t.project_id &&
              Boolean(selectedProj.domain) &&
              (t.domain_target || "").toLowerCase() === selectedProj.domain?.toLowerCase())
          : false;
        if (!matchesId && !matchesSlug && !matchesSelected) return false;
      }
      if (sliceFilter && (t.slice_name || "core") !== sliceFilter) return false;
      if (typeFilter && t.task_type !== typeFilter) return false;
      if (priorityFilter && t.priority !== priorityFilter) return false;

      if (q) {
        const numStr = formatTaskNumber(t).toLowerCase();
        const rawCode = (t.code || "").toLowerCase();
        const rawNum = String(t.task_number || "");
        const instr = getTaskInstruction(t).toLowerCase();
        const slice = (t.slice_name || "core").toLowerCase();
        const agent = (t.assigned_agent || "").toLowerCase();
        const projName = (t.project_name || "").toLowerCase();
        const matches =
          numStr.includes(q) ||
          rawCode.includes(q) ||
          rawNum === q ||
          `#${rawNum}`.includes(q) ||
          t.title.toLowerCase().includes(q) ||
          instr.includes(q) ||
          slice.includes(q) ||
          projName.includes(q) ||
          t.task_type.toLowerCase().includes(q) ||
          agent.includes(q);
        if (!matches) return false;
      }
      return true;
    });
  }, [tasks, projectsList, statusTab, periodFilter, projectFilter, sliceFilter, typeFilter, priorityFilter, searchQuery]);

  const filteredTasks = useMemo(() => {
    return periodAndAttributeFilteredTasks.filter((t) => {
      const normalized = normalizeStatusKey(t.status);
      if (statusTab === "new" && normalized !== "new" && normalized !== "draft") return false;
      if (statusTab === "draft" && normalized !== "draft") return false;
      if (statusTab === "interview" && normalized !== "interview") return false;
      if (statusTab === "planned" && normalized !== "planned") return false;
      if (statusTab === "in_progress" && normalized !== "in_progress") return false;
      if (statusTab === "review" && normalized !== "review") return false;
      if (statusTab === "completed" && normalized !== "completed") return false;
      if (statusTab === "blocked" && normalized !== "blocked" && normalized !== "failed") {
        return false;
      }
      return true;
    });
  }, [periodAndAttributeFilteredTasks, statusTab]);

  const periodTaskTotals = useMemo(() => {
    let backlog = 0;
    let inProgress = 0;
    let review = 0;
    let completed = 0;
    for (const t of periodAndAttributeFilteredTasks) {
      const st = normalizeStatusKey(t.status);
      if (st === "draft" || st === "new" || st === "interview" || st === "planned") {
        backlog += 1;
      } else if (st === "in_progress") {
        inProgress += 1;
      } else if (st === "review") {
        review += 1;
      } else if (st === "completed") {
        completed += 1;
      }
    }
    return [
      {
        key: "backlog",
        label: "Backlog",
        value: backlog,
      },
      {
        key: "in_progress",
        label: "Em Execução",
        value: inProgress,
        valueClassName: "text-blue-600 dark:text-blue-400",
      },
      {
        key: "review",
        label: "Homologação",
        value: review,
        valueClassName: "text-amber-600 dark:text-amber-400",
      },
      {
        key: "completed",
        label: "Concluídas",
        value: completed,
        valueClassName: "text-emerald-600 dark:text-emerald-400",
      },
      {
        key: "period_total",
        label: "Total no período",
        value: periodAndAttributeFilteredTasks.length,
        highlight: true,
        tooltip: "Quantidade total de tarefas no período e filtros selecionados.",
      },
    ];
  }, [periodAndAttributeFilteredTasks]);

  const sortedFilteredTasks = useMemo(() => {
    if (!dateSort) return filteredTasks;
    const factor = dateSort.direction === "asc" ? 1 : -1;
    return [...filteredTasks].sort((a, b) => {
      const tsA = a.created_at ? parseDateSortTimestamp(a.created_at) : null;
      const tsB = b.created_at ? parseDateSortTimestamp(b.created_at) : null;
      if (tsA === null && tsB === null) return 0;
      if (tsA === null) return 1;
      if (tsB === null) return -1;
      return (tsA - tsB) * factor;
    });
  }, [filteredTasks, dateSort]);

  const paginatedTasks = useMemo(() => {
    const start = (page - 1) * pageSize;
    return sortedFilteredTasks.slice(start, start + pageSize);
  }, [sortedFilteredTasks, page, pageSize]);

  const draftCount = useMemo(
    () => tasks.filter((t) => normalizeStatusKey(t.status) === "draft").length,
    [tasks]
  );

  const stageCounts = useMemo(() => {
    const counts: Record<StatusFilterKey, number> = {
      all: periodAndAttributeFilteredTasks.length,
      new: 0,
      draft: 0,
      interview: 0,
      planned: 0,
      in_progress: 0,
      review: 0,
      completed: 0,
      blocked: 0,
    };
    for (const t of periodAndAttributeFilteredTasks) {
      const st = normalizeStatusKey(t.status);
      if (st === "new" || st === "draft") {
        counts.new += 1;
        if (st === "draft") counts.draft += 1;
      } else if (st === "interview") counts.interview += 1;
      else if (st === "planned") counts.planned += 1;
      else if (st === "in_progress") counts.in_progress += 1;
      else if (st === "review") counts.review += 1;
      else if (st === "completed") counts.completed += 1;
      else if (st === "blocked" || st === "failed") counts.blocked += 1;
    }
    return counts;
  }, [periodAndAttributeFilteredTasks]);

  const mobileStageChips: Array<{ slug: string; key: StatusFilterKey; label: string }> = [
    { slug: "abertas", key: "new", label: "Abertas" },
    { slug: "entrevista", key: "interview", label: "Entrevista" },
    { slug: "plano", key: "planned", label: "Plano" },
    { slug: "execucao", key: "in_progress", label: "Execução" },
    { slug: "homologacao", key: "review", label: "Homologação" },
    { slug: "concluidas", key: "completed", label: "Concluídas" },
    { slug: "todas", key: "all", label: "Todas" },
  ];

  useEffect(() => {
    setPage(1);
  }, [statusTab, periodFilter, projectFilter, sliceFilter, typeFilter, priorityFilter, searchQuery]);

  const selectedTask = useMemo(() => {
    const fromList = tasks.find((t) => t.id === selectedTaskId) || null;
    if (selectedTaskDetail && selectedTaskDetail.id === selectedTaskId) {
      return selectedTaskDetail;
    }
    return fromList;
  }, [tasks, selectedTaskId, selectedTaskDetail]);
  const selectedRemoteInfo = selectedTask ? describeRemoteState(selectedTask) : null;

  useEffect(() => {
    if (
      !selectedTaskId ||
      isPromptModalOpen ||
      Boolean(deletingDraftTask) ||
      Boolean(cancellingTask) ||
      Boolean(interviewModalTask) ||
      Boolean(answeringQuestion)
    ) {
      return;
    }
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setSelectedTaskId(null);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [selectedTaskId, isPromptModalOpen, deletingDraftTask, cancellingTask, interviewModalTask, answeringQuestion]);

  const handleCopyCliRef = (task: DevTask) => {
    const taskRef = formatTaskNumber(task) || task.id;
    const cmd = `python3 tools/scripts/dev_tasks.py get ${taskRef}`;
    void navigator.clipboard.writeText(cmd);
    setCopiedRef(task.id);
    setTimeout(() => setCopiedRef(null), 2000);
  };

  const handleCopyExecuteCommand = (task: DevTask) => {
    const taskRef = formatTaskNumber(task);
    void navigator.clipboard.writeText(`executar ${taskRef}`);
    setCopiedExecRef(task.id);
    setTimeout(() => setCopiedExecRef(null), 2000);
  };

  const openCreateDraftModal = () => {
    setEditingDraftTask(null);
    setIsPromptModalOpen(true);
  };

  const openEditDraftModal = (task: DevTask) => {
    setEditingDraftTask(task);
    setIsPromptModalOpen(true);
  };

  const handleCopyDraftPrompt = (task: DevTask) => {
    const taskRef = formatTaskNumber(task);
    const body = getTaskInstruction(task) || task.title;
    void navigator.clipboard.writeText(`Tarefa ${taskRef}\n\n${body}`);
    setCopiedPromptRef(task.id);
    setTimeout(() => setCopiedPromptRef(null), 2000);
  };

  const handleDraftSaved = (saved: unknown) => {
    if (saved && typeof saved === "object" && "id" in saved) {
      const savedTask = saved as DevTask;
      if (selectedTaskId === savedTask.id) {
        setSelectedTaskDetail(savedTask);
      }
    }
    void fetchTasks();
  };

  const openInterviewModal = (task: DevTask, tab: InterviewTabKey = "terminal") => {
    setInterviewInitialTab(tab);
    setInterviewModalTask(task);
  };

  const handleInterviewTaskUpdated = (updatedTask: DevTask) => {
    if (selectedTaskId === updatedTask.id) {
      setSelectedTaskDetail(updatedTask);
    }
    setInterviewModalTask((prev) => {
      if (!prev || prev.id !== updatedTask.id) return prev;
      return normalizeStatusKey(updatedTask.status) === "interview" ? updatedTask : null;
    });
    void fetchTasks();
  };

  const isWorkspaceAdmin =
    activeWorkspace?.role === "owner" || activeWorkspace?.role === "admin";
  const answerableStages = useMemo(
    () => new Set(["interview", "planned", "blocked", "review"]),
    []
  );

  const handleQuestionAnswered = (result: AnswerQuestionResponse) => {
    setSelectedTaskDetail(result.task);
    setTasks((prev) =>
      prev.map((item) => (item.id === result.task.id ? result.task : item))
    );
    setAnsweringQuestion(null);
    setAnswerFeedback("Resposta registrada na Compilação e prontidão recalculada.");
    window.setTimeout(() => {
      setAnswerFeedback((prev) =>
        prev === "Resposta registrada na Compilação e prontidão recalculada." ? null : prev
      );
    }, 4000);
    if (activeWorkspace) {
      window.dispatchEvent(
        new CustomEvent("softforge:dev-tasks-changed", {
          detail: { workspaceId: activeWorkspace.id },
        })
      );
    }
    void fetchTasks();
  };

  const handleCopyExecPrompt = (task: DevTask) => {
    const content = (task.execution_prompt || "").trim();
    if (!content) return;
    void navigator.clipboard.writeText(content);
    setCopiedExecPromptRef(task.id);
    setTimeout(() => setCopiedExecPromptRef(null), 2000);
  };

  const handleReopenInterview = async (task: DevTask) => {
    if (!activeWorkspace || isReopening) return;
    const cleanReason = reopenReason.trim();
    if (cleanReason.length < 2) {
      setActionError("Informe o motivo para reabrir a entrevista.");
      return;
    }
    setIsReopening(true);
    setActionError(null);
    try {
      const res = await AXIOS_INSTANCE.post<DevTask>(
        `/api/v1/workspaces/${activeWorkspace.id}/dev-tasks/${task.id}/reopen-interview`,
        { reason: cleanReason }
      );
      setSelectedTaskDetail(res.data);
      setShowReopenForm(false);
      setReopenReason("");
      await fetchTasks();
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { message?: string; detail?: string } } })?.response?.data
          ?.message ||
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Não foi possível reabrir 2. Entrevista.";
      setActionError(detail);
    } finally {
      setIsReopening(false);
    }
  };

  const handleConfirmDeleteDraft = async () => {
    if (!activeWorkspace || !deletingDraftTask || isDeletingDraft) return;
    setIsDeletingDraft(true);
    setActionError(null);
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/dev-tasks/${deletingDraftTask.id}`
      );
      if (selectedTaskId === deletingDraftTask.id) {
        setSelectedTaskId(null);
        setSelectedTaskDetail(null);
      }
      setDeletingDraftTask(null);
      await fetchTasks();
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { message?: string; detail?: string } } })?.response?.data
          ?.message ||
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Não foi possível excluir a tarefa.";
      setActionError(detail);
      setErrorMsg(detail);
      setDeletingDraftTask(null);
    } finally {
      setIsDeletingDraft(false);
    }
  };

  const handleConfirmNewTask = async (task: DevTask) => {
    if (!activeWorkspace || isTransitioningTask) return;
    setIsTransitioningTask(true);
    setActionError(null);
    setErrorMsg(null);
    try {
      const res = await AXIOS_INSTANCE.post<DevTask>(
        `/api/v1/workspaces/${activeWorkspace.id}/dev-tasks/${task.id}/confirm-new`,
        {}
      );
      if (selectedTaskId === task.id) {
        setSelectedTaskDetail(res.data);
      }
      await fetchTasks();
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { message?: string; detail?: string } } })?.response?.data
          ?.message ||
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Não foi possível confirmar a tarefa em 1. Aberta.";
      setActionError(detail);
      setErrorMsg(detail);
    } finally {
      setIsTransitioningTask(false);
    }
  };

  const handleStartInterviewTask = async (task: DevTask) => {
    if (!activeWorkspace || isTransitioningTask) return;
    setIsTransitioningTask(true);
    setActionError(null);
    setErrorMsg(null);
    try {
      const res = await AXIOS_INSTANCE.post<DevTask>(
        `/api/v1/workspaces/${activeWorkspace.id}/dev-tasks/${task.id}/interview`,
        {}
      );
      if (selectedTaskId === task.id) {
        setSelectedTaskDetail(res.data);
      }
      await fetchTasks();
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { message?: string; detail?: string } } })?.response?.data
          ?.message ||
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Não foi possível iniciar a entrevista da tarefa.";
      setActionError(detail);
      setErrorMsg(detail);
    } finally {
      setIsTransitioningTask(false);
    }
  };

  const handleViewExecution = async (task: DevTask) => {
    if (openingExecutionTaskId === task.id) return;

    const role = (activeWorkspace?.role || "").toLowerCase();
    const canAccessTerminal = role === "owner" || role === "admin";
    if (!canAccessTerminal) {
      setSelectedTaskId(task.id);
      setNoActiveSessionNotice({
        taskId: task.id,
        message: "O acesso ao Terminal PTY requer perfil Admin ou Owner neste workspace.",
      });
      return;
    }

    if (!activeWorkspace?.id) {
      setSelectedTaskId(task.id);
      setNoActiveSessionNotice({
        taskId: task.id,
        message: "Nenhuma sessão TUI ativa no servidor para esta tarefa.",
      });
      return;
    }

    setOpeningExecutionTaskId(task.id);
    setActionError(null);
    try {
      const res = await AXIOS_INSTANCE.get<{ items?: TerminalSessionItem[] }>(
        `/api/v1/workspaces/${activeWorkspace.id}/terminal/sessions`
      );
      const sessions = Array.isArray(res.data?.items) ? res.data.items : [];
      const matched = resolveLiveExecutionSession(task, sessions);
      if (matched) {
        setNoActiveSessionNotice(null);
        const route = getSliceRouteForProfile(matched.profile);
        navigate(`${route}?session=${encodeURIComponent(matched.id)}`);
        return;
      }
      setSelectedTaskId(task.id);
      setNoActiveSessionNotice({
        taskId: task.id,
        message: "Nenhuma sessão TUI ativa no servidor para esta tarefa.",
      });
    } catch (err: unknown) {
      const statusCode = (err as { response?: { status?: number } })?.response?.status;
      if (statusCode !== 403 && task.terminal_session_id) {
        const profile = resolveDefaultAgentProfile(task.agent_profile || task.assigned_agent);
        navigate(`/ia/${profile}?session=${encodeURIComponent(task.terminal_session_id)}`);
        return;
      }
      setSelectedTaskId(task.id);
      setNoActiveSessionNotice({
        taskId: task.id,
        message: "Nenhuma sessão TUI ativa no servidor para esta tarefa.",
      });
    } finally {
      setOpeningExecutionTaskId(null);
    }
  };

  const handleCopyConversationId = (task: DevTask) => {
    const convId = (task.agent_conversation_id || "").trim();
    if (!convId) return;
    void navigator.clipboard.writeText(convId);
    setCopiedConversationRef(task.id);
    setTimeout(() => setCopiedConversationRef(null), 2000);
  };

  const handleResumeConversation = async (task: DevTask) => {
    if (!activeWorkspace || !task.agent_conversation_id || resumingTaskId) return;
    setActionError(null);
    setResumingTaskId(task.id);
    try {
      const res = await resumeTaskConversation(activeWorkspace.id, task.id);
      setTasks((prev) => prev.map((t) => (t.id === res.task.id ? res.task : t)));
      if (selectedTaskId === res.task.id) {
        setSelectedTaskDetail(res.task);
      }
      navigate(`/ia/${res.agent_profile}?session=${encodeURIComponent(res.session_id)}`);
    } catch (err: unknown) {
      setActionError(
        err instanceof Error ? err.message : "Erro ao retomar conversa da tarefa."
      );
    } finally {
      setResumingTaskId(null);
    }
  };

  const handleTaskExecuted = (result: DevTaskExecuteResponse, autoOpen: boolean) => {
    setExecuteModalTask(null);
    if (selectedTaskId === result.task.id) {
      setSelectedTaskDetail(result.task);
    }
    window.dispatchEvent(
      new CustomEvent("softforge:dev-tasks-changed", {
        detail: { workspaceId: activeWorkspace?.id },
      })
    );
    void fetchTasks();
    if (autoOpen && result.agent_route) {
      navigate(result.agent_route);
      return;
    }
    setExecutionBanner({
      taskCode: result.task.code || formatTaskNumber(result.task),
      agentRoute: result.agent_route,
      agentProfile: result.agent_profile,
      executionHost: result.execution_host,
    });
  };

  const handleCancelExecution = async () => {
    if (!activeWorkspace || !cancellingTask) return;
    setIsCancellingExecution(true);
    setActionError(null);
    setErrorMsg(null);
    try {
      const res = await AXIOS_INSTANCE.post<DevTask>(
        `/api/v1/workspaces/${activeWorkspace.id}/dev-tasks/${cancellingTask.id}/cancel-execution`,
        {}
      );
      if (selectedTaskId === res.data.id) setSelectedTaskDetail(res.data);
      setExecutionBanner(null);
      await fetchTasks();
    } catch (err: unknown) {
      const message =
        (err as { response?: { data?: { message?: string } } })?.response?.data?.message ||
        "Não foi possível cancelar a execução.";
      setActionError(message);
      setErrorMsg(message);
    } finally {
      setIsCancellingExecution(false);
      setCancellingTask(null);
    }
  };

  const handleApproveTask = async (task: DevTask) => {
    if (!activeWorkspace) return;
    setIsApproving(true);
    setActionError(null);
    try {
      const res = await AXIOS_INSTANCE.post<DevTask>(
        `/api/v1/workspaces/${activeWorkspace.id}/dev-tasks/${task.id}/approve`,
        {}
      );
      setSelectedTaskDetail(res.data);
      await fetchTasks();
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { message?: string; detail?: string } } })?.response?.data
          ?.message ||
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Não foi possível concluir a tarefa.";
      setActionError(detail);
    } finally {
      setIsApproving(false);
    }
  };

  const handleReturnTask = async (task: DevTask) => {
    if (!activeWorkspace) return;
    const cleanReason = returnReason.trim();
    if (cleanReason.length < 2) {
      setActionError("Informe o motivo da devolução.");
      return;
    }
    setIsReturning(true);
    setActionError(null);
    try {
      const res = await AXIOS_INSTANCE.post<DevTask>(
        `/api/v1/workspaces/${activeWorkspace.id}/dev-tasks/${task.id}/return`,
        { reason: cleanReason }
      );
      setSelectedTaskDetail(res.data);
      setShowReturnForm(false);
      setReturnReason("");
      await fetchTasks();
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { message?: string; detail?: string } } })?.response?.data
          ?.message ||
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Não foi possível devolver a tarefa.";
      setActionError(detail);
    } finally {
      setIsReturning(false);
    }
  };

  const hasActiveFilters = Boolean(
    searchQuery.trim() ||
      projectFilter ||
      sliceFilter ||
      typeFilter ||
      priorityFilter ||
      (statusTab === "all" && periodFilter !== "all")
  );

  const clearInlineFilters = () => {
    setProjectFilter("");
    setSliceFilter("");
    setTypeFilter("");
    setPriorityFilter("");
    setPeriodFilter("all");
    setSearchQuery("");
    if (new URLSearchParams(search).has("project")) {
      navigate(pathname, { replace: true });
    }
  };

  const resetFilters = () => {
    setProjectFilter("");
    setSliceFilter("");
    setTypeFilter("");
    setPriorityFilter("");
    setPeriodFilter("all");
    setSearchQuery("");
    if (statusTab !== "all") {
      navigate("/ia/tarefas/todas");
    } else if (new URLSearchParams(search).has("project")) {
      navigate(pathname, { replace: true });
    }
  };

  const activePeriodFilterChips = useMemo<PeriodFilterChip[]>(() => {
    const chips: PeriodFilterChip[] = [];
    if (projectFilter) {
      const projObj = projectsList.find(
        (p) => p.id === projectFilter || p.slug.toLowerCase() === projectFilter.toLowerCase()
      );
      chips.push({
        key: "project",
        label: `Projeto: ${projObj?.name || projectFilter}`,
        onClear: () => handleProjectFilterChange(""),
      });
    }
    if (sliceFilter) {
      chips.push({
        key: "slice",
        label: `Slice: ${sliceFilter}`,
        onClear: () => setSliceFilter(""),
      });
    }
    if (typeFilter) {
      chips.push({
        key: "type",
        label: `Tipo: ${TASK_TYPE_LABELS[typeFilter] || typeFilter}`,
        onClear: () => setTypeFilter(""),
      });
    }
    if (priorityFilter) {
      chips.push({
        key: "priority",
        label: `Prioridade: ${PRIORITY_META[priorityFilter]?.label || priorityFilter}`,
        onClear: () => setPriorityFilter(""),
      });
    }
    if (searchQuery.trim()) {
      chips.push({
        key: "search",
        label: `Pesquisa: "${searchQuery.trim()}"`,
        onClear: () => setSearchQuery(""),
      });
    }
    return chips;
  }, [projectFilter, projectsList, sliceFilter, typeFilter, priorityFilter, searchQuery]);

  return (
    <div className="space-y-4">
      <ListingHeader
        title="Tarefas de IA"
        subtitle="Pipeline de tarefas agênticas."
        primaryActionLabel="Nova Tarefa"
        onPrimaryAction={openCreateDraftModal}
        actions={
          <div className="flex items-center gap-2">
            {isWorkspaceAdmin && autoDispatchSettings && (
              <Button
                size="sm"
                variant={autoDispatchSettings.effective_enabled ? "outline" : "destructive"}
                onClick={() => void handleToggleAutoDispatch()}
                disabled={togglingAutoDispatch}
                data-testid="toggle-auto-dispatch-btn"
                className="h-8 text-xs gap-1.5"
                title="Pausar ou retomar disparo automático de tarefas auto_execute via PTY DEV"
              >
                {autoDispatchSettings.effective_enabled ? (
                  <IconPlayerPause size={14} />
                ) : (
                  <IconPlayerPlay size={14} />
                )}
                <span>
                  {togglingAutoDispatch
                    ? "Salvando..."
                    : autoDispatchSettings.effective_enabled
                      ? "Auto-execução: Ativa"
                      : "Auto-execução: Pausada"}
                </span>
              </Button>
            )}
            <Button
              size="sm"
              variant="outline"
              onClick={fetchTasks}
              disabled={loading}
              className="h-8 text-xs gap-1.5"
            >
              <IconRefresh size={14} className={loading ? "animate-spin" : ""} />
              <span>Atualizar</span>
            </Button>
          </div>
        }
      />

      {autoDispatchSettings && !autoDispatchSettings.effective_enabled && (
        <div
          role="status"
          data-testid="auto-dispatch-paused-banner"
          className="p-3 text-xs bg-amber-500/10 border border-amber-500/30 text-amber-900 dark:text-amber-200 rounded-md flex items-center gap-2"
        >
          <IconAlertTriangle size={15} className="text-amber-600 dark:text-amber-400 shrink-0" />
          <span>
            {!autoDispatchSettings.global_env_enabled
              ? "Despacho automático bloqueado globalmente pelo servidor (SOFTFORGE_AUTO_DISPATCH_ENABLED=false)."
              : "Despacho automático pausado neste workspace (kill switch). Novas tarefas com auto_execute ficarão em espera até serem retomadas."}
          </span>
        </div>
      )}

      {errorMsg && (
        <div className="p-3 text-xs bg-destructive/10 border border-destructive/30 text-destructive rounded-md">
          {errorMsg}
        </div>
      )}

      {executionBanner && (
        <div className="p-3 text-xs bg-emerald-500/10 border border-emerald-500/30 text-emerald-900 dark:text-emerald-200 rounded-md flex items-center justify-between gap-3 flex-wrap">
          <div className="flex items-center gap-2">
            <IconTerminal2 size={15} className="text-emerald-600 dark:text-emerald-400 shrink-0" />
            {executionBanner.executionHost ? (
              <span>
                Tarefa <strong className="font-mono">{executionBanner.taskCode}</strong> na fila do
                servidor <strong className="font-mono">{executionBanner.executionHost}</strong>.
              </span>
            ) : (
              <span>
                Sessão <strong className="font-mono">{executionBanner.agentProfile}</strong> iniciada
                para a tarefa <strong className="font-mono">{executionBanner.taskCode}</strong> em{" "}
                <strong>4. Em Execução</strong>.
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            {executionBanner.agentRoute && (
              <Button
                type="button"
                size="sm"
                variant="default"
                onClick={() => navigate(executionBanner.agentRoute!)}
                className="h-7 text-xs gap-1"
              >
                <IconTerminal2 size={13} />
                <span>Ver Execução</span>
              </Button>
            )}
            <Button
              type="button"
              size="sm"
              variant="ghost"
              onClick={() => setExecutionBanner(null)}
              className="h-7 w-7 p-0"
              aria-label="Dispensar aviso"
            >
              <IconX size={14} />
            </Button>
          </div>
        </div>
      )}

      {statusTab === "all" ? (
        <PeriodListingFilters
          tableKey={DEV_TASKS_TABLE_KEY}
          period={periodFilter}
          onPeriodChange={setPeriodFilter}
          searchValue={searchQuery}
          onSearchChange={setSearchQuery}
          searchPlaceholder="Buscar código, título ou slice..."
          primaryFilterSlot={
            projectOptions.length > 0 ? (
              <div className="flex flex-col gap-1 min-w-[200px]">
                <label className="text-xs font-normal text-muted-foreground">
                  Projeto
                </label>
                <SearchableSelect
                  options={projectOptions}
                  value={projectFilter}
                  onChange={handleProjectFilterChange}
                  placeholder="Todos os projetos"
                  searchPlaceholder="Buscar projeto..."
                />
              </div>
            ) : (
              <div className="flex flex-col gap-1 min-w-[180px]">
                <label className="text-xs font-normal text-muted-foreground">
                  Slice
                </label>
                <SearchableSelect
                  options={sliceOptions}
                  value={sliceFilter}
                  onChange={setSliceFilter}
                  placeholder="Todas as slices"
                  searchPlaceholder="Buscar slice..."
                />
              </div>
            )
          }
          hasMoreFiltersActive={Boolean(
            (projectOptions.length > 0 && sliceFilter) || typeFilter || priorityFilter
          )}
          onClearAllFilters={clearInlineFilters}
          chips={activePeriodFilterChips}
          moreFiltersContent={
            <>
              {projectOptions.length > 0 && (
                <div className="space-y-1">
                  <label className="text-xs font-normal text-muted-foreground">
                    Slice
                  </label>
                  <select
                    value={sliceFilter}
                    onChange={(e) => setSliceFilter(e.target.value)}
                    className="w-full h-8 px-2.5 text-xs font-medium rounded-lg border border-input bg-background text-foreground focus:outline-none focus:border-primary"
                  >
                    <option value="">Todas as slices</option>
                    {sliceOptions.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label.replace(/^Slice:\s*/, "")}
                      </option>
                    ))}
                  </select>
                </div>
              )}

              <div className="space-y-1">
                <label className="text-xs font-normal text-muted-foreground">
                  Tipo
                </label>
                <select
                  value={typeFilter}
                  onChange={(e) => setTypeFilter(e.target.value)}
                  className="w-full h-8 px-2.5 text-xs font-medium rounded-lg border border-input bg-background text-foreground focus:outline-none focus:border-primary"
                >
                  <option value="">Todos os tipos</option>
                  {Object.entries(TASK_TYPE_LABELS).map(([val, label]) => (
                    <option key={val} value={val}>
                      {label}
                    </option>
                  ))}
                </select>
              </div>

              <div className="space-y-1">
                <label className="text-xs font-normal text-muted-foreground">
                  Prioridade
                </label>
                <select
                  value={priorityFilter}
                  onChange={(e) => setPriorityFilter(e.target.value)}
                  className="w-full h-8 px-2.5 text-xs font-medium rounded-lg border border-input bg-background text-foreground focus:outline-none focus:border-primary"
                >
                  <option value="">Todas as prioridades</option>
                  {Object.entries(PRIORITY_META).map(([val, meta]) => (
                    <option key={val} value={val}>
                      {meta.label}
                    </option>
                  ))}
                </select>
              </div>
            </>
          }
          totals={periodTaskTotals}
        />
      ) : (
        <ListingFilters
          tableKey={DEV_TASKS_TABLE_KEY}
          searchValue={searchQuery}
          onSearchChange={setSearchQuery}
          searchPlaceholder="Buscar código, título ou slice..."
          rightSlot={
            <div className="flex items-center gap-2 flex-wrap sm:flex-nowrap">
              {projectOptions.length > 0 && (
                <div className="w-44">
                  <SearchableSelect
                    options={projectOptions}
                    value={projectFilter}
                    onChange={handleProjectFilterChange}
                    placeholder="Projeto"
                    searchPlaceholder="Buscar projeto..."
                  />
                </div>
              )}
              <div className="w-44">
                <SearchableSelect
                  options={sliceOptions}
                  value={sliceFilter}
                  onChange={setSliceFilter}
                  placeholder="Slice"
                  searchPlaceholder="Buscar slice..."
                />
              </div>
              <div className="w-40">
                <SearchableSelect
                  options={typeOptions}
                  value={typeFilter}
                  onChange={setTypeFilter}
                  placeholder="Tipo"
                  searchPlaceholder="Buscar tipo..."
                />
              </div>
              {hasActiveFilters && (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={clearInlineFilters}
                  className="h-8 px-2 text-xs text-muted-foreground hover:text-foreground gap-1 shrink-0"
                >
                  <IconX size={13} />
                  <span>Limpar</span>
                </Button>
              )}
            </div>
          }
        />
      )}

      {(statusTab === "new" || statusTab === "draft") && draftCount > 0 && (
        <div
          data-testid="dev-tasks-drafts-pending-hint"
          className="rounded-md border border-amber-500/30 bg-amber-500/5 px-3 py-2 text-xs flex items-center justify-between gap-2 flex-wrap"
        >
          <span className="text-amber-800 dark:text-amber-300 font-medium">
            {draftCount} {draftCount === 1 ? "pendente de revisão" : "pendentes de revisão"} (Rascunho)
          </span>
          {statusTab === "new" ? (
            <button
              type="button"
              onClick={() => navigate("/ia/tarefas/rascunho")}
              className="text-xs font-medium text-primary hover:underline"
            >
              Ver Rascunhos
            </button>
          ) : (
            <button
              type="button"
              onClick={() => navigate("/ia/tarefas/abertas")}
              className="text-xs font-medium text-primary hover:underline"
            >
              Ver todas em 1. Aberta
            </button>
          )}
        </div>
      )}

      {/* Barra rolável de estágios exclusiva para mobile (< md) */}
      {isMobile && (
        <div
          data-testid="dev-tasks-mobile-stage-chips"
          className="md:hidden flex items-center gap-1.5 overflow-x-auto pb-1"
        >
          {mobileStageChips.map((chip) => {
            const isActive = statusTab === chip.key;
            const count = stageCounts[chip.key] ?? 0;
            return (
              <button
                key={chip.slug}
                type="button"
                onClick={() => navigate(`/ia/tarefas/${chip.slug}`)}
                className={`shrink-0 inline-flex items-center gap-1.5 rounded-full border px-3 min-h-9 text-xs font-medium transition-colors ${
                  isActive
                    ? "border-primary bg-primary text-primary-foreground"
                    : "border-border bg-card text-foreground hover:bg-muted"
                }`}
              >
                <span>{chip.label}</span>
                <span
                  className={`font-mono text-[11px] ${
                    isActive ? "text-primary-foreground/90" : "text-muted-foreground"
                  }`}
                >
                  {count}
                </span>
              </button>
            );
          })}
        </div>
      )}

      {/* Cards empilhados exclusivos para mobile (< md) vs DataTableCard no Desktop */}
      {isMobile ? (
        <div data-testid="dev-tasks-mobile-cards" className="md:hidden space-y-2.5">
          {filteredTasks.length === 0 && !loading ? (
            (() => {
              const hasFilters = Boolean(
                projectFilter ||
                  sliceFilter ||
                  typeFilter ||
                  priorityFilter ||
                  searchQuery ||
                  (statusTab === "all" && periodFilter !== "all")
              );
              const canCreateDraftHere =
                !hasFilters &&
                (statusTab === "all" || statusTab === "new" || statusTab === "draft");
              return (
                <div className="rounded-xl border border-border bg-card p-2">
                  <EmptyState
                    title="Nenhuma tarefa encontrada"
                    description={
                      (statusTab === "draft" || statusTab === "new") && !hasFilters
                        ? "Nenhuma tarefa nesta etapa de entrada. Clique em Nova Tarefa para redigir o prompt."
                        : "Crie uma tarefa via Nova Tarefa ou avance tarefas pelos agentes."
                    }
                    actionLabel={
                      canCreateDraftHere
                        ? "Nova Tarefa"
                        : hasFilters || statusTab !== "all"
                          ? "Limpar"
                          : undefined
                    }
                    onAction={
                      canCreateDraftHere
                        ? openCreateDraftModal
                        : hasFilters || statusTab !== "all"
                          ? resetFilters
                          : undefined
                    }
                  />
                </div>
              );
            })()
          ) : (
            paginatedTasks.map((task) => {
              const isSelected = selectedTaskId === task.id;
              const numFormatted = formatTaskNumber(task);
              const instructionText = getTaskInstruction(task);
              const priorityInfo = PRIORITY_META[task.priority] || PRIORITY_META.medium;
              const statusInfo = STATUS_META[task.status] || STATUS_META.planned;
              const remoteInfo = describeRemoteState(task);
              const typeLabel = TASK_TYPE_LABELS[task.task_type] || task.task_type;
              return (
                <div
                  key={task.id}
                  role="button"
                  tabIndex={0}
                  onClick={() => setSelectedTaskId(isSelected ? null : task.id)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      setSelectedTaskId(isSelected ? null : task.id);
                    }
                  }}
                  className={`rounded-xl border p-3.5 shadow-2xs transition-colors cursor-pointer space-y-2 ${
                    isSelected
                      ? "border-primary bg-primary/5"
                      : "border-border bg-card active:bg-muted/40"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2 min-w-0">
                      <span className="font-mono text-xs font-bold text-primary shrink-0">
                        {numFormatted}
                      </span>
                      <span className="inline-flex items-center gap-1 text-[11px] truncate">
                        <span className={`h-2 w-2 rounded-full shrink-0 ${statusInfo.dotClass}`} />
                        <span className={statusInfo.textClass}>{statusInfo.label}</span>
                      </span>
                    </div>
                    <span className={`text-[11px] shrink-0 ${priorityInfo.className}`}>
                      {priorityInfo.label}
                    </span>
                  </div>

                  <div className="text-sm font-semibold text-foreground leading-snug break-words">
                    {task.title}
                  </div>

                  {instructionText && (
                    <p className="text-xs text-muted-foreground line-clamp-2 leading-relaxed">
                      {instructionText}
                    </p>
                  )}

                  {remoteInfo && (
                    <div className="flex items-center gap-1.5 text-xs text-foreground">
                      <span className={`h-2 w-2 rounded-full shrink-0 ${remoteInfo.dotClass}`} />
                      <span>{remoteInfo.label}</span>
                    </div>
                  )}

                  <div className="flex items-center justify-between gap-2 pt-1 text-[11px] text-muted-foreground border-t border-border/50">
                    <span className="font-mono truncate">
                      <span className="uppercase font-semibold text-foreground">{typeLabel}</span>
                      {` · ${task.slice_name || "core"}`}
                      {task.project_name ? ` · ${task.project_name}` : ""}
                    </span>
                    <span className="font-mono shrink-0">{formatDateBrShort(task.created_at)}</span>
                  </div>
                </div>
              );
            })
          )}

          {filteredTasks.length > pageSize && (
            <div className="flex items-center justify-between gap-2 pt-1">
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="h-10 text-xs"
              >
                Anterior
              </Button>
              <span className="text-xs text-muted-foreground font-mono">
                Página {page} de {Math.max(1, Math.ceil(filteredTasks.length / pageSize))}
              </span>
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={page >= Math.ceil(filteredTasks.length / pageSize)}
                onClick={() => setPage((p) => p + 1)}
                className="h-10 text-xs"
              >
                Próxima
              </Button>
            </div>
          )}
        </div>
      ) : (
        <DataTableCard
        tableKey={DEV_TASKS_TABLE_KEY}
        sort={dateSort}
        onSortChange={(next) => {
          setDateSort(next);
          setPage(1);
        }}
        pagination={{
          page,
          pageSize,
          totalItems: filteredTasks.length,
          onPageChange: setPage,
        }}
      >
        <table className="w-full text-left text-xs border-collapse">
          <thead>
            <tr className="border-b border-border bg-muted/40 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
              <th className="w-12 px-3 py-2.5 text-center">Ações</th>
              <th className="w-24 px-3 py-2.5">Código</th>
              <th className="w-32 px-3 py-2.5">Tipo</th>
              <th className="w-24 px-3 py-2.5">Prioridade</th>
              <th className="px-3 py-2.5">Título</th>
              <th className="w-28 px-3 py-2.5 whitespace-nowrap">Data</th>
              <th className="w-40 px-3 py-2.5">Estágio</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {paginatedTasks.map((task, idx) => {
              const isSelected = selectedTaskId === task.id;
              const numFormatted = formatTaskNumber(task);
              const instructionText = getTaskInstruction(task);
              const priorityInfo = PRIORITY_META[task.priority] || PRIORITY_META.medium;
              const normalizedStatus = normalizeStatusKey(task.status);
              const statusInfo = STATUS_META[task.status] || STATUS_META.planned;
              const remoteInfo = describeRemoteState(task);
              const typeLabel = TASK_TYPE_LABELS[task.task_type] || task.task_type;
              const subTotal = task.subtasks_total || 0;
              const subDone = task.subtasks_completed || 0;

              return (
                <tr
                  key={task.id}
                  onClick={() => setSelectedTaskId(isSelected ? null : task.id)}
                  className={`cursor-pointer transition-colors ${
                    isSelected
                      ? "bg-amber-50/90 dark:bg-amber-950/30 row-active"
                      : idx % 2 === 1
                        ? "bg-muted/20 hover:bg-muted/50"
                        : "bg-card hover:bg-muted/50"
                  }`}
                >
                  <td
                    className="w-12 px-3 py-2.5 text-center align-top"
                    onClick={(e) => e.stopPropagation()}
                  >
                    <ActionMenu title={`Ações da tarefa ${numFormatted}`}>
                      <ActionMenuItem
                        icon={<IconEye size={14} />}
                        label={isSelected ? "Fechar" : "Visualizar"}
                        onClick={() => setSelectedTaskId(isSelected ? null : task.id)}
                      />
                      {(normalizedStatus === "draft" || normalizedStatus === "new") && (
                        <>
                          <ActionMenuSeparator />
                          {normalizedStatus === "draft" ? (
                            <ActionMenuItem
                              icon={<IconCheck size={14} />}
                              label="Confirmar"
                              onClick={() => void handleConfirmNewTask(task)}
                            />
                          ) : (
                            <ActionMenuItem
                              icon={<IconMessages size={14} />}
                              label="Iniciar entrevista"
                              onClick={() => void handleStartInterviewTask(task)}
                            />
                          )}
                          <ActionMenuItem
                            icon={<IconPencil size={14} />}
                            label="Editar"
                            onClick={() => openEditDraftModal(task)}
                          />
                          <ActionMenuItem
                            icon={
                              copiedPromptRef === task.id ? (
                                <IconCheck size={14} className="text-emerald-500" />
                              ) : (
                                <IconCopy size={14} />
                              )
                            }
                            label="Copiar Prompt"
                            onClick={() => handleCopyDraftPrompt(task)}
                          />
                        </>
                      )}
                      {normalizedStatus === "interview" && (
                        <>
                          <ActionMenuSeparator />
                          <ActionMenuItem
                            icon={<IconMessages size={14} />}
                            label="Entrevista"
                            onClick={() => openInterviewModal(task, "terminal")}
                          />
                        </>
                      )}
                      {task.remote_state && task.remote_state !== "cancelling" && (
                        <>
                          <ActionMenuSeparator />
                          <ActionMenuItem
                            icon={<IconX size={14} />}
                            label="Cancelar execução"
                            onClick={() => setCancellingTask(task)}
                          />
                        </>
                      )}
                      {!task.remote_state &&
                        (normalizedStatus === "planned" ||
                        normalizedStatus === "blocked" ||
                        normalizedStatus === "failed") && (
                        <>
                          <ActionMenuSeparator />
                          <ActionMenuItem
                            icon={<IconPlayerPlay size={14} />}
                            label={normalizedStatus === "planned" ? "Executar" : "Reexecutar"}
                            onClick={() => setExecuteModalTask(task)}
                          />
                        </>
                      )}
                      {normalizedStatus === "in_progress" && !task.remote_state && (
                        <>
                          <ActionMenuSeparator />
                          <ActionMenuItem
                            icon={<IconTerminal2 size={14} />}
                            label={openingExecutionTaskId === task.id ? "Abrindo..." : "Ver Execução"}
                            onClick={() => void handleViewExecution(task)}
                          />
                        </>
                      )}
                      {task.agent_conversation_id &&
                        !task.terminal_session_id &&
                        !task.project_execution_host && (
                        <>
                          <ActionMenuSeparator />
                          <ActionMenuItem
                            icon={<IconRotate2 size={14} />}
                            label={
                              resumingTaskId === task.id
                                ? "Retomando..."
                                : "Retomar conversa"
                            }
                            onClick={() => void handleResumeConversation(task)}
                          />
                        </>
                      )}
                      {canDeleteDevTask(task, activeWorkspace?.role) && (
                        <>
                          <ActionMenuSeparator />
                          <ActionMenuItem
                            variant="danger"
                            icon={<IconTrash size={14} />}
                            label="Excluir"
                            onClick={() => setDeletingDraftTask(task)}
                          />
                        </>
                      )}
                      <ActionMenuSeparator />
                      <ActionMenuItem
                        icon={
                          copiedRef === task.id ? (
                            <IconCheck size={14} className="text-emerald-500" />
                          ) : (
                            <IconCopy size={14} />
                          )
                        }
                        label="Copiar"
                        onClick={() => handleCopyCliRef(task)}
                      />
                    </ActionMenu>
                  </td>

                  <td className="px-3 py-2.5 align-top font-mono font-bold text-primary whitespace-nowrap">
                    <div>{numFormatted}</div>
                    {subTotal > 0 && (
                      <div
                        className="mt-0.5 text-[10px] font-medium text-muted-foreground"
                        title={`Subtarefas concluídas: ${subDone} de ${subTotal}`}
                      >
                        {subDone}/{subTotal}
                      </div>
                    )}
                  </td>

                  <td className="px-3 py-2.5 align-top whitespace-nowrap">
                    <div className="font-mono text-[11px] font-semibold uppercase text-foreground">
                      {typeLabel}
                    </div>
                    <div className="mt-0.5 font-mono text-[10px] text-muted-foreground">
                      {task.slice_name || "core"}
                    </div>
                  </td>

                  <td className={`px-3 py-2.5 align-top text-[11px] whitespace-nowrap ${priorityInfo.className}`}>
                    {priorityInfo.label}
                  </td>

                  <td className="px-3 py-2.5 align-top min-w-[280px]">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-semibold text-foreground leading-snug break-words">
                        {task.title}
                      </span>
                      {normalizedStatus === "draft" && (
                        <span
                          data-testid={`draft-badge-${task.id}`}
                          className="inline-flex items-center rounded border border-amber-500/30 bg-amber-500/10 px-1.5 py-0.5 text-[10px] font-medium text-amber-700 dark:text-amber-300"
                        >
                          Rascunho
                        </span>
                      )}
                    </div>
                    {task.project_name && (
                      <div className="mt-0.5 font-mono text-[10px] text-primary/90 flex items-center gap-1 truncate">
                        <IconFolders size={11} className="shrink-0" />
                        <span>{task.project_name}</span>
                      </div>
                    )}
                    {instructionText && (
                      <p className="mt-0.5 text-[11px] text-muted-foreground line-clamp-1 leading-relaxed">
                        {instructionText}
                      </p>
                    )}
                  </td>

                  <td className="px-3 py-2.5 align-top font-mono text-[11px] text-muted-foreground whitespace-nowrap">
                    {formatDateBrShort(task.created_at)}
                  </td>

                  <td className="px-3 py-2.5 align-top whitespace-nowrap">
                    <div className="flex items-center gap-1.5">
                      <span className={`h-2 w-2 rounded-full shrink-0 ${statusInfo.dotClass}`} />
                      <span className={`text-[11px] ${statusInfo.textClass}`}>
                        {statusInfo.label}
                      </span>
                    </div>
                    {remoteInfo && (
                      <div
                        data-testid={`remote-state-${task.id}`}
                        title={remoteInfo.hint}
                        className="mt-1 flex items-center gap-1.5 text-[11px] text-foreground"
                      >
                        <span className={`h-2 w-2 rounded-full shrink-0 ${remoteInfo.dotClass}`} />
                        <span>{remoteInfo.label}</span>
                      </div>
                    )}
                    <div className="mt-1 font-mono text-[10px] text-muted-foreground flex items-center gap-1">
                      <IconRobot size={11} className="text-primary shrink-0" />
                      <span>{task.assigned_agent || "autônomo"}</span>
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>

        {filteredTasks.length === 0 && !loading && (() => {
          const hasFilters = Boolean(
            projectFilter ||
              sliceFilter ||
              typeFilter ||
              priorityFilter ||
              searchQuery ||
              (statusTab === "all" && periodFilter !== "all")
          );
          const canCreateDraftHere =
            !hasFilters &&
            (statusTab === "all" || statusTab === "new" || statusTab === "draft");
          return (
            <EmptyState
              title="Nenhuma tarefa encontrada"
              description={
                (statusTab === "draft" || statusTab === "new") && !hasFilters
                  ? "Nenhuma tarefa nesta etapa de entrada. Clique em Nova Tarefa para redigir o prompt."
                  : "Crie uma tarefa via Nova Tarefa ou avance tarefas pelos agentes."
              }
              actionLabel={
                canCreateDraftHere
                  ? "Nova Tarefa"
                  : hasFilters || statusTab !== "all"
                    ? "Limpar"
                    : undefined
              }
              onAction={
                canCreateDraftHere
                  ? openCreateDraftModal
                  : hasFilters || statusTab !== "all"
                    ? resetFilters
                    : undefined
              }
            />
          );
        })()}
      </DataTableCard>
      )}

      {selectedTask && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={`Conteúdo da tarefa ${formatTaskNumber(selectedTask)}`}
          className="fixed inset-0 m-0 z-50 flex justify-end"
        >
          <div
            className="fixed inset-0 m-0 bg-black/50 backdrop-blur-xs transition-opacity animate-in fade-in-0 duration-150"
            onClick={() => setSelectedTaskId(null)}
          />

          <aside className="relative z-10 w-full max-w-2xl max-md:max-w-none max-md:border-l-0 max-md:pt-safe max-md:pb-safe h-full bg-card text-card-foreground border-l border-border shadow-2xl flex flex-col animate-in slide-in-from-right duration-200">
            <div className="p-4 border-b border-border bg-muted/20 shrink-0 space-y-2.5">
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <div className="flex items-center gap-2 flex-wrap text-xs">
                  <span className="font-mono text-sm font-bold text-primary">
                    {formatTaskNumber(selectedTask)}
                  </span>
                  <span className="text-muted-foreground">•</span>
                  <span className="inline-flex items-center gap-1.5">
                    <span
                      className={`h-2 w-2 rounded-full shrink-0 ${
                        (STATUS_META[selectedTask.status] || STATUS_META.planned).dotClass
                      }`}
                    />
                    <span
                      className={
                        (STATUS_META[selectedTask.status] || STATUS_META.planned).textClass
                      }
                    >
                      {(STATUS_META[selectedTask.status] || STATUS_META.planned).label}
                    </span>
                  </span>
                  <span className="text-muted-foreground">•</span>
                  <span className="font-mono uppercase font-semibold text-foreground">
                    {TASK_TYPE_LABELS[selectedTask.task_type] || selectedTask.task_type}
                  </span>
                  <span className="text-muted-foreground">•</span>
                  <span className="font-mono text-muted-foreground">
                    {selectedTask.slice_name || "core"}
                  </span>
                  {selectedTask.project_name && (
                    <>
                      <span className="text-muted-foreground">•</span>
                      <span className="inline-flex items-center gap-1 font-mono text-primary">
                        <IconFolders size={12} />
                        <span>{selectedTask.project_name}</span>
                      </span>
                    </>
                  )}
                  <span className="text-muted-foreground">•</span>
                  <span
                    className={
                      (PRIORITY_META[selectedTask.priority] || PRIORITY_META.medium).className
                    }
                  >
                    {(PRIORITY_META[selectedTask.priority] || PRIORITY_META.medium).label}
                  </span>
                </div>

                <div className="flex items-center gap-1.5 shrink-0 flex-wrap">
                  {(normalizeStatusKey(selectedTask.status) === "draft" ||
                    normalizeStatusKey(selectedTask.status) === "new") && (
                    <>
                      {normalizeStatusKey(selectedTask.status) === "draft" ? (
                        <Button
                          type="button"
                          size="sm"
                          variant="default"
                          disabled={isTransitioningTask}
                          onClick={() => void handleConfirmNewTask(selectedTask)}
                          title="Confirmar rascunho em 1. Aberta"
                          className="h-7 px-2.5 text-[11px] gap-1"
                        >
                          <IconCheck size={13} />
                          <span>Confirmar</span>
                        </Button>
                      ) : (
                        <Button
                          type="button"
                          size="sm"
                          variant="default"
                          disabled={isTransitioningTask}
                          onClick={() => void handleStartInterviewTask(selectedTask)}
                          title="Mover para 2. Entrevista"
                          className="h-7 px-2.5 text-[11px] gap-1"
                        >
                          <IconMessages size={13} />
                          <span>Iniciar entrevista</span>
                        </Button>
                      )}
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={() => openEditDraftModal(selectedTask)}
                        title="Editar título e prompt da tarefa"
                        className="h-7 px-2.5 text-[11px] gap-1"
                      >
                        <IconPencil size={13} />
                        <span>Editar</span>
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={() => handleCopyDraftPrompt(selectedTask)}
                        title="Copiar código e prompt para colar no agente"
                        className="h-7 px-2.5 text-[11px] gap-1"
                      >
                        {copiedPromptRef === selectedTask.id ? (
                          <>
                            <IconCheck size={13} className="text-emerald-500" />
                            <span>Copiado</span>
                          </>
                        ) : (
                          <>
                            <IconCopy size={13} />
                            <span>Copiar Prompt</span>
                          </>
                        )}
                      </Button>
                    </>
                  )}
                  {normalizeStatusKey(selectedTask.status) === "interview" && (
                    <Button
                      type="button"
                      size="sm"
                      variant="default"
                      onClick={() => openInterviewModal(selectedTask, "terminal")}
                      title="Abrir assistente de entrevista (Terminal TUI + Chat + Compilação)"
                      className="h-7 px-2.5 text-[11px] gap-1"
                    >
                      <IconMessages size={13} />
                      <span>Entrevista</span>
                    </Button>
                  )}
                  {selectedTask.remote_state && selectedTask.remote_state !== "cancelling" && (
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      data-testid="drawer-cancel-execution-btn"
                      onClick={() => setCancellingTask(selectedTask)}
                      className="h-7 px-2.5 text-[11px] gap-1"
                    >
                      <IconX size={13} />
                      <span>Cancelar execução</span>
                    </Button>
                  )}
                  {!selectedTask.remote_state &&
                    (normalizeStatusKey(selectedTask.status) === "planned" ||
                    normalizeStatusKey(selectedTask.status) === "blocked" ||
                    normalizeStatusKey(selectedTask.status) === "failed") && (
                    <>
                      <Button
                        size="sm"
                        variant="default"
                        onClick={() => setExecuteModalTask(selectedTask)}
                        title={
                          selectedTask.project_execution_host
                            ? `Colocar na fila do servidor ${selectedTask.project_execution_host}`
                            : "Iniciar sessão PTY do agente para esta tarefa"
                        }
                        className="h-7 px-2.5 text-[11px] gap-1"
                      >
                        <IconPlayerPlay size={13} />
                        <span>
                          {normalizeStatusKey(selectedTask.status) === "planned"
                            ? "Executar"
                            : "Reexecutar"}
                        </span>
                      </Button>
                      {normalizeStatusKey(selectedTask.status) === "planned" && (
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          onClick={() => setShowReopenForm((prev) => !prev)}
                          title="Reabrir 2. Entrevista preservando o plano"
                          className="h-7 px-2.5 text-[11px] gap-1"
                        >
                          <IconRotate2 size={13} />
                          <span>Reabrir</span>
                        </Button>
                      )}
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => handleCopyExecuteCommand(selectedTask)}
                        title={`Copiar comando: executar ${formatTaskNumber(selectedTask)}`}
                        className="h-7 px-2 text-[11px] gap-1"
                      >
                        {copiedExecRef === selectedTask.id ? (
                          <IconCheck size={13} className="text-emerald-500" />
                        ) : (
                          <IconCopy size={13} />
                        )}
                      </Button>
                    </>
                  )}
                  {canDeleteDevTask(selectedTask, activeWorkspace?.role) && (
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      onClick={() => setDeletingDraftTask(selectedTask)}
                      title="Excluir tarefa"
                      data-testid="drawer-delete-task-btn"
                      className="h-7 px-2.5 text-[11px] gap-1 text-destructive hover:text-destructive"
                    >
                      <IconTrash size={13} />
                      <span>Excluir</span>
                    </Button>
                  )}
                  {normalizeStatusKey(selectedTask.status) === "in_progress" && !selectedTask.remote_state && (
                    <Button
                      size="sm"
                      variant="default"
                      data-testid="drawer-view-execution-btn"
                      disabled={openingExecutionTaskId === selectedTask.id}
                      onClick={() => void handleViewExecution(selectedTask)}
                      className="h-7 px-2.5 text-[11px] gap-1"
                    >
                      <IconTerminal2 size={13} />
                      <span>
                        {openingExecutionTaskId === selectedTask.id
                          ? "Abrindo..."
                          : "Ver Execução"}
                      </span>
                    </Button>
                  )}
                  {selectedTask.agent_conversation_id &&
                    !selectedTask.project_execution_host &&
                    (!selectedTask.terminal_session_id ||
                      noActiveSessionNotice?.taskId === selectedTask.id) && (
                      <Button
                        size="sm"
                        variant="default"
                        data-testid="drawer-resume-conversation-btn"
                        disabled={resumingTaskId === selectedTask.id}
                        onClick={() => void handleResumeConversation(selectedTask)}
                        className="h-7 px-2.5 text-[11px] gap-1"
                      >
                        <IconRotate2 size={13} />
                        <span>
                          {resumingTaskId === selectedTask.id
                            ? "Retomando..."
                            : "Retomar conversa"}
                        </span>
                      </Button>
                    )}
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => handleCopyCliRef(selectedTask)}
                    className="h-7 px-2.5 text-[11px] gap-1"
                  >
                    {copiedRef === selectedTask.id ? (
                      <>
                        <IconCheck size={13} className="text-emerald-500" />
                        <span>Copiado</span>
                      </>
                    ) : (
                      <>
                        <IconCopy size={13} />
                        <span>CLI</span>
                      </>
                    )}
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => setSelectedTaskId(null)}
                    className="h-7 w-7 p-0 text-muted-foreground hover:text-foreground"
                    title="Fechar (ESC)"
                    aria-label="Fechar Drawer"
                  >
                    <IconX size={15} />
                  </Button>
                </div>
              </div>

              <h2 className="text-base font-bold text-foreground leading-snug break-words">
                {selectedTask.title}
              </h2>

              {/* Stepper horizontal dos 6 estágios */}
              <div className="flex items-center gap-1.5 flex-wrap pt-1 text-[11px]">
                {PIPELINE_STAGES.map((stage, sIdx) => {
                  const rawNorm = normalizeStatusKey(selectedTask.status);
                  const currentNorm = rawNorm === "draft" ? "new" : rawNorm;
                  const currentIdx = PIPELINE_STAGES.findIndex((s) => s.key === currentNorm);
                  const isActive = stage.key === currentNorm;
                  const isDone = currentIdx > sIdx;
                  return (
                    <span
                      key={stage.key}
                      className={`px-2 py-0.5 rounded border font-mono ${
                        isActive
                          ? "border-primary bg-primary/10 text-primary font-semibold"
                          : isDone
                            ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400"
                            : "border-border bg-background text-muted-foreground"
                      }`}
                    >
                      {stage.label}
                    </span>
                  );
                })}
              </div>

              <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] font-mono text-muted-foreground">
                <span>Agente: {selectedTask.assigned_agent || "autônomo"}</span>
                {selectedTask.agent_conversation_id && (
                  <span
                    data-testid="drawer-agent-conversation-meta"
                    className="inline-flex items-center gap-1 text-foreground"
                  >
                    <span>
                      Conversa:{" "}
                      {selectedTask.agent_profile ||
                        resolveDefaultAgentProfile(selectedTask.assigned_agent)}{" "}
                      · {selectedTask.agent_conversation_id.slice(0, 8)}
                    </span>
                    <button
                      type="button"
                      onClick={() => handleCopyConversationId(selectedTask)}
                      className="inline-flex h-4 w-4 items-center justify-center rounded text-muted-foreground hover:text-foreground"
                      title="Copiar ID completo da conversa"
                      aria-label="Copiar ID completo da conversa"
                    >
                      {copiedConversationRef === selectedTask.id ? (
                        <IconCheck size={11} className="text-emerald-500" />
                      ) : (
                        <IconCopy size={11} />
                      )}
                    </button>
                  </span>
                )}
                {selectedTask.dev_commit_sha && (
                  <span className="inline-flex items-center gap-1 text-foreground">
                    <IconGitCommit size={12} className="text-primary" />
                    Dev: {selectedTask.dev_commit_sha}
                  </span>
                )}
                {selectedTask.prod_version && (
                  <span className="text-emerald-600 dark:text-emerald-400 font-semibold">
                    Prod: {selectedTask.prod_version}
                  </span>
                )}
                {selectedTask.auto_execute && (
                  <span className="text-foreground">
                    Auto-execução: Ativa ({selectedTask.auto_execute_timeout_minutes ?? 30} min)
                  </span>
                )}
                {selectedTask.dispatch_status && !selectedTask.dispatch_status.startsWith("remote_") && (
                  <span className="text-foreground">
                    Despacho: {selectedTask.dispatch_status}
                  </span>
                )}
                {selectedTask.created_by_actor && (
                  <span>Criada por: {selectedTask.created_by_actor}</span>
                )}
                {selectedTask.dispatched_by_actor && (
                  <span>Disparada por: {selectedTask.dispatched_by_actor}</span>
                )}
              </div>
            </div>

            <div className="flex-1 overflow-y-auto p-5 space-y-5 text-xs">
              {selectedRemoteInfo && (
                <div
                  role="status"
                  data-testid="drawer-remote-state"
                  className="flex items-start gap-2 rounded-md border border-border bg-muted/40 px-3 py-2"
                >
                  <span className={`mt-1 h-2 w-2 rounded-full shrink-0 ${selectedRemoteInfo.dotClass}`} />
                  <div>
                    <div className="font-semibold text-foreground">{selectedRemoteInfo.label}</div>
                    <div className="text-[11px] text-muted-foreground">{selectedRemoteInfo.hint}</div>
                  </div>
                </div>
              )}

              {selectedTask.dispatch_error && (
                <div
                  role="alert"
                  data-testid="drawer-dispatch-error"
                  className="flex items-start gap-2 rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
                >
                  <IconAlertTriangle size={15} className="mt-0.5 shrink-0" />
                  <span>{selectedTask.dispatch_error}</span>
                </div>
              )}

              {actionError && (
                <div className="p-2.5 text-xs bg-destructive/10 border border-destructive/30 text-destructive rounded-md">
                  {actionError}
                </div>
              )}

              {noActiveSessionNotice?.taskId === selectedTask.id && (
                <div
                  data-testid="drawer-no-live-session-notice"
                  role="status"
                  className="flex items-start gap-2 rounded-md border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-900 dark:text-amber-200"
                >
                  <IconTerminal2 size={15} className="mt-0.5 shrink-0 text-amber-600 dark:text-amber-400" />
                  <span>
                    {noActiveSessionNotice.message}
                    {selectedTask.agent_conversation_id
                      ? " Você pode acompanhar a timeline abaixo ou usar Retomar conversa."
                      : ""}
                  </span>
                </div>
              )}

              {/* Ações Exclusivas de Homologação (5. Homologação) */}
              {normalizeStatusKey(selectedTask.status) === "review" && (
                <div className="rounded-md border border-amber-500/30 bg-amber-500/5 p-3.5 space-y-3">
                  <div className="flex items-center justify-between gap-2 flex-wrap">
                    <span className="font-semibold text-foreground">
                      Decisão da Homologação
                    </span>
                    <div className="flex items-center gap-2">
                      <Button
                        type="button"
                        size="sm"
                        variant="default"
                        disabled={isApproving || isReturning}
                        onClick={() => void handleApproveTask(selectedTask)}
                        className="h-7 text-xs gap-1"
                      >
                        <IconCheck size={14} />
                        <span>{isApproving ? "Salvando..." : "Concluir"}</span>
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={isApproving || isReturning}
                        onClick={() => setShowReturnForm((prev) => !prev)}
                        className="h-7 text-xs gap-1"
                      >
                        <IconRotate2 size={14} />
                        <span>Devolver</span>
                      </Button>
                    </div>
                  </div>

                  {showReturnForm && (
                    <div className="space-y-2 pt-2 border-t border-border">
                      <label
                        htmlFor="dev-task-return-reason"
                        className="block text-xs font-normal text-muted-foreground"
                      >
                        Motivo da devolução
                      </label>
                      <textarea
                        id="dev-task-return-reason"
                        rows={3}
                        value={returnReason}
                        onChange={(e) => setReturnReason(e.target.value)}
                        placeholder="Descreva o ajuste necessário para retornar a 3. Plano..."
                        className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs text-foreground placeholder:text-muted-foreground focus:border-primary focus:outline-hidden"
                      />
                      <div className="flex items-center justify-end gap-2">
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          onClick={() => {
                            setShowReturnForm(false);
                            setReturnReason("");
                          }}
                          className="h-7 text-xs"
                        >
                          Cancelar
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant="destructive"
                          disabled={isReturning || returnReason.trim().length < 2}
                          onClick={() => void handleReturnTask(selectedTask)}
                          className="h-7 text-xs"
                        >
                          {isReturning ? "Salvando..." : "Confirmar"}
                        </Button>
                      </div>
                    </div>
                  )}
                </div>
              )}

              {normalizeStatusKey(selectedTask.status) === "planned" && showReopenForm && (
                <div className="rounded-md border border-border bg-muted/20 p-3.5 space-y-2.5">
                  <label
                    htmlFor="dev-task-reopen-reason"
                    className="block text-xs font-normal text-muted-foreground"
                  >
                    Motivo para reabrir 2. Entrevista (plano preservado)
                  </label>
                  <textarea
                    id="dev-task-reopen-reason"
                    rows={2}
                    value={reopenReason}
                    onChange={(e) => setReopenReason(e.target.value)}
                    placeholder="Descreva o ajuste ou nova dúvida para retornar a 2. Entrevista..."
                    className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs text-foreground placeholder:text-muted-foreground focus:border-primary focus:outline-hidden"
                  />
                  <div className="flex items-center justify-end gap-2">
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      onClick={() => {
                        setShowReopenForm(false);
                        setReopenReason("");
                      }}
                      className="h-7 text-xs"
                    >
                      Cancelar
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="default"
                      disabled={isReopening || reopenReason.trim().length < 2}
                      onClick={() => void handleReopenInterview(selectedTask)}
                      className="h-7 text-xs"
                    >
                      {isReopening ? "Salvando..." : "Confirmar"}
                    </Button>
                  </div>
                </div>
              )}

              {normalizeStatusKey(selectedTask.status) === "interview" &&
                !selectedTask.interview_summary && (
                  <div
                    data-testid="drawer-interview-cta"
                    className="rounded-md border border-sky-500/30 bg-sky-500/5 p-3.5 flex items-center justify-between gap-3 flex-wrap"
                  >
                    <div className="space-y-0.5">
                      <div className="font-semibold text-foreground">
                        Entrevista em aberto (Modo Rascunho)
                      </div>
                      <p className="text-[11px] text-muted-foreground">
                        Converse com o assistente, compile as decisões e gere o plano revisável
                        antes de assumir a execução.
                      </p>
                    </div>
                    <Button
                      type="button"
                      size="sm"
                      variant="default"
                      onClick={() => openInterviewModal(selectedTask, "terminal")}
                      className="h-7 text-xs gap-1"
                    >
                      <IconMessages size={13} />
                      <span>Entrevista</span>
                    </Button>
                  </div>
                )}

              {selectedTask.interview_summary && (
                <div className="space-y-1.5" data-testid="drawer-interview-summary">
                  <div className="flex items-center justify-between gap-2">
                    <div className="font-bold uppercase tracking-wider text-[11px] text-muted-foreground flex items-center gap-1.5">
                      <IconFileDescription size={14} className="text-primary" />
                      <span>Compilação da Entrevista</span>
                    </div>
                    {normalizeStatusKey(selectedTask.status) === "interview" && (
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={() => openInterviewModal(selectedTask, "compilation")}
                        className="h-6 px-2 text-[11px] gap-1"
                      >
                        <IconPencil size={12} />
                        <span>Editar</span>
                      </Button>
                    )}
                  </div>
                  <div className="rounded-md border border-border bg-muted/30 p-3.5 text-xs text-foreground whitespace-pre-wrap break-words">
                    <MarkdownRenderer size="sm" content={selectedTask.interview_summary} />
                  </div>
                </div>
              )}

              {selectedTask.plan_markdown && (
                <div className="space-y-1.5">
                  <div className="font-bold uppercase tracking-wider text-[11px] text-muted-foreground">
                    Plano
                  </div>
                  <div className="rounded-md border border-border bg-muted/30 p-3.5 text-xs text-foreground">
                    <MarkdownRenderer size="sm" content={selectedTask.plan_markdown} />
                  </div>
                </div>
              )}

              {selectedTask.execution_prompt && (
                <div className="space-y-1.5" data-testid="drawer-execution-prompt">
                  <div className="flex items-center justify-between gap-2">
                    <div className="font-bold uppercase tracking-wider text-[11px] text-muted-foreground">
                      Prompt de Execução Curado (~{estimatePromptTokens(selectedTask.execution_prompt)}{" "}
                      tokens)
                    </div>
                    <Button
                      type="button"
                      size="sm"
                      variant="ghost"
                      onClick={() => handleCopyExecPrompt(selectedTask)}
                      className="h-6 px-2 text-[11px] gap-1"
                    >
                      {copiedExecPromptRef === selectedTask.id ? (
                        <>
                          <IconCheck size={12} className="text-emerald-500" />
                          <span>Copiado</span>
                        </>
                      ) : (
                        <>
                          <IconCopy size={12} />
                          <span>Copiar</span>
                        </>
                      )}
                    </Button>
                  </div>
                  <div className="rounded-md border border-border bg-card p-3.5 text-xs text-foreground whitespace-pre-wrap break-words">
                    <MarkdownRenderer size="sm" content={selectedTask.execution_prompt} />
                  </div>
                </div>
              )}

              {selectedTask.self_evaluation && (
                <div
                  className="rounded-md border border-border bg-card p-3.5 space-y-2.5"
                  data-testid="drawer-self-evaluation"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-muted-foreground">
                      Autoavaliação de Prontidão
                    </span>
                    <span className="font-mono text-xs font-bold text-primary tabular-nums">
                      {selectedTask.self_evaluation.score}/100
                    </span>
                  </div>
                  {selectedTask.self_evaluation.checks &&
                    selectedTask.self_evaluation.checks.length > 0 && (
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
                        {selectedTask.self_evaluation.checks.map((chk) => (
                          <div
                            key={chk.id}
                            className="rounded border border-border bg-muted/20 px-2 py-1.5 flex items-start gap-1.5"
                          >
                            {chk.status === "pass" ? (
                              <IconCheck size={13} className="text-emerald-500 shrink-0 mt-0.5" />
                            ) : chk.status === "warn" ? (
                              <IconAlertTriangle
                                size={13}
                                className="text-amber-500 shrink-0 mt-0.5"
                              />
                            ) : (
                              <IconX size={13} className="text-destructive shrink-0 mt-0.5" />
                            )}
                            <div className="min-w-0">
                              <div className="font-medium text-foreground">{chk.label}</div>
                              <div className="text-[10px] text-muted-foreground break-words">
                                {chk.detail}
                              </div>
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  {answerFeedback && (
                    <div
                      role="status"
                      data-testid="drawer-answer-feedback"
                      className="rounded border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1.5 text-[11px] font-medium text-emerald-700 dark:text-emerald-300"
                    >
                      {answerFeedback}
                    </div>
                  )}
                  {selectedTask.self_evaluation.open_questions &&
                    selectedTask.self_evaluation.open_questions.length > 0 && (
                      <div
                        data-testid="drawer-open-questions"
                        className="rounded border border-amber-500/30 bg-amber-500/10 p-2.5 space-y-2"
                      >
                        <div className="text-[11px] font-semibold text-amber-800 dark:text-amber-200">
                          Perguntas em aberto ({selectedTask.self_evaluation.open_questions.length})
                        </div>
                        <ul className="space-y-1.5">
                          {selectedTask.self_evaluation.open_questions.map((q, idx) => {
                            const canAnswer =
                              isWorkspaceAdmin &&
                              answerableStages.has(normalizeStatusKey(selectedTask.status));
                            return (
                              <li
                                key={`${idx}-${q.slice(0, 24)}`}
                                className="flex items-start justify-between gap-2 text-[11px] text-foreground"
                              >
                                <span className="leading-snug break-words">{q}</span>
                                {canAnswer && (
                                  <Button
                                    type="button"
                                    size="sm"
                                    variant="outline"
                                    data-testid={`drawer-answer-question-btn-${idx}`}
                                    onClick={() => setAnsweringQuestion(q)}
                                    className="h-6 px-2 text-[11px] shrink-0"
                                  >
                                    Responder
                                  </Button>
                                )}
                              </li>
                            );
                          })}
                        </ul>
                      </div>
                    )}
                </div>
              )}

              <div className="space-y-1.5">
                <div className="font-bold uppercase tracking-wider text-[11px] text-muted-foreground">
                  Instrução
                </div>
                <div className="rounded-md border border-border bg-muted/30 p-3.5 text-xs text-foreground">
                  <MarkdownRenderer
                    size="sm"
                    content={
                      getTaskInstruction(selectedTask) ||
                      "Nenhuma instrução detalhada registrada."
                    }
                  />
                </div>
              </div>

              {selectedTask.delivery_summary && (
                <div className="space-y-1.5">
                  <div className="font-bold uppercase tracking-wider text-[11px] text-muted-foreground">
                    Resumo da Entrega
                  </div>
                  <div className="rounded-md border border-emerald-500/25 bg-emerald-500/5 p-3.5 text-xs text-foreground">
                    <MarkdownRenderer size="sm" content={selectedTask.delivery_summary} />
                  </div>
                </div>
              )}

              {/* Árvore de Subtarefas */}
              {selectedTask.subtasks && selectedTask.subtasks.length > 0 && (
                <div className="rounded-md border border-border bg-card p-3.5 space-y-2.5">
                  <div className="font-semibold text-muted-foreground flex items-center justify-between gap-2">
                    <span className="flex items-center gap-1.5">
                      <IconListDetails size={14} className="text-primary" />
                      <span>Subtarefas</span>
                    </span>
                    <span className="font-mono text-[11px] text-foreground">
                      {selectedTask.subtasks_completed || 0}/{selectedTask.subtasks_total || selectedTask.subtasks.length}
                    </span>
                  </div>
                  <div className="space-y-1.5">
                    {selectedTask.subtasks.map((sub) => {
                      const subStatus = STATUS_META[sub.status] || STATUS_META.planned;
                      return (
                        <div
                          key={sub.id}
                          className="rounded border border-border bg-muted/20 px-2.5 py-2 space-y-1"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <div className="flex items-center gap-2 min-w-0">
                              <span className="font-mono font-bold text-primary shrink-0">
                                {formatTaskNumber(sub)}
                              </span>
                              <span className="font-medium text-foreground truncate">
                                {sub.title}
                              </span>
                            </div>
                            <span className={`inline-flex items-center gap-1 shrink-0 text-[11px] ${subStatus.textClass}`}>
                              <span className={`h-1.5 w-1.5 rounded-full ${subStatus.dotClass}`} />
                              {subStatus.label}
                            </span>
                          </div>
                          {(sub.assigned_agent || sub.delivery_summary) && (
                            <div className="text-[11px] text-muted-foreground flex flex-wrap gap-x-2">
                              {sub.assigned_agent && (
                                <span className="font-mono">Agente: {sub.assigned_agent}</span>
                              )}
                              {sub.delivery_summary && (
                                <span className="truncate">{sub.delivery_summary}</span>
                              )}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              {selectedTask.target_files && selectedTask.target_files.length > 0 && (
                <div className="rounded-md border border-border bg-card p-3.5 space-y-2">
                  <div className="font-semibold text-muted-foreground flex items-center gap-1.5">
                    <IconFileCode size={14} className="text-primary" />
                    <span>Arquivos-Alvo</span>
                  </div>
                  <ul className="space-y-1 font-mono text-[11px] text-foreground">
                    {selectedTask.target_files.map((file, idx) => (
                      <li key={idx} className="break-all">
                        • {file}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {selectedTask.acceptance_criteria && selectedTask.acceptance_criteria.length > 0 && (
                <div className="rounded-md border border-border bg-card p-3.5 space-y-2">
                  <div className="font-semibold text-muted-foreground flex items-center gap-1.5">
                    <IconCheck size={14} className="text-emerald-500" />
                    <span>Critérios de Aceite</span>
                  </div>
                  <ul className="space-y-1 text-foreground">
                    {selectedTask.acceptance_criteria.map((crit, idx) => (
                      <li key={idx} className="break-words">
                        • {crit}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {selectedTask.verification_command && (
                <div className="space-y-1.5">
                  <div className="font-semibold text-muted-foreground flex items-center gap-1.5">
                    <IconTerminal2 size={14} className="text-primary" />
                    <span>Verificação (Guardrail)</span>
                  </div>
                  <pre className="whitespace-pre-wrap break-words rounded-md bg-zinc-950 p-3 font-mono text-xs text-emerald-400 border border-zinc-800">
                    $ {selectedTask.verification_command}
                  </pre>
                </div>
              )}

              {selectedTask.verification_output && (
                <div className="space-y-1.5">
                  <div className="font-semibold text-muted-foreground">
                    Saída da Verificação
                  </div>
                  <pre className="whitespace-pre-wrap break-words rounded-md bg-zinc-950 p-3 font-mono text-[11px] text-zinc-200 border border-zinc-800">
                    {selectedTask.verification_output}
                  </pre>
                </div>
              )}

              <EntityAttachments
                entityType="dev_tasks"
                entityId={selectedTask.id}
                entityLabel={`${formatTaskNumber(selectedTask)} — ${selectedTask.title}`}
                contextGroup="tarefas_ia"
                targetRoute="/ia/tarefas/todas"
                title="Anexos"
                compact={true}
              />

              <div className="space-y-2 pt-3 border-t border-border">
                <div className="font-semibold text-muted-foreground flex items-center gap-1.5">
                  <IconHistory size={14} className="text-primary" />
                  <span>Log ({selectedTask.notes?.length || 0})</span>
                </div>
                {!selectedTask.notes || selectedTask.notes.length === 0 ? (
                  <p className="text-muted-foreground italic">
                    Nenhuma nota registrada.
                  </p>
                ) : (
                  <div className="space-y-2">
                    {selectedTask.notes.map((n) => (
                      <div
                        key={n.id}
                        className="rounded-md border border-border bg-muted/25 p-2.5 space-y-1"
                      >
                        <div className="flex items-center justify-between text-[10px] font-mono text-muted-foreground">
                          <span className="font-semibold text-foreground">
                            {n.author} • {n.note_type}
                          </span>
                          <span>{new Date(n.created_at).toLocaleString("pt-BR")}</span>
                        </div>
                        <MarkdownRenderer size="sm" content={n.content} />
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>

            <div className="p-3.5 border-t border-border bg-muted/20 flex items-center justify-between shrink-0">
              <span className="text-[11px] text-muted-foreground font-mono">
                ESC para fechar
              </span>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setSelectedTaskId(null)}
                className="h-7 text-xs"
              >
                Fechar
              </Button>
            </div>
          </aside>
        </div>
      )}

      {activeWorkspace && (
        <>
          <ExecuteTaskModal
            open={Boolean(executeModalTask)}
            workspaceId={activeWorkspace.id}
            task={executeModalTask}
            allTasks={tasks}
            onClose={() => setExecuteModalTask(null)}
            onExecuted={handleTaskExecuted}
          />
          <TaskPromptModal
            open={isPromptModalOpen}
            workspaceId={activeWorkspace.id}
            editingTask={editingDraftTask}
            onClose={() => {
              setIsPromptModalOpen(false);
              setEditingDraftTask(null);
            }}
            onSaved={handleDraftSaved}
          />
          <InterviewWorkspaceModal
            open={Boolean(interviewModalTask)}
            workspaceId={activeWorkspace.id}
            task={interviewModalTask}
            initialTab={interviewInitialTab}
            onClose={() => setInterviewModalTask(null)}
            onTaskUpdated={handleInterviewTaskUpdated}
          />
          <AnswerQuestionModal
            open={Boolean(answeringQuestion && selectedTask)}
            workspaceId={activeWorkspace.id}
            task={selectedTask}
            question={answeringQuestion}
            onClose={() => setAnsweringQuestion(null)}
            onAnswered={handleQuestionAnswered}
          />
          <Modal
            open={Boolean(cancellingTask)}
            onClose={() => {
              if (!isCancellingExecution) setCancellingTask(null);
            }}
            size="sm"
            icon={<IconX size={17} />}
            title="Cancelar execução"
            subtitle={
              cancellingTask
                ? `${formatTaskNumber(cancellingTask)} — ${cancellingTask.title}`
                : undefined
            }
            footer={
              <>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={isCancellingExecution}
                  onClick={() => setCancellingTask(null)}
                >
                  Voltar
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="destructive"
                  disabled={isCancellingExecution}
                  onClick={() => void handleCancelExecution()}
                >
                  {isCancellingExecution ? "Cancelando..." : "Confirmar cancelamento"}
                </Button>
              </>
            }
          >
            <p className="text-xs text-muted-foreground leading-relaxed">
              {cancellingTask?.remote_state === "queued"
                ? "A tarefa sai da fila e continua em 3. Plano."
                : "O servidor encerra a sessão e a tarefa fica bloqueada. O que ainda não foi enviado ao GitHub pode se perder."}
            </p>
          </Modal>
          <Modal
            open={Boolean(deletingDraftTask)}
            onClose={() => {
              if (!isDeletingDraft) setDeletingDraftTask(null);
            }}
            size="sm"
            icon={<IconTrash size={17} />}
            title={getDeleteModalMeta(deletingDraftTask).title}
            subtitle={
              deletingDraftTask
                ? `${formatTaskNumber(deletingDraftTask)} — ${deletingDraftTask.title}`
                : undefined
            }
            footer={
              <>
                <span className="text-[11px] text-muted-foreground">
                  Ação permanente
                </span>
                <div className="flex items-center gap-2">
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={isDeletingDraft}
                    onClick={() => setDeletingDraftTask(null)}
                    className="h-8 text-xs"
                  >
                    Cancelar
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="destructive"
                    disabled={isDeletingDraft}
                    onClick={() => void handleConfirmDeleteDraft()}
                    className="h-8 text-xs"
                  >
                    {isDeletingDraft ? "Excluindo..." : "Confirmar Exclusão"}
                  </Button>
                </div>
              </>
            }
          >
            <p className="text-xs text-muted-foreground leading-relaxed">
              {getDeleteModalMeta(deletingDraftTask).description}
            </p>
          </Modal>
        </>
      )}
    </div>
  );
};
export default DevTasksView;
