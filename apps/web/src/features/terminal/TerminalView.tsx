import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { FitAddon } from "@xterm/addon-fit";
import { WebLinksAddon } from "@xterm/addon-web-links";
import { WebglAddon } from "@xterm/addon-webgl";
import { Terminal } from "@xterm/xterm";
import "@xterm/xterm/css/xterm.css";
import {
  IconBolt,
  IconBrandOpenai,
  IconCheck,
  IconClipboard,
  IconCodeAsterisk,
  IconCopy,
  IconEdit,
  IconInfoCircle,
  IconMaximize,
  IconMinimize,
  IconPlayerPlay,
  IconPlugConnected,
  IconPlus,
  IconPower,
  IconRobot,
  IconSettings,
  IconSourceCode,
  IconSparkles,
  IconTerminal2,
  IconX,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { type FilterShortcutTab } from "@/components/ui/listing-filters";
import {
  SliceSettingsDrawer,
  type WorkspaceSliceSettingsData,
} from "@/components/ui/slice-settings-drawer";
import { useRouter } from "@/core/router";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { AXIOS_INSTANCE, refreshAccessTokenSilently } from "@/lib/api-client";
import { cn } from "@/lib/utils";
import { PromptCuratorModal } from "./components/PromptCuratorModal";
import { TerminalManagementSections } from "./components/TerminalManagementSections";
import {
  CloseSessionConfirmModal,
  SnippetFormModal,
} from "./components/TerminalModals";
import { getDefaultTerminalCwd } from "./settings";
import {
  ACTIVE_SPINNER_RE,
  PROMPT_SLASH_SHORTCUTS,
  SNIPPET_CATEGORY_LABELS,
  type PendingCloseSessionInfo,
  type PromptHistoryEntry,
  type TerminalActivityState,
  type TerminalCatalogResponse,
  type TerminalProfileInfo,
  type TerminalProfileType,
  type TerminalSessionItem,
  type TerminalSnippetCategory,
  type TerminalSnippetItem,
  compactPromptForTokenEconomy,
  decodeBase64Utf8,
  detectWaitingForInteraction,
  encodeUtf8Base64,
  estimatePromptTokens,
  extractTabNumber,
  extractTaskCode,
  formatAgentTabTooltip,
  formatDisplayTabLabel,
  formatTabNumber,
  getDefaultProfileForSlice,
  getExecutorBadgeLabel,
  getNextSequentialTabTitle,
  getProfileIcon,
  getSliceRouteForProfile,
  getSliceSettingsKeyForProfile,
  getTabStatusIndicatorProps,
  getTerminalCloseTabTooltip,
  getTerminalEmptyStateMessage,
  getTerminalSpawnButtonLabel,
  getTerminalSpawnButtonTooltip,
  isAgentExecutorProfile,
  isAgentSessionProfile,
  isOpenDevTaskStatus,
  normalizeSessionsSequentialTitles,
  resolveActiveTerminalSlice,
  resolveXtermThemeFromDom,
  stripAnsiForActivity,
} from "./terminalUtils";

export { compactPromptForTokenEconomy, estimatePromptTokens } from "./terminalUtils";

// customShellLayout: true (definido em ./meta.ts)
export { FEATURE_META } from "./meta";

export const TerminalView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const workspaceId = activeWorkspace?.id;
  const { segments, pathname = "/", search = "", navigate } = useRouter();

  const requestedSessionId = useMemo(() => {
    if (!search) return null;
    const params = new URLSearchParams(search);
    return params.get("session")?.trim() || null;
  }, [search]);
  const requestedSessionIdRef = useRef<string | null>(null);
  const consumedQuerySessionRef = useRef<string | null>(null);
  requestedSessionIdRef.current = requestedSessionId;
  useEffect(() => {
    if (!requestedSessionId) {
      consumedQuerySessionRef.current = null;
    }
  }, [requestedSessionId]);

  const activeSlice = useMemo(() => resolveActiveTerminalSlice(segments), [segments]);
  const isEmulatorSlice =
    activeSlice === "console" ||
    activeSlice === "hermes" ||
    activeSlice === "agy" ||
    activeSlice === "claude" ||
    activeSlice === "codex" ||
    activeSlice === "opencode";

  const [catalog, setCatalog] = useState<TerminalCatalogResponse | null>(null);
  const [sessions, setSessions] = useState<TerminalSessionItem[]>([]);
  const [snippets, setSnippets] = useState<TerminalSnippetItem[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [hasLoadedCatalog, setHasLoadedCatalog] = useState<boolean>(false);
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [isSpawning, setIsSpawning] = useState<boolean>(false);
  const autoSpawnedSliceRef = useRef<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [wsStatus, setWsStatus] = useState<"disconnected" | "connecting" | "connected">(
    "disconnected"
  );
  const [copiedFeedback, setCopiedFeedback] = useState<boolean>(false);
  const [pastedFeedback, setPastedFeedback] = useState<boolean>(false);
  const [copiedSnippetId, setCopiedSnippetId] = useState<string | null>(null);
  const [isFullscreen, setIsFullscreen] = useState<boolean>(false);
  const [isSliceDrawerOpen, setIsSliceDrawerOpen] = useState<boolean>(false);
  const [sliceDefaultCwds, setSliceDefaultCwds] = useState<Record<string, string>>({});
  const [agySkipPermissions, setAgySkipPermissions] = useState<boolean>(true);
  const [claudeSkipPermissions, setClaudeSkipPermissions] = useState<boolean>(true);
  const [codexSkipPermissions, setCodexSkipPermissions] = useState<boolean>(true);
  const [opencodeSkipPermissions, setOpencodeSkipPermissions] = useState<boolean>(true);

  // Filtros e Modal de Snippets (`/app/agentico/comandos` + Drawer Rápido em Tela)
  const [snippetExecutorFilter, setSnippetExecutorFilter] = useState<string>("all");
  const [snippetCategoryFilter, setSnippetCategoryFilter] = useState<string>("all");
  const [snippetSearch, setSnippetSearch] = useState<string>("");
  const [isQuickCommandsOpen, setIsQuickCommandsOpen] = useState<boolean>(false);
  const [quickCommandsScope, setQuickCommandsScope] = useState<"current" | "all">(
    "current"
  );
  const [quickCommandsSearch, setQuickCommandsSearch] = useState<string>("");
  const [isSnippetModalOpen, setIsSnippetModalOpen] = useState<boolean>(false);
  const [editingSnippet, setEditingSnippet] = useState<TerminalSnippetItem | null>(null);
  const [snippetTitle, setSnippetTitle] = useState<string>("");
  const [snippetCommand, setSnippetCommand] = useState<string>("");
  const [snippetDescription, setSnippetDescription] = useState<string>("");
  const [snippetCategory, setSnippetCategory] =
    useState<TerminalSnippetCategory>("custom");
  const [snippetProfile, setSnippetProfile] = useState<TerminalProfileType>("host_bash");
  const [snippetCwd, setSnippetCwd] = useState<string>("");
  const [snippetAutoExecute, setSnippetAutoExecute] = useState<boolean>(true);
  const [isSavingSnippet, setIsSavingSnippet] = useState<boolean>(false);
  const [isRunningSnippetId, setIsRunningSnippetId] = useState<string | null>(null);

  // Estado do Modal Editor de Prompt (Gestor de Prompt — 1º Passo)
  const [isPromptEditorOpen, setIsPromptEditorOpen] = useState<boolean>(false);
  const [promptDraft, setPromptDraft] = useState<string>("");
  const [promptSideTab, setPromptSideTab] = useState<"favorites" | "history">(
    "favorites"
  );
  const [promptSideSearch, setPromptSideSearch] = useState<string>("");
  const [promptHistory, setPromptHistory] = useState<PromptHistoryEntry[]>([]);
  const [promptSavedFeedback, setPromptSavedFeedback] = useState<string | null>(null);
  const [promptTokensSavedTotal, setPromptTokensSavedTotal] = useState<number>(0);
  const [showSaveFavoriteForm, setShowSaveFavoriteForm] = useState<boolean>(false);
  const [quickFavoriteTitle, setQuickFavoriteTitle] = useState<string>("");
  const [quickFavoriteCategory, setQuickFavoriteCategory] =
    useState<TerminalSnippetCategory>("custom");
  const [isQuickSavingFavorite, setIsQuickSavingFavorite] = useState<boolean>(false);
  const [isSendingPrompt, setIsSendingPrompt] = useState<boolean>(false);
  const promptTextareaRef = useRef<HTMLTextAreaElement | null>(null);

  // Filtro de busca na aba Perfis & Diretórios
  const [cwdSearch, setCwdSearch] = useState<string>("");

  // Refs do xterm.js e WebSocket
  const terminalHostRef = useRef<HTMLDivElement | null>(null);
  const xtermRef = useRef<Terminal | null>(null);
  const fitAddonRef = useRef<FitAddon | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectCounterRef = useRef<number>(0);
  const [reconnectTrigger, setReconnectTrigger] = useState<number>(0);

  // Estado operacional dinâmico das bolinhas de cada aba:
  // "idle" (Verde = liberado), "working" (Amarelo = trabalhando), "waiting_input" (Vermelho = aguardando interação)
  const [sessionActivityStates, setSessionActivityStates] = useState<
    Record<string, TerminalActivityState>
  >({});
  const sessionActivityMetaRef = useRef<
    Record<
      string,
      {
        lastEnterAt: number;
        lastOutputAt: number;
        lastBackendActivityAt: number;
        tailSinceEnter: string;
        wasWorkingInBackground: boolean;
        latchedWaiting: boolean;
      }
    >
  >({});
  const activeSessionIdRef = useRef<string | null>(null);
  useEffect(() => {
    activeSessionIdRef.current = activeSessionId;
  }, [activeSessionId]);

  const getOrInitActivityMeta = useCallback((sessionId: string) => {
    let meta = sessionActivityMetaRef.current[sessionId];
    if (!meta) {
      meta = {
        lastEnterAt: 0,
        lastOutputAt: 0,
        lastBackendActivityAt: 0,
        tailSinceEnter: "",
        wasWorkingInBackground: false,
        latchedWaiting: false,
      };
      sessionActivityMetaRef.current[sessionId] = meta;
    }
    return meta;
  }, []);

  const updateSessionActivityState = useCallback(
    (sessionId: string, nextState: TerminalActivityState) => {
      setSessionActivityStates((prev) =>
        prev[sessionId] === nextState ? prev : { ...prev, [sessionId]: nextState }
      );
    },
    []
  );

  const acknowledgeTabSelection = useCallback(
    (sessionId: string) => {
      const meta = sessionActivityMetaRef.current[sessionId];
      if (meta && meta.wasWorkingInBackground) {
        meta.wasWorkingInBackground = false;
        if (!meta.latchedWaiting) {
          updateSessionActivityState(sessionId, "idle");
        }
      }
    },
    [updateSessionActivityState]
  );

  // Confirmação ao fechar aba com tarefa em aberto, bolinha Amarela (working) ou Vermelha (waiting_input)
  const [pendingCloseSession, setPendingCloseSession] =
    useState<PendingCloseSessionInfo | null>(null);

  // Detecta se existe qualquer aba viva com bolinha diferente de Verde (Amarela = trabalhando ou Vermelha = aguardando interação)
  const hasNonGreenTabs = useMemo(() => {
    return sessions.some((s) => {
      if (!s.is_alive) return false;
      const st = sessionActivityStates[s.id] || s.activity_state || "idle";
      return st === "working" || st === "waiting_input";
    });
  }, [sessions, sessionActivityStates]);

  // Trava de sessão ocupada + Keep-Alive proativo de JWT + Proteção contra fechamento acidental da guia
  useEffect(() => {
    try {
      if (hasNonGreenTabs) {
        localStorage.setItem("softforge_terminal_busy_lock", "1");
      } else {
        localStorage.removeItem("softforge_terminal_busy_lock");
      }
    } catch {
      // Ignora
    }

    if (!hasNonGreenTabs) {
      return;
    }

    // Renova preventivamente o token JWT assim que entra em estado ocupado/aguardando e a cada 10 minutos
    void refreshAccessTokenSilently();
    const keepAliveTimer = window.setInterval(() => {
      void refreshAccessTokenSilently();
    }, 10 * 60 * 1000);

    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", onBeforeUnload);

    return () => {
      window.clearInterval(keepAliveTimer);
      window.removeEventListener("beforeunload", onBeforeUnload);
    };
  }, [hasNonGreenTabs]);

  // Sessões visíveis de acordo com a fatia ativa (Hermes = hermes, Agy = agy, Claude = claude, Codex = codex, Console = host_bash/container_shell)
  const visibleSessions = useMemo(() => {
    if (activeSlice === "hermes") {
      return sessions.filter((s) => s.profile === "hermes");
    }
    if (activeSlice === "agy") {
      return sessions.filter((s) => s.profile === "agy");
    }
    if (activeSlice === "claude") {
      return sessions.filter((s) => s.profile === "claude");
    }
    if (activeSlice === "codex") {
      return sessions.filter((s) => s.profile === "codex");
    }
    if (activeSlice === "opencode") {
      return sessions.filter((s) => s.profile === "opencode");
    }
    if (activeSlice === "console") {
      return sessions.filter(
        (s) => s.profile === "host_bash" || s.profile === "container_shell"
      );
    }
    return sessions;
  }, [sessions, activeSlice]);

  // Garante que activeSessionId pertença às sessões visíveis da fatia atual e respeita ?session=<id>
  useEffect(() => {
    if (!isEmulatorSlice) return;
    if (requestedSessionId && consumedQuerySessionRef.current !== requestedSessionId) {
      if (visibleSessions.some((s) => s.id === requestedSessionId)) {
        consumedQuerySessionRef.current = requestedSessionId;
        setActiveSessionId(requestedSessionId);
        navigate(pathname, { replace: true });
        return;
      }
      if (!hasLoadedCatalog || isLoading) {
        return;
      }
      consumedQuerySessionRef.current = requestedSessionId;
      navigate(pathname, { replace: true });
    }
    if (activeSessionId && visibleSessions.some((s) => s.id === activeSessionId)) {
      return;
    }
    setActiveSessionId(
      visibleSessions.length > 0 ? visibleSessions[visibleSessions.length - 1].id : null
    );
  }, [
    activeSlice,
    isEmulatorSlice,
    visibleSessions,
    activeSessionId,
    requestedSessionId,
    hasLoadedCatalog,
    isLoading,
    navigate,
    pathname,
  ]);

  const activeSession = useMemo(
    () => visibleSessions.find((s) => s.id === activeSessionId) ?? null,
    [visibleSessions, activeSessionId]
  );

  const fetchCatalogSessionsAndSnippets = useCallback(async () => {
    if (!workspaceId) return;
    setIsLoading(true);
    setErrorMessage(null);
    try {
      const [catRes, sessRes, snipRes] = await Promise.all([
        AXIOS_INSTANCE.get<TerminalCatalogResponse>(
          `/api/v1/workspaces/${workspaceId}/terminal/catalog`
        ),
        AXIOS_INSTANCE.get<{ items: TerminalSessionItem[] }>(
          `/api/v1/workspaces/${workspaceId}/terminal/sessions`
        ),
        AXIOS_INSTANCE.get<{ items: TerminalSnippetItem[] }>(
          `/api/v1/workspaces/${workspaceId}/terminal/snippets`
        ),
      ]);
      setCatalog(catRes.data);
      const list = normalizeSessionsSequentialTitles(sessRes.data.items || []);
      setSessions(list);
      setSnippets(snipRes.data.items || []);

      // Carrega os diretórios padrão customizados por fatia (terminal, terminal_hermes, terminal_agy, terminal_claude, terminal_codex, terminal_opencode)
      const sliceIdsToLoad = [
        "terminal",
        "terminal_hermes",
        "terminal_agy",
        "terminal_claude",
        "terminal_codex",
        "terminal_opencode",
      ] as const;
      const settingsResults = await Promise.allSettled(
        sliceIdsToLoad.map((sid) =>
          AXIOS_INSTANCE.get<WorkspaceSliceSettingsData>(
            `/api/v1/workspaces/${workspaceId}/slices/${sid}/settings`
          )
        )
      );
      const nextSliceCwds: Record<string, string> = {};
      settingsResults.forEach((res, idx) => {
        if (res.status === "fulfilled") {
          const params = res.value.data?.custom_params || {};
          const customCwd = String(params.default_cwd || "").trim();
          if (customCwd) {
            nextSliceCwds[sliceIdsToLoad[idx]] = customCwd;
          }
          if (sliceIdsToLoad[idx] === "terminal_agy" && params.skip_permissions !== undefined) {
            setAgySkipPermissions(Boolean(params.skip_permissions));
          }
          if (
            sliceIdsToLoad[idx] === "terminal_claude" &&
            params.skip_permissions !== undefined
          ) {
            setClaudeSkipPermissions(Boolean(params.skip_permissions));
          }
          if (
            sliceIdsToLoad[idx] === "terminal_codex" &&
            params.skip_permissions !== undefined
          ) {
            setCodexSkipPermissions(Boolean(params.skip_permissions));
          }
          if (
            sliceIdsToLoad[idx] === "terminal_opencode" &&
            params.skip_permissions !== undefined
          ) {
            setOpencodeSkipPermissions(Boolean(params.skip_permissions));
          }
        }
      });
      setSliceDefaultCwds(nextSliceCwds);
      setActiveSessionId((prev) => {
        const pendingSid = requestedSessionIdRef.current;
        if (pendingSid && list.some((s) => s.id === pendingSid)) {
          return pendingSid;
        }
        if (prev && list.some((s) => s.id === prev)) {
          return prev;
        }
        return list.length > 0 ? list[list.length - 1].id : null;
      });
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Não foi possível carregar o Terminal PTY (verifique se seu perfil é Admin/Owner).";
      setErrorMessage(detail);
    } finally {
      setIsLoading(false);
      setHasLoadedCatalog(true);
    }
  }, [workspaceId]);

  useEffect(() => {
    void fetchCatalogSessionsAndSnippets();
  }, [fetchCatalogSessionsAndSnippets]);

  // Polling leve em background para sincronizar o status (Verde / Amarelo / Vermelho) de todas as abas
  useEffect(() => {
    if (!workspaceId) return;
    const pollTimer = window.setInterval(async () => {
      try {
        const res = await AXIOS_INSTANCE.get<{ items: TerminalSessionItem[] }>(
          `/api/v1/workspaces/${workspaceId}/terminal/sessions`
        );
        const list = normalizeSessionsSequentialTitles(res.data.items || []);
        setSessions(list);
        const currentActiveId = activeSessionIdRef.current;
        setSessionActivityStates((prev) => {
          let changed = false;
          const next = { ...prev };
          for (const sess of list) {
            const meta = getOrInitActivityMeta(sess.id);
            const isBg = sess.id !== currentActiveId;
            const backendDelta =
              meta.lastBackendActivityAt > 0 &&
              sess.last_activity_at > meta.lastBackendActivityAt + 0.15;
            meta.lastBackendActivityAt = Math.max(
              meta.lastBackendActivityAt,
              sess.last_activity_at
            );

            if (!sess.is_alive) {
              if (next[sess.id] !== "idle") {
                next[sess.id] = "idle";
                changed = true;
              }
              continue;
            }

            if (isBg) {
              if (sess.activity_state === "working" || backendDelta) {
                meta.wasWorkingInBackground = true;
                if (next[sess.id] !== "working") {
                  next[sess.id] = "working";
                  changed = true;
                }
              } else if (
                sess.activity_state === "waiting_input" ||
                meta.wasWorkingInBackground ||
                meta.latchedWaiting
              ) {
                if (sess.activity_state === "waiting_input") {
                  meta.latchedWaiting = true;
                }
                if (next[sess.id] !== "waiting_input") {
                  next[sess.id] = "waiting_input";
                  changed = true;
                }
              } else if (!next[sess.id]) {
                next[sess.id] = "idle";
                changed = true;
              }
            } else if (!next[sess.id]) {
              next[sess.id] = sess.activity_state || "idle";
              changed = true;
            }
          }
          return changed ? next : prev;
        });
      } catch {
        // Ignora falhas transitórias de rede no polling silencioso
      }
    }, 2200);
    return () => {
      window.clearInterval(pollTimer);
    };
  }, [workspaceId, getOrInitActivityMeta]);

  useEffect(() => {
    const onSliceSettingsUpdated = (e: Event) => {
      const detail = (
        e as CustomEvent<{
          sliceId?: string;
          customParams?: Record<string, any>;
        }>
      ).detail;
      if (!detail?.sliceId) return;
      const nextCwd = String(detail.customParams?.default_cwd || "").trim();
      setSliceDefaultCwds((prev) => ({
        ...prev,
        [detail.sliceId!]: nextCwd || getDefaultTerminalCwd(),
      }));
      if (
        detail.sliceId === "terminal_agy" &&
        detail.customParams?.skip_permissions !== undefined
      ) {
        setAgySkipPermissions(Boolean(detail.customParams.skip_permissions));
      }
      if (
        detail.sliceId === "terminal_claude" &&
        detail.customParams?.skip_permissions !== undefined
      ) {
        setClaudeSkipPermissions(Boolean(detail.customParams.skip_permissions));
      }
      if (
        detail.sliceId === "terminal_codex" &&
        detail.customParams?.skip_permissions !== undefined
      ) {
        setCodexSkipPermissions(Boolean(detail.customParams.skip_permissions));
      }
      if (
        detail.sliceId === "terminal_opencode" &&
        detail.customParams?.skip_permissions !== undefined
      ) {
        setOpencodeSkipPermissions(Boolean(detail.customParams.skip_permissions));
      }
    };
    window.addEventListener("softforge:slice-settings-updated", onSliceSettingsUpdated);
    return () => {
      window.removeEventListener("softforge:slice-settings-updated", onSliceSettingsUpdated);
    };
  }, []);

  // Carrega rascunho persistente e histórico recente do Editor de Prompt por workspace/fatia
  const promptDraftStorageKey = useMemo(
    () => `softforge_prompt_editor_draft_${workspaceId || "default"}_${activeSlice}`,
    [workspaceId, activeSlice]
  );
  const promptHistoryStorageKey = useMemo(
    () => `softforge_prompt_editor_history_${workspaceId || "default"}`,
    [workspaceId]
  );

  useEffect(() => {
    try {
      const savedDraft = localStorage.getItem(promptDraftStorageKey);
      setPromptDraft(savedDraft || "");
    } catch {
      // Ignora
    }
  }, [promptDraftStorageKey]);

  useEffect(() => {
    try {
      if (promptDraft) {
        localStorage.setItem(promptDraftStorageKey, promptDraft);
      } else {
        localStorage.removeItem(promptDraftStorageKey);
      }
    } catch {
      // Ignora
    }
  }, [promptDraft, promptDraftStorageKey]);

  useEffect(() => {
    try {
      const rawHistory = localStorage.getItem(promptHistoryStorageKey);
      if (!rawHistory) {
        setPromptHistory([]);
        return;
      }
      const parsed = JSON.parse(rawHistory) as PromptHistoryEntry[];
      setPromptHistory(Array.isArray(parsed) ? parsed.slice(0, 25) : []);
    } catch {
      setPromptHistory([]);
    }
  }, [promptHistoryStorageKey]);

  useEffect(() => {
    const onOpenPromptEditor = () => {
      setIsSliceDrawerOpen(false);
      setIsQuickCommandsOpen(false);
      setIsPromptEditorOpen(true);
    };
    window.addEventListener("softforge:open-prompt-editor", onOpenPromptEditor);
    return () => {
      window.removeEventListener("softforge:open-prompt-editor", onOpenPromptEditor);
    };
  }, []);

  const resolveDefaultCwdForProfile = useCallback(
    (prof: TerminalProfileType): string => {
      if (prof === "container_shell") return "/app";
      const sliceKey = getSliceSettingsKeyForProfile(prof);
      const profileMeta = catalog?.profiles.find((p) => p.id === prof);
      return (
        sliceDefaultCwds[sliceKey] ||
        profileMeta?.default_cwd ||
        getDefaultTerminalCwd()
      );
    },
    [catalog, sliceDefaultCwds]
  );

  const handleSpawnSession = useCallback(
    async (
      profileOverride?: TerminalProfileType,
      cwdOverride?: string,
      titleOverride?: string,
      redirectToConsole?: boolean
    ): Promise<TerminalSessionItem | null> => {
      if (!workspaceId) return null;
      const prof = profileOverride ?? getDefaultProfileForSlice(activeSlice);
      const cwd = cwdOverride || resolveDefaultCwdForProfile(prof);
      const isAgentProf = isAgentSessionProfile(prof);
      const sequentialTitle = isAgentProf
        ? undefined
        : getNextSequentialTabTitle(sessions, prof);
      const rawTitle = (titleOverride || "").trim();
      const extractedNum = !isAgentProf ? extractTabNumber(rawTitle) : null;
      const title = isAgentProf
        ? extractTaskCode(rawTitle) ?? undefined
        : extractedNum !== null
          ? formatTabNumber(extractedNum)
          : sequentialTitle;

      const estimatedCols =
        typeof window !== "undefined"
          ? Math.max(80, Math.min(300, Math.floor((window.innerWidth - 280) / 8.15)))
          : 120;
      const estimatedRows =
        typeof window !== "undefined"
          ? Math.max(20, Math.min(100, Math.floor((window.innerHeight - 175) / 19)))
          : 34;
      const cols = xtermRef.current?.cols || estimatedCols;
      const rows = xtermRef.current?.rows || estimatedRows;

      setIsSpawning(true);
      setErrorMessage(null);
      try {
        const res = await AXIOS_INSTANCE.post<TerminalSessionItem>(
          `/api/v1/workspaces/${workspaceId}/terminal/sessions`,
          {
            profile: prof,
            cwd,
            title: title ?? null,
            cols,
            rows,
            skip_permissions:
              prof === "agy"
                ? agySkipPermissions
                : prof === "claude"
                  ? claudeSkipPermissions
                  : prof === "codex"
                    ? codexSkipPermissions
                    : prof === "opencode"
                      ? opencodeSkipPermissions
                      : true,
          }
        );
        const created: TerminalSessionItem = isAgentProf
          ? {
              ...res.data,
              title:
                extractTaskCode(res.data.task_code) ||
                extractTaskCode(res.data.title) ||
                res.data.title,
            }
          : {
              ...res.data,
              title:
                extractTabNumber(res.data.title) !== null
                  ? formatTabNumber(extractTabNumber(res.data.title)!)
                  : title || "#01",
            };
        setSessions((prev) => [...prev.filter((s) => s.id !== created.id), created]);
        setActiveSessionId(created.id);
        if (redirectToConsole) {
          navigate(getSliceRouteForProfile(prof));
        }
        return created;
      } catch (err: unknown) {
        const detail =
          (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
          "Falha ao iniciar sessão de terminal.";
        setErrorMessage(detail);
        return null;
      } finally {
        setIsSpawning(false);
      }
    },
    [
      workspaceId,
      activeSlice,
      resolveDefaultCwdForProfile,
      sessions,
      navigate,
      agySkipPermissions,
      claudeSkipPermissions,
      codexSkipPermissions,
      opencodeSkipPermissions,
    ]
  );

  const handleCloseSession = useCallback(
    async (
      sessionId: string,
      unfinishedTaskAction?: "keep_pending" | "cancel",
      e?: React.MouseEvent
    ) => {
      e?.stopPropagation();
      if (!workspaceId) return;
      try {
        const qs = unfinishedTaskAction
          ? `?unfinished_task_action=${encodeURIComponent(unfinishedTaskAction)}`
          : "";
        await AXIOS_INSTANCE.delete(
          `/api/v1/workspaces/${workspaceId}/terminal/sessions/${sessionId}${qs}`
        );
        window.dispatchEvent(
          new CustomEvent("softforge:dev-tasks-changed", {
            detail: { workspaceId },
          })
        );
      } catch {
        // Ignora erro caso já encerrada
      }
      setPendingCloseSession(null);
      setSessions((prev) => {
        const remaining = prev.filter((s) => s.id !== sessionId);
        if (activeSessionId === sessionId) {
          setActiveSessionId(
            remaining.length > 0 ? remaining[remaining.length - 1].id : null
          );
        }
        return remaining;
      });
    },
    [workspaceId, activeSessionId]
  );

  const requestCloseSession = useCallback(
    (sess: TerminalSessionItem, fallbackIdx: number, e?: React.MouseEvent) => {
      e?.stopPropagation();
      const effectiveState: TerminalActivityState = !sess.is_alive
        ? "idle"
        : sessionActivityStates[sess.id] || sess.activity_state || "idle";
      const hasOpenTask =
        Boolean(sess.task_persisted) && isOpenDevTaskStatus(sess.task_status);
      if (
        hasOpenTask ||
        effectiveState === "working" ||
        effectiveState === "waiting_input"
      ) {
        setPendingCloseSession({
          id: sess.id,
          label: formatDisplayTabLabel(sess, fallbackIdx),
          state: effectiveState,
          pid: sess.pid,
          taskCode: sess.task_code || formatDisplayTabLabel(sess, fallbackIdx),
          taskPersisted: Boolean(sess.task_persisted),
          taskTitle: sess.task_title || null,
          taskStatus: sess.task_status || null,
        });
        return;
      }
      void handleCloseSession(sess.id);
    },
    [sessionActivityStates, handleCloseSession]
  );

  const handleTriggerSnippet = useCallback(
    async (snippet: TerminalSnippetItem, executeImmediately: boolean) => {
      if (!workspaceId) return;
      setIsRunningSnippetId(snippet.id);
      setErrorMessage(null);
      try {
        // Prioriza a sessão ativa se ela pertencer ao mesmo executor do comando;
        // caso contrário, busca uma sessão viva do executor vinculado (Agente ou Console) ou cria uma nova.
        const currentActiveMatching =
          activeSessionId
            ? sessions.find(
                (s) =>
                  s.id === activeSessionId &&
                  s.is_alive &&
                  s.profile === snippet.target_profile
              )
            : undefined;

        let targetSession =
          currentActiveMatching ||
          sessions.find(
            (s) => s.is_alive && s.profile === snippet.target_profile
          ) ||
          null;

        if (!targetSession) {
          targetSession = await handleSpawnSession(
            snippet.target_profile,
            snippet.cwd || resolveDefaultCwdForProfile(snippet.target_profile),
            undefined,
            false
          );
        }

        if (!targetSession) {
          return;
        }

        await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${workspaceId}/terminal/sessions/${targetSession.id}/input`,
          {
            data: snippet.command,
            append_newline: executeImmediately,
          }
        );

        if (executeImmediately) {
          const meta = getOrInitActivityMeta(targetSession.id);
          meta.lastEnterAt = Date.now();
          meta.tailSinceEnter = "";
          meta.latchedWaiting = false;
          meta.wasWorkingInBackground = false;
          updateSessionActivityState(targetSession.id, "working");
        }

        setActiveSessionId(targetSession.id);
        navigate(getSliceRouteForProfile(targetSession.profile));
      } catch (err: unknown) {
        const detail =
          (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
          "Não foi possível enviar o comando para a sessão de terminal.";
        setErrorMessage(detail);
      } finally {
        setIsRunningSnippetId(null);
      }
    },
    [
      workspaceId,
      activeSessionId,
      sessions,
      handleSpawnSession,
      navigate,
      resolveDefaultCwdForProfile,
      getOrInitActivityMeta,
      updateSessionActivityState,
    ]
  );

  const openCreateSnippetModal = useCallback(
    (presetProfile?: TerminalProfileType) => {
      let defaultProf: TerminalProfileType = "host_bash";
      if (presetProfile) {
        defaultProf = presetProfile;
      } else if (activeSlice === "hermes") {
        defaultProf = "hermes";
      } else if (activeSlice === "agy") {
        defaultProf = "agy";
      } else if (activeSlice === "claude") {
        defaultProf = "claude";
      } else if (activeSlice === "codex") {
        defaultProf = "codex";
      } else if (activeSlice === "opencode") {
        defaultProf = "opencode";
      } else if (snippetExecutorFilter.startsWith("agent:")) {
        defaultProf = snippetExecutorFilter.replace(
          "agent:",
          ""
        ) as TerminalProfileType;
      }

      setEditingSnippet(null);
      setSnippetTitle("");
      setSnippetCommand("");
      setSnippetDescription("");
      setSnippetCategory("custom");
      setSnippetProfile(defaultProf);
      setSnippetCwd(getDefaultTerminalCwd());
      setSnippetAutoExecute(true);
      setIsSnippetModalOpen(true);
    },
    [activeSlice, snippetExecutorFilter]
  );

  const openEditSnippetModal = useCallback((item: TerminalSnippetItem) => {
    setEditingSnippet(item);
    setSnippetTitle(item.title);
    setSnippetCommand(item.command);
    setSnippetDescription(item.description || "");
    setSnippetCategory(item.category);
    setSnippetProfile(item.target_profile);
    setSnippetCwd(item.cwd || "");
    setSnippetAutoExecute(item.auto_execute);
    setIsSnippetModalOpen(true);
  }, []);

  const openDuplicateSnippetModal = useCallback((item: TerminalSnippetItem) => {
    setEditingSnippet(null);
    setSnippetTitle(`${item.title} (Cópia)`);
    setSnippetCommand(item.command);
    setSnippetDescription(item.description || "");
    setSnippetCategory(item.category);
    setSnippetProfile(item.target_profile);
    setSnippetCwd(item.cwd || getDefaultTerminalCwd());
    setSnippetAutoExecute(item.auto_execute);
    setIsSnippetModalOpen(true);
  }, []);

  const handleSaveSnippet = useCallback(async () => {
    if (!workspaceId || !snippetTitle.trim() || !snippetCommand.trim()) return;
    setIsSavingSnippet(true);
    setErrorMessage(null);
    try {
      if (editingSnippet) {
        const res = await AXIOS_INSTANCE.put<TerminalSnippetItem>(
          `/api/v1/workspaces/${workspaceId}/terminal/snippets/${editingSnippet.id}`,
          {
            title: snippetTitle.trim(),
            command: snippetCommand,
            description: snippetDescription.trim(),
            category: snippetCategory,
            target_profile: snippetProfile,
            cwd: snippetCwd.trim() || null,
            auto_execute: snippetAutoExecute,
          }
        );
        setSnippets((prev) =>
          prev.map((s) => (s.id === res.data.id ? res.data : s))
        );
      } else {
        const res = await AXIOS_INSTANCE.post<TerminalSnippetItem>(
          `/api/v1/workspaces/${workspaceId}/terminal/snippets`,
          {
            title: snippetTitle.trim(),
            command: snippetCommand,
            description: snippetDescription.trim(),
            category: snippetCategory,
            target_profile: snippetProfile,
            cwd: snippetCwd.trim() || null,
            auto_execute: snippetAutoExecute,
          }
        );
        setSnippets((prev) => [res.data, ...prev]);
      }
      setIsSnippetModalOpen(false);
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Não foi possível salvar o snippet de comando.";
      setErrorMessage(detail);
    } finally {
      setIsSavingSnippet(false);
    }
  }, [
    workspaceId,
    editingSnippet,
    snippetTitle,
    snippetCommand,
    snippetDescription,
    snippetCategory,
    snippetProfile,
    snippetCwd,
    snippetAutoExecute,
  ]);

  const handleDeleteSnippet = useCallback(
    async (snippetId: string) => {
      if (!workspaceId) return;
      try {
        await AXIOS_INSTANCE.delete(
          `/api/v1/workspaces/${workspaceId}/terminal/snippets/${snippetId}`
        );
        setSnippets((prev) => prev.filter((s) => s.id !== snippetId));
      } catch (err: unknown) {
        const detail =
          (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
          "Não foi possível remover o snippet.";
        setErrorMessage(detail);
      }
    },
    [workspaceId]
  );

  // Inicializa instância do @xterm/xterm e conecta o WebSocket da aba ativa quando em uma fatia com emulador
  useEffect(() => {
    const container = terminalHostRef.current;
    if (!isEmulatorSlice || !container || !workspaceId || !activeSessionId) {
      setWsStatus("disconnected");
      return;
    }

    const imeCompositionGuard = (e: KeyboardEvent) => {
      if (e.keyCode === 229 || e.key === "Process") {
        e.stopPropagation();
      }
    };
    container.addEventListener("keydown", imeCompositionGuard, true);

    const initialTheme = resolveXtermThemeFromDom();
    container.style.backgroundColor = initialTheme.background;

    const term = new Terminal({
      cursorBlink: true,
      cursorStyle: "block",
      fontFamily:
        "'JetBrains Mono', 'Fira Code', 'Cascadia Code', 'Menlo', 'Consolas', monospace",
      fontSize: 13.5,
      lineHeight: 1.22,
      scrollback: 10000,
      minimumContrastRatio: 1.2,
      allowProposedApi: true,
      macOptionIsMeta: true,
      macOptionClickForcesSelection: true,
      rightClickSelectsWord: true,
      theme: initialTheme,
    });

    const themeMutationObserver = new MutationObserver(() => {
      try {
        const nextTheme = resolveXtermThemeFromDom();
        container.style.backgroundColor = nextTheme.background;
        term.options.theme = nextTheme;
      } catch {
        // Ignora
      }
    });
    themeMutationObserver.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["class", "style"],
    });

    const fitAddon = new FitAddon();
    const webLinksAddon = new WebLinksAddon();
    term.loadAddon(fitAddon);
    term.loadAddon(webLinksAddon);
    term.open(container);

    if (term.textarea) {
      term.textarea.setAttribute("autocomplete", "off");
      term.textarea.setAttribute("autocorrect", "off");
      term.textarea.setAttribute("autocapitalize", "off");
      term.textarea.setAttribute("spellcheck", "false");
    }

    try {
      const webglAddon = new WebglAddon();
      webglAddon.onContextLoss(() => {
        webglAddon.dispose();
      });
      term.loadAddon(webglAddon);
    } catch {
      // Fallback automático para renderer Canvas/DOM
    }

    try {
      fitAddon.fit();
    } catch {
      // Ignora caso container ainda com dimensão 0
    }

    xtermRef.current = term;
    fitAddonRef.current = fitAddon;

    let lastSentCols = term.cols || 120;
    let lastSentRows = term.rows || 34;

    const token = localStorage.getItem("softforge_access_token") || "";
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const host = window.location.host;
    const query = new URLSearchParams({
      cols: String(lastSentCols),
      rows: String(lastSentRows),
    });
    if (token) {
      query.set("token", token);
    }

    const wsUrl = `${protocol}//${host}/api/v1/workspaces/${workspaceId}/terminal/sessions/${activeSessionId}/ws?${query.toString()}`;
    setWsStatus("connecting");
    const ws = new WebSocket(wsUrl);
    wsRef.current = ws;

    let outputSettleTimer: number | null = null;
    let currentSessionProfile: TerminalProfileType =
      getDefaultProfileForSlice(activeSlice);

    const scheduleOutputSettleCheck = (delayMs = 950) => {
      if (outputSettleTimer !== null) {
        window.clearTimeout(outputSettleTimer);
      }
      outputSettleTimer = window.setTimeout(() => {
        outputSettleTimer = null;
        const meta = getOrInitActivityMeta(activeSessionId);
        const elapsedSinceOutput = Date.now() - meta.lastOutputAt;
        if (detectWaitingForInteraction(meta.tailSinceEnter, currentSessionProfile)) {
          meta.latchedWaiting = true;
          updateSessionActivityState(activeSessionId, "waiting_input");
          return;
        }
        if (
          ACTIVE_SPINNER_RE.test(meta.tailSinceEnter.slice(-400)) &&
          elapsedSinceOutput < 8000
        ) {
          updateSessionActivityState(activeSessionId, "working");
          scheduleOutputSettleCheck(1100);
          return;
        }
        meta.latchedWaiting = false;
        updateSessionActivityState(activeSessionId, "idle");
      }, delayMs);
    };

    const sendInputOverWs = (text: string) => {
      if (!text || ws.readyState !== WebSocket.OPEN) return;
      const meta = getOrInitActivityMeta(activeSessionId);
      meta.wasWorkingInBackground = false;
      if (text.includes("\r") || text.includes("\n")) {
        meta.lastEnterAt = Date.now();
        meta.tailSinceEnter = "";
        meta.latchedWaiting = false;
        updateSessionActivityState(activeSessionId, "working");
        scheduleOutputSettleCheck(2200);
      } else if (meta.latchedWaiting) {
        meta.latchedWaiting = false;
        updateSessionActivityState(activeSessionId, "working");
        scheduleOutputSettleCheck(1400);
      }
      ws.send(
        JSON.stringify({
          type: "input",
          data_b64: encodeUtf8Base64(text),
        })
      );
    };

    term.attachCustomKeyEventHandler((event: KeyboardEvent) => {
      if (event.type !== "keydown") return true;
      const isCtrlOrCmd = event.ctrlKey || event.metaKey;
      if (isCtrlOrCmd && event.shiftKey && event.code === "KeyC") {
        const sel = term.getSelection();
        if (sel) {
          void navigator.clipboard.writeText(sel);
          term.clearSelection();
        }
        return false;
      }
      if (event.ctrlKey && !event.shiftKey && !event.altKey && event.key === "Backspace") {
        event.preventDefault();
        sendInputOverWs("\x17");
        return false;
      }
      return true;
    });

    ws.onopen = () => {
      reconnectCounterRef.current = 0;
      setWsStatus("connected");
      try {
        fitAddon.fit();
        const nextCols = term.cols || 120;
        const nextRows = term.rows || 34;
        if (nextCols !== lastSentCols || nextRows !== lastSentRows) {
          lastSentCols = nextCols;
          lastSentRows = nextRows;
          ws.send(
            JSON.stringify({
              type: "resize",
              cols: nextCols,
              rows: nextRows,
            })
          );
        }
      } catch {
        // Ignora
      }
      term.focus();
    };

    let isReplaying = false;
    let sessionExitedNormally = false;
    let isEffectDisposed = false;
    let autoReconnectTimer: number | null = null;
    // eslint-disable-next-line no-control-regex
    const REPLAY_QUERY_RE = /\x1b\[>0?q|\x1b\]1[01];\?(?:\x07|\x1b\\)|\x1b\]7501;\?(?:\x07|\x1b\\)|\x1b\[\?\d+\$p|\x1b\[0?c|\x1b\[\?u|\x1b\[6n|\x1b\[\?2026[hl]/g;

    ws.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data as string) as {
          type: string;
          data?: string;
          data_b64?: string;
          exit_code?: number;
          message?: string;
          session?: TerminalSessionItem;
        };
        if (msg.type === "replay") {
          term.clear();
          const rawReplay = msg.data_b64
            ? new TextDecoder("utf-8").decode(decodeBase64Utf8(msg.data_b64))
            : msg.data || "";
          if (rawReplay) {
            const sanitizedReplay = rawReplay.replace(REPLAY_QUERY_RE, "");
            isReplaying = true;
            term.write(sanitizedReplay, () => {
              isReplaying = false;
              term.scrollToBottom();
            });
          }
          if (msg.session) {
            const updatedSession = msg.session;
            currentSessionProfile = updatedSession.profile;
            setSessions((prev) =>
              prev.map((s) =>
                s.id === updatedSession.id
                  ? isAgentSessionProfile(updatedSession.profile)
                    ? {
                        ...updatedSession,
                        title:
                          extractTaskCode(updatedSession.task_code) ||
                          extractTaskCode(updatedSession.title) ||
                          s.title,
                      }
                    : {
                        ...updatedSession,
                        title:
                          extractTabNumber(updatedSession.title) !== null
                            ? formatTabNumber(extractTabNumber(updatedSession.title)!)
                            : s.title,
                      }
                  : s
              )
            );
          }
          const replayClean = stripAnsiForActivity(rawReplay);
          const meta = getOrInitActivityMeta(activeSessionId);
          meta.wasWorkingInBackground = false;
          meta.tailSinceEnter = replayClean.slice(-1400);
          if (detectWaitingForInteraction(meta.tailSinceEnter, currentSessionProfile)) {
            meta.latchedWaiting = true;
            updateSessionActivityState(activeSessionId, "waiting_input");
          } else {
            meta.latchedWaiting = false;
            updateSessionActivityState(activeSessionId, "idle");
          }
        } else if (msg.type === "output") {
          let decodedChunk = "";
          if (msg.data_b64) {
            const bytes = decodeBase64Utf8(msg.data_b64);
            term.write(bytes);
            decodedChunk = new TextDecoder("utf-8").decode(bytes);
          } else if (msg.data) {
            term.write(msg.data);
            decodedChunk = msg.data;
          }
          const cleanChunk = stripAnsiForActivity(decodedChunk);
          if (cleanChunk.trim().length > 0) {
            const meta = getOrInitActivityMeta(activeSessionId);
            meta.lastOutputAt = Date.now();
            meta.tailSinceEnter = (meta.tailSinceEnter + "\n" + cleanChunk).slice(
              -1800
            );
            updateSessionActivityState(activeSessionId, "working");
            scheduleOutputSettleCheck(950);
          }
        } else if (msg.type === "exit") {
          sessionExitedNormally = true;
          term.writeln(
            `\r\n\x1b[33m[Processo encerrado com código ${msg.exit_code ?? 0}]\x1b[0m`
          );
          setSessions((prev) =>
            prev.map((s) =>
              s.id === activeSessionId
                ? { ...s, is_alive: false, exit_code: msg.exit_code ?? 0 }
                : s
            )
          );
        } else if (msg.type === "error") {
          term.writeln(`\r\n\x1b[31m[Erro: ${msg.message || "Falha no canal PTY"}]\x1b[0m`);
        }
      } catch {
        // Ignora frames malformados
      }
    };

    ws.onclose = () => {
      setWsStatus("disconnected");
      if (!isEffectDisposed && !sessionExitedNormally) {
        reconnectCounterRef.current += 1;
        const delayMs = Math.min(5000, 1200 * reconnectCounterRef.current);
        autoReconnectTimer = window.setTimeout(() => {
          autoReconnectTimer = null;
          if (isEffectDisposed || sessionExitedNormally) return;
          void (async () => {
            await refreshAccessTokenSilently();
            if (!isEffectDisposed && !sessionExitedNormally) {
              setReconnectTrigger((n) => n + 1);
            }
          })();
        }, delayMs);
      }
    };

    ws.onerror = () => {
      setWsStatus("disconnected");
    };

    // eslint-disable-next-line no-control-regex
    const SGR_MOUSE_RE = /^\x1b\[<(\d+);(\d+);(\d+)([Mm])$/;
    // eslint-disable-next-line no-control-regex
    const TERM_PROBE_REPLY_RE = /^(?:\x1b\[\?[\d;]+c|\x1b\[\?\d+;\d+\$y|\x1b\]1[01];rgb:[^\x07\x1b]*(?:\x07|\x1b\\)|\x1bP>\|[^\x1b]*\x1b\\)+$/;
    let lastOnDataText = "";
    let lastOnDataAt = 0;

    const dataDisposable = term.onData((data) => {
      if (SGR_MOUSE_RE.test(data) || TERM_PROBE_REPLY_RE.test(data)) {
        return;
      }
      if (isReplaying && data.startsWith("\x1b")) {
        return;
      }
      lastOnDataText = data;
      lastOnDataAt = performance.now();
      sendInputOverWs(data);
    });

    const textarea = term.textarea;
    let compositionTimer: number | null = null;
    const onCompositionEnd = (e: CompositionEvent) => {
      const committed = e.data;
      if (!committed) return;
      compositionTimer = window.setTimeout(() => {
        compositionTimer = null;
        const recentlySent =
          lastOnDataText === committed && performance.now() - lastOnDataAt < 80;
        if (!recentlySent) {
          sendInputOverWs(committed);
          if (textarea) {
            textarea.value = "";
          }
        }
      }, 0);
    };
    textarea?.addEventListener("compositionend", onCompositionEnd);

    const resizeDisposable = term.onResize(({ cols, rows }) => {
      if (ws.readyState === WebSocket.OPEN && (cols !== lastSentCols || rows !== lastSentRows)) {
        lastSentCols = cols;
        lastSentRows = rows;
        ws.send(JSON.stringify({ type: "resize", cols, rows }));
      }
    });

    let resizeRaf: number | null = null;
    const resizeObserver = new ResizeObserver(() => {
      if (resizeRaf !== null) {
        window.cancelAnimationFrame(resizeRaf);
      }
      resizeRaf = window.requestAnimationFrame(() => {
        resizeRaf = null;
        try {
          fitAddon.fit();
        } catch {
          // Ignora
        }
      });
    });
    resizeObserver.observe(container);

    const onWindowFocus = () => {
      const active = document.activeElement;
      if (
        !active ||
        active === document.body ||
        active === document.documentElement ||
        container.contains(active)
      ) {
        term.focus();
      }
    };
    window.addEventListener("focus", onWindowFocus);

    const pingTimer = window.setInterval(() => {
      if (ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: "ping" }));
      }
    }, 20000);

    return () => {
      isEffectDisposed = true;
      window.clearInterval(pingTimer);
      window.removeEventListener("focus", onWindowFocus);
      if (autoReconnectTimer !== null) {
        window.clearTimeout(autoReconnectTimer);
      }
      if (resizeRaf !== null) {
        window.cancelAnimationFrame(resizeRaf);
      }
      if (compositionTimer !== null) {
        window.clearTimeout(compositionTimer);
      }
      if (outputSettleTimer !== null) {
        window.clearTimeout(outputSettleTimer);
      }
      textarea?.removeEventListener("compositionend", onCompositionEnd);
      container.removeEventListener("keydown", imeCompositionGuard, true);
      themeMutationObserver.disconnect();
      resizeObserver.disconnect();
      dataDisposable.dispose();
      resizeDisposable.dispose();
      try {
        ws.close();
      } catch {
        // Ignora
      }
      term.dispose();
      xtermRef.current = null;
      fitAddonRef.current = null;
      wsRef.current = null;
    };
  }, [
    isEmulatorSlice,
    workspaceId,
    activeSessionId,
    reconnectTrigger,
    activeSlice,
    getOrInitActivityMeta,
    updateSessionActivityState,
  ]);

  const sendRawInput = useCallback(
    (raw: string) => {
      const ws = wsRef.current;
      if (ws && ws.readyState === WebSocket.OPEN) {
        if (activeSessionId) {
          const meta = getOrInitActivityMeta(activeSessionId);
          meta.wasWorkingInBackground = false;
          if (raw.includes("\r") || raw.includes("\n")) {
            meta.lastEnterAt = Date.now();
            meta.tailSinceEnter = "";
            meta.latchedWaiting = false;
            updateSessionActivityState(activeSessionId, "working");
          } else if (meta.latchedWaiting) {
            meta.latchedWaiting = false;
            updateSessionActivityState(activeSessionId, "working");
          }
        }
        ws.send(
          JSON.stringify({
            type: "input",
            data_b64: encodeUtf8Base64(raw),
          })
        );
        xtermRef.current?.focus();
      }
    },
    [activeSessionId, getOrInitActivityMeta, updateSessionActivityState]
  );

  const handleCopySelection = useCallback(async () => {
    const sel = xtermRef.current?.getSelection() || "";
    if (!sel) return;
    try {
      await navigator.clipboard.writeText(sel);
      setCopiedFeedback(true);
      window.setTimeout(() => setCopiedFeedback(false), 1800);
      xtermRef.current?.focus();
    } catch {
      // Ignora
    }
  }, []);

  const handlePasteClipboard = useCallback(async () => {
    try {
      const text = await navigator.clipboard.readText();
      if (text) {
        sendRawInput(text);
        setPastedFeedback(true);
        window.setTimeout(() => setPastedFeedback(false), 1800);
      }
      xtermRef.current?.focus();
    } catch {
      // Ignora
    }
  }, [sendRawInput]);

  const toggleFullscreen = useCallback(() => {
    setIsFullscreen((prev) => {
      const next = !prev;
      window.requestAnimationFrame(() => {
        try {
          fitAddonRef.current?.fit();
        } catch {
          // Ignora
        }
        xtermRef.current?.focus();
      });
      return next;
    });
  }, []);

  // Perfis de Agentes de IA (Hermes, Agy e futuros agentes registrados no catálogo)
  const agentProfiles = useMemo<TerminalProfileInfo[]>(() => {
    const fromCatalog = (catalog?.profiles || []).filter((p) =>
      p.badge.toLowerCase().includes("agente")
    );
    if (fromCatalog.length > 0) return fromCatalog;
    return [
      {
        id: "hermes",
        label: "Hermes Agent TUI",
        description: "Terminal interativo oficial do Hermes Agent no servidor agy1.",
        default_cwd: getDefaultTerminalCwd(),
        badge: "Agente IA",
        available: true,
      },
      {
        id: "agy",
        label: "Gemini (Agy)",
        description: "Assistente de código Gemini / Antigravity CLI (agy) no servidor agy1.",
        default_cwd: getDefaultTerminalCwd(),
        badge: "Agente IA",
        available: true,
      },
      {
        id: "claude",
        label: "Claude",
        description: "Agente autônomo Claude Code CLI (Anthropic) no servidor agy1.",
        default_cwd: getDefaultTerminalCwd(),
        badge: "Agente IA",
        available: true,
      },
      {
        id: "codex",
        label: "Codex",
        description: "Agente autônomo OpenAI Codex CLI (codex) no servidor agy1.",
        default_cwd: getDefaultTerminalCwd(),
        badge: "Agente IA",
        available: true,
      },
      {
        id: "opencode",
        label: "OpenCode",
        description: "Agente autônomo OpenCode CLI (opencode) no servidor agy1.",
        default_cwd: getDefaultTerminalCwd(),
        badge: "Agente IA",
        available: true,
      },
    ];
  }, [catalog]);

  // Perfis de Console Operacional (Bash Host e Container Shell)
  const consoleProfiles = useMemo<TerminalProfileInfo[]>(() => {
    const fromCatalog = (catalog?.profiles || []).filter(
      (p) => !p.badge.toLowerCase().includes("agente")
    );
    if (fromCatalog.length > 0) return fromCatalog;
    return [
      {
        id: "host_bash",
        label: "Bash Host (agy1)",
        description: "Shell Bash interativo no servidor host agy1.",
        default_cwd: getDefaultTerminalCwd(),
        badge: "Host agy1",
        available: true,
      },
      {
        id: "container_shell",
        label: "Container Shell (API)",
        description: "Shell de diagnóstico dentro do container da API.",
        default_cwd: "/app",
        badge: "Container",
        available: true,
      },
    ];
  }, [catalog]);

  // Abas segmentadas por Executor (Todos | Agente: Hermes | Agente: Gemini (Agy) | ... | Console Bash)
  const snippetExecutorTabs = useMemo<FilterShortcutTab[]>(() => {
    const agentTabs: FilterShortcutTab[] = agentProfiles.map((prof) => {
      const shortName =
        prof.id === "hermes"
          ? "Agente: Hermes"
          : prof.id === "agy"
            ? "Agente: Gemini (Agy)"
            : prof.id === "claude"
              ? "Agente: Claude"
              : prof.id === "codex"
                ? "Agente: Codex"
                : prof.id === "opencode"
                  ? "Agente: OpenCode"
                  : `Agente: ${prof.label}`;
      return {
        id: `agent:${prof.id}`,
        label: shortName,
        count: snippets.filter((s) => s.target_profile === prof.id).length,
      };
    });

    const consoleCount = snippets.filter(
      (s) => !isAgentExecutorProfile(s.target_profile, catalog?.profiles)
    ).length;

    return [
      { id: "all", label: "Todos", count: snippets.length },
      ...agentTabs,
      { id: "console", label: "Console (Bash)", count: consoleCount },
    ];
  }, [agentProfiles, snippets, catalog]);

  const filteredSnippets = useMemo(() => {
    const q = snippetSearch.trim().toLowerCase();
    return snippets.filter((s) => {
      if (snippetExecutorFilter.startsWith("agent:")) {
        const targetAgent = snippetExecutorFilter.replace("agent:", "");
        if (s.target_profile !== targetAgent) return false;
      } else if (snippetExecutorFilter === "console") {
        if (isAgentExecutorProfile(s.target_profile, catalog?.profiles)) {
          return false;
        }
      }
      if (snippetCategoryFilter !== "all" && s.category !== snippetCategoryFilter) {
        return false;
      }
      if (!q) return true;
      return (
        s.title.toLowerCase().includes(q) ||
        s.command.toLowerCase().includes(q) ||
        s.description.toLowerCase().includes(q)
      );
    });
  }, [snippets, snippetExecutorFilter, snippetCategoryFilter, snippetSearch, catalog]);

  // Comandos Rápidos filtrados para o Agente ou Console que está aberto em tela
  const currentScreenSnippetsCount = useMemo(() => {
    if (activeSlice === "hermes") {
      return snippets.filter((s) => s.target_profile === "hermes").length;
    }
    if (activeSlice === "agy") {
      return snippets.filter((s) => s.target_profile === "agy").length;
    }
    if (activeSlice === "claude") {
      return snippets.filter((s) => s.target_profile === "claude").length;
    }
    if (activeSlice === "codex") {
      return snippets.filter((s) => s.target_profile === "codex").length;
    }
    if (activeSlice === "opencode") {
      return snippets.filter((s) => s.target_profile === "opencode").length;
    }
    return snippets.filter(
      (s) => s.target_profile === "host_bash" || s.target_profile === "container_shell"
    ).length;
  }, [activeSlice, snippets]);

  const inScreenQuickCommands = useMemo(() => {
    const q = quickCommandsSearch.trim().toLowerCase();
    return snippets.filter((s) => {
      if (quickCommandsScope === "current") {
        if (activeSlice === "hermes" && s.target_profile !== "hermes") return false;
        if (activeSlice === "agy" && s.target_profile !== "agy") return false;
        if (activeSlice === "claude" && s.target_profile !== "claude") return false;
        if (activeSlice === "codex" && s.target_profile !== "codex") return false;
        if (activeSlice === "opencode" && s.target_profile !== "opencode") return false;
        if (
          activeSlice === "console" &&
          s.target_profile !== "host_bash" &&
          s.target_profile !== "container_shell"
        ) {
          return false;
        }
      }
      if (!q) return true;
      return (
        s.title.toLowerCase().includes(q) ||
        s.command.toLowerCase().includes(q) ||
        s.description.toLowerCase().includes(q)
      );
    });
  }, [snippets, quickCommandsScope, activeSlice, quickCommandsSearch]);

  // Executa ou insere um Comando Rápido diretamente no Agente/Console aberto em tela sem sair da tela
  const handleExecuteSnippetInActiveScreen = useCallback(
    async (snippet: TerminalSnippetItem, executeImmediately: boolean) => {
      const ws = wsRef.current;
      if (ws && ws.readyState === WebSocket.OPEN && activeSession?.is_alive) {
        const textToSend = executeImmediately
          ? snippet.command.endsWith("\r") || snippet.command.endsWith("\n")
            ? snippet.command
            : `${snippet.command}\r`
          : snippet.command;
        sendRawInput(textToSend);
        setIsQuickCommandsOpen(false);
        window.requestAnimationFrame(() => {
          xtermRef.current?.focus();
        });
        return;
      }
      await handleTriggerSnippet(snippet, executeImmediately);
      setIsQuickCommandsOpen(false);
      window.requestAnimationFrame(() => {
        xtermRef.current?.focus();
      });
    },
    [activeSession, sendRawInput, handleTriggerSnippet]
  );

  // =========================================================================
  // LÓGICA DO MODAL EDITOR DE PROMPT (GESTOR DE PROMPT — 1º PASSO)
  // =========================================================================
  const recordPromptInHistory = useCallback(
    (
      rawPrompt: string,
      targetProf: TerminalProfileType,
      executedImmediately: boolean
    ) => {
      const clean = rawPrompt.trim();
      if (!clean) return;
      const entry: PromptHistoryEntry = {
        id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
        prompt: clean,
        target_profile: targetProf,
        estimated_tokens: estimatePromptTokens(clean),
        char_count: clean.length,
        sent_at: Date.now(),
        executed_immediately: executedImmediately,
      };
      setPromptHistory((prev) => {
        const deduplicated = prev.filter((item) => item.prompt !== clean);
        const next = [entry, ...deduplicated].slice(0, 25);
        try {
          localStorage.setItem(promptHistoryStorageKey, JSON.stringify(next));
        } catch {
          // Ignora
        }
        return next;
      });
    },
    [promptHistoryStorageKey]
  );

  const handleClearPromptHistory = useCallback(() => {
    setPromptHistory([]);
    try {
      localStorage.removeItem(promptHistoryStorageKey);
    } catch {
      // Ignora
    }
  }, [promptHistoryStorageKey]);

  const handleToggleSlashCommand = useCallback((cmd: string) => {
    setPromptDraft((prev) => {
      const trimmed = prev.trimStart();
      if (trimmed.startsWith(`${cmd} `) || trimmed === cmd) {
        return trimmed.slice(cmd.length).trimStart();
      }
      const existingSlash = PROMPT_SLASH_SHORTCUTS.find(
        (s) => trimmed.startsWith(`${s.command} `) || trimmed === s.command
      );
      if (existingSlash) {
        const rest = trimmed.slice(existingSlash.command.length).trimStart();
        return rest ? `${cmd} ${rest}` : `${cmd} `;
      }
      return trimmed ? `${cmd} ${trimmed}` : `${cmd} `;
    });
    window.requestAnimationFrame(() => {
      promptTextareaRef.current?.focus();
    });
  }, []);

  const handleAppendPromptBlock = useCallback((template: string) => {
    setPromptDraft((prev) => {
      const trimmedEnd = prev.replace(/[ \t]+$/g, "");
      if (!trimmedEnd) return template;
      const sep = trimmedEnd.endsWith("\n") ? "" : "\n";
      return `${trimmedEnd}${sep}${template}`;
    });
    window.requestAnimationFrame(() => {
      const el = promptTextareaRef.current;
      if (el) {
        el.focus();
        el.selectionStart = el.value.length;
        el.selectionEnd = el.value.length;
      }
    });
  }, []);

  const handleCompactPromptDraft = useCallback(() => {
    const { text, savedTokens, savedChars } = compactPromptForTokenEconomy(promptDraft);
    setPromptDraft(text);
    if (savedChars > 0) {
      setPromptTokensSavedTotal((prev) => prev + savedTokens);
      setPromptSavedFeedback(
        `Prompt enxugado: -${savedTokens} ~tokens (-${savedChars} caracteres)`
      );
    } else {
      setPromptSavedFeedback("O prompt já está enxuto e livre de ruídos.");
    }
    window.setTimeout(() => setPromptSavedFeedback(null), 3200);
  }, [promptDraft]);

  const handleOpenSnippetInPromptEditor = useCallback(
    (snippet: TerminalSnippetItem) => {
      setPromptDraft(snippet.command);
      setIsQuickCommandsOpen(false);
      setIsPromptEditorOpen(true);
      window.requestAnimationFrame(() => {
        promptTextareaRef.current?.focus();
      });
    },
    []
  );

  const handleSaveDraftAsFavorite = useCallback(async () => {
    const cleanPrompt = promptDraft.trim();
    const cleanTitle = quickFavoriteTitle.trim();
    if (!workspaceId || !cleanPrompt || !cleanTitle) return;

    const targetProf = getDefaultProfileForSlice(activeSlice);
    setIsQuickSavingFavorite(true);
    setErrorMessage(null);
    try {
      const res = await AXIOS_INSTANCE.post<TerminalSnippetItem>(
        `/api/v1/workspaces/${workspaceId}/terminal/snippets`,
        {
          title: cleanTitle,
          command: cleanPrompt,
          description: `Curado no Editor de Prompt (~${estimatePromptTokens(cleanPrompt)} tokens)`,
          category: quickFavoriteCategory,
          target_profile: targetProf,
          cwd: resolveDefaultCwdForProfile(targetProf),
          auto_execute: false,
        }
      );
      setSnippets((prev) => [res.data, ...prev]);
      setQuickFavoriteTitle("");
      setShowSaveFavoriteForm(false);
      setPromptSideTab("favorites");
      setPromptSavedFeedback("Salvo nos Prompts Favoritos deste agente!");
      window.setTimeout(() => setPromptSavedFeedback(null), 3000);
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Não foi possível salvar o prompt como favorito.";
      setErrorMessage(detail);
    } finally {
      setIsQuickSavingFavorite(false);
    }
  }, [
    workspaceId,
    promptDraft,
    quickFavoriteTitle,
    quickFavoriteCategory,
    activeSlice,
    resolveDefaultCwdForProfile,
  ]);

  const handleSendCuratedPrompt = useCallback(
    async (executeImmediately: boolean) => {
      const cleanPrompt = promptDraft.trim();
      if (!cleanPrompt || !workspaceId) return;

      const targetProf =
        activeSession?.profile || getDefaultProfileForSlice(activeSlice);
      recordPromptInHistory(cleanPrompt, targetProf, executeImmediately);

      const ws = wsRef.current;
      if (
        isEmulatorSlice &&
        ws &&
        ws.readyState === WebSocket.OPEN &&
        activeSession?.is_alive
      ) {
        const payload = executeImmediately
          ? cleanPrompt.endsWith("\r") || cleanPrompt.endsWith("\n")
            ? cleanPrompt
            : `${cleanPrompt}\r`
          : cleanPrompt;
        sendRawInput(payload);
        setIsPromptEditorOpen(false);
        setIsQuickCommandsOpen(false);
        window.requestAnimationFrame(() => {
          xtermRef.current?.focus();
        });
        return;
      }

      setIsSendingPrompt(true);
      setErrorMessage(null);
      try {
        let targetSession =
          sessions.find((s) => s.is_alive && s.profile === targetProf) || null;
        if (!targetSession) {
          targetSession = await handleSpawnSession(
            targetProf,
            resolveDefaultCwdForProfile(targetProf),
            undefined,
            false
          );
        }
        if (!targetSession) return;

        await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${workspaceId}/terminal/sessions/${targetSession.id}/input`,
          {
            data: cleanPrompt,
            append_newline: executeImmediately,
          }
        );

        if (executeImmediately) {
          const meta = getOrInitActivityMeta(targetSession.id);
          meta.lastEnterAt = Date.now();
          meta.tailSinceEnter = "";
          meta.latchedWaiting = false;
          meta.wasWorkingInBackground = false;
          updateSessionActivityState(targetSession.id, "working");
        }

        setActiveSessionId(targetSession.id);
        setIsPromptEditorOpen(false);
        setIsQuickCommandsOpen(false);
        navigate(getSliceRouteForProfile(targetSession.profile));
        window.requestAnimationFrame(() => {
          xtermRef.current?.focus();
        });
      } catch (err: unknown) {
        const detail =
          (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
          "Não foi possível enviar o prompt curado para o terminal.";
        setErrorMessage(detail);
      } finally {
        setIsSendingPrompt(false);
      }
    },
    [
      promptDraft,
      workspaceId,
      activeSession,
      activeSlice,
      recordPromptInHistory,
      isEmulatorSlice,
      sendRawInput,
      sessions,
      handleSpawnSession,
      resolveDefaultCwdForProfile,
      getOrInitActivityMeta,
      updateSessionActivityState,
      navigate,
    ]
  );

  const filteredCwds = useMemo(() => {
    const list = catalog?.allowed_cwds || [];
    const q = cwdSearch.trim().toLowerCase();
    if (!q) return list;
    return list.filter(
      (c) => c.label.toLowerCase().includes(q) || c.path.toLowerCase().includes(q)
    );
  }, [catalog, cwdSearch]);

  // Reinicia guarda de auto-spawn sempre que o usuário troca de menu na sidebar
  useEffect(() => {
    autoSpawnedSliceRef.current = null;
  }, [activeSlice]);

  // Zero-click auto-spawn ao abrir os menus dedicados `/app/agentico/hermes`, `/app/agentico/agy`, `/app/agentico/claude` ou `/app/agentico/console`
  useEffect(() => {
    if (
      !hasLoadedCatalog ||
      isLoading ||
      isSpawning ||
      (requestedSessionId && consumedQuerySessionRef.current !== requestedSessionId) ||
      (activeSlice !== "hermes" &&
        activeSlice !== "agy" &&
        activeSlice !== "claude" &&
        activeSlice !== "codex" &&
        activeSlice !== "opencode" &&
        activeSlice !== "console")
    ) {
      return;
    }
    if (visibleSessions.length === 0 && autoSpawnedSliceRef.current !== activeSlice) {
      autoSpawnedSliceRef.current = activeSlice;
      const targetProfile = getDefaultProfileForSlice(activeSlice);
      const defaultCwd = resolveDefaultCwdForProfile(targetProfile);
      void handleSpawnSession(targetProfile, defaultCwd, undefined, false);
    }
  }, [
    hasLoadedCatalog,
    isLoading,
    isSpawning,
    requestedSessionId,
    activeSlice,
    visibleSessions.length,
    resolveDefaultCwdForProfile,
    handleSpawnSession,
  ]);


  const sharedModals = (
    <>
      <SnippetFormModal
        open={isSnippetModalOpen}
        editingSnippet={editingSnippet}
        catalog={catalog}
        agentProfiles={agentProfiles}
        consoleProfiles={consoleProfiles}
        snippetProfile={snippetProfile}
        setSnippetProfile={setSnippetProfile}
        snippetTitle={snippetTitle}
        setSnippetTitle={setSnippetTitle}
        snippetCommand={snippetCommand}
        setSnippetCommand={setSnippetCommand}
        snippetDescription={snippetDescription}
        setSnippetDescription={setSnippetDescription}
        snippetCategory={snippetCategory}
        setSnippetCategory={setSnippetCategory}
        snippetCwd={snippetCwd}
        setSnippetCwd={setSnippetCwd}
        snippetAutoExecute={snippetAutoExecute}
        setSnippetAutoExecute={setSnippetAutoExecute}
        isSavingSnippet={isSavingSnippet}
        onClose={() => setIsSnippetModalOpen(false)}
        onSave={() => void handleSaveSnippet()}
      />
      <CloseSessionConfirmModal
        pendingCloseSession={pendingCloseSession}
        onCancel={() => setPendingCloseSession(null)}
        onConfirmClose={(targetId, unfinishedAction) => {
          setPendingCloseSession(null);
          void handleCloseSession(targetId, unfinishedAction);
        }}
      />
      <PromptCuratorModal
        open={isPromptEditorOpen}
        activeSession={activeSession}
        activeSlice={activeSlice}
        visibleSessions={visibleSessions}
        snippets={snippets}
        promptDraft={promptDraft}
        setPromptDraft={setPromptDraft}
        promptTextareaRef={promptTextareaRef}
        promptSideTab={promptSideTab}
        setPromptSideTab={setPromptSideTab}
        promptSideSearch={promptSideSearch}
        setPromptSideSearch={setPromptSideSearch}
        promptHistory={promptHistory}
        promptSavedFeedback={promptSavedFeedback}
        setPromptSavedFeedback={setPromptSavedFeedback}
        promptTokensSavedTotal={promptTokensSavedTotal}
        showSaveFavoriteForm={showSaveFavoriteForm}
        setShowSaveFavoriteForm={setShowSaveFavoriteForm}
        quickFavoriteTitle={quickFavoriteTitle}
        setQuickFavoriteTitle={setQuickFavoriteTitle}
        quickFavoriteCategory={quickFavoriteCategory}
        setQuickFavoriteCategory={setQuickFavoriteCategory}
        isQuickSavingFavorite={isQuickSavingFavorite}
        isSendingPrompt={isSendingPrompt}
        onClose={() => setIsPromptEditorOpen(false)}
        onCompactDraft={handleCompactPromptDraft}
        onToggleSlashCommand={handleToggleSlashCommand}
        onAppendPromptBlock={handleAppendPromptBlock}
        onSaveDraftAsFavorite={() => void handleSaveDraftAsFavorite()}
        onClearPromptHistory={handleClearPromptHistory}
        onSendCuratedPrompt={(execNow) => void handleSendCuratedPrompt(execNow)}
      />
    </>
  );

  if (!isEmulatorSlice) {
    return (
      <TerminalManagementSections
        activeSlice={activeSlice}
        errorMessage={errorMessage}
        setErrorMessage={setErrorMessage}
        catalog={catalog}
        sessions={sessions}
        sessionActivityStates={sessionActivityStates}
        isSpawning={isSpawning}
        snippetExecutorTabs={snippetExecutorTabs}
        snippetExecutorFilter={snippetExecutorFilter}
        setSnippetExecutorFilter={setSnippetExecutorFilter}
        snippetSearch={snippetSearch}
        setSnippetSearch={setSnippetSearch}
        snippetCategoryFilter={snippetCategoryFilter}
        setSnippetCategoryFilter={setSnippetCategoryFilter}
        filteredSnippets={filteredSnippets}
        isRunningSnippetId={isRunningSnippetId}
        copiedSnippetId={copiedSnippetId}
        setCopiedSnippetId={setCopiedSnippetId}
        cwdSearch={cwdSearch}
        setCwdSearch={setCwdSearch}
        filteredCwds={filteredCwds}
        navigate={navigate}
        setActiveSessionId={setActiveSessionId}
        openCreateSnippetModal={() => openCreateSnippetModal()}
        openEditSnippetModal={openEditSnippetModal}
        openDuplicateSnippetModal={openDuplicateSnippetModal}
        onOpenPromptEditor={() => setIsPromptEditorOpen(true)}
        onOpenSnippetInPromptEditor={handleOpenSnippetInPromptEditor}
        onDeleteSnippet={(id) => void handleDeleteSnippet(id)}
        onTriggerSnippet={(snip, execNow) => void handleTriggerSnippet(snip, execNow)}
        onRefreshCatalog={() => void fetchCatalogSessionsAndSnippets()}
        onSpawnSession={(prof, cwd, title, nav) =>
          void handleSpawnSession(prof, cwd, title, nav)
        }
        onRequestCloseSession={requestCloseSession}
        modalsSlot={sharedModals}
      />
    );
  }

  // RENDERIZAÇÃO DAS FATIAS COM EMULADOR ATIVO (`console`, `hermes`, `agy`, `claude`, `codex`, `opencode`)
  // =========================================================================
  const sliceHeaderLabel =
    activeSlice === "hermes"
      ? "Hermes"
      : activeSlice === "agy"
        ? "Gemini (Agy)"
        : activeSlice === "claude"
          ? "Claude"
          : activeSlice === "codex"
            ? "Codex"
            : activeSlice === "opencode"
              ? "OpenCode"
              : "Console";

  const activeEmulatorSliceId =
    activeSlice === "hermes"
      ? "terminal_hermes"
      : activeSlice === "agy"
        ? "terminal_agy"
        : activeSlice === "claude"
          ? "terminal_claude"
          : activeSlice === "codex"
            ? "terminal_codex"
            : activeSlice === "opencode"
              ? "terminal_opencode"
              : "terminal";

  const activeEmulatorSliceSlug =
    activeSlice === "hermes"
      ? "app/terminal/hermes"
      : activeSlice === "agy"
        ? "app/terminal/agy"
        : activeSlice === "claude"
          ? "app/terminal/claude"
          : activeSlice === "codex"
            ? "app/terminal/codex"
            : activeSlice === "opencode"
              ? "app/terminal/opencode"
              : "app/terminal/console";

  return (
    <div
      className={cn(
        "flex flex-col overflow-hidden bg-background text-foreground",
        isFullscreen
          ? "fixed inset-0 z-50 h-screen w-screen"
          : "h-full min-h-0 flex-1 w-full"
      )}
    >
      {/* Barra Superior de Abas de Sessão PTY e Controles */}
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-border bg-card px-3 py-2">
        <div className="flex items-center gap-1.5 overflow-x-auto">
          <div className="mr-2 flex items-center gap-2 border-r border-border pr-3">
            <div className="flex h-7 w-7 items-center justify-center rounded-md bg-primary/15 text-primary">
              {activeSlice === "hermes" ? (
                <IconRobot className="h-4 w-4" />
              ) : activeSlice === "agy" ? (
                <IconSparkles className="h-4 w-4" />
              ) : activeSlice === "claude" ? (
                <IconCodeAsterisk className="h-4 w-4" />
              ) : activeSlice === "codex" ? (
                <IconBrandOpenai className="h-4 w-4" />
              ) : activeSlice === "opencode" ? (
                <IconSourceCode className="h-4 w-4" />
              ) : (
                <IconTerminal2 className="h-4 w-4" />
              )}
            </div>
            <div className="hidden sm:block">
              <span className="text-xs font-semibold text-foreground">
                {sliceHeaderLabel}
              </span>
            </div>
          </div>

          {visibleSessions.map((sess, idx) => {
            const isSelected = sess.id === activeSessionId;
            const tabLabel = formatDisplayTabLabel(sess, idx);
            const effectiveState: TerminalActivityState =
              sessionActivityStates[sess.id] || sess.activity_state || "idle";
            const { dotClassName, statusTitle } = getTabStatusIndicatorProps(
              sess.is_alive,
              effectiveState,
              sess.pid
            );
            const tabTooltip = formatAgentTabTooltip(sess, statusTitle);
            return (
              <div
                key={sess.id}
                role="button"
                tabIndex={0}
                title={tabTooltip}
                onClick={() => {
                  acknowledgeTabSelection(sess.id);
                  setActiveSessionId(sess.id);
                  window.requestAnimationFrame(() => {
                    xtermRef.current?.focus();
                  });
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    acknowledgeTabSelection(sess.id);
                    setActiveSessionId(sess.id);
                    window.requestAnimationFrame(() => {
                      xtermRef.current?.focus();
                    });
                  }
                }}
                className={cn(
                  "group flex cursor-pointer items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-xs transition-colors",
                  isSelected
                    ? "border-primary/50 bg-primary/12 text-primary font-semibold shadow-2xs"
                    : "border-border bg-muted/40 text-muted-foreground hover:border-border hover:bg-muted hover:text-foreground"
                )}
              >
                <span
                  className={cn(
                    "h-2 w-2 rounded-full transition-colors",
                    dotClassName
                  )}
                  title={statusTitle}
                />
                <span className="font-mono font-semibold">{tabLabel}</span>
                <button
                  type="button"
                  onClick={(e) => requestCloseSession(sess, idx, e)}
                  className="ml-0.5 rounded p-0.5 text-muted-foreground opacity-70 hover:bg-destructive/15 hover:text-destructive group-hover:opacity-100"
                  title={getTerminalCloseTabTooltip(activeSlice, tabLabel)}
                >
                  <IconX className="h-3 w-3" />
                </button>
              </div>
            );
          })}

          <Button
            type="button"
            size="sm"
            variant="outline"
            disabled={isSpawning}
            onClick={() =>
              void handleSpawnSession(getDefaultProfileForSlice(activeSlice))
            }
            className="h-7 px-2.5 text-xs"
            title={getTerminalSpawnButtonTooltip(
              activeSlice,
              sliceHeaderLabel,
              sessions
            )}
          >
            <IconPlus className="mr-1 h-3.5 w-3.5" />
            {isSpawning ? "Abrindo..." : getTerminalSpawnButtonLabel(activeSlice)}
          </Button>
        </div>

        {/* Barra de Ações do Terminal (Ícones) */}
        <div className="flex flex-wrap items-center gap-1">
          {activeSession && (
            <>
              <div
                className="group relative inline-flex"
                title={
                  wsStatus === "connected"
                    ? `PID ${activeSession.pid} • ${activeSession.cwd}`
                    : wsStatus === "connecting"
                      ? `Conectando... • PID ${activeSession.pid} • ${activeSession.cwd}`
                      : `Desconectado • PID ${activeSession.pid} • ${activeSession.cwd}`
                }
              >
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  className={cn(
                    "h-7 w-7 p-0",
                    wsStatus === "connected"
                      ? "text-emerald-600 hover:bg-emerald-500/12 hover:text-emerald-600 dark:text-emerald-400"
                      : wsStatus === "connecting"
                        ? "text-amber-600 hover:bg-amber-500/12 hover:text-amber-600 dark:text-amber-400"
                        : "text-destructive hover:bg-destructive/12 hover:text-destructive"
                  )}
                  aria-label={
                    wsStatus === "connected"
                      ? `PID ${activeSession.pid} • ${activeSession.cwd}`
                      : wsStatus === "connecting"
                        ? `Conectando... • PID ${activeSession.pid} • ${activeSession.cwd}`
                        : `Desconectado • PID ${activeSession.pid} • ${activeSession.cwd}`
                  }
                >
                  <IconInfoCircle className="h-4 w-4" />
                </Button>
                <div
                  role="tooltip"
                  className="pointer-events-none invisible absolute right-0 top-full z-50 mt-1.5 whitespace-nowrap rounded-md border border-border bg-popover px-2.5 py-1 text-[11px] font-medium text-popover-foreground opacity-0 shadow-md transition-opacity duration-150 group-hover:visible group-hover:opacity-100"
                >
                  {wsStatus === "connected"
                    ? `PID ${activeSession.pid} • ${activeSession.cwd}`
                    : wsStatus === "connecting"
                      ? `Conectando... • PID ${activeSession.pid} • ${activeSession.cwd}`
                      : `Desconectado • PID ${activeSession.pid} • ${activeSession.cwd}`}
                </div>
              </div>

              <Button
                type="button"
                size="sm"
                variant="ghost"
                onClick={() => void handleCopySelection()}
                className="h-7 w-7 p-0 text-muted-foreground hover:bg-muted hover:text-foreground"
                title="Copiar texto selecionado"
                aria-label="Copiar texto selecionado"
              >
                {copiedFeedback ? (
                  <IconCheck className="h-4 w-4 text-emerald-500" />
                ) : (
                  <IconCopy className="h-4 w-4" />
                )}
              </Button>

              <Button
                type="button"
                size="sm"
                variant="ghost"
                onClick={() => void handlePasteClipboard()}
                className="h-7 w-7 p-0 text-muted-foreground hover:bg-muted hover:text-foreground"
                title="Colar da área de transferência"
                aria-label="Colar da área de transferência"
              >
                {pastedFeedback ? (
                  <IconCheck className="h-4 w-4 text-emerald-500" />
                ) : (
                  <IconClipboard className="h-4 w-4" />
                )}
              </Button>

              <Button
                type="button"
                size="sm"
                variant="ghost"
                onClick={() => setReconnectTrigger((n) => n + 1)}
                className="h-7 w-7 p-0 text-muted-foreground hover:bg-muted hover:text-foreground"
                title="Reconectar sessão"
                aria-label="Reconectar sessão"
              >
                <IconPlugConnected className="h-4 w-4" />
              </Button>
            </>
          )}

          <div
            className="group relative inline-flex"
            title={`Editor de Prompt — Curar e economizar tokens (${sliceHeaderLabel})`}
          >
            <Button
              type="button"
              size="sm"
              variant={isPromptEditorOpen ? "default" : "outline"}
              onClick={() => setIsPromptEditorOpen(true)}
              className="h-7 gap-1.5 px-2.5 text-xs"
              aria-label="Editor de Prompt"
            >
              <IconEdit className="h-3.5 w-3.5 text-primary" />
              <span className="hidden sm:inline">Editor de Prompt</span>
            </Button>
            <div
              role="tooltip"
              className="pointer-events-none invisible absolute right-0 top-full z-50 mt-1.5 whitespace-nowrap rounded-md border border-border bg-popover px-2.5 py-1 text-[11px] font-medium text-popover-foreground opacity-0 shadow-md transition-opacity duration-150 group-hover:visible group-hover:opacity-100"
            >
              Editor de Prompt — Curar e Economizar Tokens
            </div>
          </div>

          <div
            className="group relative inline-flex"
            title={`Comandos Rápidos (${currentScreenSnippetsCount}) — ${sliceHeaderLabel}`}
          >
            <Button
              type="button"
              size="sm"
              variant={isQuickCommandsOpen ? "default" : "ghost"}
              onClick={() => setIsQuickCommandsOpen((prev) => !prev)}
              className={cn(
                "h-7 w-7 p-0",
                !isQuickCommandsOpen &&
                  "text-muted-foreground hover:bg-muted hover:text-foreground"
              )}
              aria-label={`Comandos Rápidos (${currentScreenSnippetsCount})`}
            >
              <IconBolt className="h-4 w-4" />
            </Button>
            <div
              role="tooltip"
              className="pointer-events-none invisible absolute right-0 top-full z-50 mt-1.5 whitespace-nowrap rounded-md border border-border bg-popover px-2.5 py-1 text-[11px] font-medium text-popover-foreground opacity-0 shadow-md transition-opacity duration-150 group-hover:visible group-hover:opacity-100"
            >
              Comandos Rápidos ({currentScreenSnippetsCount})
            </div>
          </div>

          <Button
            type="button"
            size="sm"
            variant="ghost"
            onClick={toggleFullscreen}
            className="h-7 w-7 p-0 text-muted-foreground hover:bg-muted hover:text-foreground"
            title={isFullscreen ? "Restaurar tamanho padrão" : "Tela cheia"}
            aria-label={isFullscreen ? "Restaurar tamanho padrão" : "Tela cheia"}
          >
            {isFullscreen ? (
              <IconMinimize className="h-4 w-4 text-primary" />
            ) : (
              <IconMaximize className="h-4 w-4" />
            )}
          </Button>

          {activeSession && (
            <Button
              type="button"
              size="sm"
              variant="ghost"
              onClick={(e) =>
                requestCloseSession(
                  activeSession,
                  Math.max(
                    0,
                    visibleSessions.findIndex((s) => s.id === activeSession.id)
                  ),
                  e
                )
              }
              className="h-7 w-7 p-0 text-destructive hover:bg-destructive/15 hover:text-destructive"
              title="Encerrar sessão"
              aria-label="Encerrar sessão"
            >
              <IconPower className="h-4 w-4" />
            </Button>
          )}

          <button
            type="button"
            onClick={() => setIsSliceDrawerOpen(true)}
            title={`Configurações do Slice: ${sliceHeaderLabel}`}
            aria-label={`Configurações do Slice ${sliceHeaderLabel}`}
            className="ml-0.5 inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-border bg-card text-muted-foreground transition-colors hover:border-primary/40 hover:text-primary shadow-2xs"
          >
            <IconSettings size={15} stroke={1.8} />
          </button>
        </div>
      </div>

      {/* Menu Drawer de Configurações da Fatia (Hermes, Agy ou Console) */}
      <SliceSettingsDrawer
        open={isSliceDrawerOpen}
        onClose={() => setIsSliceDrawerOpen(false)}
        sliceId={activeEmulatorSliceId}
        sliceLabel={sliceHeaderLabel}
        sliceSlug={activeEmulatorSliceSlug}
      />

      {/* Mensagem de erro se houver */}
      {errorMessage && (
        <div className="flex items-center justify-between border-b border-destructive/30 bg-destructive/10 px-4 py-2 text-xs text-destructive">
          <span>{errorMessage}</span>
          <button
            type="button"
            onClick={() => setErrorMessage(null)}
            className="rounded p-1 hover:bg-destructive/20"
          >
            <IconX className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Área Principal + Painel de Execução Rápida em Tela */}
      <div className="relative flex flex-1 min-h-0 overflow-hidden">
        {activeSession ? (
          <div
            className="relative flex-1 min-h-0 overflow-hidden bg-background p-2"
            onClick={() => {
              if (!xtermRef.current?.hasSelection()) {
                xtermRef.current?.focus();
              }
            }}
          >
            <div
              ref={terminalHostRef}
              className="h-full w-full overflow-hidden rounded-lg border border-border bg-card p-1.5 shadow-inner"
            />
          </div>
        ) : (
          <div className="flex flex-1 min-h-0 flex-col items-center justify-center overflow-y-auto p-6">
            <div className="w-full max-w-md rounded-xl border border-border bg-card p-6 text-center shadow-sm space-y-4">
              <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-xl bg-primary/15 text-primary">
                {activeSlice === "hermes" ? (
                  <IconRobot className="h-6 w-6" />
                ) : activeSlice === "agy" ? (
                  <IconSparkles className="h-6 w-6" />
                ) : activeSlice === "claude" ? (
                  <IconCodeAsterisk className="h-6 w-6" />
                ) : activeSlice === "codex" ? (
                  <IconBrandOpenai className="h-6 w-6" />
                ) : activeSlice === "opencode" ? (
                  <IconSourceCode className="h-6 w-6" />
                ) : (
                  <IconTerminal2 className="h-6 w-6" />
                )}
              </div>
              <div className="space-y-1">
                <h2 className="text-sm font-semibold text-foreground">
                  {sliceHeaderLabel}
                </h2>
                <p className="text-xs text-muted-foreground">
                  {getTerminalEmptyStateMessage(
                    activeSlice,
                    sliceHeaderLabel,
                    isLoading || isSpawning
                  )}
                </p>
                <p className="font-mono text-[11px] text-muted-foreground">
                  cwd:{" "}
                  {resolveDefaultCwdForProfile(
                    getDefaultProfileForSlice(activeSlice)
                  )}
                </p>
              </div>
              <div className="pt-1">
                <Button
                  type="button"
                  size="sm"
                  disabled={isSpawning || isLoading}
                  onClick={() =>
                    void handleSpawnSession(getDefaultProfileForSlice(activeSlice))
                  }
                  className="h-8 px-4 text-xs"
                >
                  <IconPlus className="mr-1.5 h-3.5 w-3.5" />
                  {isSpawning
                    ? "Abrindo..."
                    : getTerminalSpawnButtonLabel(activeSlice)}
                </Button>
              </div>
            </div>
          </div>
        )}

        {/* Painel / Drawer Lateral de Execução Direta em Tela */}
        {isQuickCommandsOpen && (
          <div className="absolute inset-y-0 right-0 z-30 flex w-full max-w-md flex-col border-l border-border bg-card shadow-2xl">
            <div className="flex items-center justify-between border-b border-border px-4 py-3">
              <div className="min-w-0">
                <div className="flex items-center gap-1.5">
                  <IconBolt className="h-4 w-4 text-primary" />
                  <h3 className="truncate text-xs font-semibold text-foreground">
                    Comandos Rápidos — {sliceHeaderLabel}
                  </h3>
                </div>
                <p className="text-[11px] text-muted-foreground">
                  Execute direto no {sliceHeaderLabel} em tela ou insira no prompt.
                </p>
              </div>
              <div className="flex items-center gap-1">
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => {
                    setIsQuickCommandsOpen(false);
                    setIsPromptEditorOpen(true);
                  }}
                  className="h-7 px-2 text-[11px]"
                  title="Abrir o Editor de Prompt para redigir, estruturar e economizar tokens"
                >
                  <IconEdit className="mr-1 h-3 w-3 text-primary" />
                  Editor de Prompt
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() =>
                    openCreateSnippetModal(
                      activeSlice === "hermes"
                        ? "hermes"
                        : activeSlice === "agy"
                          ? "agy"
                          : activeSlice === "claude"
                            ? "claude"
                            : activeSlice === "codex"
                              ? "codex"
                              : activeSlice === "opencode"
                                ? "opencode"
                                : "host_bash"
                    )
                  }
                  className="h-7 px-2 text-[11px]"
                >
                  <IconPlus className="mr-1 h-3 w-3" />
                  Novo
                </Button>
                <button
                  type="button"
                  onClick={() => setIsQuickCommandsOpen(false)}
                  className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
                  title="Fechar painel"
                >
                  <IconX className="h-4 w-4" />
                </button>
              </div>
            </div>

            <div className="space-y-2 border-b border-border bg-muted/20 px-4 py-2.5">
              <div className="flex items-center justify-between gap-2">
                <div className="inline-flex rounded-md border border-border bg-background p-0.5">
                  <button
                    type="button"
                    onClick={() => setQuickCommandsScope("current")}
                    className={cn(
                      "rounded px-2.5 py-1 text-[11px] font-medium transition",
                      quickCommandsScope === "current"
                        ? "bg-primary text-primary-foreground"
                        : "text-muted-foreground hover:text-foreground"
                    )}
                  >
                    Deste Executor ({currentScreenSnippetsCount})
                  </button>
                  <button
                    type="button"
                    onClick={() => setQuickCommandsScope("all")}
                    className={cn(
                      "rounded px-2.5 py-1 text-[11px] font-medium transition",
                      quickCommandsScope === "all"
                        ? "bg-primary text-primary-foreground"
                        : "text-muted-foreground hover:text-foreground"
                    )}
                  >
                    Todos ({snippets.length})
                  </button>
                </div>

                <button
                  type="button"
                  onClick={() => {
                    setIsQuickCommandsOpen(false);
                    navigate("/ia/cmd");
                  }}
                  className="text-[11px] font-medium text-primary hover:underline"
                >
                  Gerenciar cadastro →
                </button>
              </div>

              <ClearableInput
                value={quickCommandsSearch}
                onChange={(e) => setQuickCommandsSearch(e.target.value)}
                onClear={() => setQuickCommandsSearch("")}
                placeholder={`Buscar comando para ${sliceHeaderLabel}...`}
                className="h-8 text-xs"
              />
            </div>

            <div className="flex-1 overflow-y-auto p-3 space-y-2.5">
              {inScreenQuickCommands.length === 0 ? (
                <div className="rounded-lg border border-dashed border-border p-6 text-center space-y-2">
                  <p className="text-xs font-medium text-foreground">
                    Nenhum comando vinculado a {sliceHeaderLabel}
                  </p>
                  <p className="text-[11px] text-muted-foreground">
                    Cadastre um comando rápido para este executor ou alterne para &ldquo;Todos&rdquo;.
                  </p>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() =>
                      openCreateSnippetModal(
                        activeSlice === "hermes"
                          ? "hermes"
                          : activeSlice === "agy"
                            ? "agy"
                            : activeSlice === "claude"
                              ? "claude"
                              : activeSlice === "codex"
                                ? "codex"
                                : activeSlice === "opencode"
                                  ? "opencode"
                                  : "host_bash"
                      )
                    }
                    className="h-7 text-xs"
                  >
                    <IconPlus className="mr-1 h-3.5 w-3.5" />
                    Cadastrar Comando para {sliceHeaderLabel}
                  </Button>
                </div>
              ) : (
                inScreenQuickCommands.map((snip) => {
                  const ProfileIcon = getProfileIcon(snip.target_profile);
                  const executorBadge = getExecutorBadgeLabel(
                    snip.target_profile,
                    catalog?.profiles
                  );
                  return (
                    <div
                      key={snip.id}
                      className="rounded-lg border border-border bg-background p-3 shadow-2xs transition hover:border-primary/40 space-y-2"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="inline-flex items-center gap-1 rounded bg-primary/12 px-1.5 py-0.5 text-[10px] font-semibold text-primary">
                              <ProfileIcon className="h-3 w-3" />
                              {executorBadge}
                            </span>
                            <span className="text-[10px] text-muted-foreground">
                              {SNIPPET_CATEGORY_LABELS[snip.category] || snip.category}
                            </span>
                          </div>
                          <h4 className="mt-1 truncate text-xs font-semibold text-foreground">
                            {snip.title}
                          </h4>
                          {snip.description && (
                            <p className="mt-0.5 line-clamp-2 text-[11px] text-muted-foreground">
                              {snip.description}
                            </p>
                          )}
                        </div>
                        <button
                          type="button"
                          onClick={() => openEditSnippetModal(snip)}
                          className="shrink-0 rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
                          title="Editar comando ou alterar Agente/Console"
                        >
                          <IconEdit className="h-3.5 w-3.5" />
                        </button>
                      </div>

                      <div className="rounded border border-border bg-muted/40 px-2.5 py-1.5 font-mono text-[11px] text-foreground">
                        <code className="block overflow-x-auto whitespace-pre-wrap break-all">
                          {snip.command}
                        </code>
                      </div>

                      <div className="flex flex-wrap items-center justify-end gap-1.5 pt-1">
                        <Button
                          type="button"
                          size="sm"
                          variant="ghost"
                          onClick={() => handleOpenSnippetInPromptEditor(snip)}
                          className="h-7 px-2 text-[11px] text-primary hover:text-primary"
                          title="Abre no Editor de Prompt para curar, complementar ou enxugar tokens antes de enviar"
                        >
                          <IconEdit className="mr-1 h-3 w-3" />
                          Curar no Editor
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          onClick={() =>
                            void handleExecuteSnippetInActiveScreen(snip, false)
                          }
                          className="h-7 px-2 text-[11px]"
                          title="Insere o texto no prompt em tela sem Enter para você complementar"
                        >
                          <IconTerminal2 className="mr-1 h-3 w-3" />
                          Inserir no Prompt
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          onClick={() =>
                            void handleExecuteSnippetInActiveScreen(snip, true)
                          }
                          className="h-7 px-2.5 text-[11px]"
                          title="Envia e executa imediatamente na sessão aberta em tela"
                        >
                          <IconPlayerPlay className="mr-1 h-3 w-3" />
                          Executar Agora
                        </Button>
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          </div>
        )}
      </div>

      {sharedModals}
    </div>
  );
};

export default TerminalView;
