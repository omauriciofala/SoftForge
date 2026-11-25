import { useCallback, useEffect, useRef, useState } from "react";
import type { SecondarySidebarItemCounter } from "@/components/ui/secondary-sidebar";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { DEV_TASKS_CHANGED_EVENT } from "./agentWorkingTasks";

export interface DevTasksStageCounts {
  new: number;
  draft: number;
  interview: number;
  planned: number;
  in_progress: number;
  review: number;
  completed: number;
  blocked: number;
  attention_total: number;
  total: number;
}

export const EMPTY_DEV_TASKS_STAGE_COUNTS: DevTasksStageCounts = {
  new: 0,
  draft: 0,
  interview: 0,
  planned: 0,
  in_progress: 0,
  review: 0,
  completed: 0,
  blocked: 0,
  attention_total: 0,
  total: 0,
};

const POLL_INTERVAL_MS = 15000;

function toNonNegativeInt(value: unknown): number {
  if (typeof value === "number" && Number.isFinite(value) && value >= 0) {
    return Math.trunc(value);
  }
  return 0;
}

export function normalizeDevTasksStageCounts(raw: unknown): DevTasksStageCounts {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
    return EMPTY_DEV_TASKS_STAGE_COUNTS;
  }
  const obj = raw as Record<string, unknown>;
  if ("items" in obj && !("attention_total" in obj) && !("planned" in obj)) {
    return EMPTY_DEV_TASKS_STAGE_COUNTS;
  }

  const newCount = toNonNegativeInt(obj.new);
  const draft = toNonNegativeInt(obj.draft);
  const interview = toNonNegativeInt(obj.interview);
  const planned = toNonNegativeInt(obj.planned);
  const in_progress = toNonNegativeInt(obj.in_progress);
  const review = toNonNegativeInt(obj.review);
  const completed = toNonNegativeInt(obj.completed);
  const blocked = toNonNegativeInt(obj.blocked);
  const attention_total =
    typeof obj.attention_total === "number" &&
    Number.isFinite(obj.attention_total) &&
    obj.attention_total >= 0
      ? Math.trunc(obj.attention_total)
      : planned + in_progress + review;
  const total =
    typeof obj.total === "number" && Number.isFinite(obj.total) && obj.total >= 0
      ? Math.trunc(obj.total)
      : newCount + draft + interview + planned + in_progress + review + completed + blocked;

  return {
    new: newCount,
    draft,
    interview,
    planned,
    in_progress,
    review,
    completed,
    blocked,
    attention_total,
    total,
  };
}

export function formatDevTasksAttentionTooltip(counts: DevTasksStageCounts): string {
  if (counts.attention_total <= 0) {
    return "";
  }
  const parts: string[] = [];
  if (counts.planned > 0) parts.push(`${counts.planned} em Plano`);
  if (counts.in_progress > 0) parts.push(`${counts.in_progress} em Execução`);
  if (counts.review > 0) parts.push(`${counts.review} em Homologação`);
  const prefix = `${counts.attention_total} ${
    counts.attention_total === 1 ? "tarefa" : "tarefas"
  } em atenção`;
  return parts.length > 0 ? `${prefix}: ${parts.join(", ")}` : prefix;
}

export function buildDevTasksSubNavCounters(
  counts: DevTasksStageCounts
): Record<string, SecondarySidebarItemCounter> {
  const abertasTotal = counts.new + counts.draft;
  return {
    abertas: {
      count: abertasTotal,
      className: "bg-indigo-500/15 text-indigo-700 dark:text-indigo-300",
      title:
        counts.draft > 0
          ? `${abertasTotal} em Abertas (${counts.draft} ${
              counts.draft === 1 ? "pendente" : "pendentes"
            } de revisão)`
          : `${abertasTotal} em Abertas`,
      testId: "subnav-dev-tasks-count-abertas",
    },
    entrevista: {
      count: counts.interview,
      className: "bg-sky-500/15 text-sky-700 dark:text-sky-300",
      title: `${counts.interview} em Entrevista`,
      testId: "subnav-dev-tasks-count-entrevista",
    },
    plano: {
      count: counts.planned,
      className: "bg-primary/15 text-primary",
      title: `${counts.planned} em Plano`,
      testId: "subnav-dev-tasks-count-plano",
    },
    execucao: {
      count: counts.in_progress,
      className: "bg-blue-500/15 text-blue-700 dark:text-blue-300",
      title: `${counts.in_progress} em Execução`,
      testId: "subnav-dev-tasks-count-execucao",
    },
    homologacao: {
      count: counts.review,
      className: "bg-amber-500/15 text-amber-700 dark:text-amber-300",
      title: `${counts.review} em Homologação`,
      testId: "subnav-dev-tasks-count-homologacao",
    },
    bloqueadas: {
      count: counts.blocked,
      className: "bg-red-500/15 text-red-700 dark:text-red-300",
      title: `${counts.blocked} Bloqueada(s)`,
      testId: "subnav-dev-tasks-count-bloqueadas",
    },
  };
}

export function useDevTasksStageCounts(opts: {
  workspaceId?: string;
  enabled: boolean;
}): DevTasksStageCounts {
  const { workspaceId, enabled } = opts;
  const [counts, setCounts] = useState<DevTasksStageCounts>(EMPTY_DEV_TASKS_STAGE_COUNTS);
  const lastSerializedRef = useRef<string>(JSON.stringify(EMPTY_DEV_TASKS_STAGE_COUNTS));
  const isActiveRef = useRef<boolean>(false);

  const fetchCounts = useCallback(async () => {
    if (!workspaceId || !enabled) {
      return;
    }
    try {
      const res = await AXIOS_INSTANCE.get<unknown>(
        `/api/v1/workspaces/${workspaceId}/dev-tasks/counts`
      );
      if (!isActiveRef.current) {
        return;
      }
      const next = normalizeDevTasksStageCounts(res.data);
      const serialized = JSON.stringify(next);
      if (serialized !== lastSerializedRef.current) {
        lastSerializedRef.current = serialized;
        setCounts(next);
      }
    } catch {
      // Fallback silencioso para falhas transitórias de rede
    }
  }, [workspaceId, enabled]);

  useEffect(() => {
    if (!workspaceId || !enabled) {
      isActiveRef.current = false;
      const emptySerialized = JSON.stringify(EMPTY_DEV_TASKS_STAGE_COUNTS);
      if (lastSerializedRef.current !== emptySerialized) {
        lastSerializedRef.current = emptySerialized;
        setCounts(EMPTY_DEV_TASKS_STAGE_COUNTS);
      }
      return;
    }

    isActiveRef.current = true;
    void fetchCounts();

    const timer = window.setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") {
        return;
      }
      void fetchCounts();
    }, POLL_INTERVAL_MS);

    const handleFocus = () => {
      void fetchCounts();
    };

    const handleVisibilityChange = () => {
      if (typeof document !== "undefined" && document.visibilityState === "visible") {
        void fetchCounts();
      }
    };

    const handleTasksChanged = (event: Event) => {
      const detail = (event as CustomEvent<{ workspaceId?: string }>).detail;
      if (detail?.workspaceId && detail.workspaceId !== workspaceId) {
        return;
      }
      void fetchCounts();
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
  }, [workspaceId, enabled, fetchCounts]);

  return counts;
}
