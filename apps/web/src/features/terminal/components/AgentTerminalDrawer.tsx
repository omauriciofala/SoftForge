import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import {
  IconAlertTriangle,
  IconCheck,
  IconClipboard,
  IconCopy,
  IconExternalLink,
  IconMaximize,
  IconMinimize,
  IconPlugConnected,
  IconRefresh,
  IconRobotFace,
  IconSettings,
  IconSparkles,
  IconX,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { useRouter } from "@/core/router";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { cn } from "@/lib/utils";
import { getDefaultTerminalCwd } from "../settings";
import {
  type TerminalActivityState,
  type TerminalProfileType,
  type TerminalSessionItem,
  getProfileIcon,
  getSliceRouteForProfile,
  getTabStatusIndicatorProps,
} from "../terminalUtils";
import {
  EmbeddedTerminalPane,
  type EmbeddedTerminalPaneHandle,
  type EmbeddedTerminalWsStatus,
} from "./EmbeddedTerminalPane";

export type AgentExecutorId = "opencode" | "agy" | "claude" | "codex" | "hermes";

export interface AgentTerminalDrawerProps {
  open: boolean;
  onClose: () => void;
}

interface DrawerAgentDefinition {
  id: AgentExecutorId;
  shortLabel: string;
  label: string;
  description: string;
}

const DRAWER_AGENTS: DrawerAgentDefinition[] = [
  {
    id: "opencode",
    shortLabel: "OpenCode",
    label: "OpenCode",
    description: "Agente autônomo padrão no servidor agy1 com suporte a AGENTS.md e MCP.",
  },
  {
    id: "agy",
    shortLabel: "Gemini (Agy)",
    label: "Gemini (Agy)",
    description: "Antigravity CLI (agy) para análises, entrevistas (/grill-me) e planos.",
  },
  {
    id: "claude",
    shortLabel: "Claude",
    label: "Claude (Claude Code)",
    description: "Claude Code CLI no servidor agy1 para código e diagnósticos.",
  },
  {
    id: "codex",
    shortLabel: "Codex",
    label: "Codex (OpenAI)",
    description: "OpenAI Codex CLI no servidor agy1.",
  },
  {
    id: "hermes",
    shortLabel: "Hermes",
    label: "Hermes Agent TUI",
    description: "Terminal interativo do Hermes conectado ao gateway agy1.",
  },
];

interface AgentSettingItemDto {
  agent_profile: AgentExecutorId;
  is_enabled: boolean;
  available?: boolean;
  unavailable_reason?: string | null;
}

type AgentAvailabilityMap = Partial<
  Record<AgentExecutorId, { available: boolean; unavailable_reason?: string | null }>
>;

type AgentVisibilityMap = Record<AgentExecutorId, boolean>;

const DEFAULT_VISIBILITY_MAP: AgentVisibilityMap = {
  opencode: true,
  agy: true,
  claude: true,
  codex: true,
  hermes: true,
};

function extractApiError(err: unknown, fallback: string): string {
  if (err && typeof err === "object") {
    const detail = (err as { response?: { data?: { detail?: unknown } } }).response?.data
      ?.detail;
    if (typeof detail === "string" && detail.trim()) {
      return detail.trim();
    }
  }
  if (err instanceof Error && err.message.trim()) {
    return err.message.trim();
  }
  return fallback;
}

export const AgentTerminalDrawer: React.FC<AgentTerminalDrawerProps> = ({
  open,
  onClose,
}) => {
  const { activeWorkspace } = useWorkspaces();
  const { navigate } = useRouter();
  const workspaceId = activeWorkspace?.id || "";

  const [drawerMode, setDrawerMode] = useState<"development" | "autonomous">(
    "development"
  );
  const [isExpanded, setIsExpanded] = useState(false);
  const [showManageAgents, setShowManageAgents] = useState(false);
  const [agentVisibility, setAgentVisibility] = useState<AgentVisibilityMap>(
    DEFAULT_VISIBILITY_MAP
  );
  const [agentAvailability, setAgentAvailability] = useState<AgentAvailabilityMap>({});
  const [hasLoadedSettings, setHasLoadedSettings] = useState(false);
  const [isSavingSettings, setIsSavingSettings] = useState(false);
  const [settingsError, setSettingsError] = useState<string | null>(null);

  const [activeAgent, setActiveAgent] = useState<AgentExecutorId>("opencode");
  const [sessionsByAgent, setSessionsByAgent] = useState<
    Partial<Record<AgentExecutorId, TerminalSessionItem>>
  >({});
  const [spawningAgents, setSpawningAgents] = useState<
    Partial<Record<AgentExecutorId, boolean>>
  >({});
  const [errorsByAgent, setErrorsByAgent] = useState<
    Partial<Record<AgentExecutorId, string>>
  >({});
  const [activityBySessionId, setActivityBySessionId] = useState<
    Record<string, TerminalActivityState>
  >({});
  const [wsStatusBySessionId, setWsStatusBySessionId] = useState<
    Record<string, EmbeddedTerminalWsStatus>
  >({});
  const [isTerminalFocused, setIsTerminalFocused] = useState(false);
  const [pendingBusyAgents, setPendingBusyAgents] = useState<string[] | null>(null);
  const [isClosing, setIsClosing] = useState(false);
  const [isPromoting, setIsPromoting] = useState(false);
  const [copiedFeedback, setCopiedFeedback] = useState(false);
  const [pastedFeedback, setPastedFeedback] = useState(false);

  const paneRefs = useRef<
    Partial<Record<AgentExecutorId, EmbeddedTerminalPaneHandle | null>>
  >({});
  const sessionsRef = useRef<Partial<Record<AgentExecutorId, TerminalSessionItem>>>(
    {}
  );
  sessionsRef.current = sessionsByAgent;
  const spawningRef = useRef<Partial<Record<AgentExecutorId, boolean>>>({});
  const promotedSessionIdsRef = useRef<Set<string>>(new Set());
  const workspaceIdRef = useRef<string>(workspaceId);
  workspaceIdRef.current = workspaceId;

  const enabledAgents = useMemo(
    () => DRAWER_AGENTS.filter((a) => agentVisibility[a.id] !== false),
    [agentVisibility]
  );

  const defaultAgentId: AgentExecutorId = useMemo(() => {
    if (enabledAgents.some((a) => a.id === "opencode")) return "opencode";
    return enabledAgents[0]?.id || "opencode";
  }, [enabledAgents]);

  const spawnAgentSession = useCallback(
    async (agentId: AgentExecutorId) => {
      if (!workspaceId) return;
      const avail = agentAvailability[agentId];
      if (avail && avail.available === false) {
        setErrorsByAgent((prev) => ({
          ...prev,
          [agentId]:
            avail.unavailable_reason || `Agente '${agentId}' indisponível no host agy1.`,
        }));
        return;
      }
      if (sessionsRef.current[agentId] || spawningRef.current[agentId]) {
        return;
      }
      spawningRef.current[agentId] = true;
      setSpawningAgents((prev) => ({ ...prev, [agentId]: true }));
      setErrorsByAgent((prev) => {
        const next = { ...prev };
        delete next[agentId];
        return next;
      });
      try {
        const res = await AXIOS_INSTANCE.post<TerminalSessionItem>(
          `/api/v1/workspaces/${workspaceId}/terminal/sessions`,
          {
            profile: agentId as TerminalProfileType,
            cwd: getDefaultTerminalCwd(),
            cols: 120,
            rows: 34,
            ephemeral: true,
          }
        );
        const created = res.data;
        promotedSessionIdsRef.current.delete(created.id);
        setSessionsByAgent((prev) => ({ ...prev, [agentId]: created }));
        setActivityBySessionId((prev) => ({
          ...prev,
          [created.id]: created.activity_state || "idle",
        }));
      } catch (err: unknown) {
        setErrorsByAgent((prev) => ({
          ...prev,
          [agentId]: extractApiError(
            err,
            `Não foi possível iniciar o agente ${agentId}. Verifique se a ponte PTY do host está ativa.`
          ),
        }));
      } finally {
        spawningRef.current[agentId] = false;
        setSpawningAgents((prev) => ({ ...prev, [agentId]: false }));
      }
    },
    [workspaceId, agentAvailability]
  );

  // Carrega configurações de visibilidade dos agentes ao abrir o drawer
  useEffect(() => {
    if (!open || !workspaceId) {
      setHasLoadedSettings(false);
      setPendingBusyAgents(null);
      setShowManageAgents(false);
      setDrawerMode("development");
      setIsTerminalFocused(false);
      return;
    }

    let cancelled = false;
    setSettingsError(null);
    void (async () => {
      try {
        const res = await AXIOS_INSTANCE.get<{ items: AgentSettingItemDto[] }>(
          `/api/v1/workspaces/${workspaceId}/terminal/agent-settings`
        );
        if (cancelled) return;
        const map: AgentVisibilityMap = { ...DEFAULT_VISIBILITY_MAP };
        const availMap: AgentAvailabilityMap = {};
        for (const item of res.data?.items || []) {
          if (item.agent_profile in map) {
            map[item.agent_profile] = Boolean(item.is_enabled);
            availMap[item.agent_profile] = {
              available: item.available !== false,
              unavailable_reason: item.unavailable_reason ?? null,
            };
          }
        }
        setAgentVisibility(map);
        setAgentAvailability(availMap);
        const firstEnabled =
          map.opencode !== false && availMap.opencode?.available !== false
            ? "opencode"
            : DRAWER_AGENTS.find(
                (a) => map[a.id] !== false && availMap[a.id]?.available !== false
              )?.id ||
              DRAWER_AGENTS.find((a) => map[a.id] !== false)?.id ||
              "opencode";
        setActiveAgent(firstEnabled);
        setHasLoadedSettings(true);
      } catch {
        if (cancelled) return;
        setAgentVisibility(DEFAULT_VISIBILITY_MAP);
        setActiveAgent("opencode");
        setHasLoadedSettings(true);
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [open, workspaceId]);

  // Auto-inicia o OpenCode (ou primeiro agente habilitado) após carregar configurações ao abrir
  useEffect(() => {
    if (!open || !hasLoadedSettings || !workspaceId) return;
    if (drawerMode !== "development") return;
    if (!sessionsRef.current[activeAgent] && !spawningRef.current[activeAgent]) {
      void spawnAgentSession(activeAgent);
    }
  }, [open, hasLoadedSettings, workspaceId, drawerMode, activeAgent, spawnAgentSession]);

  const closeEphemeralSessionById = useCallback(
    async (sid: string) => {
      if (!workspaceId || promotedSessionIdsRef.current.has(sid)) return;
      try {
        await AXIOS_INSTANCE.delete(
          `/api/v1/workspaces/${workspaceId}/terminal/sessions/${sid}`
        );
      } catch {
        // Ignora erro se sessão já encerrou
      }
    },
    [workspaceId]
  );

  // Cleanup best-effort caso o componente seja desmontado bruscamente com sessões vivas
  useEffect(() => {
    return () => {
      const wsId = workspaceIdRef.current;
      const openEntries = Object.values(sessionsRef.current).filter(
        (s): s is TerminalSessionItem =>
          Boolean(s && s.id && !promotedSessionIdsRef.current.has(s.id))
      );
      if (!wsId || openEntries.length === 0) return;
      const token =
        typeof window !== "undefined"
          ? window.localStorage.getItem("softforge_access_token") || ""
          : "";
      for (const sess of openEntries) {
        try {
          if (typeof fetch !== "undefined") {
            void fetch(
              `/api/v1/workspaces/${wsId}/terminal/sessions/${sess.id}`,
              {
                method: "DELETE",
                keepalive: true,
                headers: token ? { Authorization: `Bearer ${token}` } : undefined,
              }
            );
          }
        } catch {
          // Ignora falha em desmontagem
        }
      }
    };
  }, []);

  const finalizeAndCloseDrawer = useCallback(async () => {
    setIsClosing(true);
    const activeSessionsList = Object.values(sessionsRef.current).filter(
      (s): s is TerminalSessionItem => Boolean(s && s.id)
    );
    await Promise.allSettled(
      activeSessionsList.map((s) => closeEphemeralSessionById(s.id))
    );
    sessionsRef.current = {};
    spawningRef.current = {};
    setSessionsByAgent({});
    setSpawningAgents({});
    setErrorsByAgent({});
    setActivityBySessionId({});
    setWsStatusBySessionId({});
    setPendingBusyAgents(null);
    setIsClosing(false);
    setIsTerminalFocused(false);
    onClose();
  }, [closeEphemeralSessionById, onClose]);

  const requestCloseDrawer = useCallback(() => {
    if (isClosing) return;
    const busyLabels: string[] = [];
    for (const def of DRAWER_AGENTS) {
      const sess = sessionsRef.current[def.id];
      if (!sess) continue;
      const st = activityBySessionId[sess.id] || sess.activity_state || "idle";
      if (st === "working" && sess.is_alive) {
        busyLabels.push(def.shortLabel);
      }
    }
    if (busyLabels.length > 0) {
      setPendingBusyAgents(busyLabels);
      return;
    }
    void finalizeAndCloseDrawer();
  }, [activityBySessionId, finalizeAndCloseDrawer, isClosing]);

  // Esc fecha o drawer SOMENTE quando o foco não está no TUI (@xterm/xterm)
  useEffect(() => {
    if (!open) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      if (isTerminalFocused) return;
      if (pendingBusyAgents) {
        e.preventDefault();
        e.stopPropagation();
        setPendingBusyAgents(null);
        return;
      }
      e.preventDefault();
      e.stopPropagation();
      requestCloseDrawer();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, isTerminalFocused, pendingBusyAgents, requestCloseDrawer]);

  const handleSelectAgentTab = (agentId: AgentExecutorId) => {
    setDrawerMode("development");
    setShowManageAgents(false);
    setActiveAgent(agentId);
    if (!sessionsRef.current[agentId] && !spawningRef.current[agentId]) {
      void spawnAgentSession(agentId);
    }
  };

  const handleToggleAgentVisibility = async (
    agentId: AgentExecutorId,
    nextEnabled: boolean
  ) => {
    if (!workspaceId) return;
    const candidateMap: AgentVisibilityMap = {
      ...agentVisibility,
      [agentId]: nextEnabled,
    };
    const nextEnabledCount = DRAWER_AGENTS.filter(
      (a) => candidateMap[a.id] !== false
    ).length;
    if (nextEnabledCount < 1) {
      setSettingsError("Mantenha pelo menos 1 agente habilitado no Terminal de Agentes.");
      return;
    }

    setIsSavingSettings(true);
    setSettingsError(null);
    try {
      const payload = {
        items: DRAWER_AGENTS.map((a) => ({
          agent_profile: a.id,
          is_enabled: candidateMap[a.id] !== false,
        })),
      };
      const res = await AXIOS_INSTANCE.put<{ items: AgentSettingItemDto[] }>(
        `/api/v1/workspaces/${workspaceId}/terminal/agent-settings`,
        payload
      );
      const updatedMap: AgentVisibilityMap = { ...candidateMap };
      for (const item of res.data?.items || []) {
        if (item.agent_profile in updatedMap) {
          updatedMap[item.agent_profile] = Boolean(item.is_enabled);
        }
      }
      setAgentVisibility(updatedMap);

      if (!nextEnabled) {
        const disabledSess = sessionsRef.current[agentId];
        if (disabledSess) {
          void closeEphemeralSessionById(disabledSess.id);
          setSessionsByAgent((prev) => {
            const copy = { ...prev };
            delete copy[agentId];
            return copy;
          });
        }
        if (activeAgent === agentId) {
          const fallbackAgent: AgentExecutorId =
            updatedMap.opencode !== false
              ? "opencode"
              : DRAWER_AGENTS.find((a) => updatedMap[a.id] !== false)?.id ||
                "opencode";
          setActiveAgent(fallbackAgent);
        }
      }
    } catch (err: unknown) {
      setSettingsError(
        extractApiError(
          err,
          "Não foi possível salvar a visibilidade dos agentes."
        )
      );
    } finally {
      setIsSavingSettings(false);
    }
  };

  const handleOpenInConsole = async () => {
    const sess = sessionsByAgent[activeAgent];
    if (!workspaceId || !sess || isPromoting) return;
    setIsPromoting(true);
    try {
      const res = await AXIOS_INSTANCE.post<TerminalSessionItem>(
        `/api/v1/workspaces/${workspaceId}/terminal/sessions/${sess.id}/promote`
      );
      const promoted = res.data || sess;
      promotedSessionIdsRef.current.add(promoted.id);

      const remainingSessions = Object.values(sessionsRef.current).filter(
        (s): s is TerminalSessionItem => Boolean(s && s.id && s.id !== promoted.id)
      );
      await Promise.allSettled(
        remainingSessions.map((s) => closeEphemeralSessionById(s.id))
      );

      sessionsRef.current = {};
      spawningRef.current = {};
      setSessionsByAgent({});
      setSpawningAgents({});
      setIsTerminalFocused(false);
      onClose();
      navigate(
        `${getSliceRouteForProfile(activeAgent)}?session=${encodeURIComponent(promoted.id)}`
      );
    } catch (err: unknown) {
      setErrorsByAgent((prev) => ({
        ...prev,
        [activeAgent]: extractApiError(
          err,
          "Não foi possível promover esta sessão para o Console."
        ),
      }));
    } finally {
      setIsPromoting(false);
    }
  };

  if (!open || typeof document === "undefined") {
    return null;
  }

  const activeAgentDef =
    DRAWER_AGENTS.find((a) => a.id === activeAgent) || DRAWER_AGENTS[0];
  const activeSession = sessionsByAgent[activeAgent] || null;
  const activeError = errorsByAgent[activeAgent] || null;
  const isActiveSpawning = Boolean(spawningAgents[activeAgent]);
  const activeWsStatus: EmbeddedTerminalWsStatus =
    (activeSession && wsStatusBySessionId[activeSession.id]) || "disconnected";

  return createPortal(
    <div
      className="fixed inset-0 z-50 flex justify-end bg-background/60 backdrop-blur-[1px]"
      role="presentation"
      onClick={(e) => {
        if (e.target === e.currentTarget) {
          requestCloseDrawer();
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Terminal de Agentes"
        data-testid="agent-terminal-drawer"
        className={cn(
          "flex h-full flex-col border-l border-border bg-card text-foreground shadow-2xl transition-all duration-150",
          isExpanded
            ? "w-screen max-w-none"
            : "w-screen md:w-[50vw] md:min-w-[560px]"
        )}
      >
        {/* Cabeçalho do Drawer */}
        <header className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-border bg-card px-4 py-2.5">
          <div className="flex min-w-0 items-center gap-2.5">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-primary/12 text-primary">
              <IconRobotFace size={18} stroke={1.7} />
            </div>
            <div className="min-w-0">
              <h2 className="truncate text-sm font-semibold text-foreground leading-tight">
                Terminal de Agentes
              </h2>
              <p className="truncate text-[11px] text-muted-foreground">
                {activeWorkspace?.name || "Workspace"} • Sessões efêmeras de atendimento rápido
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {/* Seletor de Modos */}
            <div
              role="tablist"
              aria-label="Modos do Terminal de Agentes"
              className="inline-flex rounded-md border border-border bg-muted/40 p-0.5"
            >
              <button
                type="button"
                role="tab"
                aria-selected={drawerMode === "development"}
                data-testid="drawer-mode-development"
                onClick={() => setDrawerMode("development")}
                className={cn(
                  "rounded px-2.5 py-1 text-[11px] font-medium transition-colors",
                  drawerMode === "development"
                    ? "bg-primary text-primary-foreground shadow-2xs"
                    : "text-muted-foreground hover:text-foreground"
                )}
              >
                Desenvolvimento
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={drawerMode === "autonomous"}
                data-testid="drawer-mode-autonomous"
                onClick={() => {
                  setShowManageAgents(false);
                  setDrawerMode("autonomous");
                }}
                className={cn(
                  "inline-flex items-center gap-1 rounded px-2.5 py-1 text-[11px] font-medium transition-colors",
                  drawerMode === "autonomous"
                    ? "bg-primary text-primary-foreground shadow-2xs"
                    : "text-muted-foreground hover:text-foreground"
                )}
              >
                <span>Fluxos Autônomos</span>
                <span
                  className={cn(
                    "text-[10px]",
                    drawerMode === "autonomous"
                      ? "text-primary-foreground/80"
                      : "text-muted-foreground"
                  )}
                >
                  (Em breve)
                </span>
              </button>
            </div>

            <Button
              type="button"
              size="sm"
              variant={showManageAgents ? "default" : "outline"}
              data-testid="agent-drawer-manage-btn"
              onClick={() => {
                setDrawerMode("development");
                setShowManageAgents((prev) => !prev);
              }}
              className="h-7 gap-1 px-2 text-[11px]"
              title="Habilitar ou ocultar agentes deste workspace"
            >
              <IconSettings className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Gerenciar agentes</span>
            </Button>

            <Button
              type="button"
              size="sm"
              variant="ghost"
              data-testid="agent-drawer-expand-btn"
              onClick={() => setIsExpanded((prev) => !prev)}
              className="h-7 w-7 p-0 text-muted-foreground hover:bg-muted hover:text-foreground"
              title={isExpanded ? "Restaurar largura padrão (50%)" : "Expandir para tela cheia"}
              aria-label={isExpanded ? "Restaurar largura padrão" : "Expandir para tela cheia"}
            >
              {isExpanded ? (
                <IconMinimize className="h-4 w-4" />
              ) : (
                <IconMaximize className="h-4 w-4" />
              )}
            </Button>

            <Button
              type="button"
              size="sm"
              variant="ghost"
              data-testid="agent-drawer-close-btn"
              onClick={requestCloseDrawer}
              disabled={isClosing}
              className="h-7 w-7 p-0 text-muted-foreground hover:bg-muted hover:text-foreground"
              title="Fechar Terminal de Agentes"
              aria-label="Fechar Terminal de Agentes"
            >
              <IconX className="h-4 w-4" />
            </Button>
          </div>
        </header>

        {/* Confirmação de fechamento quando algum agente está ocupado */}
        {pendingBusyAgents && pendingBusyAgents.length > 0 && (
          <div
            data-testid="agent-drawer-close-confirm"
            role="alert"
            className="flex flex-wrap items-center justify-between gap-2 border-b border-amber-500/30 bg-amber-500/10 px-4 py-2.5 text-xs text-foreground"
          >
            <div className="flex items-center gap-2 min-w-0">
              <IconAlertTriangle className="h-4 w-4 shrink-0 text-amber-600 dark:text-amber-400" />
              <span>
                Há agente(s) em execução ativa ({pendingBusyAgents.join(", ")}). Fechar o
                drawer encerrará todas as sessões efêmeras abertas.
              </span>
            </div>
            <div className="flex items-center gap-1.5">
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => setPendingBusyAgents(null)}
                className="h-7 text-[11px]"
              >
                Continuar no Terminal
              </Button>
              <Button
                type="button"
                size="sm"
                variant="destructive"
                data-testid="agent-drawer-confirm-close-btn"
                disabled={isClosing}
                onClick={() => void finalizeAndCloseDrawer()}
                className="h-7 text-[11px]"
              >
                {isClosing ? "Encerrando..." : "Encerrar assim mesmo"}
              </Button>
            </div>
          </div>
        )}

        {/* Corpo Principal */}
        <div className="flex flex-1 min-h-0 overflow-hidden bg-background">
          {drawerMode === "autonomous" ? (
            <div
              data-testid="drawer-autonomous-placeholder"
              className="flex flex-1 flex-col items-center justify-center p-8 text-center"
            >
              <div className="w-full max-w-md rounded-xl border border-border bg-card p-6 space-y-3 shadow-2xs">
                <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-xl bg-primary/12 text-primary">
                  <IconSparkles className="h-5 w-5" />
                </div>
                <h3 className="text-sm font-semibold text-foreground">
                  Fluxos Autônomos — Em breve
                </h3>
                <p className="text-xs text-muted-foreground leading-relaxed">
                  A execução orquestrada de fluxos autônomos neste drawer está reservada
                  para evolução futura. Utilize a aba{" "}
                  <span className="font-semibold text-foreground">Desenvolvimento</span>{" "}
                  para chamar um agente interativo agora mesmo.
                </p>
                <div className="pt-1">
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => setDrawerMode("development")}
                    className="h-8 text-xs"
                  >
                    Voltar para Desenvolvimento
                  </Button>
                </div>
              </div>
            </div>
          ) : (
            <>
              {/* Coluna Vertical de Abas dos Agentes Habilitados */}
              <aside
                aria-label="Agentes disponíveis"
                className="flex w-40 sm:w-44 shrink-0 flex-col gap-1 overflow-y-auto border-r border-border bg-muted/20 p-2"
              >
                <div className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                  Agentes ({enabledAgents.length})
                </div>

                {enabledAgents.map((agent) => {
                  const IconComp = getProfileIcon(agent.id);
                  const sess = sessionsByAgent[agent.id];
                  const isSelected = activeAgent === agent.id && !showManageAgents;
                  const state: TerminalActivityState = sess
                    ? activityBySessionId[sess.id] || sess.activity_state || "idle"
                    : "idle";
                  const dotProps = sess
                    ? getTabStatusIndicatorProps(sess.is_alive, state, sess.pid)
                    : null;

                  return (
                    <button
                      key={agent.id}
                      type="button"
                      role="tab"
                      aria-selected={isSelected}
                      data-testid={`agent-drawer-tab-${agent.id}`}
                      onClick={() => handleSelectAgentTab(agent.id)}
                      className={cn(
                        "flex w-full items-center justify-between gap-2 rounded-md border px-2.5 py-2 text-left text-xs transition-colors",
                        isSelected
                          ? "border-primary/40 bg-primary/12 text-primary font-semibold"
                          : "border-transparent bg-transparent text-muted-foreground hover:bg-muted hover:text-foreground"
                      )}
                    >
                      <span className="flex min-w-0 items-center gap-2">
                        <IconComp className="h-4 w-4 shrink-0" />
                        <span className="truncate">{agent.shortLabel}</span>
                      </span>
                      {dotProps && (
                        <span
                          className={cn("h-2 w-2 shrink-0 rounded-full", dotProps.dotClassName)}
                          title={dotProps.statusTitle}
                        />
                      )}
                    </button>
                  );
                })}
              </aside>

              {/* Área Direita: Painel Gerenciar Agentes ou Terminal TUI Vivo */}
              <div className="relative flex flex-1 min-w-0 min-h-0 flex-col overflow-hidden">
                {showManageAgents && (
                  <div
                    data-testid="agent-drawer-manage-panel"
                    className="flex flex-1 flex-col overflow-y-auto p-5 space-y-4"
                  >
                    <div className="flex items-start justify-between gap-3 border-b border-border pb-3">
                      <div>
                        <h3 className="text-sm font-semibold text-foreground">
                          Gerenciar agentes do Workspace
                        </h3>
                        <p className="text-xs text-muted-foreground mt-0.5">
                          Escolha quais agentes aparecem na barra de abas verticais para
                          Administradores e Owners de{" "}
                          <span className="font-medium text-foreground">
                            {activeWorkspace?.name || "Workspace"}
                          </span>
                          . Pelo menos 1 agente deve permanecer ativo.
                        </p>
                      </div>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={() => setShowManageAgents(false)}
                        className="h-7 text-xs shrink-0"
                      >
                        Voltar ao Terminal
                      </Button>
                    </div>

                    {settingsError && (
                      <div
                        role="alert"
                        className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
                      >
                        {settingsError}
                      </div>
                    )}

                    <div className="space-y-2.5">
                      {DRAWER_AGENTS.map((agent) => {
                        const isEnabled = agentVisibility[agent.id] !== false;
                        const isLastEnabled = isEnabled && enabledAgents.length <= 1;
                        const avail = agentAvailability[agent.id];
                        const isUnavailable = avail?.available === false;
                        const IconComp = getProfileIcon(agent.id);
                        return (
                          <div
                            key={agent.id}
                            className="flex items-center justify-between gap-4 rounded-lg border border-border bg-card p-3"
                          >
                            <div className="flex min-w-0 items-start gap-2.5">
                              <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-primary/10 text-primary">
                                <IconComp className="h-4 w-4" />
                              </div>
                              <div className="min-w-0">
                                <div className="text-xs font-semibold text-foreground">
                                  {agent.label}
                                  {agent.id === defaultAgentId && (
                                    <span className="ml-1.5 text-[10px] font-normal text-muted-foreground">
                                      (Padrão)
                                    </span>
                                  )}
                                  {isUnavailable && (
                                    <span className="ml-1.5 text-[10px] font-medium text-destructive">
                                      (Indisponível no host)
                                    </span>
                                  )}
                                </div>
                                <p className="text-[11px] text-muted-foreground mt-0.5">
                                  {isUnavailable && avail?.unavailable_reason
                                    ? avail.unavailable_reason
                                    : agent.description}
                                </p>
                              </div>
                            </div>

                            <Switch
                              checked={isEnabled}
                              disabled={isSavingSettings || isLastEnabled}
                              aria-label={`Habilitar ${agent.label}`}
                              onCheckedChange={(checked) =>
                                void handleToggleAgentVisibility(agent.id, checked)
                              }
                            />
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}

                {!showManageAgents && (
                  <>
                    {/* Sub-barra de ações da aba ativa */}
                    <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-border bg-card px-3 py-1.5">
                      <div className="flex min-w-0 items-center gap-2 text-xs">
                        <span className="font-semibold text-foreground truncate">
                          {activeAgentDef.label}
                        </span>
                        {activeSession && (
                          <>
                            <span
                              className={cn(
                                "h-2 w-2 rounded-full",
                                activeWsStatus === "connected"
                                  ? "bg-emerald-500"
                                  : activeWsStatus === "connecting"
                                    ? "bg-amber-500 animate-pulse"
                                    : "bg-muted-foreground/50"
                              )}
                            />
                            <span className="hidden truncate font-mono text-[11px] text-muted-foreground sm:inline max-w-[260px]">
                              {activeSession.cwd}
                            </span>
                          </>
                        )}
                      </div>

                      <div className="flex items-center gap-1">
                        {activeSession && (
                          <>
                            <Button
                              type="button"
                              size="sm"
                              variant="ghost"
                              onClick={async () => {
                                const ok = await paneRefs.current[activeAgent]?.copySelection();
                                if (ok) {
                                  setCopiedFeedback(true);
                                  window.setTimeout(() => setCopiedFeedback(false), 1800);
                                }
                              }}
                              className="h-7 w-7 p-0 text-muted-foreground hover:bg-muted hover:text-foreground"
                              title="Copiar seleção"
                              aria-label="Copiar seleção"
                            >
                              {copiedFeedback ? (
                                <IconCheck className="h-3.5 w-3.5 text-emerald-500" />
                              ) : (
                                <IconCopy className="h-3.5 w-3.5" />
                              )}
                            </Button>
                            <Button
                              type="button"
                              size="sm"
                              variant="ghost"
                              onClick={async () => {
                                const ok = await paneRefs.current[activeAgent]?.pasteClipboard();
                                if (ok) {
                                  setPastedFeedback(true);
                                  window.setTimeout(() => setPastedFeedback(false), 1800);
                                }
                              }}
                              className="h-7 w-7 p-0 text-muted-foreground hover:bg-muted hover:text-foreground"
                              title="Colar"
                              aria-label="Colar"
                            >
                              {pastedFeedback ? (
                                <IconCheck className="h-3.5 w-3.5 text-emerald-500" />
                              ) : (
                                <IconClipboard className="h-3.5 w-3.5" />
                              )}
                            </Button>
                            <Button
                              type="button"
                              size="sm"
                              variant="ghost"
                              onClick={() => paneRefs.current[activeAgent]?.reconnect()}
                              className="h-7 w-7 p-0 text-muted-foreground hover:bg-muted hover:text-foreground"
                              title="Reconectar"
                              aria-label="Reconectar"
                            >
                              <IconPlugConnected className="h-3.5 w-3.5" />
                            </Button>
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              data-testid="agent-drawer-open-console-btn"
                              disabled={isPromoting}
                              onClick={() => void handleOpenInConsole()}
                              className="ml-1 h-7 gap-1 px-2 text-[11px]"
                              title={`Promover e abrir esta sessão em /ia/${activeAgent}`}
                            >
                              <IconExternalLink className="h-3.5 w-3.5" />
                              <span>
                                {isPromoting ? "Promovendo..." : "Abrir no Console"}
                              </span>
                            </Button>
                          </>
                        )}
                      </div>
                    </div>

                    {/* Estado carregando ou erro para o agente selecionado */}
                    {!activeSession && (
                      <div className="flex flex-1 items-center justify-center p-6">
                        {activeError ? (
                          <div className="w-full max-w-md rounded-xl border border-destructive/30 bg-destructive/10 p-5 text-center space-y-3">
                            <p className="text-xs font-medium text-destructive">
                              {activeError}
                            </p>
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              onClick={() => void spawnAgentSession(activeAgent)}
                              className="h-8 gap-1.5 text-xs"
                            >
                              <IconRefresh className="h-3.5 w-3.5" />
                              <span>Tentar novamente</span>
                            </Button>
                          </div>
                        ) : (
                          <div className="text-xs text-muted-foreground">
                            {isActiveSpawning
                              ? `Iniciando ${activeAgentDef.shortLabel}...`
                              : `Preparando ${activeAgentDef.shortLabel}...`}
                          </div>
                        )}
                      </div>
                    )}
                  </>
                )}

                {/* Emuladores montados em paralelo com `hidden` para preservar as sessões vivas */}
                {enabledAgents.map((agent) => {
                  const sess = sessionsByAgent[agent.id];
                  if (!sess) return null;
                  const isPaneVisible =
                    drawerMode === "development" &&
                    !showManageAgents &&
                    activeAgent === agent.id;
                  return (
                    <div
                      key={`${agent.id}-${sess.id}`}
                      className={
                        isPaneVisible
                          ? "flex flex-1 min-h-0 flex-col bg-background p-2"
                          : "hidden"
                      }
                    >
                      <EmbeddedTerminalPane
                        ref={(inst) => {
                          paneRefs.current[agent.id] = inst;
                        }}
                        workspaceId={workspaceId}
                        sessionId={sess.id}
                        profile={agent.id}
                        active={open && isPaneVisible}
                        isAlive={sess.is_alive}
                        onStatusChange={(st) =>
                          setWsStatusBySessionId((prev) => ({
                            ...prev,
                            [sess.id]: st,
                          }))
                        }
                        onActivityChange={(sid, st) =>
                          setActivityBySessionId((prev) => ({
                            ...prev,
                            [sid]: st,
                          }))
                        }
                        onExit={(sid, exitCode) => {
                          setSessionsByAgent((prev) => {
                            const cur = prev[agent.id];
                            if (!cur || cur.id !== sid) return prev;
                            return {
                              ...prev,
                              [agent.id]: { ...cur, is_alive: false, exit_code: exitCode },
                            };
                          });
                        }}
                        onFocusChange={setIsTerminalFocused}
                        containerClassName="overflow-hidden rounded-lg border border-border bg-card shadow-inner"
                      />
                    </div>
                  );
                })}
              </div>
            </>
          )}
        </div>
      </div>
    </div>,
    document.body
  );
};

export default AgentTerminalDrawer;
