import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { FitAddon } from "@xterm/addon-fit";
import { WebLinksAddon } from "@xterm/addon-web-links";
import { WebglAddon } from "@xterm/addon-webgl";
import { Terminal } from "@xterm/xterm";
import "@xterm/xterm/css/xterm.css";
import {
  IconBolt,
  IconCheck,
  IconClipboard,
  IconCopy,
  IconEdit,
  IconFolder,
  IconMaximize,
  IconMinimize,
  IconPlayerPlay,
  IconPlugConnected,
  IconPlus,
  IconPower,
  IconRefresh,
  IconRobot,
  IconServer,
  IconSettings,
  IconSparkles,
  IconTerminal2,
  IconTrash,
  IconX,
} from "@tabler/icons-react";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { ListingFilters, type FilterShortcutTab } from "@/components/ui/listing-filters";
import { ListingHeader } from "@/components/ui/listing-header";
import {
  getDefaultTerminalCwd,
  SliceSettingsDrawer,
  type WorkspaceSliceSettingsData,
} from "@/components/ui/slice-settings-drawer";
import { Switch } from "@/components/ui/switch";
import { useRouter } from "@/core/router";
import type { FeatureMetadata } from "@/features/registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { cn } from "@/lib/utils";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "terminal",
  appId: "terminal",
  slug: "console",
  aliases: [
    "terminal",
    "bash",
    "servidor",
    "containers",
    "infra",
    "host-bash",
    "docker",
    "pty",
    "shell",
    "sessoes",
    "hermes-terminal",
  ],
  label: "Console",
  icon: IconTerminal2,
  category: "addon",
  order: 10,
  showInSidebar: true,
  customShellLayout: true,
};

type TerminalProfileType = "hermes" | "agy" | "host_bash" | "container_shell";
type TerminalSnippetCategory =
  | "guardrails"
  | "docker"
  | "git"
  | "servidor"
  | "obsidian"
  | "custom";
type TerminalAppSlice = "console" | "hermes" | "agy" | "comandos" | "perfis";

interface TerminalProfileInfo {
  id: TerminalProfileType;
  label: string;
  description: string;
  default_cwd: string;
  badge: string;
  available: boolean;
}

interface TerminalAllowedCwd {
  path: string;
  label: string;
}

interface TerminalCatalogResponse {
  host_bridge_connected: boolean;
  profiles: TerminalProfileInfo[];
  allowed_cwds: TerminalAllowedCwd[];
}

interface TerminalSessionItem {
  id: string;
  workspace_id: string;
  user_id: string;
  user_email: string;
  profile: TerminalProfileType;
  title: string;
  cwd: string;
  cols: number;
  rows: number;
  pid: number;
  is_alive: boolean;
  exit_code?: number | null;
  created_at: number;
  last_activity_at: number;
  attached_clients: number;
  execution_target: "host" | "container";
}

interface TerminalSnippetItem {
  id: string;
  workspace_id: string;
  title: string;
  command: string;
  description: string;
  category: TerminalSnippetCategory;
  target_profile: TerminalProfileType;
  cwd?: string | null;
  auto_execute: boolean;
  is_builtin: boolean;
  created_at: number;
}

const SNIPPET_CATEGORY_LABELS: Record<TerminalSnippetCategory, string> = {
  guardrails: "Guardrails SoftForge",
  docker: "Docker & Containers",
  git: "Git & Versionamento",
  servidor: "Servidor agy1",
  obsidian: "Segundo Cérebro (Obsidian)",
  custom: "Customizado",
};

function resolveActiveTerminalSlice(segments: string[]): TerminalAppSlice {
  const first = segments[0]?.toLowerCase();
  const raw =
    first === "app" || first === "apps"
      ? segments[2]?.toLowerCase() || "console"
      : first === "terminal"
        ? segments[1]?.toLowerCase() || "console"
        : first || "console";

  if (["hermes", "hermes-tui", "agentes", "agentes-tui"].includes(raw)) {
    return "hermes";
  }
  if (["agy", "antigravity", "agy-cli"].includes(raw)) {
    return "agy";
  }
  if (["comandos", "snippets", "quick-commands", "atalhos"].includes(raw)) {
    return "comandos";
  }
  if (["perfis", "diretorios", "profiles", "cwds", "bridge"].includes(raw)) {
    return "perfis";
  }
  return "console";
}

function getSliceRouteForProfile(profile: TerminalProfileType): string {
  if (profile === "hermes") return "/app/terminal/hermes";
  if (profile === "agy") return "/app/terminal/agy";
  return "/app/terminal/console";
}

