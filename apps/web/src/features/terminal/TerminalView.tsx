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
  IconInfoCircle,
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
import { Modal } from "@/components/ui/modal";
import {
  getDefaultTerminalCwd,
  SliceSettingsDrawer,
  type WorkspaceSliceSettingsData,
} from "@/components/ui/slice-settings-drawer";
import { Switch } from "@/components/ui/switch";
import { useRouter } from "@/core/router";
import type { FeatureMetadata } from "@/features/registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { AXIOS_INSTANCE, refreshAccessTokenSilently } from "@/lib/api-client";
import { cn } from "@/lib/utils";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "terminal",
  appId: "agentico",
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
  order: 30,
  showInSidebar: true,
  customShellLayout: true,
};

type TerminalProfileType = "hermes" | "agy" | "host_bash" | "container_shell";
type TerminalActivityState = "idle" | "working" | "waiting_input";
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
  activity_state?: TerminalActivityState;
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

interface PromptHistoryEntry {
  id: string;
  prompt: string;
  target_profile: TerminalProfileType;
  estimated_tokens: number;
  char_count: number;
  sent_at: number;
  executed_immediately: boolean;
}

const PROMPT_SLASH_SHORTCUTS: {
  command: string;
  label: string;
  description: string;
}[] = [
  {
    command: "/grill-me",
    label: "/grill-me",
    description: "Alinhar decisões em árvore (1 pergunta por vez) antes de codificar",
  },
  {
    command: "/plan",
    label: "/plan",
    description: "Gerar plano estruturado passo a passo antes da execução",
  },
  {
    command: "/boost",
    label: "/boost",
    description: "Análise profunda, múltiplas perspectivas e verificação rigorosa",
  },
  {
    command: "/code-review",
    label: "/code-review",
    description: "Revisar código (Code Smells + Conformidade com o Plano e Blast Radius)",
  },
  {
    command: "/tdd",
    label: "/tdd",
    description: "Ciclo Red -> Green -> Refactor focado nas fronteiras públicas",
  },
  {
    command: "/compact",
    label: "/compact",
    description: "Compactar contexto da conversa para economizar janela de tokens",
  },
  {
    command: "/goal",
    label: "/goal",
    description: "Executar tarefa longa de ponta a ponta até atingir 100% da meta",
  },
];

const PROMPT_STRUCTURE_BLOCKS: {
  id: string;
  label: string;
  template: string;
  tooltip: string;
}[] = [
  {
    id: "objetivo",
    label: "+ Objetivo",
    template: "Objetivo: ",
    tooltip: "Define de forma direta o resultado esperado (economiza idas e vindas)",
  },
  {
    id: "contexto",
    label: "+ Arquivos / Rota",
    template: "Contexto/Arquivos: ",
    tooltip: "Aponta a rota ou arquivos exatos para evitar buscas desnecessárias",
  },
  {
    id: "restricoes",
    label: "+ Restrições",
    template: "Restrições: ",
    tooltip: "Delimita o que NÃO alterar para mudanças cirúrgicas",
  },
  {
    id: "aceite",
    label: "+ Validação",
    template: "Validação: ",
    tooltip: "Especifica como comprovar que a entrega funcionou",
  },
];

export function estimatePromptTokens(raw: string): number {
  const trimmed = (raw || "").trim();
  if (!trimmed) return 0;
  const words = trimmed.split(/\s+/).filter(Boolean).length;
  const charBased = Math.ceil(trimmed.length / 3.6);
  const wordBased = Math.ceil(words * 1.35);
  return Math.max(1, Math.round((charBased + wordBased) / 2));
}

