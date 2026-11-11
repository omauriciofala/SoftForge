import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconActivity,
  IconAlertTriangle,
  IconBug,
  IconCheck,
  IconChecklist,
  IconClock,
  IconCode,
  IconCopy,
  IconExternalLink,
  IconEye,
  IconFileText,
  IconPlayerPlay,
  IconPlus,
  IconRefresh,
  IconRobot,
  IconSearch,
  IconServer,
  IconShieldCheck,
  IconSparkles,
  IconTerminal2,
  IconX,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ColumnSelector } from "@/components/ui/column-selector";
import { DataTableCard } from "@/components/ui/data-table-card";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/ui/page-header";
import { useRouter } from "@/core/router";
import type { FeatureMetadata, SubNavGroup } from "@/features/registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";

export const AUDIT_SUB_NAV: SubNavGroup[] = [
  {
    id: "auditoria-geral",
    label: "Auditoria",
    items: [
      {
        id: "compliance",
        title: "Compliance",
        summary: "Trilha de auditoria e histórico imutável de eventos",
        icon: IconShieldCheck,
      },
      {
        id: "incidentes",
        title: "Incidentes Técnicos",
        summary: "Flight Recorder, 500s e requisições lentas (>1s)",
        icon: IconActivity,
      },
      {
        id: "observador",
        title: "Observador",
        summary: "Relatório de observação dos logs de produção e dev",
        icon: IconEye,
      },
    ],
  },
];

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "audit",
  appId: "core",
  slug: "auditoria",
  aliases: ["audit"],
  label: "Auditoria",
  icon: IconShieldCheck,
  category: "core",
  order: 60,
  showInSidebar: true,
  subNavSearchPlaceholder: "Filtrar auditoria...",
  subNav: AUDIT_SUB_NAV,
};

interface AuditLog {
  id: string;
  action: string;
  resource_type: string;
  resource_id?: string;
  user_email?: string;
  ip_address?: string;
  created_at: string;
  details?: Record<string, any>;
}

interface FlightLogEntry {
  timestamp: string;
  level: string;
  message: string;
  module?: string;
  line?: number;
}

interface SystemIncident {
  id: string;
  incident_id: string;
  request_id?: string;
  incident_type: string;
  status_code: number;
  duration_ms: number;
  method: string;
  path: string;
  error_type?: string;
  error_message?: string;
  traceback?: string;
  flight_logs: FlightLogEntry[];
  workspace_id?: string;
  user_email?: string;
  ip_address?: string;
  created_at: string;
}

interface ObserverPriorityItem {
  id: string;
  severity: "high" | "medium" | "low" | string;
  title: string;
  description: string;
  suggested_slice: string;
  suggested_task_type: string;
  incident_ids: string[];
  agent_prompt: string;
}

interface ContainerHealthItem {
  name: string;
  state: string;
  status: string;
  healthy: boolean;
}

interface ObserverSnapshotPayload {
  prod_containers?: ContainerHealthItem[];
  dev_containers?: ContainerHealthItem[];
  worker_queue?: {
    container?: string;
    j_complete?: number;
    j_failed?: number;
    j_retried?: number;
    j_ongoing?: number;
    queued?: number;
  };
  dev_worker_queue?: {
    container?: string;
    j_complete?: number;
    j_failed?: number;
    j_retried?: number;
    j_ongoing?: number;
  };
  prod_api_errors_24h?: number;
  prod_incidents_stats?: {
    total_all?: number;
    total_24h?: number;
    errors_500_24h?: number;
    slow_24h?: number;
  };
  prod_recent_incidents?: SystemIncident[];
  guardrails?: {
    passed?: boolean;
    summary?: string;
  };
}

interface ObserverReport {
  id: string;
  workspace_id?: string;
  triggered_by_user_id?: string;
  triggered_by_email?: string;
  trigger_source: string;
  overall_status: "healthy" | "warning" | "critical" | string;
  prod_status: "healthy" | "warning" | "critical" | string;
  prod_containers_healthy: number;
  prod_containers_total: number;
  prod_api_errors_24h: number;
  worker_j_failed: number;
  worker_j_retried: number;
  worker_j_complete: number;
  incidents_total_24h: number;
  incidents_500_24h: number;
  incidents_slow_24h: number;
  guardrails_passed: boolean;
  guardrails_summary: string;
  summary_prod: string;
  summary_observe: string;
  summary_dev: string;
  priorities: ObserverPriorityItem[];
  snapshot_payload: ObserverSnapshotPayload;
  is_resolved?: boolean;
  resolved_at?: string | null;
  resolved_by_email?: string | null;
  created_at: string;
}

interface CreatedDevTaskBanner {
  task_number: number;
  formatted_number: string;
  title: string;
  slice_name: string;
}

const INCIDENT_CODE_REGEX = /\b(INC-\d{8}-[A-F0-9]{4,8})\b/g;

