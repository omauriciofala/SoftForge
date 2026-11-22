import {
  IconBrandOpenai,
  IconCodeAsterisk,
  IconRobot,
  IconServer,
  IconSourceCode,
  IconSparkles,
  IconTerminal2,
} from "@tabler/icons-react";
import { parseAppRouteSegments } from "@/features/registry";

export type TerminalProfileType =
  | "hermes"
  | "agy"
  | "claude"
  | "codex"
  | "opencode"
  | "host_bash"
  | "container_shell";
export type TerminalActivityState = "idle" | "working" | "waiting_input";
export type TerminalSnippetCategory =
  | "guardrails"
  | "docker"
  | "git"
  | "servidor"
  | "obsidian"
  | "custom";
export type TerminalAppSlice =
  | "console"
  | "hermes"
  | "agy"
  | "claude"
  | "codex"
  | "opencode"
  | "comandos"
  | "perfis";

export interface TerminalProfileInfo {
  id: TerminalProfileType;
  label: string;
  description: string;
  default_cwd: string;
  badge: string;
  available: boolean;
}

export interface TerminalAllowedCwd {
  path: string;
  label: string;
}

export interface TerminalCatalogResponse {
  host_bridge_connected: boolean;
  profiles: TerminalProfileInfo[];
  allowed_cwds: TerminalAllowedCwd[];
}

export interface TerminalSessionItem {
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
  task_code?: string | null;
  task_persisted?: boolean;
  task_id?: string | null;
  task_title?: string | null;
  task_status?: string | null;
}

