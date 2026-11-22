import { useCallback, useEffect, useRef, useState } from "react";
import { AXIOS_INSTANCE } from "@/lib/api-client";

export const DEV_TASKS_CHANGED_EVENT = "softforge:dev-tasks-changed";

export type AgentSidebarFeatureId =
  | "terminal_hermes"
  | "terminal_agy"
  | "terminal_claude"
  | "terminal_codex"
  | "terminal_opencode";

export interface RunningAgentTaskSummary {
  id: string;
  code?: string | null;
  formatted_number?: string | null;
  task_number?: number | null;
  title: string;
  status: string;
  assigned_agent?: string | null;
}

const POLL_INTERVAL_MS = 8000;

export function resolveAgentFeatureIdFromAssignedAgent(
  assignedAgent?: string | null
): AgentSidebarFeatureId | null {
  const normalized = (assignedAgent || "").trim().toLowerCase();
  if (!normalized) {
    return null;
  }
  if (normalized.includes("hermes")) {
    return "terminal_hermes";
  }
  if (
    normalized === "agy" ||
    normalized.startsWith("agy") ||
    normalized.includes("antigravity") ||
    normalized.includes("gemini")
  ) {
    return "terminal_agy";
  }
  if (normalized.includes("claude") || normalized.includes("anthropic")) {
    return "terminal_claude";
  }
  if (normalized.includes("codex") || normalized.includes("openai")) {
    return "terminal_codex";
  }
  if (normalized.includes("opencode") || normalized === "oc" || normalized.includes("open-code")) {
    return "terminal_opencode";
  }
  return null;
}

export function formatRunningTaskCode(task: RunningAgentTaskSummary): string {
  const code = (task.code || "").trim();
  if (code) {
    return code;
  }
  const formatted = (task.formatted_number || "").trim();
  if (formatted) {
    return formatted;
  }
  if (typeof task.task_number === "number" && Number.isFinite(task.task_number)) {
    return `#${String(Math.max(1, task.task_number)).padStart(3, "0")}`;
  }
  return task.id;
}

export function groupRunningTasksByAgentFeature(
  tasks: RunningAgentTaskSummary[]
): Partial<Record<AgentSidebarFeatureId, RunningAgentTaskSummary[]>> {
  const grouped: Partial<Record<AgentSidebarFeatureId, RunningAgentTaskSummary[]>> = {};

  for (const task of tasks) {
    if (!task || task.status !== "in_progress") {
      continue;
    }
    const featureId = resolveAgentFeatureIdFromAssignedAgent(task.assigned_agent);
    if (!featureId) {
      continue;
    }
    if (!grouped[featureId]) {
      grouped[featureId] = [];
    }
    grouped[featureId]!.push(task);
  }

  return grouped;
}

export function formatAgentRunningTasksTooltip(
  tasks: RunningAgentTaskSummary[]
): string {
  if (!tasks.length) {
    return "";
  }
  if (tasks.length === 1) {
    const task = tasks[0];
    return `Em execução: ${formatRunningTaskCode(task)} — ${task.title}`;
  }
  const items = tasks.map(
    (task) => `${formatRunningTaskCode(task)} — ${task.title}`
  );
  return `${tasks.length} em execução: ${items.join(" • ")}`;
}

export function useAgentRunningTasksByFeature(opts: {
  workspaceId?: string;
  enabled: boolean;
}): Partial<Record<AgentSidebarFeatureId, RunningAgentTaskSummary[]>> {
  const { workspaceId, enabled } = opts;
  const [byFeature, setByFeature] = useState<
    Partial<Record<AgentSidebarFeatureId, RunningAgentTaskSummary[]>>
  >({});
  const lastSerializedRef = useRef<string>("{}");
  const isActiveRef = useRef<boolean>(false);

  const fetchRunningTasks = useCallback(async () => {
    if (!workspaceId || !enabled) {
      return;
    }
    try {
      const res = await AXIOS_INSTANCE.get<{ items?: RunningAgentTaskSummary[] }>(
        `/api/v1/workspaces/${workspaceId}/dev-tasks?status=in_progress&limit=50`
      );
      if (!isActiveRef.current) {
        return;
      }
      const list = Array.isArray(res.data?.items) ? res.data.items : [];
      const grouped = groupRunningTasksByAgentFeature(list);
      const serialized = JSON.stringify(grouped);
      if (serialized !== lastSerializedRef.current) {
        lastSerializedRef.current = serialized;
        setByFeature(grouped);
      }
    } catch {
      // Fallback silencioso para falhas transitórias de rede
    }
  }, [workspaceId, enabled]);

  useEffect(() => {
    if (!workspaceId || !enabled) {
      isActiveRef.current = false;
      lastSerializedRef.current = "{}";
      setByFeature((prev) => (Object.keys(prev).length === 0 ? prev : {}));
      return;
    }

    isActiveRef.current = true;
    void fetchRunningTasks();

    const timer = window.setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") {
        return;
      }
      void fetchRunningTasks();
    }, POLL_INTERVAL_MS);

    const handleFocus = () => {
      void fetchRunningTasks();
    };

    const handleVisibilityChange = () => {
      if (typeof document !== "undefined" && document.visibilityState === "visible") {
        void fetchRunningTasks();
      }
    };

    const handleTasksChanged = (event: Event) => {
      const detail = (event as CustomEvent<{ workspaceId?: string }>).detail;
      if (detail?.workspaceId && detail.workspaceId !== workspaceId) {
        return;
      }
      void fetchRunningTasks();
    };

    window.addEventListener("focus", handleFocus);
    window.addEventListener(DEV_TASKS_CHANGED_EVENT, handleTasksChanged);
    if (typeof document !== "undefined") {
      document.addEventListener("visibilitychange", handleVisibilityChange);
    }

    return () => {
      isActiveRef.current = false;
      window.clearInterval(timer);
      window.removeEventListener("focus", handleFocus);
      window.removeEventListener(DEV_TASKS_CHANGED_EVENT, handleTasksChanged);
      if (typeof document !== "undefined") {
        document.removeEventListener("visibilitychange", handleVisibilityChange);
      }
    };
  }, [workspaceId, enabled, fetchRunningTasks]);

  return byFeature;
}