export const AuditView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const { segments, navigate } = useRouter();
  const requestedSub = (segments[1] || "compliance").toLowerCase();
  const activeSection = ["compliance", "incidentes", "observador"].includes(
    requestedSub
  )
    ? requestedSub
    : "compliance";

  // State: Trilha de Auditoria
  const [auditLogs, setAuditLogs] = useState<AuditLog[]>([]);
  const [auditLoading, setAuditLoading] = useState(false);
  const [auditSearch, setAuditSearch] = useState("");

  // State: Incidentes do Flight Recorder
  const [incidents, setIncidents] = useState<SystemIncident[]>([]);
  const [incidentsLoading, setIncidentsLoading] = useState(false);
  const [incidentsSearch, setIncidentsSearch] = useState("");
  const [selectedIncident, setSelectedIncident] =
    useState<SystemIncident | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);

  // State: Observador (Relatórios, Execução Sob Demanda e Ações Rápidas)
  const [observerReports, setObserverReports] = useState<ObserverReport[]>([]);
  const [selectedReportId, setSelectedReportId] = useState<string | null>(null);
  const [observerLoading, setObserverLoading] = useState(false);
  const [observerRunning, setObserverRunning] = useState(false);
  const [showContainersDetail, setShowContainersDetail] = useState(false);
  const [observerHistoryTab, setObserverHistoryTab] = useState<
    "atuais" | "resolvidos"
  >("atuais");
  const [resolvingReportId, setResolvingReportId] = useState<string | null>(
    null
  );

  // State: Modal Rápido de Criação de Tarefa (/app/agentico/tarefas/todas)
  const [isTaskModalOpen, setIsTaskModalOpen] = useState(false);
  const [taskTitle, setTaskTitle] = useState("");
  const [taskSlice, setTaskSlice] = useState("audit");
  const [taskType, setTaskType] = useState<
    "bugfix" | "refactor" | "feature" | "chore"
  >("bugfix");
  const [taskPriority, setTaskPriority] = useState<
    "low" | "medium" | "high" | "urgent"
  >("medium");
  const [taskInstruction, setTaskInstruction] = useState("");
  const [isCreatingTask, setIsCreatingTask] = useState(false);
  const [createdTaskBanner, setCreatedTaskBanner] =
    useState<CreatedDevTaskBanner | null>(null);
  const [dispatchingAgent, setDispatchingAgent] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const fetchAuditLogs = useCallback(async () => {
    if (!activeWorkspace) return;
    setAuditLoading(true);
    try {
      const res = await AXIOS_INSTANCE.get<{ items: AuditLog[]; total: number }>(
        `/api/v1/workspaces/${activeWorkspace.id}/audit-logs?page=1&page_size=50`
      );
      setAuditLogs(res.data.items);
    } catch (err) {
      console.error("Erro ao carregar logs de auditoria:", err);
    } finally {
      setAuditLoading(false);
    }
  }, [activeWorkspace]);

  const fetchIncidents = useCallback(async () => {
    if (!activeWorkspace) return;
    setIncidentsLoading(true);
    try {
      const res = await AXIOS_INSTANCE.get<{
        items: SystemIncident[];
        total: number;
      }>(
        `/api/v1/workspaces/${activeWorkspace.id}/incidents?page=1&page_size=50`
      );
      setIncidents(res.data.items);
    } catch (err) {
      console.error("Erro ao carregar incidentes técnicos:", err);
    } finally {
      setIncidentsLoading(false);
    }
  }, [activeWorkspace]);

  const fetchObserverReports = useCallback(async () => {
    if (!activeWorkspace) return;
    setObserverLoading(true);
    setActionError(null);
    try {
      const res = await AXIOS_INSTANCE.get<{
        items: ObserverReport[];
        total: number;
        latest: ObserverReport | null;
      }>(`/api/v1/workspaces/${activeWorkspace.id}/observer/reports?limit=25`);
      const list = res.data.items || [];
      setObserverReports(list);
      setSelectedReportId((prev) => {
        if (prev && list.some((r) => r.id === prev)) return prev;
        return list.length > 0 ? list[0].id : null;
      });
    } catch (err) {
      console.error("Erro ao carregar relatórios do Observador:", err);
      setActionError("Não foi possível carregar os relatórios do Observador.");
    } finally {
      setObserverLoading(false);
    }
  }, [activeWorkspace]);

  const handleRunObservationNow = useCallback(async () => {
    if (!activeWorkspace) return;
    setObserverRunning(true);
    setActionError(null);
    try {
      const res = await AXIOS_INSTANCE.post<ObserverReport>(
        `/api/v1/workspaces/${activeWorkspace.id}/observer/run`,
        { trigger_source: "manual_ui" }
      );
      const created = res.data;
      const resolvedNow = new Date().toISOString();
      setObserverReports((prev) => [
        created,
        ...prev
          .filter((r) => r.id !== created.id)
          .map((r) =>
            r.is_resolved
              ? r
              : {
                  ...r,
                  is_resolved: true,
                  resolved_at: r.resolved_at || resolvedNow,
                }
          ),
      ]);
      setSelectedReportId(created.id);
      setObserverHistoryTab("atuais");
    } catch (err) {
      console.error("Erro ao executar observação:", err);
      setActionError("Falha ao executar a varredura do Observador.");
    } finally {
      setObserverRunning(false);
    }
  }, [activeWorkspace]);

  const handleResolveObserverReport = useCallback(
    async (reportId: string) => {
      if (!activeWorkspace) return;
      setResolvingReportId(reportId);
      setActionError(null);
      try {
        const res = await AXIOS_INSTANCE.post<ObserverReport>(
          `/api/v1/workspaces/${activeWorkspace.id}/observer/reports/${reportId}/resolve`
        );
        const updated = res.data;
        setObserverReports((prev) =>
          prev.map((r) => (r.id === updated.id ? updated : r))
        );
      } catch (err) {
        console.error("Erro ao marcar execução como resolvida:", err);
        setActionError("Não foi possível marcar a execução como resolvida.");
      } finally {
        setResolvingReportId(null);
      }
    },
    [activeWorkspace]
  );

  useEffect(() => {
    if (activeSection === "compliance") {
      void fetchAuditLogs();
    } else if (activeSection === "incidentes") {
      void fetchIncidents();
    } else if (activeSection === "observador") {
      void fetchObserverReports();
      void fetchIncidents();
    }
  }, [
    activeWorkspace?.id,
    activeSection,
    fetchAuditLogs,
    fetchIncidents,
    fetchObserverReports,
  ]);

  const activeReport = useMemo(() => {
    if (!observerReports.length) return null;
    return (
      observerReports.find((r) => r.id === selectedReportId) ||
      observerReports[0]
    );
  }, [observerReports, selectedReportId]);

  const currentObserverReports = useMemo(
    () => observerReports.filter((r) => !r.is_resolved),
    [observerReports]
  );

  const resolvedObserverReports = useMemo(
    () => observerReports.filter((r) => Boolean(r.is_resolved)),
    [observerReports]
  );

  const displayedObserverReports =
    observerHistoryTab === "atuais"
      ? currentObserverReports
      : resolvedObserverReports;

  // Mapa unificado de incidentes (Produção do snapshot + local do workspace) para clique imediato em qualquer INC-XXXX
  const incidentByCode = useMemo(() => {
    const map = new Map<string, SystemIncident>();
    for (const inc of incidents) {
      if (inc.incident_id) map.set(inc.incident_id, inc);
    }
    const prodList = activeReport?.snapshot_payload?.prod_recent_incidents || [];
    for (const inc of prodList) {
      if (inc.incident_id) map.set(inc.incident_id, inc);
    }
    return map;
  }, [incidents, activeReport]);

  const handleOpenIncidentByCode = useCallback(
    async (code: string) => {
      const found = incidentByCode.get(code);
      if (found) {
        setSelectedIncident(found);
        return;
      }
      if (!activeWorkspace) return;
      try {
        const res = await AXIOS_INSTANCE.get<SystemIncident>(
          `/api/v1/workspaces/${activeWorkspace.id}/incidents/${code}`
        );
        setSelectedIncident(res.data);
      } catch {
        setActionError(
          `Detalhes completos do incidente ${code} não encontrados neste ambiente.`
        );
      }
    },
    [incidentByCode, activeWorkspace]
  );

  // Renderiza texto transformando códigos INC-YYYYMMDD-XXXX em botões clicáveis para o Flight Recorder
  const renderTextWithClickableIncidents = useCallback(
    (text: string) => {
      if (!text) return null;
      const parts = text.split(INCIDENT_CODE_REGEX);
      return parts.map((part, idx) => {
        if (/^INC-\d{8}-[A-F0-9]{4,8}$/.test(part)) {
          return (
            <button
              key={`${part}-${idx}`}
              type="button"
              onClick={() => void handleOpenIncidentByCode(part)}
              className="inline-flex items-center gap-1 font-mono text-[11px] font-semibold text-primary bg-primary/10 hover:bg-primary/20 px-1.5 py-0.5 rounded mx-0.5 transition-colors cursor-pointer"
              title={`Inspecionar Flight Recorder de ${part}`}
            >
              <IconBug size={12} stroke={1.75} />
              {part}
            </button>
          );
        }
        return <React.Fragment key={idx}>{part}</React.Fragment>;
      });
    },
    [handleOpenIncidentByCode]
  );

  const openTaskModalFromPriority = useCallback((p: ObserverPriorityItem) => {
    setTaskTitle(p.title.slice(0, 190));
    setTaskSlice(p.suggested_slice || "audit");
    const mappedType = ["bugfix", "refactor", "feature", "chore"].includes(
      p.suggested_task_type
    )
      ? (p.suggested_task_type as "bugfix" | "refactor" | "feature" | "chore")
      : "bugfix";
    setTaskType(mappedType);
    const mappedPriority =
      p.severity === "high"
        ? "high"
        : p.severity === "low"
        ? "low"
        : "medium";
    setTaskPriority(mappedPriority);
    setTaskInstruction(
      `${p.description}\n\n` +
        (p.incident_ids?.length
          ? `Incidentes relacionados (Flight Recorder): ${p.incident_ids.join(", ")}\n`
          : "") +
        ` Diretriz: Diagnosticar a causa raiz em dev-softforge.redepronta.com e validar com ./tools/sf-cli/target/release/sf audit-design.`
    );
    setIsTaskModalOpen(true);
  }, []);

  const openTaskModalFromIncident = useCallback((inc: SystemIncident) => {
    const inferredSlice = inc.path.includes("/pessoas")
      ? "pessoas"
      : inc.path.includes("/storage")
      ? "storage"
      : inc.path.includes("/terminal")
      ? "terminal"
      : inc.path.includes("/whatsapp")
      ? "whatsapp"
      : inc.path.includes("/tickets")
      ? "tickets"
      : "audit";
    const is500 = inc.incident_type === "EXCEPTION_500" || inc.status_code >= 500;
    setTaskTitle(
      is500
        ? `Corrigir erro ${inc.status_code} em ${inc.method} ${inc.path} (${inc.incident_id})`
        : `Otimizar latência (${inc.duration_ms.toFixed(0)}ms) em ${inc.method} ${inc.path} (${inc.incident_id})`
    );
    setTaskSlice(inferredSlice);
    setTaskType(is500 ? "bugfix" : "refactor");
    setTaskPriority(is500 ? "high" : "medium");
    setTaskInstruction(
      `Incidente capturado pelo Flight Recorder: ${inc.incident_id}\n` +
        `- Tipo: ${inc.incident_type} (HTTP ${inc.status_code})\n` +
        `- Rota: ${inc.method} ${inc.path}\n` +
        `- Latência: ${inc.duration_ms.toFixed(1)} ms\n` +
        (inc.error_type ? `- Exceção: ${inc.error_type}: ${inc.error_message || ""}\n` : "") +
        `\nInvestigar e corrigir em dev-softforge.redepronta.com garantindo 100% nos guardrails.`
    );
    setIsTaskModalOpen(true);
  }, []);

  const handleConfirmCreateTask = useCallback(
    async (e: React.FormEvent) => {
      e.preventDefault();
      if (!activeWorkspace || !taskTitle.trim()) return;
      setIsCreatingTask(true);
      setActionError(null);
      try {
        const res = await AXIOS_INSTANCE.post<{
          task_number: number;
          formatted_number: string;
          title: string;
          slice_name: string;
        }>(`/api/v1/workspaces/${activeWorkspace.id}/dev-tasks`, {
          title: taskTitle.trim(),
          slice_name: taskSlice.trim() || "audit",
          task_type: taskType,
          priority: taskPriority,
          instruction: taskInstruction.trim(),
          verification_command:
            "./tools/sf-cli/target/release/sf audit-design",
        });
        setCreatedTaskBanner(res.data);
        setIsTaskModalOpen(false);
      } catch (err) {
        console.error("Erro ao criar tarefa:", err);
        setActionError("Não foi possível criar a tarefa em /app/agentico/tarefas/todas.");
      } finally {
        setIsCreatingTask(false);
      }
    },
    [activeWorkspace, taskTitle, taskSlice, taskType, taskPriority, taskInstruction]
  );

  const handleSendToAgentTerminal = useCallback(
    async (targetProfile: "agy" | "hermes", promptText: string) => {
      if (!activeWorkspace) return;
      const key = `${targetProfile}:${promptText.slice(0, 24)}`;
      setDispatchingAgent(key);
      setActionError(null);
      try {
        const sessRes = await AXIOS_INSTANCE.get<{
          items: Array<{ id: string; profile: string; is_alive: boolean }>;
        }>(`/api/v1/workspaces/${activeWorkspace.id}/terminal/sessions`);
        const existing = (sessRes.data.items || []).find(
          (s) => s.is_alive && s.profile === targetProfile
        );

        let sessionId = existing?.id;
        if (!sessionId) {
          const createRes = await AXIOS_INSTANCE.post<{ id: string }>(
            `/api/v1/workspaces/${activeWorkspace.id}/terminal/sessions`,
            {
              profile: targetProfile,
              title: `${
                targetProfile === "agy" ? "Gemini (Agy)" : "Hermes"
              } • Observador`,
              cols: 120,
              rows: 34,
              skip_permissions: true,
            }
          );
          sessionId = createRes.data.id;
        }

        await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${activeWorkspace.id}/terminal/sessions/${sessionId}/input`,
          {
            data: promptText,
            append_newline: false,
          }
        );

        navigate(
          targetProfile === "agy"
            ? "/app/agentico/agy"
            : "/app/agentico/hermes"
        );
      } catch (err) {
        console.error("Erro ao enviar para o agente no App Agêntico:", err);
        setActionError(
          "Não foi possível enviar o comando para a sessão do agente no App Agêntico."
        );
      } finally {
        setDispatchingAgent(null);
      }
    },
    [activeWorkspace, navigate]
  );

  const copyToClipboard = (text: string, id: string) => {
    navigator.clipboard.writeText(text);
    setCopiedId(id);
    setTimeout(() => setCopiedId(null), 2000);
  };

  const filteredAuditLogs = auditLogs.filter(
    (log) =>
      log.action.toLowerCase().includes(auditSearch.toLowerCase()) ||
      (log.user_email &&
        log.user_email.toLowerCase().includes(auditSearch.toLowerCase())) ||
      log.resource_type.toLowerCase().includes(auditSearch.toLowerCase())
  );

  const filteredIncidents = incidents.filter(
    (inc) =>
      inc.incident_id.toLowerCase().includes(incidentsSearch.toLowerCase()) ||
      inc.path.toLowerCase().includes(incidentsSearch.toLowerCase()) ||
      (inc.error_message &&
        inc.error_message
          .toLowerCase()
          .includes(incidentsSearch.toLowerCase())) ||
      (inc.error_type &&
        inc.error_type.toLowerCase().includes(incidentsSearch.toLowerCase()))
  );

  const getLogLevelBadge = (level: string) => {
    switch (level.toUpperCase()) {
      case "ERROR":
      case "CRITICAL":
        return (
          <Badge
            variant="destructive"
            className="text-[10px] uppercase font-mono px-1.5 py-0"
          >
            ERROR
          </Badge>
        );
      case "WARNING":
        return (
          <Badge className="bg-amber-500/20 text-amber-500 hover:bg-amber-500/30 text-[10px] uppercase font-mono px-1.5 py-0 border-amber-500/30">
            WARN
          </Badge>
        );
      case "INFO":
        return (
          <Badge className="bg-blue-500/20 text-blue-500 hover:bg-blue-500/30 text-[10px] uppercase font-mono px-1.5 py-0 border-blue-500/30">
            INFO
          </Badge>
        );
      default:
        return (
          <Badge
            variant="outline"
            className="text-muted-foreground text-[10px] uppercase font-mono px-1.5 py-0"
          >
            DEBUG
          </Badge>
        );
    }
  };

  const renderTriggerSourceLabel = (source: string) => {
    if (source === "cli_skill") return "Skill CLI";
    if (source === "manual_ui") return "Painel Web";
    return "Automático";
  };

  return (
    <div className="space-y-6">
      {activeSection === "compliance" && (
        <PageHeader
          title="Auditoria & Compliance"
          subtitle="Trilha de eventos imutável, segurança e histórico."
          actions={
            <div className="flex items-center gap-2">
              <Button
                variant="outline"
                size="sm"
                onClick={() => void fetchAuditLogs()}
                className="gap-1.5 h-9"
                disabled={auditLoading}
              >
                <IconRefresh
                  size={15}
                  stroke={1.75}
                  className={auditLoading ? "animate-spin" : ""}
                />
                Atualizar
              </Button>
              <ColumnSelector tableKey="/auditoria:audit" />
            </div>
          }
        />
      )}
      {activeSection === "incidentes" && (
        <PageHeader
          title="Incidentes Técnicos"
          subtitle="Flight Recorder, 500s e requisições lentas (>1s)."
          actions={
            <div className="flex items-center gap-2">
              <Button
                variant="outline"
                size="sm"
                onClick={() => void fetchIncidents()}
                className="gap-1.5 h-9"
                disabled={incidentsLoading}
              >
                <IconRefresh
                  size={15}
                  stroke={1.75}
                  className={incidentsLoading ? "animate-spin" : ""}
                />
                Atualizar
              </Button>
              <ColumnSelector tableKey="/auditoria:incidents" />
            </div>
          }
        />
      )}
      {activeSection === "observador" && (
        <PageHeader
          title="Observador"
          subtitle="Relatório de observação dos logs de produção e dev."
          actions={
            <div className="flex items-center gap-2">
              <Button
                size="sm"
                onClick={() => void handleRunObservationNow()}
                className="gap-1.5 h-9"
                disabled={observerRunning}
              >
                <IconPlayerPlay
                  size={15}
                  stroke={1.75}
                  className={observerRunning ? "animate-pulse" : ""}
                />
                {observerRunning ? "Observando..." : "Executar"}
              </Button>
              <Button
                variant="outline"
                size="sm"
                onClick={() => void fetchObserverReports()}
                className="gap-1.5 h-9"
                disabled={observerLoading}
              >
                <IconRefresh
                  size={15}
                  stroke={1.75}
                  className={observerLoading ? "animate-spin" : ""}
                />
                Atualizar
              </Button>
              <ColumnSelector tableKey="/auditoria:observador-history" />
            </div>
          }
        />
      )}

      {actionError && (
        <div className="rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-2.5 text-xs text-destructive flex items-center justify-between">
          <span className="flex items-center gap-2">
            <IconAlertTriangle size={15} stroke={1.75} />
            {actionError}
          </span>
          <button
            type="button"
            onClick={() => setActionError(null)}
            className="text-destructive/80 hover:text-destructive"
          >
            <IconX size={14} stroke={1.75} />
          </button>
        </div>
      )}

      {createdTaskBanner && (
        <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-xs flex items-center justify-between gap-4">
          <div className="flex items-center gap-2 text-emerald-700 dark:text-emerald-300">
            <IconCheck size={16} stroke={2} />
            <span>
              Tarefa{" "}
              <strong className="font-mono">
                {createdTaskBanner.formatted_number}
              </strong>{" "}
              ({createdTaskBanner.title}) criada com sucesso na fatia{" "}
              <code className="font-mono bg-emerald-500/20 px-1 rounded">
                {createdTaskBanner.slice_name}
              </code>
              !
            </span>
          </div>
          <div className="flex items-center gap-2">
            <Button
              size="sm"
              variant="outline"
              onClick={() => navigate("/app/agentico/tarefas/todas")}
              className="h-7 text-xs gap-1"
            >
              <IconExternalLink size={13} stroke={1.75} />
              Abrir
            </Button>
            <button
              type="button"
              onClick={() => setCreatedTaskBanner(null)}
              className="text-muted-foreground hover:text-foreground"
            >
              <IconX size={14} stroke={1.75} />
            </button>
          </div>
        </div>
      )}

      {/* SECAO 1: COMPLIANCE */}
      {activeSection === "compliance" && (
        <div className="space-y-4">
          <div className="flex items-center justify-between gap-4">
            <div className="relative w-72">
              <IconSearch className="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
              <Input
                placeholder="Filtrar por ação, recurso ou e-mail..."
                value={auditSearch}
                onChange={(e) => setAuditSearch(e.target.value)}
                className="pl-9 h-9 text-xs"
              />
            </div>
          </div>

          <DataTableCard tableKey="/auditoria:audit">
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="bg-muted/50 border-b text-muted-foreground uppercase font-semibold text-[11px]">
                  <tr>
                    <th className="py-3 px-4">Ação</th>
                    <th className="py-3 px-4">Tipo de Recurso</th>
                    <th className="py-3 px-4">Usuário</th>
                    <th className="py-3 px-4">Endereço IP</th>
                    <th className="py-3 px-4">Data & Horário</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {auditLoading ? (
                    <tr>
                      <td colSpan={5} className="text-center py-12">
                        <div className="h-6 w-6 animate-spin rounded-full border-2 border-primary border-t-transparent mx-auto" />
                      </td>
                    </tr>
                  ) : filteredAuditLogs.length === 0 ? (
                    <tr>
                      <td
                        colSpan={5}
                        className="text-center py-12 text-muted-foreground"
                      >
                        Nenhum evento de conformidade encontrado.
                      </td>
                    </tr>
                  ) : (
                    filteredAuditLogs.map((log) => (
                      <tr
                        key={log.id}
                        className="hover:bg-muted/20 transition-colors"
                      >
                        <td className="py-3 px-4">
                          <span className="font-mono text-[11px] font-medium text-foreground">
                            {log.action}
                          </span>
                        </td>
                        <td className="py-3 px-4 font-medium text-foreground">
                          {log.resource_type}
                          {log.resource_id && (
                            <span className="text-muted-foreground text-[10px] block font-mono">
                              ID: {log.resource_id.substring(0, 8)}...
                            </span>
                          )}
                        </td>
                        <td className="py-3 px-4 text-muted-foreground">
                          {log.user_email || (
                            <span className="italic">Sistema / Worker</span>
                          )}
                        </td>
                        <td className="py-3 px-4 font-mono text-muted-foreground">
                          {log.ip_address || "127.0.0.1"}
                        </td>
                        <td className="py-3 px-4 text-muted-foreground whitespace-nowrap">
                          {new Date(log.created_at).toLocaleString()}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </DataTableCard>
        </div>
      )}

      {/* SECAO 2: INCIDENTES TECNICOS (FLIGHT RECORDER) */}
      {activeSection === "incidentes" && (
        <div className="space-y-4">
          <div className="flex items-center justify-between gap-4">
            <div className="relative w-80">
              <IconSearch className="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
              <Input
                placeholder="Filtrar por ID (INC-...), rota ou erro..."
                value={incidentsSearch}
                onChange={(e) => setIncidentsSearch(e.target.value)}
                className="pl-9 h-9 text-xs"
              />
            </div>
          </div>

          <DataTableCard tableKey="/auditoria:incidents">
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="bg-muted/50 border-b text-muted-foreground uppercase font-semibold text-[11px]">
                  <tr>
                    <th className="py-3 px-4">Incidente ID</th>
                    <th className="py-3 px-4">Tipo & Status</th>
                    <th className="py-3 px-4">Método & Rota</th>
                    <th className="py-3 px-4">Latência</th>
                    <th className="py-3 px-4">Logs em Ring Buffer</th>
                    <th className="py-3 px-4">Data & Horário</th>
                    <th className="py-3 px-4 text-right">Ações</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {incidentsLoading ? (
                    <tr>
                      <td colSpan={7} className="text-center py-12">
                        <div className="h-6 w-6 animate-spin rounded-full border-2 border-primary border-t-transparent mx-auto" />
                      </td>
                    </tr>
                  ) : filteredIncidents.length === 0 ? (
                    <tr>
                      <td
                        colSpan={7}
                        className="text-center py-12 text-muted-foreground"
                      >
                        Nenhum incidente técnico ou alerta de latência registrado.
                        O sistema está operando perfeitamente.
                      </td>
                    </tr>
                  ) : (
                    filteredIncidents.map((inc) => (
                      <tr
                        key={inc.id}
                        className="hover:bg-muted/20 transition-colors"
                      >
                        <td className="py-3 px-4">
                          <span className="font-mono font-bold text-foreground text-xs flex items-center gap-1.5">
                            {inc.incident_id}
                            <button
                              type="button"
                              onClick={() =>
                                copyToClipboard(inc.incident_id, inc.id)
                              }
                              title="Copiar ID do incidente"
                              className="text-muted-foreground hover:text-foreground transition-colors"
                            >
                              <IconCopy size={13} stroke={1.75} />
                            </button>
                          </span>
                        </td>
                        <td className="py-3 px-4">
                          <div className="flex items-center gap-1.5">
                            {inc.incident_type === "EXCEPTION_500" ? (
                              <span className="inline-flex items-center gap-1 font-mono text-[11px] font-semibold text-destructive">
                                <IconAlertTriangle size={13} stroke={1.75} />
                                500 ERROR
                              </span>
                            ) : (
                              <span className="inline-flex items-center gap-1 font-mono text-[11px] font-semibold text-amber-600 dark:text-amber-400">
                                <IconClock size={13} stroke={1.75} />
                                SLOW ({inc.status_code})
                              </span>
                            )}
                          </div>
                        </td>
                        <td className="py-3 px-4 font-mono">
                          <span className="font-bold text-foreground mr-1.5">
                            {inc.method}
                          </span>
                          <span
                            className="text-muted-foreground truncate max-w-xs inline-block align-bottom"
                            title={inc.path}
                          >
                            {inc.path}
                          </span>
                        </td>
                        <td className="py-3 px-4 font-mono font-semibold">
                          <span
                            className={
                              inc.duration_ms > 1000
                                ? "text-amber-600 dark:text-amber-400"
                                : "text-muted-foreground"
                            }
                          >
                            {inc.duration_ms.toFixed(1)} ms
                          </span>
                        </td>
                        <td className="py-3 px-4 font-mono text-[11px] text-muted-foreground">
                          {inc.flight_logs?.length || 0} eventos
                        </td>
                        <td className="py-3 px-4 text-muted-foreground whitespace-nowrap">
                          {new Date(inc.created_at).toLocaleString()}
                        </td>
                        <td className="py-3 px-4 text-right">
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => setSelectedIncident(inc)}
                            className="h-7 text-xs gap-1.5 font-medium hover:border-primary"
                          >
                            <IconBug
                              size={13}
                              stroke={1.75}
                              className="text-primary"
                            />
                            Inspecionar
                          </Button>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </DataTableCard>
        </div>
      )}

      {/* SECAO 3: OBSERVADOR (MOTOR REAL PROD + DEV + HISTORICO + ACOES RAPIDAS) */}
      {activeSection === "observador" && (
        <div className="space-y-6">
          <Card className="border-border">
            <CardHeader className="pb-3 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
              <div>
                <CardTitle className="text-sm flex items-center gap-2">
                  <IconEye size={16} className="text-primary" />
                  <span>Relatório Consolidado de Observação (Produção + Dev)</span>
                </CardTitle>
                <CardDescription className="text-xs mt-1">
                  Varredura ao vivo de{" "}
                  <span className="font-semibold text-foreground">
                    Produção primeiro
                  </span>{" "}
                  (containers <code className="font-mono">softforge-prod-*</code>,
                  fila do worker e incidentes do Flight Recorder), seguida por{" "}
                  <span className="font-semibold text-foreground">
                    Desenvolvimento
                  </span>{" "}
                  e guardrails (
                  <code className="font-mono text-[11px] bg-muted px-1 rounded">
                    /observa-softforge.redepronta.com
                  </code>
                  ).
                </CardDescription>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() =>
                    void handleSendToAgentTerminal(
                      "agy",
                      "/observa-softforge.redepronta.com"
                    )
                  }
                  disabled={Boolean(dispatchingAgent)}
                  className="h-8 text-xs gap-1.5"
                  title="Enviar comando /observa-softforge.redepronta.com para Gemini (Agy)"
                >
                  <IconSparkles size={14} stroke={1.75} className="text-primary" />
                  Gemini (Agy)
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() =>
                    void handleSendToAgentTerminal(
                      "hermes",
                      "/observa-softforge.redepronta.com"
                    )
                  }
                  disabled={Boolean(dispatchingAgent)}
                  className="h-8 text-xs gap-1.5"
                  title="Enviar comando /observa-softforge.redepronta.com para Hermes"
                >
                  <IconRobot size={14} stroke={1.75} className="text-amber-500" />
                  Hermes
                </Button>
              </div>
            </CardHeader>

            <CardContent className="space-y-5">
              {observerLoading && !activeReport ? (
                <div className="py-12 text-center">
                  <div className="h-6 w-6 animate-spin rounded-full border-2 border-primary border-t-transparent mx-auto mb-2" />
                  <p className="text-xs text-muted-foreground">
                    Coletando telemetria de Produção e Desenvolvimento...
                  </p>
                </div>
              ) : activeReport ? (
                <>
                  {/* 4 KPI Cards Dinâmicos */}
                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                    <div className="rounded-lg border border-border bg-muted/20 p-3.5">
                      <span className="text-[10px] uppercase font-semibold text-muted-foreground block">
                        Produção ({activeReport.prod_containers_healthy}/
                        {activeReport.prod_containers_total} containers)
                      </span>
                      <span
                        className={`text-xl font-bold flex items-center gap-1.5 mt-0.5 ${
                          activeReport.prod_status === "critical"
                            ? "text-destructive"
                            : activeReport.prod_status === "warning"
                            ? "text-amber-600 dark:text-amber-400"
                            : "text-emerald-600 dark:text-emerald-400"
                        }`}
                      >
                        <IconActivity size={18} stroke={2} />
                        {activeReport.prod_status === "critical"
                          ? "Degradado"
                          : activeReport.prod_status === "warning"
                          ? "Atenção"
                          : "Saudável"}
                      </span>
                      <span className="text-[11px] text-muted-foreground block mt-0.5">
                        {activeReport.prod_api_errors_24h === 0
                          ? "zero 5xx / ERROR nas últimas 24h"
                          : `${activeReport.prod_api_errors_24h} erro(s) 5xx/ERROR em 24h`}
                      </span>
                    </div>

                    <div className="rounded-lg border border-border bg-muted/20 p-3.5">
                      <span className="text-[10px] uppercase font-semibold text-muted-foreground block">
                        Fila (Worker Prod)
                      </span>
                      <span
                        className={`text-xl font-bold flex items-center gap-1.5 mt-0.5 ${
                          activeReport.worker_j_failed > 0
                            ? "text-amber-600 dark:text-amber-400"
                            : "text-emerald-600 dark:text-emerald-400"
                        }`}
                      >
                        <IconChecklist size={18} stroke={2} />
                        j_failed={activeReport.worker_j_failed}
                      </span>
                      <span className="text-[11px] text-muted-foreground block mt-0.5">
                        j_retried={activeReport.worker_j_retried} · j_complete=
                        {activeReport.worker_j_complete}
                      </span>
                    </div>

                    <div className="rounded-lg border border-border bg-muted/20 p-3.5">
                      <span className="text-[10px] uppercase font-semibold text-muted-foreground block">
                        Incidentes (Flight 24h)
                      </span>
                      <span
                        className={`text-xl font-bold flex items-center gap-1.5 mt-0.5 ${
                          activeReport.incidents_500_24h > 0
                            ? "text-destructive"
                            : activeReport.incidents_total_24h > 0
                            ? "text-amber-600 dark:text-amber-400"
                            : "text-emerald-600 dark:text-emerald-400"
                        }`}
                      >
                        <IconAlertTriangle size={18} stroke={2} />
                        {activeReport.incidents_total_24h}
                      </span>
                      <span className="text-[11px] text-muted-foreground block mt-0.5">
                        {activeReport.incidents_500_24h}× 500 Error ·{" "}
                        {activeReport.incidents_slow_24h}× SLOW_REQUEST
                      </span>
                    </div>

                    <div className="rounded-lg border border-border bg-muted/20 p-3.5">
                      <span className="text-[10px] uppercase font-semibold text-muted-foreground block">
                        Guardrails (Dev)
                      </span>
                      <span
                        className={`text-xl font-bold flex items-center gap-1.5 mt-0.5 ${
                          activeReport.guardrails_passed
                            ? "text-emerald-600 dark:text-emerald-400"
                            : "text-destructive"
                        }`}
                      >
                        <IconShieldCheck size={18} stroke={2} />
                        {activeReport.guardrails_passed ? "100%" : "Falha"}
                      </span>
                      <span
                        className="text-[11px] text-muted-foreground truncate block mt-0.5"
                        title={activeReport.guardrails_summary}
                      >
                        sf audit-design + testes passando
                      </span>
                    </div>
                  </div>

                  {/* Bloco do Relatório Selecionado */}
                  <div className="rounded-lg border border-border overflow-hidden">
                    <div className="px-4 py-2.5 bg-muted/40 border-b border-border flex flex-wrap items-center justify-between gap-2 text-xs">
                      <div className="flex items-center gap-2 font-semibold flex-wrap">
                        <IconRobot size={15} stroke={1.75} className="text-primary" />
                        <span>
                          Observação registrada em{" "}
                          {new Date(activeReport.created_at).toLocaleString(
                            "pt-BR"
                          )}
                        </span>
                        <span className="text-muted-foreground font-normal">
                          ({renderTriggerSourceLabel(activeReport.trigger_source)}
                          {activeReport.triggered_by_email
                            ? ` · ${activeReport.triggered_by_email}`
                            : ""}
                          )
                        </span>
                        {activeReport.is_resolved && (
                          <span className="font-mono text-[10px] font-semibold uppercase text-emerald-600 dark:text-emerald-400">
                            · RESOLVIDO
                          </span>
                        )}
                      </div>
                      <button
                        type="button"
                        onClick={() =>
                          setShowContainersDetail((prev) => !prev)
                        }
                        className="text-[11px] text-primary hover:underline flex items-center gap-1 font-medium"
                      >
                        <IconServer size={13} stroke={1.75} />
                        {showContainersDetail
                          ? "Ocultar containers"
                          : "Ver containers Prod/Dev"}
                      </button>
                    </div>

                    <div className="space-y-2.5 p-4 text-xs text-muted-foreground">
                      <div className="flex items-start gap-2">
                        <span className="shrink-0 w-24 font-mono text-[10px] font-semibold text-primary pt-0.5">
                          PRODUÇÃO
                        </span>
                        <span className="text-foreground/90 leading-relaxed">
                          {renderTextWithClickableIncidents(
                            activeReport.summary_prod
                          )}
                        </span>
                      </div>
                      <div className="flex items-start gap-2">
                        <span className="shrink-0 w-24 font-mono text-[10px] font-semibold text-amber-600 dark:text-amber-400 pt-0.5">
                          OBSERVAR
                        </span>
                        <span className="text-foreground/90 leading-relaxed">
                          {renderTextWithClickableIncidents(
                            activeReport.summary_observe
                          )}
                        </span>
                      </div>
                      <div className="flex items-start gap-2">
                        <span className="shrink-0 w-24 font-mono text-[10px] font-semibold text-emerald-600 dark:text-emerald-400 pt-0.5">
                          DEV
                        </span>
                        <span className="text-foreground/90 leading-relaxed">
                          {renderTextWithClickableIncidents(
                            activeReport.summary_dev
                          )}
                        </span>
                      </div>
                    </div>

                    {/* Detalhe opcional de containers Prod & Dev */}
                    {showContainersDetail && (
                      <div className="border-t border-border bg-muted/10 p-4 grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                        <div>
                          <h5 className="font-semibold text-[11px] uppercase tracking-wider text-muted-foreground mb-2">
                            Containers de Produção (softforge-prod-*)
                          </h5>
                          <div className="space-y-1.5">
                            {(
                              activeReport.snapshot_payload?.prod_containers || []
                            ).map((c) => (
                              <div
                                key={c.name}
                                className="flex items-center justify-between px-2.5 py-1.5 rounded border border-border bg-background font-mono text-[11px]"
                              >
                                <span className="font-medium text-foreground">
                                  {c.name}
                                </span>
                                <span
                                  className={
                                    c.healthy
                                      ? "text-emerald-600 dark:text-emerald-400"
                                      : "text-destructive font-semibold"
                                  }
                                >
                                  {c.status}
                                </span>
                              </div>
                            ))}
                          </div>
                        </div>
                        <div>
                          <h5 className="font-semibold text-[11px] uppercase tracking-wider text-muted-foreground mb-2">
                            Containers de Desenvolvimento (softforge-dev-*)
                          </h5>
                          <div className="space-y-1.5">
                            {(
                              activeReport.snapshot_payload?.dev_containers || []
                            ).map((c) => (
                              <div
                                key={c.name}
                                className="flex items-center justify-between px-2.5 py-1.5 rounded border border-border bg-background font-mono text-[11px]"
                              >
                                <span className="font-medium text-foreground">
                                  {c.name}
                                </span>
                                <span
                                  className={
                                    c.healthy
                                      ? "text-emerald-600 dark:text-emerald-400"
                                      : "text-destructive font-semibold"
                                  }
                                >
                                  {c.status}
                                </span>
                              </div>
                            ))}
                          </div>
                        </div>
                      </div>
                    )}
                  </div>

                  {/* Prioridades Sugeridas & Ações Rápidas (1-Clique) */}
                  <div className="space-y-3">
                    <div className="flex items-center justify-between">
                      <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground flex items-center gap-1.5">
                        <IconChecklist size={15} stroke={1.75} className="text-primary" />
                        Prioridades Sugeridas & Ações Rápidas (
                        {activeReport.priorities?.length || 0})
                      </h4>
                      <span className="text-[11px] text-muted-foreground">
                        Clique em um incidente <code className="font-mono">INC-...</code>{" "}
                        para abrir o Flight Recorder
                      </span>
                    </div>

                    {!activeReport.priorities ||
                    activeReport.priorities.length === 0 ? (
                      <div className="rounded-lg border border-dashed border-border p-4 text-xs text-muted-foreground flex items-center gap-2">
                        <IconCheck
                          size={16}
                          stroke={2}
                          className="text-emerald-600 dark:text-emerald-400"
                        />
                        Nenhuma anomalia ou prioridade pendente detectada nesta
                        varredura. Produção e Desenvolvimento operando 100% dentro
                        dos parâmetros.
                      </div>
                    ) : (
                      <div className="space-y-2.5">
                        {activeReport.priorities.map((p) => (
                          <div
                            key={p.id}
                            className="rounded-lg border border-border bg-card p-3.5 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-3"
                          >
                            <div className="space-y-1">
                              <div className="flex flex-wrap items-center gap-2">
                                <span
                                  className={`font-mono text-[10px] font-bold uppercase px-1.5 py-0.5 rounded ${
                                    p.severity === "high"
                                      ? "bg-destructive/15 text-destructive"
                                      : p.severity === "medium"
                                      ? "bg-amber-500/15 text-amber-600 dark:text-amber-400"
                                      : "bg-blue-500/15 text-blue-600 dark:text-blue-400"
                                  }`}
                                >
                                  {p.severity === "high"
                                    ? "ALTA"
                                    : p.severity === "medium"
                                    ? "MÉDIA"
                                    : "BAIXA"}
                                </span>
                                <span className="font-semibold text-xs text-foreground">
                                  {p.title}
                                </span>
                                <span className="font-mono text-[10px] text-muted-foreground bg-muted px-1.5 py-0.5 rounded">
                                  slice: {p.suggested_slice}
                                </span>
                              </div>
                              <p className="text-xs text-muted-foreground leading-relaxed">
                                {renderTextWithClickableIncidents(p.description)}
                              </p>
                            </div>

                            <div className="flex flex-wrap items-center gap-2 shrink-0">
                              <Button
                                size="sm"
                                variant="default"
                                onClick={() => openTaskModalFromPriority(p)}
                                className="h-8 text-xs gap-1.5"
                              >
                                <IconPlus size={14} stroke={1.75} />
                                Criar Tarefa
                              </Button>
                              <Button
                                size="sm"
                                variant="outline"
                                onClick={() =>
                                  void handleSendToAgentTerminal(
                                    "agy",
                                    p.agent_prompt
                                  )
                                }
                                disabled={Boolean(dispatchingAgent)}
                                className="h-8 text-xs gap-1.5"
                                title="Enviar diagnóstico desta prioridade para Gemini (Agy) no Terminal"
                              >
                                <IconSparkles
                                  size={14}
                                  stroke={1.75}
                                  className="text-primary"
                                />
                                Gemini (Agy)
                              </Button>
                              <Button
                                size="sm"
                                variant="outline"
                                onClick={() =>
                                  void handleSendToAgentTerminal(
                                    "hermes",
                                    p.agent_prompt
                                  )
                                }
                                disabled={Boolean(dispatchingAgent)}
                                className="h-8 text-xs gap-1.5"
                                title="Enviar diagnóstico desta prioridade para Hermes no Terminal"
                              >
                                <IconRobot
                                  size={14}
                                  stroke={1.75}
                                  className="text-amber-500"
                                />
                                Hermes
                              </Button>
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </>
              ) : null}
            </CardContent>
          </Card>

          {/* Tabela de Histórico de Observações Persistidas (Abas ATUAIS / RESOLVIDOS) */}
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                Histórico de Execuções do Observador ({observerReports.length})
              </h3>
              <div className="inline-flex items-center rounded-lg border border-border bg-muted/30 p-0.5">
                <button
                  type="button"
                  onClick={() => setObserverHistoryTab("atuais")}
                  className={`px-3 py-1 rounded-md text-xs font-semibold transition-colors flex items-center gap-1.5 ${
                    observerHistoryTab === "atuais"
                      ? "bg-background text-foreground shadow-sm"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  <span>ATUAIS</span>
                  <span className="font-mono text-[10px] opacity-80">
                    ({currentObserverReports.length})
                  </span>
                </button>
                <button
                  type="button"
                  onClick={() => setObserverHistoryTab("resolvidos")}
                  className={`px-3 py-1 rounded-md text-xs font-semibold transition-colors flex items-center gap-1.5 ${
                    observerHistoryTab === "resolvidos"
                      ? "bg-background text-foreground shadow-sm"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  <span>RESOLVIDOS</span>
                  <span className="font-mono text-[10px] opacity-80">
                    ({resolvedObserverReports.length})
                  </span>
                </button>
              </div>
            </div>
            <DataTableCard tableKey="/auditoria:observador-history">
              <div className="overflow-x-auto">
                <table className="w-full text-xs text-left">
                  <thead className="bg-muted/50 border-b text-muted-foreground uppercase font-semibold text-[11px]">
                    <tr>
                      <th className="py-3 px-4">Data & Horário</th>
                      <th className="py-3 px-4">Origem</th>
                      <th className="py-3 px-4">Status Geral</th>
                      <th className="py-3 px-4">Produção</th>
                      <th className="py-3 px-4">Fila Worker</th>
                      <th className="py-3 px-4">Incidentes (24h)</th>
                      <th className="py-3 px-4">Guardrails</th>
                      <th className="py-3 px-4 text-right">Ações</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {displayedObserverReports.length === 0 ? (
                      <tr>
                        <td
                          colSpan={8}
                          className="text-center py-8 text-muted-foreground"
                        >
                          {observerHistoryTab === "atuais"
                            ? "Nenhuma execução atual pendente. Clique em Executar acima ou consulte a aba RESOLVIDOS."
                            : "Nenhuma execução resolvida registrada até o momento."}
                        </td>
                      </tr>
                    ) : (
                      displayedObserverReports.map((rep) => {
                        const isSelected = activeReport?.id === rep.id;
                        const originalStatusLabel =
                          rep.overall_status === "critical"
                            ? "CRÍTICO"
                            : rep.overall_status === "warning"
                            ? "ATENÇÃO"
                            : "SAUDÁVEL";
                        return (
                          <tr
                            key={rep.id}
                            className={`transition-colors ${
                              isSelected
                                ? "bg-primary/5"
                                : "hover:bg-muted/20"
                            }`}
                          >
                            <td className="py-3 px-4 font-mono whitespace-nowrap text-foreground">
                              {new Date(rep.created_at).toLocaleString("pt-BR")}
                            </td>
                            <td className="py-3 px-4 text-muted-foreground">
                              {renderTriggerSourceLabel(rep.trigger_source)}
                            </td>
                            <td className="py-3 px-4">
                              {rep.is_resolved ? (
                                <div className="flex items-center gap-1.5 flex-wrap">
                                  <span className="font-mono text-[11px] font-semibold uppercase text-emerald-600 dark:text-emerald-400">
                                    RESOLVIDO
                                  </span>
                                  <span className="text-[10px] text-muted-foreground font-mono">
                                    (era {originalStatusLabel})
                                  </span>
                                </div>
                              ) : (
                                <span
                                  className={`font-mono text-[11px] font-semibold uppercase ${
                                    rep.overall_status === "critical"
                                      ? "text-destructive"
                                      : rep.overall_status === "warning"
                                      ? "text-amber-600 dark:text-amber-400"
                                      : "text-emerald-600 dark:text-emerald-400"
                                  }`}
                                >
                                  {originalStatusLabel}
                                </span>
                              )}
                            </td>
                            <td className="py-3 px-4 font-mono text-muted-foreground">
                              {rep.prod_containers_healthy}/
                              {rep.prod_containers_total} ok ·{" "}
                              {rep.prod_api_errors_24h} 5xx
                            </td>
                            <td className="py-3 px-4 font-mono text-muted-foreground">
                              j_failed={rep.worker_j_failed}
                            </td>
                            <td className="py-3 px-4 font-mono text-muted-foreground">
                              {rep.incidents_total_24h} ({rep.incidents_500_24h}×
                              500, {rep.incidents_slow_24h}× slow)
                            </td>
                            <td className="py-3 px-4 font-mono">
                              <span
                                className={
                                  rep.guardrails_passed
                                    ? "text-emerald-600 dark:text-emerald-400"
                                    : "text-destructive"
                                }
                              >
                                {rep.guardrails_passed ? "100%" : "FALHA"}
                              </span>
                            </td>
                            <td className="py-3 px-4 text-right">
                              <div className="inline-flex items-center justify-end gap-1.5">
                                {!rep.is_resolved && (
                                  <Button
                                    size="sm"
                                    variant="outline"
                                    disabled={resolvingReportId === rep.id}
                                    onClick={() =>
                                      void handleResolveObserverReport(rep.id)
                                    }
                                    className="h-7 text-xs gap-1"
                                  >
                                    <IconCheck
                                      size={13}
                                      stroke={2}
                                      className="text-emerald-600 dark:text-emerald-400"
                                    />
                                    Resolver
                                  </Button>
                                )}
                                <Button
                                  size="sm"
                                  variant={isSelected ? "default" : "outline"}
                                  onClick={() => setSelectedReportId(rep.id)}
                                  className="h-7 text-xs"
                                >
                                  {isSelected ? "Visualizando" : "Visualizar"}
                                </Button>
                              </div>
                            </td>
                          </tr>
                        );
                      })
                    )}
                  </tbody>
                </table>
              </div>
            </DataTableCard>
          </div>
        </div>
      )}

      {/* MODAL RÁPIDO DE REVISÃO PARA CRIAR TAREFA EM /APP/AGENTICO/TAREFAS/TODAS */}
      {isTaskModalOpen && (
        <div className="fixed inset-0 m-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm animate-in fade-in duration-200">
          <div className="bg-card text-card-foreground border border-border rounded-xl shadow-2xl max-w-xl w-full overflow-hidden">
            <div className="px-6 py-4 border-b border-border flex items-center justify-between bg-muted/40">
              <div className="flex items-center gap-2.5">
                <div className="p-2 rounded-lg bg-primary/10 text-primary">
                  <IconChecklist size={18} stroke={1.75} />
                </div>
                <div>
                  <h3 className="font-bold text-sm">
                    Criar Tarefa Agêntica (/app/agentico/tarefas)
                  </h3>
                  <p className="text-xs text-muted-foreground">
                    Revise ou ajuste os campos antes de registrar a tarefa para os
                    agentes.
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setIsTaskModalOpen(false)}
                className="text-muted-foreground hover:text-foreground p-1 rounded-md hover:bg-muted"
              >
                <IconX size={18} stroke={1.75} />
              </button>
            </div>

            <form onSubmit={handleConfirmCreateTask} className="p-6 space-y-4">
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-foreground">
                  Título da Tarefa
                </label>
                <Input
                  value={taskTitle}
                  onChange={(e) => setTaskTitle(e.target.value)}
                  placeholder="Ex: Otimizar consulta de listagem em /pessoas..."
                  required
                  className="text-xs h-9"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-foreground">
                    Slice (Fatia)
                  </label>
                  <Input
                    value={taskSlice}
                    onChange={(e) => setTaskSlice(e.target.value)}
                    placeholder="audit"
                    required
                    className="text-xs h-9 font-mono"
                  />
                </div>
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-foreground">
                    Tipo
                  </label>
                  <select
                    value={taskType}
                    onChange={(e) =>
                      setTaskType(
                        e.target.value as
                          | "bugfix"
                          | "refactor"
                          | "feature"
                          | "chore"
                      )
                    }
                    className="w-full h-9 rounded-md border border-input bg-background px-3 text-xs"
                  >
                    <option value="bugfix">bugfix</option>
                    <option value="refactor">refactor</option>
                    <option value="feature">feature</option>
                    <option value="chore">chore</option>
                  </select>
                </div>
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-foreground">
                    Prioridade
                  </label>
                  <select
                    value={taskPriority}
                    onChange={(e) =>
                      setTaskPriority(
                        e.target.value as "low" | "medium" | "high" | "urgent"
                      )
                    }
                    className="w-full h-9 rounded-md border border-input bg-background px-3 text-xs"
                  >
                    <option value="low">low</option>
                    <option value="medium">medium</option>
                    <option value="high">high</option>
                    <option value="urgent">urgent</option>
                  </select>
                </div>
              </div>

              <div className="space-y-1.5">
                <label className="text-xs font-medium text-foreground">
                  Instrução Técnica & Evidências
                </label>
                <textarea
                  value={taskInstruction}
                  onChange={(e) => setTaskInstruction(e.target.value)}
                  rows={5}
                  className="w-full rounded-md border border-input bg-background p-3 text-xs font-mono leading-relaxed"
                  required
                />
              </div>

              <div className="flex items-center justify-end gap-2 pt-2 border-t border-border">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setIsTaskModalOpen(false)}
                  className="h-8 text-xs"
                >
                  Cancelar
                </Button>
                <Button
                  type="submit"
                  size="sm"
                  disabled={isCreatingTask}
                  className="h-8 text-xs gap-1.5"
                >
                  <IconPlus size={14} stroke={1.75} />
                  {isCreatingTask ? "Criando..." : "Salvar"}
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* MODAL DE INSPEÇÃO DO FLIGHT RECORDER */}
      {selectedIncident && (
        <div className="fixed inset-0 m-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm animate-in fade-in duration-200">
          <div className="bg-card text-card-foreground border border-border rounded-xl shadow-2xl max-w-4xl w-full max-h-[90vh] flex flex-col overflow-hidden">
            {/* Modal Header */}
            <div className="px-6 py-4 border-b border-border flex items-center justify-between bg-muted/40">
              <div className="flex items-center gap-3">
                <div className="p-2 rounded-lg bg-primary/10 text-primary">
                  <IconActivity size={20} stroke={1.75} />
                </div>
                <div>
                  <h3 className="font-bold text-lg flex items-center gap-2">
                    Relatório de Voo:{" "}
                    <span className="font-mono text-primary">
                      {selectedIncident.incident_id}
                    </span>
                  </h3>
                  <p className="text-xs text-muted-foreground">
                    Capturado pelo Flight Recorder com ring buffer em memória e
                    sanitização estrita.
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setSelectedIncident(null)}
                className="text-muted-foreground hover:text-foreground p-1 rounded-md hover:bg-muted transition-colors"
              >
                <IconX size={20} stroke={1.75} />
              </button>
            </div>

            {/* Modal Body */}
            <div className="p-6 overflow-y-auto space-y-6">
              {/* Quick Details Grid */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 bg-muted/30 p-3 rounded-lg border border-border text-xs">
                <div>
                  <span className="text-muted-foreground block text-[10px] uppercase font-semibold">
                    Tipo
                  </span>
                  <span className="font-mono font-bold text-foreground">
                    {selectedIncident.incident_type}
                  </span>
                </div>
                <div>
                  <span className="text-muted-foreground block text-[10px] uppercase font-semibold">
                    Status HTTP
                  </span>
                  <span className="font-mono font-bold text-foreground">
                    {selectedIncident.status_code}
                  </span>
                </div>
                <div>
                  <span className="text-muted-foreground block text-[10px] uppercase font-semibold">
                    Duração
                  </span>
                  <span className="font-mono font-bold text-primary">
                    {selectedIncident.duration_ms.toFixed(2)} ms
                  </span>
                </div>
                <div>
                  <span className="text-muted-foreground block text-[10px] uppercase font-semibold">
                    Request ID
                  </span>
                  <span
                    className="font-mono text-muted-foreground truncate block"
                    title={selectedIncident.request_id || "N/A"}
                  >
                    {selectedIncident.request_id || "N/A"}
                  </span>
                </div>
              </div>

              <div className="text-xs font-mono bg-muted/20 border border-border rounded-lg px-3 py-2 flex items-center justify-between">
                <span>
                  <strong>{selectedIncident.method}</strong>{" "}
                  {selectedIncident.path}
                </span>
                <span className="text-muted-foreground">
                  {new Date(selectedIncident.created_at).toLocaleString(
                    "pt-BR"
                  )}
                </span>
              </div>

              {/* Error Message & Details */}
              {(selectedIncident.error_type ||
                selectedIncident.error_message) && (
                <div className="p-4 rounded-lg bg-destructive/10 border border-destructive/20 space-y-2">
                  <div className="flex items-center gap-2 text-destructive font-semibold text-xs">
                    <IconAlertTriangle size={16} stroke={1.75} />
                    <span>
                      {selectedIncident.error_type || "Exceção do Sistema"}
                    </span>
                  </div>
                  {selectedIncident.error_message && (
                    <p className="text-xs font-mono text-destructive/90 break-words">
                      {selectedIncident.error_message}
                    </p>
                  )}
                </div>
              )}

              {/* Stack Trace (if present) */}
              {selectedIncident.traceback && (
                <div className="space-y-2">
                  <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground flex items-center gap-1.5">
                    <IconCode size={14} stroke={1.75} />
                    Stack Traceback Sanitizado
                  </h4>
                  <pre className="p-3 bg-muted rounded-lg font-mono text-[11px] text-muted-foreground leading-relaxed whitespace-pre-wrap break-words border border-border">
                    {selectedIncident.traceback}
                  </pre>
                </div>
              )}

              {/* In-Memory Ring Buffer Logs */}
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground flex items-center gap-1.5">
                    <IconFileText size={14} stroke={1.75} />
                    Eventos de Log Anteriores à Falha (
                    {selectedIncident.flight_logs?.length || 0})
                  </h4>
                  <span className="text-[11px] text-muted-foreground italic">
                    Dados mascarados por LGPD/OWASP
                  </span>
                </div>

                {!selectedIncident.flight_logs ||
                selectedIncident.flight_logs.length === 0 ? (
                  <div className="text-center py-8 border border-dashed rounded-lg text-muted-foreground text-xs">
                    Nenhum log granular emitido durante a execução desta
                    requisição.
                  </div>
                ) : (
                  <div className="border border-border rounded-lg overflow-hidden bg-card">
                    <div className="divide-y divide-border font-mono text-[11px]">
                      {selectedIncident.flight_logs.map((log, idx) => (
                        <div
                          key={idx}
                          className="p-2.5 flex items-start gap-3 hover:bg-muted/40 transition-colors"
                        >
                          <span className="text-muted-foreground/70 shrink-0 text-[10px]">
                            {log.timestamp
                              ? new Date(log.timestamp).toLocaleTimeString()
                              : "--:--:--"}
                          </span>
                          <span className="shrink-0">
                            {getLogLevelBadge(log.level)}
                          </span>
                          <span className="text-primary/70 shrink-0 font-semibold text-[10px]">
                            {log.module ? `${log.module}:${log.line}` : ""}
                          </span>
                          <span className="text-foreground break-all flex-1">
                            {log.message}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </div>

            {/* Modal Footer com Ações Rápidas (Criar Tarefa, Gemini, Hermes, Copiar, Fechar) */}
            <div className="px-6 py-3 border-t border-border flex flex-wrap items-center justify-between gap-2 bg-muted/20">
              <span className="text-xs text-muted-foreground font-mono">
                {copiedId
                  ? "Copiado para a área de transferência!"
                  : `ID: ${selectedIncident.incident_id}`}
              </span>
              <div className="flex flex-wrap gap-2">
                <Button
                  size="sm"
                  variant="default"
                  onClick={() => {
                    const inc = selectedIncident;
                    setSelectedIncident(null);
                    openTaskModalFromIncident(inc);
                  }}
                  className="gap-1.5 text-xs h-8"
                >
                  <IconPlus size={14} stroke={1.75} />
                  Criar Tarefa
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => {
                    const inc = selectedIncident;
                    setSelectedIncident(null);
                    void handleSendToAgentTerminal(
                      "agy",
                      `Investigue o incidente ${inc.incident_id} (${inc.incident_type}, HTTP ${inc.status_code}, ${inc.duration_ms.toFixed(0)}ms em ${inc.method} ${inc.path}) capturado pelo Flight Recorder.`
                    );
                  }}
                  className="gap-1.5 text-xs h-8"
                >
                  <IconTerminal2 size={14} stroke={1.75} className="text-primary" />
                  Gemini (Agy)
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => {
                    const inc = selectedIncident;
                    setSelectedIncident(null);
                    void handleSendToAgentTerminal(
                      "hermes",
                      `Investigue o incidente ${inc.incident_id} (${inc.incident_type}, HTTP ${inc.status_code}, ${inc.duration_ms.toFixed(0)}ms em ${inc.method} ${inc.path}) capturado pelo Flight Recorder.`
                    );
                  }}
                  className="gap-1.5 text-xs h-8"
                >
                  <IconRobot size={14} stroke={1.75} className="text-amber-500" />
                  Hermes
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() =>
                    copyToClipboard(
                      JSON.stringify(selectedIncident, null, 2),
                      selectedIncident.id
                    )
                  }
                  className="gap-1.5 text-xs h-8"
                >
                  <IconCopy size={14} stroke={1.75} />
                  Copiar
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => setSelectedIncident(null)}
                  className="text-xs h-8"
                >
                  Fechar
                </Button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