export interface TerminalSnippetItem {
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

export interface PendingCloseSessionInfo {
  id: string;
  label: string;
  state: TerminalActivityState;
  pid: number;
  taskCode?: string | null;
  taskPersisted?: boolean;
  taskTitle?: string | null;
  taskStatus?: string | null;
}

export const SNIPPET_CATEGORY_LABELS: Record<TerminalSnippetCategory, string> = {
  guardrails: "Guardrails SoftForge",
  docker: "Docker & Containers",
  git: "Git & Versionamento",
  servidor: "Servidor agy1",
  obsidian: "Segundo Cérebro (Obsidian)",
  custom: "Customizado",
};

export interface PromptHistoryEntry {
  id: string;
  prompt: string;
  target_profile: TerminalProfileType;
  estimated_tokens: number;
  char_count: number;
  sent_at: number;
  executed_immediately: boolean;
}

export const PROMPT_SLASH_SHORTCUTS: {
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

export const PROMPT_STRUCTURE_BLOCKS: {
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

export function resolveActiveTerminalSlice(segments: string[]): TerminalAppSlice {
  const raw = parseAppRouteSegments(segments).sliceSegment?.toLowerCase() || "console";

  if (["hermes", "hermes-tui", "agentes", "agentes-tui"].includes(raw)) {
    return "hermes";
  }
  if (["agy", "gemini", "antigravity", "agy-cli"].includes(raw)) {
    return "agy";
  }
  if (["claude", "claude-code", "anthropic", "claude-cli"].includes(raw)) {
    return "claude";
  }
  if (["codex", "openai-codex", "openai", "codex-cli"].includes(raw)) {
    return "codex";
  }
  if (["opencode", "open-code", "opencode-cli", "oc"].includes(raw)) {
    return "opencode";
  }
  if (["cmd", "comandos", "snippets", "quick-commands", "atalhos"].includes(raw)) {
    return "comandos";
  }
  if (["perfis", "diretorios", "profiles", "cwds", "bridge"].includes(raw)) {
    return "perfis";
  }
  return "console";
}

export function getSliceRouteForProfile(profile: TerminalProfileType): string {
  if (profile === "hermes") return "/ia/hermes";
  if (profile === "agy") return "/ia/agy";
  if (profile === "claude") return "/ia/claude";
  if (profile === "codex") return "/ia/codex";
  if (profile === "opencode") return "/ia/opencode";
  return "/ia/console";
}

export function getDefaultProfileForSlice(slice: TerminalAppSlice): TerminalProfileType {
  if (slice === "hermes") return "hermes";
  if (slice === "agy") return "agy";
  if (slice === "claude") return "claude";
  if (slice === "codex") return "codex";
  if (slice === "opencode") return "opencode";
  return "host_bash";
}

export function getSliceSettingsKeyForProfile(profile: TerminalProfileType): string {
  if (profile === "hermes") return "terminal_hermes";
  if (profile === "agy") return "terminal_agy";
  if (profile === "claude") return "terminal_claude";
  if (profile === "codex") return "terminal_codex";
  if (profile === "opencode") return "terminal_opencode";
  return "terminal";
}

export function isSameProfileGroup(a: TerminalProfileType, b: TerminalProfileType): boolean {
  if (a === "host_bash" || a === "container_shell") {
    return b === "host_bash" || b === "container_shell";
  }
  return a === b;
}

export const AGENT_TASK_CODE_RE = /^[2-9A-HJ-NP-Z]{3}-[2-9A-HJ-NP-Z]{3}$/;

const TASK_STATUS_LABELS: Record<string, string> = {
  interview: "Entrevista",
  planned: "Plano",
  todo: "Plano",
  in_progress: "Em Execução",
  review: "Homologação",
  homologation: "Homologação",
  completed: "Concluída",
  blocked: "Bloqueada",
  failed: "Falhou",
  cancelled: "Cancelada",
};

export function isAgentSessionProfile(profile: TerminalProfileType): boolean {
  return (
    profile === "hermes" ||
    profile === "agy" ||
    profile === "claude" ||
    profile === "codex" ||
    profile === "opencode"
  );
}

export function extractTaskCode(raw?: string | null): string | null {
  if (!raw) return null;
  const cleaned = raw.trim().replace(/^#/, "").trim().toUpperCase();
  return AGENT_TASK_CODE_RE.test(cleaned) ? cleaned : null;
}

export function isOpenDevTaskStatus(status?: string | null): boolean {
  return Boolean(status && (status === "interview" || status === "in_progress"));
}

export function formatTabNumber(num: number): string {
  return `#${String(Math.max(1, num)).padStart(2, "0")}`;
}

export function extractTabNumber(rawTitle?: string | null): number | null {
  if (!rawTitle) return null;
  const match = rawTitle.match(/#(\d+)/);
  if (!match) return null;
  const parsed = Number.parseInt(match[1], 10);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
}

export function normalizeSessionsSequentialTitles(
  rawList: TerminalSessionItem[]
): TerminalSessionItem[] {
  const counters: Record<string, number> = {};
  const sorted = [...rawList].sort((a, b) => a.created_at - b.created_at);
  return sorted.map((sess) => {
    if (isAgentSessionProfile(sess.profile)) {
      const resolvedCode =
        extractTaskCode(sess.task_code) || extractTaskCode(sess.title);
      if (resolvedCode) {
        return {
          ...sess,
          title: resolvedCode,
          task_code: sess.task_code || resolvedCode,
        };
      }
      return sess;
    }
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

export function getNextSequentialTabTitle(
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

export function formatDisplayTabLabel(
  sess: TerminalSessionItem,
  fallbackIndex: number
): string {
  if (isAgentSessionProfile(sess.profile)) {
    return (
      extractTaskCode(sess.task_code) ||
      extractTaskCode(sess.title) ||
      sess.title ||
      formatTabNumber(fallbackIndex + 1)
    );
  }
  const extracted = extractTabNumber(sess.title);
  return formatTabNumber(extracted ?? fallbackIndex + 1);
}

export function isAgentTerminalSlice(slice: TerminalAppSlice): boolean {
  return (
    slice === "hermes" ||
    slice === "agy" ||
    slice === "claude" ||
    slice === "codex" ||
    slice === "opencode"
  );
}

export function getTerminalSpawnButtonLabel(slice: TerminalAppSlice): string {
  return isAgentTerminalSlice(slice) ? "Tarefa" : "Aba";
}

export function getTerminalSpawnButtonTooltip(
  slice: TerminalAppSlice,
  sliceHeaderLabel: string,
  allSessions: TerminalSessionItem[]
): string {
  if (isAgentTerminalSlice(slice)) {
    return `Abrir nova tarefa de ${sliceHeaderLabel} com código único`;
  }
  return `Abrir nova aba ${getNextSequentialTabTitle(
    allSessions,
    getDefaultProfileForSlice(slice)
  )} de ${sliceHeaderLabel}`;
}

export function getTerminalEmptyStateMessage(
  slice: TerminalAppSlice,
  sliceHeaderLabel: string,
  isBusy: boolean
): string {
  if (isBusy) {
    return isAgentTerminalSlice(slice)
      ? `Iniciando tarefa de ${sliceHeaderLabel}...`
      : `Iniciando sessão #01 de ${sliceHeaderLabel}...`;
  }
  return isAgentTerminalSlice(slice)
    ? `Nenhuma tarefa aberta em ${sliceHeaderLabel}.`
    : `Nenhuma aba aberta em ${sliceHeaderLabel}.`;
}

export function getTerminalCloseTabTooltip(
  slice: TerminalAppSlice,
  tabLabel: string
): string {
  return isAgentTerminalSlice(slice)
    ? `Encerrar tarefa ${tabLabel}`
    : `Encerrar aba ${tabLabel}`;
}

export function formatAgentTabTooltip(
  sess: TerminalSessionItem,
  statusTitle: string
): string {
  if (!isAgentSessionProfile(sess.profile)) {
    return statusTitle;
  }
  const code =
    extractTaskCode(sess.task_code) || extractTaskCode(sess.title) || sess.title;
  if (sess.task_persisted) {
    const statusLabel =
      (sess.task_status && TASK_STATUS_LABELS[sess.task_status]) ||
      sess.task_status ||
      "Salva";
    const titleSuffix = sess.task_title ? ` — ${sess.task_title}` : "";
    return `Tarefa ${code} (${statusLabel})${titleSuffix} • ${statusTitle}`;
  }
  return `Prévia ${code} (não salva — será descartada ao fechar sem trabalho) • ${statusTitle}`;
}

// eslint-disable-next-line no-control-regex
export const ANSI_ESCAPE_CLEAN_RE = /\x1b(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|P[^\x1b]*\x1b\\)/g;
export const WAITING_FOR_INTERACTION_RE =
  /(?:\(Recommended\)|Select an option|Enter to select|Enter to confirm|Use arrow keys|Type your answer|Escolha uma op[çc][ãa]o|\[(?:y\/n|Y\/n|y\/N|s\/n|S\/n|s\/N)\]|\((?:y\/n|Y\/n|y\/N|s\/n|S\/n|s\/N)\)|(?:Allow|Approve|Confirm|Proceed)\b[^.\n]{0,60}\?|(?:Deseja continuar|Confirma)\b[^.\n]{0,60}\??|\[sudo\] password|Password:|Enter passphrase|passphrase for|Press Enter to continue|Pressione Enter)/i;
export const ACTIVE_SPINNER_RE =
  /(?:[⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏]|(?:Thinking|Working|Executing|Generating|Running)\.{0,3}|Esc to interrupt|ctrl\+c to interrupt)/i;

export function stripAnsiForActivity(raw: string): string {
  return (raw || "").replace(ANSI_ESCAPE_CLEAN_RE, "");
}

export function detectWaitingForInteraction(
  cleanTail: string,
  profile: TerminalProfileType
): boolean {
  if (!cleanTail) return false;
  const tail = cleanTail.slice(-1400);
  if (WAITING_FOR_INTERACTION_RE.test(tail)) {
    return true;
  }
  if (
    profile === "agy" ||
    profile === "hermes" ||
    profile === "claude" ||
    profile === "codex" ||
    profile === "opencode"
  ) {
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

export function getTabStatusIndicatorProps(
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

export function decodeBase64Utf8(b64: string): Uint8Array {
  const binary = window.atob(b64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return bytes;
}

export function encodeUtf8Base64(text: string): string {
  const bytes = new TextEncoder().encode(text);
  let binary = "";
  for (let i = 0; i < bytes.length; i += 1) {
    binary += String.fromCharCode(bytes[i]);
  }
  return window.btoa(binary);
}

export function getProfileIcon(profile: TerminalProfileType) {
  switch (profile) {
    case "hermes":
      return IconRobot;
    case "agy":
      return IconSparkles;
    case "claude":
      return IconCodeAsterisk;
    case "codex":
      return IconBrandOpenai;
    case "opencode":
      return IconSourceCode;
    case "host_bash":
      return IconServer;
    default:
      return IconTerminal2;
  }
}

export function getProfileLabel(profile: TerminalProfileType): string {
  switch (profile) {
    case "hermes":
      return "Hermes Agent TUI";
    case "agy":
      return "Gemini (Agy)";
    case "claude":
      return "Claude (Claude Code)";
    case "codex":
      return "Codex (OpenAI)";
    case "opencode":
      return "OpenCode";
    case "host_bash":
      return "Console — Bash Host (agy1)";
    default:
      return "Console — Container Shell (API)";
  }
}

export function isAgentExecutorProfile(
  profile: TerminalProfileType,
  catalogProfiles?: TerminalProfileInfo[]
): boolean {
  const found = catalogProfiles?.find((p) => p.id === profile);
  if (found) {
    return found.badge.toLowerCase().includes("agente");
  }
  return (
    profile === "hermes" ||
    profile === "agy" ||
    profile === "claude" ||
    profile === "codex" ||
    profile === "opencode"
  );
}

export function getExecutorBadgeLabel(
  profile: TerminalProfileType,
  catalogProfiles?: TerminalProfileInfo[]
): string {
  const found = catalogProfiles?.find((p) => p.id === profile);
  if (isAgentExecutorProfile(profile, catalogProfiles)) {
    if (profile === "hermes") return "Agente: Hermes";
    if (profile === "agy") return "Agente: Gemini (Agy)";
    if (profile === "claude") return "Agente: Claude";
    if (profile === "codex") return "Agente: Codex";
    if (profile === "opencode") return "Agente: OpenCode";
    return `Agente: ${found?.label || profile}`;
  }
  if (profile === "host_bash") return "Console: Bash Host";
  return "Console: Container Shell";
}

export function hslTokensToHex(rawHsl: string, fallbackHex: string): string {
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

export function hexToRgba(hex: string, alpha: number): string {
  const clean = hex.replace("#", "").trim();
  if (clean.length !== 6) return `rgba(37, 99, 235, ${alpha})`;
  const r = parseInt(clean.slice(0, 2), 16);
  const g = parseInt(clean.slice(2, 4), 16);
  const b = parseInt(clean.slice(4, 6), 16);
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

export function resolveXtermThemeFromDom() {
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