function decodeBase64Utf8(b64: string): Uint8Array {
  const binary = window.atob(b64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return bytes;
}

function encodeUtf8Base64(text: string): string {
  const bytes = new TextEncoder().encode(text);
  let binary = "";
  for (let i = 0; i < bytes.length; i += 1) {
    binary += String.fromCharCode(bytes[i]);
  }
  return window.btoa(binary);
}

function getProfileIcon(profile: TerminalProfileType) {
  switch (profile) {
    case "hermes":
      return IconRobot;
    case "agy":
      return IconSparkles;
    case "host_bash":
      return IconServer;
    default:
      return IconTerminal2;
  }
}

function getProfileLabel(profile: TerminalProfileType): string {
  switch (profile) {
    case "hermes":
      return "Hermes Agent TUI";
    case "agy":
      return "Antigravity CLI (agy)";
    case "host_bash":
      return "Bash Host (agy1)";
    default:
      return "Container Shell (API)";
  }
}

function hslTokensToHex(rawHsl: string, fallbackHex: string): string {
  const trimmed = (rawHsl || "").trim();
  if (!trimmed) return fallbackHex;
  if (trimmed.startsWith("#")) return trimmed;

  const parts = trimmed.replace(/,/g, " ").split(/\s+/).filter(Boolean);
  if (parts.length < 3) return fallbackHex;

  const h = parseFloat(parts[0]);
  const s = parseFloat(parts[1].replace("%", "")) / 100;
  const l = parseFloat(parts[2].replace("%", "")) / 100;
  if (Number.isNaN(h) || Number.isNaN(s) || Number.isNaN(l)) return fallbackHex;

  const c = (1 - Math.abs(2 * l - 1)) * s;
  const x = c * (1 - Math.abs(((h / 60) % 2) - 1));
  const m = l - c / 2;
  let rPrime = 0;
  let gPrime = 0;
  let bPrime = 0;

  if (h >= 0 && h < 60) {
    rPrime = c;
    gPrime = x;
  } else if (h >= 60 && h < 120) {
    rPrime = x;
    gPrime = c;
  } else if (h >= 120 && h < 180) {
    gPrime = c;
    bPrime = x;
  } else if (h >= 180 && h < 240) {
    gPrime = x;
    bPrime = c;
  } else if (h >= 240 && h < 300) {
    rPrime = x;
    bPrime = c;
  } else {
    rPrime = c;
    bPrime = x;
  }

  const toHex = (v: number) =>
    Math.round(Math.max(0, Math.min(255, (v + m) * 255)))
      .toString(16)
      .padStart(2, "0");

  return `#${toHex(rPrime)}${toHex(gPrime)}${toHex(bPrime)}`;
}

function hexToRgba(hex: string, alpha: number): string {
  const clean = hex.replace("#", "").trim();
  if (clean.length !== 6) return `rgba(37, 99, 235, ${alpha})`;
  const r = parseInt(clean.slice(0, 2), 16);
  const g = parseInt(clean.slice(2, 4), 16);
  const b = parseInt(clean.slice(4, 6), 16);
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

function resolveXtermThemeFromDom() {
  if (typeof window === "undefined" || typeof document === "undefined") {
    return {
      background: "#161f2c",
      foreground: "#f8fafc",
      cursor: "#3b82f6",
    };
  }
  const root = document.documentElement;
  const isDark = root.classList.contains("dark");
  const computed = window.getComputedStyle(root);

  const bgHex = isDark
    ? hslTokensToHex(
        computed.getPropertyValue("--card") || computed.getPropertyValue("--background"),
        "#161f2c"
      )
    : "#161f2c";
  const fgHex = isDark
    ? hslTokensToHex(
        computed.getPropertyValue("--card-foreground") || computed.getPropertyValue("--foreground"),
        "#f8fafc"
      )
    : "#f8fafc";
  const primaryHex = hslTokensToHex(
    computed.getPropertyValue("--primary"),
    isDark ? "#38bdf8" : "#3b82f6"
  );

  return {
    background: bgHex,
    foreground: fgHex,
    cursor: primaryHex,
    cursorAccent: bgHex,
    selectionBackground: hexToRgba(primaryHex, 0.32),
    black: "#1e293b",
    red: "#f87171",
    green: "#4ade80",
    yellow: "#facc15",
    blue: "#60a5fa",
    magenta: "#c084fc",
    cyan: "#22d3ee",
    white: "#f1f5f9",
    brightBlack: "#94a3b8",
    brightRed: "#fca5a5",
    brightGreen: "#86efac",
    brightYellow: "#fde047",
    brightBlue: "#93c5fd",
    brightMagenta: "#d8b4fe",
    brightCyan: "#67e8f9",
    brightWhite: "#ffffff",
  };
}

export const TerminalView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const workspaceId = activeWorkspace?.id;
  const { segments, navigate } = useRouter();

  const activeSlice = useMemo(() => resolveActiveTerminalSlice(segments), [segments]);
  const isEmulatorSlice =
    activeSlice === "console" || activeSlice === "hermes" || activeSlice === "agy";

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

  // Modal / Drawer de Nova Sessão
  const [isNewModalOpen, setIsNewModalOpen] = useState<boolean>(false);
  const [selectedProfile, setSelectedProfile] = useState<TerminalProfileType>("hermes");
  const [selectedCwd, setSelectedCwd] = useState<string>(() => getDefaultTerminalCwd());
  const [customTitle, setCustomTitle] = useState<string>("");

  // Filtros e Modal de Snippets (`/app/terminal/comandos`)
  const [snippetCategoryFilter, setSnippetCategoryFilter] = useState<string>("all");
  const [snippetSearch, setSnippetSearch] = useState<string>("");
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

  // Filtro de busca na aba Perfis & Diretórios
  const [cwdSearch, setCwdSearch] = useState<string>("");

  // Refs do xterm.js e WebSocket
  const terminalHostRef = useRef<HTMLDivElement | null>(null);
  const xtermRef = useRef<Terminal | null>(null);
  const fitAddonRef = useRef<FitAddon | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectCounterRef = useRef<number>(0);
  const [reconnectTrigger, setReconnectTrigger] = useState<number>(0);

  // Sessões visíveis de acordo com a fatia ativa (Hermes = hermes, Agy = agy, Console = host_bash/container_shell)
  const visibleSessions = useMemo(() => {
    if (activeSlice === "hermes") {
      return sessions.filter((s) => s.profile === "hermes");
    }
    if (activeSlice === "agy") {
      return sessions.filter((s) => s.profile === "agy");
    }
    if (activeSlice === "console") {
      return sessions.filter(
        (s) => s.profile === "host_bash" || s.profile === "container_shell"
      );
    }
    return sessions;
  }, [sessions, activeSlice]);

  // Perfis exibidos no Launchpad de acordo com a fatia ativa
  const visibleProfiles = useMemo(() => {
    const all = catalog?.profiles || [];
    if (activeSlice === "hermes") {
      return all.filter((p) => p.id === "hermes");
    }
    if (activeSlice === "agy") {
      return all.filter((p) => p.id === "agy");
    }
    if (activeSlice === "console") {
      return all.filter((p) => p.id === "host_bash" || p.id === "container_shell");
    }
    return all;
  }, [catalog, activeSlice]);

  // Garante que activeSessionId pertença às sessões visíveis da fatia atual
  useEffect(() => {
    if (!isEmulatorSlice) return;
    if (activeSessionId && visibleSessions.some((s) => s.id === activeSessionId)) {
      return;
    }
    setActiveSessionId(
      visibleSessions.length > 0 ? visibleSessions[visibleSessions.length - 1].id : null
    );
  }, [activeSlice, isEmulatorSlice, visibleSessions, activeSessionId]);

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
      const list = sessRes.data.items || [];
      setSessions(list);
      setSnippets(snipRes.data.items || []);

      // Carrega os diretórios padrão customizados por fatia (terminal, terminal_hermes, terminal_agy)
      const sliceIdsToLoad = ["terminal", "terminal_hermes", "terminal_agy"] as const;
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
        }
      });
      setSliceDefaultCwds(nextSliceCwds);
      setActiveSessionId((prev) => {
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
    };
    window.addEventListener("softforge:slice-settings-updated", onSliceSettingsUpdated);
    return () => {
      window.removeEventListener("softforge:slice-settings-updated", onSliceSettingsUpdated);
    };
  }, []);

  const handleSpawnSession = useCallback(
    async (
      profileOverride?: TerminalProfileType,
      cwdOverride?: string,
      titleOverride?: string,
      redirectToConsole?: boolean
    ): Promise<TerminalSessionItem | null> => {
      if (!workspaceId) return null;
      const prof = profileOverride ?? selectedProfile;
      const profileMeta = catalog?.profiles.find((p) => p.id === prof);
      const cwd =
        cwdOverride ??
        (selectedCwd || profileMeta?.default_cwd || getDefaultTerminalCwd());
      const title = (titleOverride ?? customTitle).trim() || undefined;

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
            title,
            cols,
            rows,
            skip_permissions: prof === "agy" ? agySkipPermissions : true,
          }
        );
        const created = res.data;
        setSessions((prev) => [...prev.filter((s) => s.id !== created.id), created]);
        setActiveSessionId(created.id);
        setIsNewModalOpen(false);
        setCustomTitle("");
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
      selectedProfile,
      selectedCwd,
      customTitle,
      catalog,
      navigate,
      agySkipPermissions,
    ]
  );

  const handleCloseSession = useCallback(
    async (sessionId: string, e?: React.MouseEvent) => {
      e?.stopPropagation();
      if (!workspaceId) return;
      try {
        await AXIOS_INSTANCE.delete(
          `/api/v1/workspaces/${workspaceId}/terminal/sessions/${sessionId}`
        );
      } catch {
        // Ignora erro caso já encerrada
      }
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

  const handleTriggerSnippet = useCallback(
    async (snippet: TerminalSnippetItem, executeImmediately: boolean) => {
      if (!workspaceId) return;
      setIsRunningSnippetId(snippet.id);
      setErrorMessage(null);
      try {
        // Prioriza a sessão ativa se estiver viva; caso contrário, busca uma sessão viva compatível ou cria uma nova
        let targetSession =
          (activeSessionId
            ? sessions.find((s) => s.id === activeSessionId && s.is_alive)
            : undefined) ||
          sessions.find(
            (s) => s.is_alive && s.profile === snippet.target_profile
          ) ||
          sessions.find((s) => s.is_alive) ||
          null;

        if (!targetSession) {
          targetSession = await handleSpawnSession(
            snippet.target_profile,
            snippet.cwd || undefined,
            `${getProfileLabel(snippet.target_profile)} • ${snippet.title}`,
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
    [workspaceId, activeSessionId, sessions, handleSpawnSession, navigate]
  );

  const openCreateSnippetModal = useCallback(() => {
    setEditingSnippet(null);
    setSnippetTitle("");
    setSnippetCommand("");
    setSnippetDescription("");
    setSnippetCategory("custom");
    setSnippetProfile("host_bash");
    setSnippetCwd("/var/www/dev-softforge.redepronta.com");
    setSnippetAutoExecute(true);
    setIsSnippetModalOpen(true);
  }, []);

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

    const sendInputOverWs = (text: string) => {
      if (!text || ws.readyState !== WebSocket.OPEN) return;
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
            setSessions((prev) =>
              prev.map((s) => (s.id === updatedSession.id ? updatedSession : s))
            );
          }
        } else if (msg.type === "output") {
          if (msg.data_b64) {
            term.write(decodeBase64Utf8(msg.data_b64));
          } else if (msg.data) {
            term.write(msg.data);
          }
        } else if (msg.type === "exit") {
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
      window.clearInterval(pingTimer);
      window.removeEventListener("focus", onWindowFocus);
      if (resizeRaf !== null) {
        window.cancelAnimationFrame(resizeRaf);
      }
      if (compositionTimer !== null) {
        window.clearTimeout(compositionTimer);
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
  }, [isEmulatorSlice, workspaceId, activeSessionId, reconnectTrigger]);

  const sendRawInput = useCallback((raw: string) => {
    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(
        JSON.stringify({
          type: "input",
          data_b64: encodeUtf8Base64(raw),
        })
      );
      xtermRef.current?.focus();
    }
  }, []);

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

  const snippetTabs = useMemo<FilterShortcutTab[]>(() => {
    const countByCat = (cat: TerminalSnippetCategory) =>
      snippets.filter((s) => s.category === cat).length;
    return [
      { id: "all", label: "Todos", count: snippets.length },
      { id: "guardrails", label: "Guardrails", count: countByCat("guardrails") },
      { id: "docker", label: "Docker", count: countByCat("docker") },
      { id: "git", label: "Git", count: countByCat("git") },
      { id: "servidor", label: "Servidor agy1", count: countByCat("servidor") },
      { id: "obsidian", label: "Obsidian", count: countByCat("obsidian") },
      { id: "custom", label: "Customizados", count: countByCat("custom") },
    ];
  }, [snippets]);

  const filteredSnippets = useMemo(() => {
    const q = snippetSearch.trim().toLowerCase();
    return snippets.filter((s) => {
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
  }, [snippets, snippetCategoryFilter, snippetSearch]);

  const filteredCwds = useMemo(() => {
    const list = catalog?.allowed_cwds || [];
    const q = cwdSearch.trim().toLowerCase();
    if (!q) return list;
    return list.filter(
      (c) => c.label.toLowerCase().includes(q) || c.path.toLowerCase().includes(q)
    );
  }, [catalog, cwdSearch]);

  const openModalWithPreset = useCallback(
    (defaultProfile?: TerminalProfileType) => {
      const targetProf =
        defaultProfile ||
        (activeSlice === "hermes"
          ? "hermes"
          : activeSlice === "agy"
            ? "agy"
            : "host_bash");
      const sliceKey =
        targetProf === "hermes"
          ? "terminal_hermes"
          : targetProf === "agy"
            ? "terminal_agy"
            : "terminal";
      const meta = catalog?.profiles.find((p) => p.id === targetProf);
      setSelectedProfile(targetProf);
      setSelectedCwd(
        sliceDefaultCwds[sliceKey] || meta?.default_cwd || getDefaultTerminalCwd()
      );
      setIsNewModalOpen(true);
    },
    [activeSlice, catalog, sliceDefaultCwds]
  );

  // Reinicia guarda de auto-spawn sempre que o usuário troca de menu na sidebar
  useEffect(() => {
    autoSpawnedSliceRef.current = null;
  }, [activeSlice]);

  // Zero-click auto-spawn ao abrir os menus dedicados `/app/terminal/hermes`, `/app/terminal/agy` ou `/app/terminal/console`
  useEffect(() => {
    if (
      !hasLoadedCatalog ||
      isLoading ||
      isSpawning ||
      (activeSlice !== "hermes" && activeSlice !== "agy" && activeSlice !== "console")
    ) {
      return;
    }
    if (visibleSessions.length === 0 && autoSpawnedSliceRef.current !== activeSlice) {
      autoSpawnedSliceRef.current = activeSlice;
      const targetProfile: TerminalProfileType =
        activeSlice === "hermes"
          ? "hermes"
          : activeSlice === "agy"
            ? "agy"
            : "host_bash";
      const sliceKey =
        activeSlice === "hermes"
          ? "terminal_hermes"
          : activeSlice === "agy"
            ? "terminal_agy"
            : "terminal";
      const profileMeta = catalog?.profiles.find((p) => p.id === targetProfile);
      const defaultCwd =
        sliceDefaultCwds[sliceKey] ||
        getDefaultTerminalCwd() ||
        profileMeta?.default_cwd;
      const defaultLabel =
        profileMeta?.label ||
        (targetProfile === "hermes"
          ? "Hermes Agent TUI"
          : targetProfile === "agy"
            ? "Antigravity CLI (agy)"
            : "Bash Host (agy1)");
      void handleSpawnSession(targetProfile, defaultCwd, defaultLabel, false);
    }
  }, [
    hasLoadedCatalog,
    isLoading,
    isSpawning,
    activeSlice,
    visibleSessions.length,
    catalog,
    sliceDefaultCwds,
    handleSpawnSession,
  ]);

  // =========================================================================
  // RENDERIZAÇÃO DAS FATIAS 4 (`comandos`) e 5 (`perfis`)
  // =========================================================================
  if (!isEmulatorSlice) {
    return (
      <div className="flex h-full min-h-0 flex-1 flex-col overflow-y-auto bg-background text-foreground p-4 sm:p-6 space-y-5">
        {errorMessage && (
          <div className="flex items-center justify-between rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-2.5 text-xs text-destructive">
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

        {activeSlice === "comandos" ? (
          <>
            <ListingHeader
              title="Comandos Rápidos & Snippets"
              subtitle="Biblioteca operacional e atalhos para sessões PTY ativas."
              sliceId="terminal_comandos"
              primaryActionLabel="Novo Snippet"
              onPrimaryAction={openCreateSnippetModal}
              actions={
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => navigate("/app/terminal/console")}
                  className="h-8 gap-1.5 text-xs"
                >
                  <IconTerminal2 className="h-3.5 w-3.5" />
                  <span>Ir para Console ({sessions.length})</span>
                </Button>
              }
            />

            <ListingFilters
              tabs={snippetTabs}
              activeTab={snippetCategoryFilter}
              onTabChange={setSnippetCategoryFilter}
              search={snippetSearch}
              onSearchChange={setSnippetSearch}
              searchPlaceholder="Filtrar por título, comando ou descrição..."
              showColumnSelector={false}
            />

            {filteredSnippets.length === 0 ? (
              <DataTableCard>
                <EmptyState
                  icon={<IconBolt size={24} stroke={1.6} />}
                  title="Nenhum comando rápido encontrado"
                  description="Ajuste o filtro de busca ou cadastre um novo Snippet customizado para o seu Workspace."
                  actionLabel="Novo Snippet"
                  onAction={openCreateSnippetModal}
                />
              </DataTableCard>
            ) : (
              <div className="grid grid-cols-1 gap-3.5 lg:grid-cols-2">
                {filteredSnippets.map((snip) => {
                  const ProfileIcon = getProfileIcon(snip.target_profile);
                  const isBusy = isRunningSnippetId === snip.id;
                  return (
                    <div
                      key={snip.id}
                      className="flex flex-col justify-between rounded-lg border border-border bg-card p-4 shadow-2xs transition hover:border-primary/40"
                    >
                      <div className="space-y-2.5">
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <div className="flex flex-wrap items-center gap-2">
                              <h3 className="truncate text-sm font-semibold text-foreground">
                                {snip.title}
                              </h3>
                              <span className="rounded bg-primary/10 px-2 py-0.5 text-[10px] font-semibold text-primary">
                                {SNIPPET_CATEGORY_LABELS[snip.category] || snip.category}
                              </span>
                              {!snip.is_builtin && (
                                <span className="rounded border border-border bg-muted px-1.5 py-0.5 text-[10px] font-medium text-muted-foreground">
                                  Workspace
                                </span>
                              )}
                            </div>
                            {snip.description && (
                              <p className="mt-1 text-xs text-muted-foreground">
                                {snip.description}
                              </p>
                            )}
                          </div>

                          {!snip.is_builtin && (
                            <ActionMenu>
                              <ActionMenuItem
                                icon={<IconEdit className="h-4 w-4" />}
                                onClick={() => openEditSnippetModal(snip)}
                              >
                                Editar Snippet
                              </ActionMenuItem>
                              <ActionMenuSeparator />
                              <ActionMenuItem
                                variant="danger"
                                icon={<IconTrash className="h-4 w-4" />}
                                onClick={() => void handleDeleteSnippet(snip.id)}
                              >
                                Excluir Snippet
                              </ActionMenuItem>
                            </ActionMenu>
                          )}
                        </div>

                        <div className="group relative flex items-center justify-between gap-2 rounded-md border border-border bg-muted/40 px-3 py-2 font-mono text-xs text-foreground">
                          <code className="overflow-x-auto whitespace-pre-wrap break-all">
                            {snip.command}
                          </code>
                          <button
                            type="button"
                            onClick={() => {
                              void navigator.clipboard.writeText(snip.command);
                              setCopiedSnippetId(snip.id);
                              window.setTimeout(() => setCopiedSnippetId(null), 1600);
                            }}
                            className="shrink-0 rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
                            title="Copiar comando"
                          >
                            {copiedSnippetId === snip.id ? (
                              <IconCheck className="h-3.5 w-3.5 text-emerald-500" />
                            ) : (
                              <IconCopy className="h-3.5 w-3.5" />
                            )}
                          </button>
                        </div>
                      </div>

                      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
                        <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
                          <span className="inline-flex items-center gap-1 font-medium text-foreground/85">
                            <ProfileIcon className="h-3.5 w-3.5 text-primary" />
                            {getProfileLabel(snip.target_profile)}
                          </span>
                          {snip.cwd && (
                            <span className="truncate font-mono text-[10px]">
                              • {snip.cwd}
                            </span>
                          )}
                        </div>

                        <div className="flex items-center gap-1.5">
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            disabled={isBusy}
                            onClick={() => void handleTriggerSnippet(snip, false)}
                            className="h-7 px-2.5 text-xs"
                            title="Insere o comando no prompt da sessão ativa sem pressionar Enter"
                          >
                            <IconTerminal2 className="mr-1 h-3.5 w-3.5" />
                            Inserir no Prompt
                          </Button>
                          <Button
                            type="button"
                            size="sm"
                            disabled={isBusy}
                            onClick={() => void handleTriggerSnippet(snip, true)}
                            className="h-7 px-2.5 text-xs"
                            title="Envia o comando com Enter para execução imediata no Console PTY"
                          >
                            <IconPlayerPlay className="mr-1 h-3.5 w-3.5" />
                            {isBusy ? "Enviando..." : "Executar"}
                          </Button>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </>
        ) : (
          /* Fatia 5: Perfis & Diretórios (`/app/terminal/perfis`) */
          <>
            <ListingHeader
              title="Perfis de Execução & Diretórios Homologados"
              subtitle="Ponte PTY (agy1), perfis, diretórios e sessões ativas."
              sliceId="terminal_perfis"
              primaryActionLabel="Nova Sessão PTY"
              onPrimaryAction={() => openModalWithPreset("hermes")}
              actions={
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => void fetchCatalogSessionsAndSnippets()}
                  className="h-8 gap-1.5 text-xs"
                >
                  <IconRefresh className="h-3.5 w-3.5" />
                  <span>Atualizar Status</span>
                </Button>
              }
            />

            {/* Resumo Executivo da Ponte PTY e Sessões */}
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div className="rounded-lg border border-border bg-card p-3.5 shadow-2xs">
                <span className="text-[11px] font-medium text-muted-foreground">
                  Ponte PTY Host (agy1)
                </span>
                <div className="mt-1 flex items-center gap-2">
                  <span
                    className={cn(
                      "h-2.5 w-2.5 rounded-full",
                      catalog?.host_bridge_connected ? "bg-emerald-500" : "bg-amber-500"
                    )}
                  />
                  <span className="text-sm font-semibold text-foreground">
                    {catalog?.host_bridge_connected
                      ? "Conectada (172.18.0.1:9129)"
                      : "Fallback Local (Container)"}
                  </span>
                </div>
              </div>

              <div className="rounded-lg border border-border bg-card p-3.5 shadow-2xs">
                <span className="text-[11px] font-medium text-muted-foreground">
                  Perfis Homologados
                </span>
                <div className="mt-1 text-lg font-semibold text-foreground">
                  {catalog?.profiles.length || 4}
                </div>
              </div>

              <div className="rounded-lg border border-border bg-card p-3.5 shadow-2xs">
                <span className="text-[11px] font-medium text-muted-foreground">
                  Diretórios Permitidos (allowed_cwds)
                </span>
                <div className="mt-1 text-lg font-semibold text-foreground">
                  {catalog?.allowed_cwds.length || 0}
                </div>
              </div>

              <div className="rounded-lg border border-border bg-card p-3.5 shadow-2xs">
                <span className="text-[11px] font-medium text-muted-foreground">
                  Sessões PTY Ativas no Workspace
                </span>
                <div className="mt-1 text-lg font-semibold text-primary">
                  {sessions.filter((s) => s.is_alive).length} / 12
                </div>
              </div>
            </div>

            {/* Grid de Perfis de Execução */}
            <div className="space-y-2.5">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                Perfis de Execução PTY
              </h2>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                {(catalog?.profiles || []).map((prof) => {
                  const IconComp = getProfileIcon(prof.id);
                  return (
                    <div
                      key={prof.id}
                      className="flex flex-col justify-between rounded-lg border border-border bg-card p-4 shadow-2xs"
                    >
                      <div>
                        <div className="mb-2 flex items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <IconComp className="h-4 w-4 text-primary" />
                            <span className="text-sm font-semibold text-foreground">
                              {prof.label}
                            </span>
                          </div>
                          <span className="rounded bg-primary/10 px-2 py-0.5 text-[10px] font-semibold text-primary">
                            {prof.badge}
                          </span>
                        </div>
                        <p className="mb-3 text-xs leading-relaxed text-muted-foreground">
                          {prof.description}
                        </p>
                      </div>
                      <div className="flex items-center justify-between border-t border-border pt-3">
                        <span className="truncate font-mono text-[11px] text-muted-foreground">
                          {prof.default_cwd}
                        </span>
                        <Button
                          type="button"
                          size="sm"
                          disabled={isSpawning}
                          onClick={() =>
                            void handleSpawnSession(
                              prof.id,
                              prof.default_cwd,
                              prof.label,
                              true
                            )
                          }
                          className="h-7 px-2.5 text-xs"
                        >
                          <IconPlayerPlay className="mr-1 h-3.5 w-3.5" />
                          Iniciar
                        </Button>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            {/* Tabela de Diretórios de Trabalho Permitidos (`allowed_cwds`) */}
            <div className="space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                  Diretórios de Trabalho Homologados (`allowed_cwds`)
                </h2>
                <ClearableInput
                  value={cwdSearch}
                  onChange={(e) => setCwdSearch(e.target.value)}
                  onClear={() => setCwdSearch("")}
                  placeholder="Filtrar diretório ou projeto..."
                  containerClassName="w-full sm:w-64"
                  className="h-8 text-xs"
                />
              </div>

              <DataTableCard>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-border bg-muted/40 text-[11px] font-semibold uppercase text-muted-foreground">
                        <th className="px-4 py-2.5">Projeto / Ambiente</th>
                        <th className="px-4 py-2.5">Caminho Absoluto (`cwd`)</th>
                        <th className="px-4 py-2.5 text-right">Abertura Rápida</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {filteredCwds.map((item) => (
                        <tr key={item.path} className="hover:bg-muted/30">
                          <td className="px-4 py-2.5 font-medium text-foreground">
                            <span className="inline-flex items-center gap-2">
                              <IconFolder className="h-4 w-4 text-primary" />
                              {item.label}
                            </span>
                          </td>
                          <td className="px-4 py-2.5 font-mono text-muted-foreground">
                            {item.path}
                          </td>
                          <td className="px-4 py-2.5 text-right">
                            <div className="inline-flex items-center justify-end gap-1.5">
                              <Button
                                type="button"
                                size="sm"
                                variant="outline"
                                disabled={isSpawning}
                                onClick={() =>
                                  void handleSpawnSession(
                                    item.path === "/app" ? "container_shell" : "host_bash",
                                    item.path,
                                    `Bash • ${item.path.split("/").pop() || "root"}`,
                                    true
                                  )
                                }
                                className="h-7 px-2.5 text-xs"
                              >
                                <IconServer className="mr-1 h-3.5 w-3.5" />
                                Abrir Bash
                              </Button>
                              {item.path !== "/app" && (
                                <Button
                                  type="button"
                                  size="sm"
                                  variant="outline"
                                  disabled={isSpawning}
                                  onClick={() =>
                                    void handleSpawnSession(
                                      "agy",
                                      item.path,
                                      `Agy • ${item.path.split("/").pop() || "root"}`,
                                      true
                                    )
                                  }
                                  className="h-7 px-2.5 text-xs"
                                >
                                  <IconSparkles className="mr-1 h-3.5 w-3.5 text-primary" />
                                  Abrir Agy CLI
                                </Button>
                              )}
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </DataTableCard>
            </div>

            {/* Tabela de Governança de Sessões PTY Ativas */}
            <div className="space-y-2.5">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                Sessões PTY Ativas no Workspace ({sessions.length})
              </h2>
              <DataTableCard>
                {sessions.length === 0 ? (
                  <EmptyState
                    icon={<IconTerminal2 size={24} stroke={1.6} />}
                    title="Nenhuma sessão PTY em execução"
                    description="Inicie uma sessão em um dos perfis acima para abrir um pseudo-terminal persistente."
                  />
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead>
                        <tr className="border-b border-border bg-muted/40 text-[11px] font-semibold uppercase text-muted-foreground">
                          <th className="px-4 py-2.5">Aba / Título</th>
                          <th className="px-4 py-2.5">Perfil</th>
                          <th className="px-4 py-2.5">Diretório (`cwd`)</th>
                          <th className="px-4 py-2.5">PID / Janela</th>
                          <th className="px-4 py-2.5">Operador</th>
                          <th className="px-4 py-2.5 text-right">Ações</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border">
                        {sessions.map((sess) => {
                          const IconComp = getProfileIcon(sess.profile);
                          return (
                            <tr key={sess.id} className="hover:bg-muted/30">
                              <td className="px-4 py-2.5 font-semibold text-foreground">
                                <span className="inline-flex items-center gap-2">
                                  <span
                                    className={cn(
                                      "h-2 w-2 rounded-full",
                                      sess.is_alive
                                        ? "bg-emerald-500"
                                        : "bg-muted-foreground/50"
                                    )}
                                  />
                                  {sess.title}
                                </span>
                              </td>
                              <td className="px-4 py-2.5">
                                <span className="inline-flex items-center gap-1.5 text-foreground/90">
                                  <IconComp className="h-3.5 w-3.5 text-primary" />
                                  {getProfileLabel(sess.profile)}
                                </span>
                              </td>
                              <td className="px-4 py-2.5 font-mono text-muted-foreground">
                                {sess.cwd}
                              </td>
                              <td className="px-4 py-2.5 font-mono text-muted-foreground">
                                PID {sess.pid} • {sess.cols}×{sess.rows}
                              </td>
                              <td className="px-4 py-2.5 text-muted-foreground">
                                {sess.user_email}
                              </td>
                              <td className="px-4 py-2.5 text-right">
                                <div className="inline-flex items-center justify-end gap-1.5">
                                  <Button
                                    type="button"
                                    size="sm"
                                    variant="outline"
                                    onClick={() => {
                                      setActiveSessionId(sess.id);
                                      navigate(getSliceRouteForProfile(sess.profile));
                                    }}
                                    className="h-7 px-2.5 text-xs"
                                  >
                                    Abrir Terminal
                                  </Button>
                                  <Button
                                    type="button"
                                    size="sm"
                                    variant="ghost"
                                    onClick={() => void handleCloseSession(sess.id)}
                                    className="h-7 px-2 text-xs text-destructive hover:bg-destructive/15"
                                  >
                                    <IconPower className="h-3.5 w-3.5" />
                                  </Button>
                                </div>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                )}
              </DataTableCard>
            </div>
          </>
        )}

        {/* Modal de Criação / Edição de Snippet Customizado */}
        {isSnippetModalOpen && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-xs">
            <div className="w-full max-w-lg rounded-xl border border-border bg-card p-5 text-card-foreground shadow-2xl">
              <div className="mb-4 flex items-center justify-between border-b border-border pb-3">
                <div className="flex items-center gap-2">
                  <IconBolt className="h-4 w-4 text-primary" />
                  <h3 className="text-sm font-semibold">
                    {editingSnippet
                      ? "Editar Snippet de Comando"
                      : "Novo Snippet de Comando Rápido"}
                  </h3>
                </div>
                <button
                  type="button"
                  onClick={() => setIsSnippetModalOpen(false)}
                  className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
                >
                  <IconX className="h-4 w-4" />
                </button>
              </div>

              <div className="space-y-3.5">
                <div>
                  <label className="mb-1 block text-xs font-medium text-muted-foreground">
                    Título do Comando *
                  </label>
                  <ClearableInput
                    value={snippetTitle}
                    onChange={(e) => setSnippetTitle(e.target.value)}
                    onClear={() => setSnippetTitle("")}
                    placeholder="Ex.: Rodar Testes da Fatia Storage"
                    className="h-8 text-xs"
                  />
                </div>

                <div>
                  <label className="mb-1 block text-xs font-medium text-muted-foreground">
                    Linha de Comando (Shell / TUI) *
                  </label>
                  <textarea
                    rows={3}
                    value={snippetCommand}
                    onChange={(e) => setSnippetCommand(e.target.value)}
                    placeholder="Ex.: pytest src/slices/storage/tests/ -q"
                    className="w-full rounded-md border border-input bg-background px-3 py-2 font-mono text-xs text-foreground placeholder:text-muted-foreground focus:border-primary focus:outline-hidden"
                  />
                </div>

                <div>
                  <label className="mb-1 block text-xs font-medium text-muted-foreground">
                    Descrição Operacional (opcional)
                  </label>
                  <ClearableInput
                    value={snippetDescription}
                    onChange={(e) => setSnippetDescription(e.target.value)}
                    onClear={() => setSnippetDescription("")}
                    placeholder="Explica brevemente o propósito deste comando"
                    className="h-8 text-xs"
                  />
                </div>

                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div>
                    <label className="mb-1 block text-xs font-medium text-muted-foreground">
                      Categoria
                    </label>
                    <select
                      value={snippetCategory}
                      onChange={(e) =>
                        setSnippetCategory(e.target.value as TerminalSnippetCategory)
                      }
                      className="h-8 w-full rounded-md border border-input bg-background px-2.5 text-xs text-foreground focus:border-primary focus:outline-hidden"
                    >
                      <option value="custom">Customizado</option>
                      <option value="guardrails">Guardrails SoftForge</option>
                      <option value="docker">Docker & Containers</option>
                      <option value="git">Git & Versionamento</option>
                      <option value="servidor">Servidor agy1</option>
                      <option value="obsidian">Segundo Cérebro (Obsidian)</option>
                    </select>
                  </div>

                  <div>
                    <label className="mb-1 block text-xs font-medium text-muted-foreground">
                      Perfil Recomendado
                    </label>
                    <select
                      value={snippetProfile}
                      onChange={(e) =>
                        setSnippetProfile(e.target.value as TerminalProfileType)
                      }
                      className="h-8 w-full rounded-md border border-input bg-background px-2.5 text-xs text-foreground focus:border-primary focus:outline-hidden"
                    >
                      <option value="host_bash">Bash Host (agy1)</option>
                      <option value="container_shell">Container Shell (API)</option>
                      <option value="hermes">Hermes Agent TUI</option>
                      <option value="agy">Antigravity CLI (agy)</option>
                    </select>
                  </div>
                </div>

                <div>
                  <label className="mb-1 block text-xs font-medium text-muted-foreground">
                    Diretório Inicial Sugerido (`cwd`)
                  </label>
                  <select
                    value={snippetCwd}
                    onChange={(e) => setSnippetCwd(e.target.value)}
                    className="h-8 w-full rounded-md border border-input bg-background px-2.5 text-xs text-foreground focus:border-primary focus:outline-hidden"
                  >
                    <option value="">Manter diretório da sessão ativa</option>
                    {(catalog?.allowed_cwds || []).map((c) => (
                      <option key={c.path} value={c.path}>
                        {c.label}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="flex items-center justify-between rounded-lg border border-border bg-muted/30 px-3 py-2">
                  <div>
                    <span className="block text-xs font-medium text-foreground">
                      Executar imediatamente com Enter
                    </span>
                    <span className="text-[11px] text-muted-foreground">
                      Quando ativado, o botão padrão envia quebra de linha (`\n`) ao PTY.
                    </span>
                  </div>
                  <Switch
                    checked={snippetAutoExecute}
                    onCheckedChange={setSnippetAutoExecute}
                  />
                </div>
              </div>

              <div className="mt-5 flex items-center justify-end gap-2 border-t border-border pt-3">
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => setIsSnippetModalOpen(false)}
                  className="text-xs"
                >
                  Cancelar
                </Button>
                <Button
                  type="button"
                  size="sm"
                  disabled={
                    isSavingSnippet || !snippetTitle.trim() || !snippetCommand.trim()
                  }
                  onClick={() => void handleSaveSnippet()}
                  className="text-xs"
                >
                  {isSavingSnippet ? "Salvando..." : "Salvar Snippet"}
                </Button>
              </div>
            </div>
          </div>
        )}

        {/* Modal de Nova Sessão também disponível na aba Perfis */}
        {isNewModalOpen && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-xs">
            <div className="w-full max-w-lg rounded-xl border border-border bg-card p-5 text-card-foreground shadow-2xl">
              <div className="mb-4 flex items-center justify-between border-b border-border pb-3">
                <div className="flex items-center gap-2">
                  <IconBolt className="h-4 w-4 text-primary" />
                  <h3 className="text-sm font-semibold">Nova Sessão de Terminal PTY</h3>
                </div>
                <button
                  type="button"
                  onClick={() => setIsNewModalOpen(false)}
                  className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
                >
                  <IconX className="h-4 w-4" />
                </button>
              </div>

              <div className="space-y-4">
                <div>
                  <label className="mb-1.5 block text-xs font-medium text-muted-foreground">
                    Perfil de Execução
                  </label>
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                    {(catalog?.profiles || []).map((prof) => {
                      const IconComp = getProfileIcon(prof.id);
                      const active = selectedProfile === prof.id;
                      return (
                        <button
                          key={prof.id}
                          type="button"
                          onClick={() => {
                            setSelectedProfile(prof.id);
                            setSelectedCwd(prof.default_cwd);
                          }}
                          className={cn(
                            "flex flex-col items-start rounded-lg border p-2.5 text-left transition",
                            active
                              ? "border-primary bg-primary/10 text-foreground"
                              : "border-border bg-muted/30 text-foreground/85 hover:border-primary/40"
                          )}
                        >
                          <span className="flex items-center gap-1.5 text-xs font-semibold">
                            <IconComp className="h-3.5 w-3.5 text-primary" />
                            {prof.label}
                          </span>
                          <span className="mt-1 line-clamp-2 text-[11px] text-muted-foreground">
                            {prof.description}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div>
                  <label className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
                    <IconFolder className="h-3.5 w-3.5 text-primary" />
                    Diretório de Trabalho Inicial (`cwd`)
                  </label>
                  <select
                    value={selectedCwd}
                    onChange={(e) => setSelectedCwd(e.target.value)}
                    className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs text-foreground focus:border-primary focus:outline-hidden"
                  >
                    {(catalog?.allowed_cwds || []).map((c) => (
                      <option key={c.path} value={c.path}>
                        {c.label}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="mb-1.5 block text-xs font-medium text-muted-foreground">
                    Título da Aba (opcional)
                  </label>
                  <ClearableInput
                    value={customTitle}
                    onChange={(e) => setCustomTitle(e.target.value)}
                    onClear={() => setCustomTitle("")}
                    placeholder="Ex.: Hermes Principal, Deploy CoreDebian..."
                    className="h-8 text-xs"
                  />
                </div>
              </div>

              <div className="mt-5 flex items-center justify-end gap-2 border-t border-border pt-3">
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => setIsNewModalOpen(false)}
                  className="text-xs"
                >
                  Cancelar
                </Button>
                <Button
                  type="button"
                  size="sm"
                  disabled={isSpawning}
                  onClick={() => void handleSpawnSession(undefined, undefined, undefined, true)}
                  className="text-xs"
                >
                  <IconPlayerPlay className="mr-1.5 h-3.5 w-3.5" />
                  {isSpawning ? "Iniciando..." : "Abrir Terminal"}
                </Button>
              </div>
            </div>
          </div>
        )}
      </div>
    );
  }

  // =========================================================================
  // RENDERIZAÇÃO DAS FATIAS COM EMULADOR ATIVO (`console`, `hermes`, `agy`)
  // =========================================================================
  const sliceHeaderLabel =
    activeSlice === "hermes"
      ? "Hermes"
      : activeSlice === "agy"
        ? "Agy (Antigravity)"
        : "Console";

  const activeEmulatorSliceId =
    activeSlice === "hermes"
      ? "terminal_hermes"
      : activeSlice === "agy"
        ? "terminal_agy"
        : "terminal";

  const activeEmulatorSliceSlug =
    activeSlice === "hermes"
      ? "app/terminal/hermes"
      : activeSlice === "agy"
        ? "app/terminal/agy"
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

          {visibleSessions.map((sess) => {
            const IconComp = getProfileIcon(sess.profile);
            const isSelected = sess.id === activeSessionId;
            return (
              <div
                key={sess.id}
                role="button"
                tabIndex={0}
                onClick={() => {
                  setActiveSessionId(sess.id);
                  window.requestAnimationFrame(() => {
                    xtermRef.current?.focus();
                  });
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    setActiveSessionId(sess.id);
                    window.requestAnimationFrame(() => {
                      xtermRef.current?.focus();
                    });
                  }
                }}
                className={cn(
                  "group flex cursor-pointer items-center gap-2 rounded-md border px-2.5 py-1.5 text-xs transition-colors",
                  isSelected
                    ? "border-primary/50 bg-primary/12 text-primary font-semibold shadow-2xs"
                    : "border-border bg-muted/40 text-muted-foreground hover:border-border hover:bg-muted hover:text-foreground"
                )}
              >
                <span
                  className={cn(
                    "h-2 w-2 rounded-full",
                    sess.is_alive ? "bg-emerald-500" : "bg-muted-foreground/50"
                  )}
                  title={sess.is_alive ? `Ativo (PID ${sess.pid})` : "Processo encerrado"}
                />
                <IconComp className="h-3.5 w-3.5 shrink-0 text-primary" />
                <span className="max-w-[150px] truncate font-medium">{sess.title}</span>
                <button
                  type="button"
                  onClick={(e) => void handleCloseSession(sess.id, e)}
                  className="ml-1 rounded p-0.5 text-muted-foreground opacity-70 hover:bg-destructive/15 hover:text-destructive group-hover:opacity-100"
                  title="Encerrar e fechar aba"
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
            onClick={() => openModalWithPreset()}
            className="h-7 px-2.5 text-xs"
          >
            <IconPlus className="mr-1 h-3.5 w-3.5" />
            Nova Aba
          </Button>
        </div>

        {/* Barra de Ações do Terminal (Ícones) */}
        <div className="flex flex-wrap items-center gap-1">
          {activeSession && (
            <>
              <span
                className={cn(
                  "mr-1.5 hidden items-center gap-1.5 rounded px-2 py-0.5 text-[11px] font-medium md:inline-flex",
                  wsStatus === "connected"
                    ? "bg-emerald-500/12 text-emerald-600 dark:text-emerald-400"
                    : wsStatus === "connecting"
                      ? "bg-amber-500/12 text-amber-600 dark:text-amber-400"
                      : "bg-destructive/12 text-destructive"
                )}
              >
                <span
                  className={cn(
                    "h-1.5 w-1.5 rounded-full",
                    wsStatus === "connected"
                      ? "bg-emerald-500"
                      : wsStatus === "connecting"
                        ? "bg-amber-500 animate-pulse"
                        : "bg-destructive"
                  )}
                />
                {wsStatus === "connected"
                  ? `PID ${activeSession.pid} • ${activeSession.cwd}`
                  : wsStatus === "connecting"
                    ? "Conectando..."
                    : "Desconectado"}
              </span>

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

          <Button
            type="button"
            size="sm"
            variant="ghost"
            onClick={() => navigate("/app/terminal/comandos")}
            className="h-7 px-2 text-xs text-muted-foreground hover:bg-muted hover:text-foreground"
            title="Abrir biblioteca de Comandos Rápidos & Snippets"
          >
            <IconBolt className="mr-1 h-3.5 w-3.5 text-primary" />
            <span className="hidden sm:inline">Snippets</span>
          </Button>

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
              onClick={() => void handleCloseSession(activeSession.id)}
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

      {/* Área Principal: Emulador @xterm/xterm ou Launchpad Contextual da Fatia */}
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
          <div className="w-full max-w-3xl rounded-xl border border-border bg-card p-6 shadow-sm">
            <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-3">
                <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-primary/15 text-primary">
                  {activeSlice === "hermes" ? (
                    <IconRobot className="h-6 w-6" />
                  ) : activeSlice === "agy" ? (
                    <IconSparkles className="h-6 w-6" />
                  ) : (
                    <IconTerminal2 className="h-6 w-6" />
                  )}
                </div>
                <div>
                  <h2 className="text-base font-semibold text-foreground">
                    {activeSlice === "hermes"
                      ? "Hermes Agent TUI (hermes --tui)"
                      : activeSlice === "agy"
                        ? "Antigravity CLI (agy)"
                        : "Console — Bash Host (agy1)"}
                  </h2>
                  <p className="text-xs text-muted-foreground">
                    {activeSlice === "hermes"
                      ? "Terminal interativo oficial do Hermes Agent conectado ao gateway local do servidor agy1."
                      : activeSlice === "agy"
                        ? "Assistente de código Antigravity CLI no servidor agy1 com escolha de diretório de projeto."
                        : "Shell Bash interativo no servidor agy1 com persistência de estado PTY."}
                  </p>
                </div>
              </div>

              {/* Seletor Rápido de Diretório para o Launchpad */}
              {(catalog?.allowed_cwds || []).length > 0 && (
                <div className="flex items-center gap-2">
                  <IconFolder className="h-4 w-4 text-primary" />
                  <select
                    value={selectedCwd}
                    onChange={(e) => setSelectedCwd(e.target.value)}
                    className="h-8 rounded-md border border-input bg-background px-2.5 text-xs text-foreground focus:border-primary focus:outline-hidden"
                    title="Diretório de trabalho inicial (cwd)"
                  >
                    {(catalog?.allowed_cwds || []).map((c) => (
                      <option key={c.path} value={c.path}>
                        {c.label}
                      </option>
                    ))}
                  </select>
                </div>
              )}
            </div>

            {isLoading ? (
              <div className="py-8 text-center text-xs text-muted-foreground">
                Carregando catálogo de terminais...
              </div>
            ) : (
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                {visibleProfiles.map((prof) => {
                  const IconComp = getProfileIcon(prof.id);
                  const launchCwd =
                    prof.id === "container_shell"
                      ? "/app"
                      : selectedCwd || prof.default_cwd;
                  return (
                    <div
                      key={prof.id}
                      className="flex flex-col justify-between rounded-lg border border-border bg-muted/20 p-4 transition hover:border-primary/50"
                    >
                      <div>
                        <div className="mb-2 flex items-center justify-between">
                          <div className="flex items-center gap-2">
                            <IconComp className="h-4 w-4 text-primary" />
                            <span className="text-sm font-semibold text-foreground">
                              {prof.label}
                            </span>
                          </div>
                          <span className="rounded bg-primary/10 px-2 py-0.5 text-[10px] font-semibold text-primary">
                            {prof.badge}
                          </span>
                        </div>
                        <p className="mb-3 text-xs leading-relaxed text-muted-foreground">
                          {prof.description}
                        </p>
                      </div>
                      <div className="flex items-center justify-between border-t border-border pt-3">
                        <span className="truncate font-mono text-[11px] text-muted-foreground">
                          {launchCwd}
                        </span>
                        <Button
                          type="button"
                          size="sm"
                          disabled={isSpawning}
                          onClick={() =>
                            void handleSpawnSession(prof.id, launchCwd, prof.label)
                          }
                          className="h-7 px-3 text-xs"
                        >
                          <IconPlayerPlay className="mr-1 h-3.5 w-3.5" />
                          Iniciar
                        </Button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Modal de Criação de Nova Aba com Escolha de Perfil e Diretório */}
      {isNewModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-xs">
          <div className="w-full max-w-lg rounded-xl border border-border bg-card p-5 text-card-foreground shadow-2xl">
            <div className="mb-4 flex items-center justify-between border-b border-border pb-3">
              <div className="flex items-center gap-2">
                <IconBolt className="h-4 w-4 text-primary" />
                <h3 className="text-sm font-semibold">Nova Sessão de Terminal PTY</h3>
              </div>
              <button
                type="button"
                onClick={() => setIsNewModalOpen(false)}
                className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
              >
                <IconX className="h-4 w-4" />
              </button>
            </div>

            <div className="space-y-4">
              <div>
                <label className="mb-1.5 block text-xs font-medium text-muted-foreground">
                  Perfil de Execução
                </label>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {(catalog?.profiles || []).map((prof) => {
                    const IconComp = getProfileIcon(prof.id);
                    const active = selectedProfile === prof.id;
                    return (
                      <button
                        key={prof.id}
                        type="button"
                        onClick={() => {
                          setSelectedProfile(prof.id);
                          setSelectedCwd(prof.default_cwd);
                        }}
                        className={cn(
                          "flex flex-col items-start rounded-lg border p-2.5 text-left transition",
                          active
                            ? "border-primary bg-primary/10 text-foreground"
                            : "border-border bg-muted/30 text-foreground/85 hover:border-primary/40"
                        )}
                      >
                        <div className="flex w-full items-center justify-between">
                          <span className="flex items-center gap-1.5 text-xs font-semibold">
                            <IconComp className="h-3.5 w-3.5 text-primary" />
                            {prof.label}
                          </span>
                        </div>
                        <span className="mt-1 line-clamp-2 text-[11px] text-muted-foreground">
                          {prof.description}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>

              <div>
                <label className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
                  <IconFolder className="h-3.5 w-3.5 text-primary" />
                  Diretório de Trabalho Inicial (`cwd`)
                </label>
                <select
                  value={selectedCwd}
                  onChange={(e) => setSelectedCwd(e.target.value)}
                  className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs text-foreground focus:border-primary focus:outline-hidden"
                >
                  {(catalog?.allowed_cwds || []).map((c) => (
                    <option key={c.path} value={c.path}>
                      {c.label}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="mb-1.5 block text-xs font-medium text-muted-foreground">
                  Título da Aba (opcional)
                </label>
                <ClearableInput
                  value={customTitle}
                  onChange={(e) => setCustomTitle(e.target.value)}
                  onClear={() => setCustomTitle("")}
                  placeholder="Ex.: Hermes Principal, Deploy CoreDebian..."
                  className="h-8 text-xs"
                />
              </div>
            </div>

            <div className="mt-5 flex items-center justify-end gap-2 border-t border-border pt-3">
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => setIsNewModalOpen(false)}
                className="text-xs"
              >
                Cancelar
              </Button>
              <Button
                type="button"
                size="sm"
                disabled={isSpawning}
                onClick={() => void handleSpawnSession()}
                className="text-xs"
              >
                <IconPlayerPlay className="mr-1.5 h-3.5 w-3.5" />
                {isSpawning ? "Iniciando..." : "Abrir Terminal"}
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default TerminalView;