export function compactPromptForTokenEconomy(raw: string): {
  text: string;
  savedTokens: number;
  savedChars: number;
} {
  const beforeTokens = estimatePromptTokens(raw);
  const beforeChars = (raw || "").length;

  const cleanedLines = (raw || "")
    .replace(/\r\n/g, "\n")
    .split("\n")
    .map((line) => {
      const trimmedRight = line.replace(/[ \t]+$/g, "");
      if (/^(Objetivo|Contexto\/Arquivos|Restrições|Validação):\s*$/i.test(trimmedRight.trim())) {
        return "";
      }
      if (/^\s*[-*•]\s*$/.test(trimmedRight)) {
        return "";
      }
      return trimmedRight.replace(/([^\s])[ \t]{2,}/g, "$1 ");
    });

  const compacted = cleanedLines
    .join("\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim();

  const afterTokens = estimatePromptTokens(compacted);
  const afterChars = compacted.length;

  return {
    text: compacted,
    savedTokens: Math.max(0, beforeTokens - afterTokens),
    savedChars: Math.max(0, beforeChars - afterChars),
  };
}

function resolveActiveTerminalSlice(segments: string[]): TerminalAppSlice {
  const first = segments[0]?.toLowerCase();
  const raw =
    first === "app" || first === "apps"
      ? segments[2]?.toLowerCase() || "console"
      : first === "terminal" || first === "agentico"
        ? segments[1]?.toLowerCase() || "console"
        : first || "console";

  if (["hermes", "hermes-tui", "agentes", "agentes-tui"].includes(raw)) {
    return "hermes";
  }
  if (["agy", "gemini", "antigravity", "agy-cli"].includes(raw)) {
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
  if (profile === "hermes") return "/app/agentico/hermes";
  if (profile === "agy") return "/app/agentico/agy";
  return "/app/agentico/console";
}

function getDefaultProfileForSlice(slice: TerminalAppSlice): TerminalProfileType {
  if (slice === "hermes") return "hermes";
  if (slice === "agy") return "agy";
  return "host_bash";
}

function getSliceSettingsKeyForProfile(profile: TerminalProfileType): string {
  if (profile === "hermes") return "terminal_hermes";
  if (profile === "agy") return "terminal_agy";
  return "terminal";
}

function isSameProfileGroup(a: TerminalProfileType, b: TerminalProfileType): boolean {
  if (a === "host_bash" || a === "container_shell") {
    return b === "host_bash" || b === "container_shell";
  }
  return a === b;
}

function formatTabNumber(num: number): string {
  return `#${String(Math.max(1, num)).padStart(2, "0")}`;
}

function extractTabNumber(rawTitle?: string | null): number | null {
  if (!rawTitle) return null;
  const match = rawTitle.match(/#(\d+)/);
  if (!match) return null;
  const parsed = Number.parseInt(match[1], 10);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
}

function normalizeSessionsSequentialTitles(
  rawList: TerminalSessionItem[]
): TerminalSessionItem[] {
  const counters: Record<string, number> = {};
  const sorted = [...rawList].sort((a, b) => a.created_at - b.created_at);
  return sorted.map((sess) => {
    const groupKey =
      sess.profile === "host_bash" || sess.profile === "container_shell"
        ? "console"
        : sess.profile;
    const existingNum = extractTabNumber(sess.title);
    if (existingNum !== null) {
      counters[groupKey] = Math.max(counters[groupKey] || 0, existingNum);
      return {
        ...sess,
        title: formatTabNumber(existingNum),
      };
    }
    const nextNum = (counters[groupKey] || 0) + 1;
    counters[groupKey] = nextNum;
    return {
      ...sess,
      title: formatTabNumber(nextNum),
    };
  });
}

function getNextSequentialTabTitle(
  allSessions: TerminalSessionItem[],
  targetProfile: TerminalProfileType
): string {
  const matching = allSessions
    .filter((s) => isSameProfileGroup(s.profile, targetProfile))
    .slice()
    .sort((a, b) => a.created_at - b.created_at);
  let maxNum = 0;
  matching.forEach((sess, idx) => {
    const extracted = extractTabNumber(sess.title);
    const num = extracted ?? idx + 1;
    if (num > maxNum) {
      maxNum = num;
    }
  });
  return formatTabNumber(maxNum + 1);
}

function formatDisplayTabLabel(
  sess: TerminalSessionItem,
  fallbackIndex: number
): string {
  const extracted = extractTabNumber(sess.title);
  return formatTabNumber(extracted ?? fallbackIndex + 1);
}

// eslint-disable-next-line no-control-regex
const ANSI_ESCAPE_CLEAN_RE = /\x1b(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|P[^\x1b]*\x1b\\)/g;
const WAITING_FOR_INTERACTION_RE =
  /(?:\(Recommended\)|Select an option|Enter to select|Enter to confirm|Use arrow keys|Type your answer|Escolha uma op[çc][ãa]o|\[(?:y\/n|Y\/n|y\/N|s\/n|S\/n|s\/N)\]|\((?:y\/n|Y\/n|y\/N|s\/n|S\/n|s\/N)\)|(?:Allow|Approve|Confirm|Proceed)\b[^.\n]{0,60}\?|(?:Deseja continuar|Confirma)\b[^.\n]{0,60}\??|\[sudo\] password|Password:|Enter passphrase|passphrase for|Press Enter to continue|Pressione Enter)/i;
const ACTIVE_SPINNER_RE =
  /(?:[⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏]|(?:Thinking|Working|Executing|Generating|Running)\.{0,3}|Esc to interrupt|ctrl\+c to interrupt)/i;

function stripAnsiForActivity(raw: string): string {
  return (raw || "").replace(ANSI_ESCAPE_CLEAN_RE, "");
}

function detectWaitingForInteraction(
  cleanTail: string,
  profile: TerminalProfileType
): boolean {
  if (!cleanTail) return false;
  const tail = cleanTail.slice(-1400);
  if (WAITING_FOR_INTERACTION_RE.test(tail)) {
    return true;
  }
  if (profile === "agy" || profile === "hermes") {
    const meaningfulLines: string[] = [];
    for (const rawLine of tail.split(/\r?\n/)) {
      const line = rawLine.trim();
      if (!line) continue;
      if (/^[─━│┃╭╮╰╯┌┐└┘═║╔╗╚╝>•❯*>\s]+$/.test(line)) continue;
      const lower = line.toLowerCase();
      if (
        lower.includes("shift+tab") ||
        lower.includes("ctrl+c") ||
        lower.includes("alt+") ||
        lower.includes("/help") ||
        lower.includes("type a message") ||
        lower.includes("digite") ||
        lower.includes("tokens") ||
        lower.includes("context")
      ) {
        continue;
      }
      meaningfulLines.push(line);
    }
    const lastThree = meaningfulLines.slice(-3);
    for (const candidate of lastThree) {
      if (candidate.endsWith("?") && candidate.length > 8) {
        return true;
      }
    }
  }
  return false;
}

function getTabStatusIndicatorProps(
  isAlive: boolean,
  activityState: TerminalActivityState,
  pid: number
): { dotClassName: string; statusTitle: string; statusShortLabel: string } {
  if (!isAlive) {
    return {
      dotClassName: "bg-muted-foreground/50",
      statusTitle: "Processo encerrado",
      statusShortLabel: "Encerrado",
    };
  }
  if (activityState === "working") {
    return {
      dotClassName: "bg-amber-500 animate-pulse ring-2 ring-amber-500/30",
      statusTitle: `Trabalhando... (PID ${pid})`,
      statusShortLabel: "Trabalhando",
    };
  }
  if (activityState === "waiting_input") {
    return {
      dotClassName: "bg-red-500 animate-pulse ring-2 ring-red-500/35",
      statusTitle: `Aguardando interação (PID ${pid})`,
      statusShortLabel: "Aguardando interação",
    };
  }
  return {
    dotClassName: "bg-emerald-500",
    statusTitle: `Liberado para usar (PID ${pid})`,
    statusShortLabel: "Liberado para usar",
  };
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
      return "Gemini (Agy)";
    case "host_bash":
      return "Console — Bash Host (agy1)";
    default:
      return "Console — Container Shell (API)";
  }
}

function isAgentExecutorProfile(
  profile: TerminalProfileType,
  catalogProfiles?: TerminalProfileInfo[]
): boolean {
  const found = catalogProfiles?.find((p) => p.id === profile);
  if (found) {
    return found.badge.toLowerCase().includes("agente");
  }
  return profile === "hermes" || profile === "agy";
}

function getExecutorBadgeLabel(
  profile: TerminalProfileType,
  catalogProfiles?: TerminalProfileInfo[]
): string {
  const found = catalogProfiles?.find((p) => p.id === profile);
  if (isAgentExecutorProfile(profile, catalogProfiles)) {
    if (profile === "hermes") return "Agente: Hermes";
    if (profile === "agy") return "Agente: Gemini (Agy)";
    return `Agente: ${found?.label || profile}`;
  }
  if (profile === "host_bash") return "Console: Bash Host";
  return "Console: Container Shell";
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

  // Confirmação ao fechar aba com bolinha Amarela (working) ou Vermelha (waiting_input)
  const [pendingCloseSession, setPendingCloseSession] = useState<{
    id: string;
    label: string;
    state: TerminalActivityState;
    pid: number;
  } | null>(null);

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
      const list = normalizeSessionsSequentialTitles(sessRes.data.items || []);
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
      const sequentialTitle = getNextSequentialTabTitle(sessions, prof);
      const rawTitle = (titleOverride || "").trim();
      const extractedNum = extractTabNumber(rawTitle);
      const title =
        extractedNum !== null ? formatTabNumber(extractedNum) : sequentialTitle;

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
        const created: TerminalSessionItem = {
          ...res.data,
          title:
            extractTabNumber(res.data.title) !== null
              ? formatTabNumber(extractTabNumber(res.data.title)!)
              : title,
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
      if (effectiveState === "working" || effectiveState === "waiting_input") {
        setPendingCloseSession({
          id: sess.id,
          label: formatDisplayTabLabel(sess, fallbackIdx),
          state: effectiveState,
          pid: sess.pid,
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
                  ? {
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

  // Zero-click auto-spawn ao abrir os menus dedicados `/app/agentico/hermes`, `/app/agentico/agy` ou `/app/agentico/console`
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
      const targetProfile = getDefaultProfileForSlice(activeSlice);
      const defaultCwd = resolveDefaultCwdForProfile(targetProfile);
      void handleSpawnSession(targetProfile, defaultCwd, undefined, false);
    }
  }, [
    hasLoadedCatalog,
    isLoading,
    isSpawning,
    activeSlice,
    visibleSessions.length,
    resolveDefaultCwdForProfile,
    handleSpawnSession,
  ]);

  const renderSnippetModal = () => {
    if (!isSnippetModalOpen) return null;
    const isSelectedAgent = isAgentExecutorProfile(snippetProfile, catalog?.profiles);
    return (
      <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-xs">
        <div className="max-h-[92vh] w-full max-w-xl overflow-y-auto rounded-xl border border-border bg-card p-5 text-card-foreground shadow-2xl">
          <div className="mb-4 flex items-center justify-between border-b border-border pb-3">
            <div className="flex items-center gap-2">
              <IconBolt className="h-4 w-4 text-primary" />
              <div>
                <h3 className="text-sm font-semibold">
                  {editingSnippet
                    ? "Editar Comando Rápido & Executor"
                    : "Novo Comando Rápido"}
                </h3>
                <p className="text-[11px] text-muted-foreground">
                  Defina qual Agente de IA ou Console executará este comando e edite seu conteúdo.
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setIsSnippetModalOpen(false)}
              className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              <IconX className="h-4 w-4" />
            </button>
          </div>

          <div className="space-y-4">
            {/* 1. Especificação do Executor: Agentes de IA vs Console Operacional */}
            <div className="rounded-lg border border-border bg-muted/20 p-3 space-y-3">
              <div>
                <span className="block text-xs font-semibold text-foreground">
                  1. Quem vai executar este comando? *
                </span>
                <span className="text-[11px] text-muted-foreground">
                  Vincule o comando a um Agente Autônomo de IA (hoje Hermes ou Agy, ou futuros agentes) ou ao Console Operacional (Bash).
                </span>
              </div>

              <div className="space-y-2">
                <span className="block text-[10px] font-semibold uppercase tracking-wider text-primary">
                  Agentes Autônomos de IA
                </span>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {agentProfiles.map((prof) => {
                    const IconComp = getProfileIcon(prof.id);
                    const isSelected = snippetProfile === prof.id;
                    return (
                      <button
                        key={prof.id}
                        type="button"
                        onClick={() => {
                          setSnippetProfile(prof.id);
                          if (!snippetCwd) {
                            setSnippetCwd(prof.default_cwd);
                          }
                        }}
                        className={cn(
                          "flex flex-col items-start rounded-lg border p-2.5 text-left transition",
                          isSelected
                            ? "border-primary bg-primary/12 text-foreground shadow-2xs"
                            : "border-border bg-card text-foreground/85 hover:border-primary/40"
                        )}
                      >
                        <div className="flex w-full items-center justify-between gap-1.5">
                          <span className="inline-flex items-center gap-1.5 text-xs font-semibold">
                            <IconComp className="h-3.5 w-3.5 text-primary" />
                            {prof.id === "hermes"
                              ? "Hermes Agent"
                              : prof.id === "agy"
                                ? "Gemini (Agy)"
                                : prof.label}
                          </span>
                          <span className="rounded bg-primary/10 px-1.5 py-0.5 text-[9px] font-semibold text-primary">
                            Agente IA
                          </span>
                        </div>
                        <span className="mt-1 line-clamp-1 text-[10px] text-muted-foreground">
                          Envia prompt/comando direto ao agente em tela
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="space-y-2 pt-1">
                <span className="block text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                  Console Operacional (Terminal Interativo Normal)
                </span>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {consoleProfiles.map((prof) => {
                    const IconComp = getProfileIcon(prof.id);
                    const isSelected = snippetProfile === prof.id;
                    return (
                      <button
                        key={prof.id}
                        type="button"
                        onClick={() => {
                          setSnippetProfile(prof.id);
                          if (prof.id === "container_shell") {
                            setSnippetCwd("/app");
                          }
                        }}
                        className={cn(
                          "flex flex-col items-start rounded-lg border p-2.5 text-left transition",
                          isSelected
                            ? "border-primary bg-primary/12 text-foreground shadow-2xs"
                            : "border-border bg-card text-foreground/85 hover:border-primary/40"
                        )}
                      >
                        <div className="flex w-full items-center justify-between gap-1.5">
                          <span className="inline-flex items-center gap-1.5 text-xs font-semibold">
                            <IconComp className="h-3.5 w-3.5 text-primary" />
                            {prof.id === "host_bash"
                              ? "Console (Bash Host)"
                              : prof.label}
                          </span>
                          <span className="rounded border border-border bg-muted px-1.5 py-0.5 text-[9px] font-medium text-muted-foreground">
                            Console
                          </span>
                        </div>
                        <span className="mt-1 line-clamp-1 text-[10px] text-muted-foreground">
                          Executa comando shell no terminal do operador
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-muted-foreground">
                2. Título do Comando Rápido *
              </label>
              <ClearableInput
                value={snippetTitle}
                onChange={(e) => setSnippetTitle(e.target.value)}
                onClear={() => setSnippetTitle("")}
                placeholder={
                  isSelectedAgent
                    ? "Ex.: Planejamento Estruturado (/plan)"
                    : "Ex.: Rodar Testes da Fatia Storage"
                }
                className="h-8 text-xs"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-muted-foreground">
                {isSelectedAgent
                  ? "3. Prompt ou Comando para o Agente em Tela *"
                  : "3. Linha de Comando Shell para o Console (Bash) *"}
              </label>
              <textarea
                rows={3}
                value={snippetCommand}
                onChange={(e) => setSnippetCommand(e.target.value)}
                placeholder={
                  isSelectedAgent
                    ? "Ex.: /grill-me ou instrução direta para o agente executar..."
                    : "Ex.: pytest src/slices/storage/tests/ -q"
                }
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
                placeholder="Explica brevemente o propósito deste comando ou prompt"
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
            </div>

            <div className="flex items-center justify-between rounded-lg border border-border bg-muted/30 px-3 py-2">
              <div>
                <span className="block text-xs font-medium text-foreground">
                  Executar imediatamente com Enter
                </span>
                <span className="text-[11px] text-muted-foreground">
                  Desative se preferir apenas inserir no prompt para complementar antes de enviar.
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
              {isSavingSnippet ? "Salvando..." : "Salvar"}
            </Button>
          </div>
        </div>
      </div>
    );
  };

  const renderCloseSessionConfirmModal = () => {
    if (!pendingCloseSession) return null;
    const isWorking = pendingCloseSession.state === "working";
    const statusBadgeClass = isWorking
      ? "border-amber-500/40 bg-amber-500/12 text-amber-600 dark:text-amber-400"
      : "border-rose-500/40 bg-rose-500/12 text-rose-600 dark:text-rose-400";
    const statusDotClass = isWorking ? "bg-amber-400" : "bg-rose-500";
    const statusLabel = isWorking
      ? "Trabalhando (Amarelo)"
      : "Aguardando Interação (Vermelho)";

    return (
      <Modal
        open={Boolean(pendingCloseSession)}
        onClose={() => setPendingCloseSession(null)}
        title={`Encerrar aba ${pendingCloseSession.label}?`}
        subtitle="Sessão ativa com atividade pendente no terminal."
        size="sm"
        footer={
          <>
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() => setPendingCloseSession(null)}
              className="text-xs"
            >
              Manter Sessão Aberta
            </Button>
            <Button
              type="button"
              size="sm"
              variant="destructive"
              onClick={() => {
                const targetId = pendingCloseSession.id;
                setPendingCloseSession(null);
                void handleCloseSession(targetId);
              }}
              className="text-xs"
            >
              Encerrar Mesmo Assim
            </Button>
          </>
        }
      >
        <div className="space-y-3 text-xs">
          <div className="flex items-center gap-2">
            <span
              className={cn(
                "inline-flex items-center gap-1.5 rounded-md border px-2 py-1 font-medium",
                statusBadgeClass
              )}
            >
              <span className={cn("h-2 w-2 rounded-full animate-pulse", statusDotClass)} />
              {statusLabel}
            </span>
            <span className="font-mono font-semibold text-foreground">
              {pendingCloseSession.label}
            </span>
          </div>
          <p className="text-muted-foreground leading-relaxed">
            {isWorking
              ? "O agente ou processo nesta aba ainda está executando comandos em tempo real. Encerrar agora interromperá imediatamente a execução em andamento."
              : "Esta aba está aguardando uma resposta ou revisão sua no terminal. Encerrar agora descartará o estado atual da sessão."}
          </p>
        </div>
      </Modal>
    );
  };

  const renderPromptEditorModal = () => {
    if (!isPromptEditorOpen) return null;

    const targetProf =
      activeSession?.profile || getDefaultProfileForSlice(activeSlice);
    const targetExecutorLabel =
      targetProf === "hermes"
        ? "Hermes Agent"
        : targetProf === "agy"
          ? "Gemini (Agy)"
          : "Console (Bash)";
    const TargetIcon = getProfileIcon(targetProf);

    const charCount = promptDraft.length;
    const trimmedPrompt = promptDraft.trim();
    const wordCount = trimmedPrompt
      ? trimmedPrompt.split(/\s+/).filter(Boolean).length
      : 0;
    const lineCount = promptDraft ? promptDraft.split(/\r?\n/).length : 1;
    const estimatedTokens = estimatePromptTokens(promptDraft);

    const sideQuery = promptSideSearch.trim().toLowerCase();
    const favoritePromptsForAgent = snippets.filter((s) => {
      if (
        (targetProf === "hermes" || targetProf === "agy") &&
        s.target_profile !== targetProf
      ) {
        return false;
      }
      if (!sideQuery) return true;
      return (
        s.title.toLowerCase().includes(sideQuery) ||
        s.command.toLowerCase().includes(sideQuery) ||
        s.description.toLowerCase().includes(sideQuery)
      );
    });

    const filteredPromptHistory = promptHistory.filter((h) => {
      if (!sideQuery) return true;
      return h.prompt.toLowerCase().includes(sideQuery);
    });

    const activeTabNumberLabel = activeSession
      ? formatDisplayTabLabel(
          activeSession,
          Math.max(
            0,
            visibleSessions.findIndex((s) => s.id === activeSession.id)
          )
        )
      : "Nova Sessão";

    return (
      <Modal
        open={isPromptEditorOpen}
        onClose={() => setIsPromptEditorOpen(false)}
        title={`Editor de Prompt — ${targetExecutorLabel}`}
        subtitle="Redija, estruture e enxugue prompts para economizar tokens."
        icon={<IconEdit className="h-4 w-4" />}
        size="xl"
        allowFullscreenToggle
        subHeader={
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-md border border-border bg-card px-2.5 py-1 font-medium text-foreground">
                <TargetIcon className="h-3.5 w-3.5 text-primary" />
                <span>{targetExecutorLabel}</span>
                <span className="font-mono text-muted-foreground">
                  ({activeTabNumberLabel})
                </span>
              </span>

              <span className="inline-flex items-center gap-1.5 rounded-md border border-primary/30 bg-primary/10 px-2.5 py-1 font-mono font-semibold text-primary">
                ~{estimatedTokens} tokens
              </span>

              <span className="text-[11px] text-muted-foreground">
                {wordCount} palavras • {charCount} caracteres • {lineCount}{" "}
                {lineCount === 1 ? "linha" : "linhas"}
              </span>

              {promptTokensSavedTotal > 0 && (
                <span className="inline-flex items-center gap-1 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[11px] font-medium text-emerald-600 dark:text-emerald-400">
                  <IconCheck className="h-3 w-3" />
                  Economia acumulada: -{promptTokensSavedTotal} ~tokens
                </span>
              )}
            </div>

            <div className="flex items-center gap-1.5">
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={!trimmedPrompt}
                onClick={handleCompactPromptDraft}
                className="h-7 gap-1.5 px-2.5 text-xs"
                title="Remove linhas vazias duplicadas, espaços excedentes e marcadores em branco para economizar tokens"
              >
                <IconSparkles className="h-3.5 w-3.5 text-primary" />
                <span>Enxugar Prompt (Economizar Tokens)</span>
              </Button>

              <Button
                type="button"
                size="sm"
                variant="ghost"
                disabled={!promptDraft}
                onClick={() => {
                  void navigator.clipboard.writeText(promptDraft);
                  setPromptSavedFeedback("Prompt copiado para a área de transferência!");
                  window.setTimeout(() => setPromptSavedFeedback(null), 2200);
                }}
                className="h-7 px-2 text-xs text-muted-foreground hover:text-foreground"
                title="Copiar texto do editor"
              >
                <IconCopy className="mr-1 h-3.5 w-3.5" />
                Copiar
              </Button>

              <Button
                type="button"
                size="sm"
                variant="ghost"
                disabled={!promptDraft}
                onClick={() => setPromptDraft("")}
                className="h-7 px-2 text-xs text-muted-foreground hover:text-destructive"
                title="Limpar rascunho atual"
              >
                <IconTrash className="mr-1 h-3.5 w-3.5" />
                Limpar
              </Button>
            </div>
          </div>
        }
        footer={
          <>
            <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
              <span>
                Rascunho salvo automaticamente •{" "}
                <strong className="font-semibold text-foreground">Enter</strong> quebra
                linha •{" "}
                <strong className="font-semibold text-foreground">Ctrl+Enter</strong>{" "}
                insere no terminal
              </span>
              {promptSavedFeedback && (
                <span className="font-medium text-emerald-600 dark:text-emerald-400">
                  • {promptSavedFeedback}
                </span>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => setIsPromptEditorOpen(false)}
                className="text-xs"
              >
                Fechar (Manter Rascunho)
              </Button>

              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={!trimmedPrompt || isSendingPrompt}
                onClick={() => void handleSendCuratedPrompt(false)}
                className="gap-1.5 text-xs"
                title="Insere o prompt curado no terminal ativo sem pressionar Enter, permitindo revisar antes de executar"
              >
                <IconTerminal2 className="h-3.5 w-3.5" />
                <span>Inserir no Terminal (Sem Enter)</span>
              </Button>

              <Button
                type="button"
                size="sm"
                disabled={!trimmedPrompt || isSendingPrompt}
                onClick={() => void handleSendCuratedPrompt(true)}
                className="gap-1.5 text-xs"
                title="Envia o prompt curado e pressiona Enter imediatamente no terminal"
              >
                <IconPlayerPlay className="h-3.5 w-3.5" />
                <span>
                  {isSendingPrompt
                    ? "Enviando..."
                    : `Enviar com Enter (${targetExecutorLabel})`}
                </span>
              </Button>
            </div>
          </>
        }
      >
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          {/* Coluna Esquerda / Principal: Redação e Curadoria (7 colunas) */}
          <div className="space-y-3 lg:col-span-7">
            {/* 1. Chips de Slash Commands / Fluxos de Engenharia */}
            <div className="rounded-lg border border-border bg-muted/20 p-3 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-1">
                <span className="text-[11px] font-semibold text-foreground">
                  1. Fluxo / Slash Command (1 clique para prefixar ou alternar)
                </span>
                <span className="text-[10px] text-muted-foreground">
                  Direciona o modo de raciocínio do agente
                </span>
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                {PROMPT_SLASH_SHORTCUTS.map((item) => {
                  const isPrefixActive =
                    trimmedPrompt === item.command ||
                    trimmedPrompt.startsWith(`${item.command} `);
                  return (
                    <button
                      key={item.command}
                      type="button"
                      onClick={() => handleToggleSlashCommand(item.command)}
                      title={item.description}
                      className={cn(
                        "inline-flex items-center gap-1 rounded-md border px-2.5 py-1 font-mono text-xs transition",
                        isPrefixActive
                          ? "border-primary bg-primary text-primary-foreground font-semibold shadow-2xs"
                          : "border-border bg-background text-foreground hover:border-primary/50 hover:bg-muted"
                      )}
                    >
                      <span>{item.label}</span>
                    </button>
                  );
                })}
              </div>
            </div>

            {/* 2. Blocos Estruturados de Curadoria */}
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-muted/15 px-3 py-2">
              <span className="text-[11px] font-medium text-muted-foreground">
                2. Estruturar prompt enxuto:
              </span>
              <div className="flex flex-wrap items-center gap-1.5">
                {PROMPT_STRUCTURE_BLOCKS.map((blk) => (
                  <button
                    key={blk.id}
                    type="button"
                    onClick={() => handleAppendPromptBlock(blk.template)}
                    title={blk.tooltip}
                    className="rounded border border-border bg-background px-2 py-1 text-[11px] font-medium text-foreground transition hover:border-primary/40 hover:text-primary"
                  >
                    {blk.label}
                  </button>
                ))}
              </div>
            </div>

            {/* 3. Área de Texto Confortável do Prompt */}
            <div className="space-y-1.5">
              <div className="flex items-center justify-between">
                <label
                  htmlFor="softforge-prompt-editor-textarea"
                  className="text-xs font-semibold text-foreground"
                >
                  3. Redação e Curadoria do Prompt
                </label>
                <button
                  type="button"
                  onClick={() => setShowSaveFavoriteForm((prev) => !prev)}
                  disabled={!trimmedPrompt}
                  className="inline-flex items-center gap-1 text-[11px] font-semibold text-primary hover:underline disabled:opacity-40"
                >
                  <IconPlus className="h-3.5 w-3.5" />
                  <span>Favoritar Prompt</span>
                </button>
              </div>

              <textarea
                id="softforge-prompt-editor-textarea"
                ref={promptTextareaRef}
                rows={12}
                value={promptDraft}
                onChange={(e) => setPromptDraft(e.target.value)}
                onKeyDown={(e) => {
                  if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
                    e.preventDefault();
                    if (e.shiftKey) {
                      void handleSendCuratedPrompt(true);
                    } else {
                      void handleSendCuratedPrompt(false);
                    }
                  }
                }}
                placeholder={`Redija ou cole aqui seu prompt para ${targetExecutorLabel}...\n\nDica: Use Enter livremente para organizar em múltiplas linhas sem disparar no terminal.\nQuando terminar de curar, clique em "Inserir no Terminal" (ou Ctrl+Enter) ou "Enviar com Enter".`}
                className="w-full min-h-[260px] resize-y rounded-lg border border-input bg-background p-3.5 font-mono text-xs leading-relaxed text-foreground placeholder:text-muted-foreground focus:border-primary focus:outline-hidden shadow-inner"
              />
            </div>

            {/* Formulário Rápido para Salvar o Rascunho Atual como Prompt Favorito */}
            {showSaveFavoriteForm && (
              <div className="rounded-lg border border-primary/30 bg-primary/5 p-3 space-y-2.5">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-foreground">
                    Salvar Prompt Curado nos Favoritos ({targetExecutorLabel})
                  </span>
                  <button
                    type="button"
                    onClick={() => setShowSaveFavoriteForm(false)}
                    className="rounded p-0.5 text-muted-foreground hover:text-foreground"
                  >
                    <IconX className="h-3.5 w-3.5" />
                  </button>
                </div>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                  <div className="sm:col-span-2">
                    <ClearableInput
                      value={quickFavoriteTitle}
                      onChange={(e) => setQuickFavoriteTitle(e.target.value)}
                      onClear={() => setQuickFavoriteTitle("")}
                      placeholder="Título do prompt favorito (ex.: Auditar Fatia & Testes)"
                      className="h-8 text-xs"
                    />
                  </div>
                  <div>
                    <select
                      value={quickFavoriteCategory}
                      onChange={(e) =>
                        setQuickFavoriteCategory(
                          e.target.value as TerminalSnippetCategory
                        )
                      }
                      className="h-8 w-full rounded-md border border-input bg-background px-2 text-xs text-foreground focus:border-primary focus:outline-hidden"
                    >
                      <option value="custom">Customizado</option>
                      <option value="guardrails">Guardrails SoftForge</option>
                      <option value="git">Git & Versionamento</option>
                      <option value="docker">Docker & Containers</option>
                      <option value="servidor">Servidor agy1</option>
                      <option value="obsidian">Segundo Cérebro (Obsidian)</option>
                    </select>
                  </div>
                </div>
                <div className="flex justify-end gap-2">
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => setShowSaveFavoriteForm(false)}
                    className="h-7 text-xs"
                  >
                    Cancelar
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    disabled={
                      isQuickSavingFavorite ||
                      !quickFavoriteTitle.trim() ||
                      !trimmedPrompt
                    }
                    onClick={() => void handleSaveDraftAsFavorite()}
                    className="h-7 text-xs"
                  >
                    {isQuickSavingFavorite ? "Salvando..." : "Salvar"}
                  </Button>
                </div>
              </div>
            )}
          </div>

          {/* Coluna Direita: Biblioteca de Favoritos & Histórico Recente (5 colunas) */}
          <div className="flex flex-col rounded-lg border border-border bg-muted/15 overflow-hidden lg:col-span-5">
            <div className="border-b border-border bg-card p-3 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <div className="inline-flex rounded-md border border-border bg-background p-0.5">
                  <button
                    type="button"
                    onClick={() => setPromptSideTab("favorites")}
                    className={cn(
                      "rounded px-2.5 py-1 text-[11px] font-medium transition",
                      promptSideTab === "favorites"
                        ? "bg-primary text-primary-foreground"
                        : "text-muted-foreground hover:text-foreground"
                    )}
                  >
                    Prompts Favoritos ({favoritePromptsForAgent.length})
                  </button>
                  <button
                    type="button"
                    onClick={() => setPromptSideTab("history")}
                    className={cn(
                      "rounded px-2.5 py-1 text-[11px] font-medium transition",
                      promptSideTab === "history"
                        ? "bg-primary text-primary-foreground"
                        : "text-muted-foreground hover:text-foreground"
                    )}
                  >
                    Histórico ({filteredPromptHistory.length})
                  </button>
                </div>

                {promptSideTab === "history" && promptHistory.length > 0 && (
                  <button
                    type="button"
                    onClick={handleClearPromptHistory}
                    className="text-[11px] text-muted-foreground hover:text-destructive"
                  >
                    Limpar histórico
                  </button>
                )}
              </div>

              <ClearableInput
                value={promptSideSearch}
                onChange={(e) => setPromptSideSearch(e.target.value)}
                onClear={() => setPromptSideSearch("")}
                placeholder={
                  promptSideTab === "favorites"
                    ? "Buscar nos prompts favoritos..."
                    : "Buscar no histórico de prompts enviados..."
                }
                className="h-8 text-xs"
              />
            </div>

            <div className="flex-1 overflow-y-auto max-h-[380px] p-3 space-y-2.5">
              {promptSideTab === "favorites" ? (
                favoritePromptsForAgent.length === 0 ? (
                  <div className="rounded-lg border border-dashed border-border p-5 text-center space-y-2">
                    <p className="text-xs font-medium text-foreground">
                      Nenhum prompt favorito encontrado
                    </p>
                    <p className="text-[11px] text-muted-foreground">
                      Redija um prompt à esquerda e clique em &ldquo;Salvar nos Prompts
                      Favoritos&rdquo; para reutilizar com 1 clique.
                    </p>
                  </div>
                ) : (
                  favoritePromptsForAgent.map((snip) => {
                    const snipTokens = estimatePromptTokens(snip.command);
                    return (
                      <div
                        key={snip.id}
                        className="rounded-lg border border-border bg-card p-3 shadow-2xs transition hover:border-primary/40 space-y-2"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <h4 className="truncate text-xs font-semibold text-foreground">
                              {snip.title}
                            </h4>
                            {snip.description && (
                              <p className="mt-0.5 line-clamp-1 text-[11px] text-muted-foreground">
                                {snip.description}
                              </p>
                            )}
                          </div>
                          <span className="shrink-0 rounded bg-muted px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground">
                            ~{snipTokens} tok
                          </span>
                        </div>

                        <div className="rounded border border-border bg-muted/40 px-2.5 py-1.5 font-mono text-[11px] text-foreground">
                          <code className="line-clamp-3 whitespace-pre-wrap break-all">
                            {snip.command}
                          </code>
                        </div>

                        <div className="flex items-center justify-end gap-1.5">
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            onClick={() => {
                              setPromptDraft((prev) =>
                                prev.trim()
                                  ? `${prev.trimEnd()}\n\n${snip.command}`
                                  : snip.command
                              );
                              promptTextareaRef.current?.focus();
                            }}
                            className="h-7 px-2 text-[11px]"
                            title="Anexa este prompt ao final do rascunho atual"
                          >
                            + Anexar
                          </Button>
                          <Button
                            type="button"
                            size="sm"
                            onClick={() => {
                              setPromptDraft(snip.command);
                              promptTextareaRef.current?.focus();
                            }}
                            className="h-7 px-2.5 text-[11px]"
                            title="Carrega este prompt no editor para curar antes de enviar"
                          >
                            Carregar no Editor
                          </Button>
                        </div>
                      </div>
                    );
                  })
                )
              ) : filteredPromptHistory.length === 0 ? (
                <div className="rounded-lg border border-dashed border-border p-5 text-center space-y-1.5">
                  <p className="text-xs font-medium text-foreground">
                    Histórico de prompts vazio
                  </p>
                  <p className="text-[11px] text-muted-foreground">
                    Os prompts que você enviar por este editor ficarão registrados aqui
                    para reutilização rápida.
                  </p>
                </div>
              ) : (
                filteredPromptHistory.map((item) => (
                  <div
                    key={item.id}
                    className="rounded-lg border border-border bg-card p-3 shadow-2xs transition hover:border-primary/40 space-y-2"
                  >
                    <div className="flex items-center justify-between gap-2 text-[10px] text-muted-foreground">
                      <span>
                        {new Date(item.sent_at).toLocaleTimeString("pt-BR", {
                          hour: "2-digit",
                          minute: "2-digit",
                        })}{" "}
                        • {getProfileLabel(item.target_profile)}
                      </span>
                      <span className="font-mono font-medium text-primary">
                        ~{item.estimated_tokens} tok
                      </span>
                    </div>

                    <div className="rounded border border-border bg-muted/40 px-2.5 py-1.5 font-mono text-[11px] text-foreground">
                      <code className="line-clamp-3 whitespace-pre-wrap break-all">
                        {item.prompt}
                      </code>
                    </div>

                    <div className="flex items-center justify-end gap-1.5">
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={() => {
                          setPromptDraft(item.prompt);
                          promptTextareaRef.current?.focus();
                        }}
                        className="h-7 px-2.5 text-[11px]"
                      >
                        Reutilizar no Editor
                      </Button>
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      </Modal>
    );
  };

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
              title="Comandos Rápidos"
              subtitle="Cadastre, edite e vincule comandos aos Agentes IA ou Console."
              sliceId="terminal_comandos"
              primaryActionLabel="Novo Comando Rápido"
              onPrimaryAction={() => openCreateSnippetModal()}
              actions={
                <div className="flex flex-wrap items-center gap-1.5">
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => setIsPromptEditorOpen(true)}
                    className="h-8 gap-1.5 text-xs"
                    title="Abrir o Editor de Prompt para redigir, estruturar e economizar tokens"
                  >
                    <IconEdit className="h-3.5 w-3.5 text-primary" />
                    <span>Editor de Prompt</span>
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => navigate("/app/agentico/hermes")}
                    className="h-8 gap-1.5 text-xs"
                  >
                    <IconRobot className="h-3.5 w-3.5 text-primary" />
                    <span>Hermes</span>
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => navigate("/app/agentico/agy")}
                    className="h-8 gap-1.5 text-xs"
                  >
                    <IconSparkles className="h-3.5 w-3.5 text-primary" />
                    <span>Gemini (Agy)</span>
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => navigate("/app/agentico/console")}
                    className="h-8 gap-1.5 text-xs"
                  >
                    <IconTerminal2 className="h-3.5 w-3.5" />
                    <span>Console</span>
                  </Button>
                </div>
              }
            />

            <ListingFilters
              tabs={snippetExecutorTabs}
              activeTab={snippetExecutorFilter}
              onTabChange={setSnippetExecutorFilter}
              search={snippetSearch}
              onSearchChange={setSnippetSearch}
              searchPlaceholder="Filtrar por título, comando, prompt ou descrição..."
              rightSlot={
                <select
                  value={snippetCategoryFilter}
                  onChange={(e) => setSnippetCategoryFilter(e.target.value)}
                  className="h-9 rounded-md border border-input bg-background px-2.5 text-xs text-foreground focus:border-primary focus:outline-hidden"
                  title="Filtrar por categoria"
                >
                  <option value="all">Todas as categorias</option>
                  <option value="guardrails">Guardrails SoftForge</option>
                  <option value="docker">Docker & Containers</option>
                  <option value="git">Git & Versionamento</option>
                  <option value="servidor">Servidor agy1</option>
                  <option value="obsidian">Segundo Cérebro (Obsidian)</option>
                  <option value="custom">Customizados</option>
                </select>
              }
            />

            {filteredSnippets.length === 0 ? (
              <DataTableCard>
                <EmptyState
                  icon={<IconBolt size={24} stroke={1.6} />}
                  title="Nenhum comando rápido encontrado para este filtro"
                  description="Cadastre um novo Comando Rápido vinculado a um Agente (Hermes, Agy) ou ao Console (Bash)."
                  actionLabel="Novo Comando Rápido"
                  onAction={() => openCreateSnippetModal()}
                />
              </DataTableCard>
            ) : (
              <div className="grid grid-cols-1 gap-3.5 lg:grid-cols-2">
                {filteredSnippets.map((snip) => {
                  const ProfileIcon = getProfileIcon(snip.target_profile);
                  const isBusy = isRunningSnippetId === snip.id;
                  const isAgent = isAgentExecutorProfile(
                    snip.target_profile,
                    catalog?.profiles
                  );
                  const executorBadge = getExecutorBadgeLabel(
                    snip.target_profile,
                    catalog?.profiles
                  );
                  return (
                    <div
                      key={snip.id}
                      className="flex flex-col justify-between rounded-lg border border-border bg-card p-4 shadow-2xs transition hover:border-primary/40"
                    >
                      <div className="space-y-2.5">
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <div className="flex flex-wrap items-center gap-2">
                              <span
                                className={cn(
                                  "inline-flex items-center gap-1 rounded px-2 py-0.5 text-[10px] font-semibold",
                                  isAgent
                                    ? "bg-primary/15 text-primary"
                                    : "border border-border bg-muted text-foreground/85"
                                )}
                              >
                                <ProfileIcon className="h-3 w-3 text-primary" />
                                {executorBadge}
                              </span>
                              <span className="rounded bg-muted/70 px-2 py-0.5 text-[10px] font-medium text-muted-foreground">
                                {SNIPPET_CATEGORY_LABELS[snip.category] || snip.category}
                              </span>
                            </div>
                            <h3 className="mt-1.5 truncate text-sm font-semibold text-foreground">
                              {snip.title}
                            </h3>
                            {snip.description && (
                              <p className="mt-0.5 text-xs text-muted-foreground">
                                {snip.description}
                              </p>
                            )}
                          </div>

                          <ActionMenu>
                            <ActionMenuItem
                              icon={<IconSparkles className="h-4 w-4" />}
                              onClick={() => handleOpenSnippetInPromptEditor(snip)}
                            >
                              Curar no Editor de Prompt
                            </ActionMenuItem>
                            <ActionMenuItem
                              icon={<IconEdit className="h-4 w-4" />}
                              onClick={() => openEditSnippetModal(snip)}
                            >
                              Editar Comando / Executor
                            </ActionMenuItem>
                            <ActionMenuItem
                              icon={<IconCopy className="h-4 w-4" />}
                              onClick={() => openDuplicateSnippetModal(snip)}
                            >
                              Duplicar Comando
                            </ActionMenuItem>
                            <ActionMenuSeparator />
                            <ActionMenuItem
                              variant="danger"
                              icon={<IconTrash className="h-4 w-4" />}
                              onClick={() => void handleDeleteSnippet(snip.id)}
                            >
                              Excluir Comando
                            </ActionMenuItem>
                          </ActionMenu>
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
                          {snip.cwd ? (
                            <span className="truncate font-mono text-[10px]">
                              cwd: {snip.cwd}
                            </span>
                          ) : (
                            <span className="text-[10px]">
                              cwd: diretório da sessão ativa
                            </span>
                          )}
                        </div>

                        <div className="flex flex-wrap items-center gap-1.5">
                          <Button
                            type="button"
                            size="sm"
                            variant="ghost"
                            onClick={() => handleOpenSnippetInPromptEditor(snip)}
                            className="h-7 px-2 text-xs text-primary hover:text-primary"
                            title="Abre este comando no Editor de Prompt para curar e enxugar tokens antes de enviar"
                          >
                            <IconEdit className="mr-1 h-3.5 w-3.5" />
                            Curar no Editor
                          </Button>
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            disabled={isBusy}
                            onClick={() => void handleTriggerSnippet(snip, false)}
                            className="h-7 px-2.5 text-xs"
                            title="Abre a tela do Agente/Console vinculado e insere no prompt sem pressionar Enter"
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
                            title="Envia com Enter para execução direta pelo Agente ou Console vinculado"
                          >
                            <IconPlayerPlay className="mr-1 h-3.5 w-3.5" />
                            {isBusy
                              ? "Enviando..."
                              : snip.target_profile === "hermes"
                                ? "Executar no Hermes"
                                : snip.target_profile === "agy"
                                  ? "Executar no Gemini (Agy)"
                                  : "Executar no Console"}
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
          /* Fatia 5: Perfis & Diretórios (`/app/agentico/perfis`) */
          <>
            <ListingHeader
              title="Perfis de Execução & Diretórios Homologados"
              subtitle="Ponte PTY (agy1), perfis, diretórios e sessões ativas."
              sliceId="terminal_perfis"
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
                                      `Gemini (Agy) • ${item.path.split("/").pop() || "root"}`,
                                      true
                                    )
                                  }
                                  className="h-7 px-2.5 text-xs"
                                >
                                  <IconSparkles className="mr-1 h-3.5 w-3.5 text-primary" />
                                  Abrir Gemini (Agy)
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
                        {sessions.map((sess, idx) => {
                          const IconComp = getProfileIcon(sess.profile);
                          const tabLabel = formatDisplayTabLabel(sess, idx);
                          const effectiveState: TerminalActivityState =
                            sessionActivityStates[sess.id] ||
                            sess.activity_state ||
                            "idle";
                          const { dotClassName, statusTitle } =
                            getTabStatusIndicatorProps(
                              sess.is_alive,
                              effectiveState,
                              sess.pid
                            );
                          return (
                            <tr key={sess.id} className="hover:bg-muted/30">
                              <td className="px-4 py-2.5 font-semibold text-foreground">
                                <span className="inline-flex items-center gap-2 font-mono">
                                  <span
                                    className={cn(
                                      "h-2 w-2 rounded-full transition-colors",
                                      dotClassName
                                    )}
                                    title={statusTitle}
                                  />
                                  {tabLabel}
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
                                    onClick={(e) => requestCloseSession(sess, idx, e)}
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

        {/* Modal de Criação / Edição de Comando Rápido */}
        {renderSnippetModal()}
        {renderCloseSessionConfirmModal()}
        {renderPromptEditorModal()}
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
        ? "Gemini (Agy)"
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
            return (
              <div
                key={sess.id}
                role="button"
                tabIndex={0}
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
                  title={`Encerrar e fechar aba ${tabLabel}`}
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
            title={`Abrir nova aba ${getNextSequentialTabTitle(
              sessions,
              getDefaultProfileForSlice(activeSlice)
            )} de ${sliceHeaderLabel}`}
          >
            <IconPlus className="mr-1 h-3.5 w-3.5" />
            {isSpawning ? "Abrindo..." : "Nova Aba"}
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
                ) : (
                  <IconTerminal2 className="h-6 w-6" />
                )}
              </div>
              <div className="space-y-1">
                <h2 className="text-sm font-semibold text-foreground">
                  {sliceHeaderLabel}
                </h2>
                <p className="text-xs text-muted-foreground">
                  {isLoading || isSpawning
                    ? `Iniciando sessão #01 de ${sliceHeaderLabel}...`
                    : `Nenhuma aba aberta em ${sliceHeaderLabel}.`}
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
                  {isSpawning ? "Abrindo #01..." : "Nova Aba (#01)"}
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
                    navigate("/app/agentico/comandos");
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

      {/* Modal de Criação / Edição de Comando Rápido e Editor de Prompt também acessíveis direto do Emulador */}
      {renderSnippetModal()}
      {renderCloseSessionConfirmModal()}
      {renderPromptEditorModal()}
    </div>
  );
};

export default TerminalView;
