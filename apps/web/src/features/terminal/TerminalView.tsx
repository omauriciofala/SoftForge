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
  IconFolder,
  IconMaximize,
  IconMinimize,
  IconPlayerPlay,
  IconPlugConnected,
  IconPlus,
  IconPower,
  IconRobot,
  IconServer,
  IconSparkles,
  IconTerminal2,
  IconX,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import type { FeatureMetadata } from "@/features/registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { cn } from "@/lib/utils";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "terminal",
  appId: "core",
  slug: "terminal",
  aliases: ["pty", "shell", "console", "hermes-terminal"],
  label: "Terminal",
  icon: IconTerminal2,
  category: "addon",
  order: 5,
  showInSidebar: true,
  customShellLayout: true,
};

type TerminalProfileType = "hermes" | "agy" | "host_bash" | "container_shell";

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

  // O canvas interno do terminal (@xterm/xterm) permanece sempre escuro (#161f2c no Modo Claro
  // ou --card no Modo Escuro) para preservar 100% da fidelidade das cores TrueColor/ANSI
  // de TUIs como o Hermes (--tui), Antigravity e Claude Code, enquanto a moldura/abas
  // respeita o tema Claro/Escuro e o cursor/seleção acompanha a cor primária (--primary) ativa.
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

  const [catalog, setCatalog] = useState<TerminalCatalogResponse | null>(null);
  const [sessions, setSessions] = useState<TerminalSessionItem[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [isSpawning, setIsSpawning] = useState<boolean>(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [wsStatus, setWsStatus] = useState<"disconnected" | "connecting" | "connected">(
    "disconnected"
  );
  const [copiedFeedback, setCopiedFeedback] = useState<boolean>(false);
  const [pastedFeedback, setPastedFeedback] = useState<boolean>(false);
  const [isFullscreen, setIsFullscreen] = useState<boolean>(false);

  // Modal / Drawer de Nova Sessão
  const [isNewModalOpen, setIsNewModalOpen] = useState<boolean>(false);
  const [selectedProfile, setSelectedProfile] = useState<TerminalProfileType>("hermes");
  const [selectedCwd, setSelectedCwd] = useState<string>("/home/mol");
  const [customTitle, setCustomTitle] = useState<string>("");

  // Refs do xterm.js e WebSocket
  const terminalHostRef = useRef<HTMLDivElement | null>(null);
  const xtermRef = useRef<Terminal | null>(null);
  const fitAddonRef = useRef<FitAddon | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectCounterRef = useRef<number>(0);
  const [reconnectTrigger, setReconnectTrigger] = useState<number>(0);

  const activeSession = useMemo(
    () => sessions.find((s) => s.id === activeSessionId) ?? null,
    [sessions, activeSessionId]
  );

  const fetchCatalogAndSessions = useCallback(async () => {
    if (!workspaceId) return;
    setIsLoading(true);
    setErrorMessage(null);
    try {
      const [catRes, sessRes] = await Promise.all([
        AXIOS_INSTANCE.get<TerminalCatalogResponse>(
          `/api/v1/workspaces/${workspaceId}/terminal/catalog`
        ),
        AXIOS_INSTANCE.get<{ items: TerminalSessionItem[] }>(
          `/api/v1/workspaces/${workspaceId}/terminal/sessions`
        ),
      ]);
      setCatalog(catRes.data);
      const list = sessRes.data.items || [];
      setSessions(list);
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
    }
  }, [workspaceId]);

  useEffect(() => {
    void fetchCatalogAndSessions();
  }, [fetchCatalogAndSessions]);

  const handleSpawnSession = useCallback(
    async (
      profileOverride?: TerminalProfileType,
      cwdOverride?: string,
      titleOverride?: string
    ) => {
      if (!workspaceId) return;
      const prof = profileOverride ?? selectedProfile;
      const profileMeta = catalog?.profiles.find((p) => p.id === prof);
      const cwd = cwdOverride ?? (selectedCwd || profileMeta?.default_cwd || "/home/mol");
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
          }
        );
        const created = res.data;
        setSessions((prev) => [...prev.filter((s) => s.id !== created.id), created]);
        setActiveSessionId(created.id);
        setIsNewModalOpen(false);
        setCustomTitle("");
      } catch (err: unknown) {
        const detail =
          (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
          "Falha ao iniciar sessão de terminal.";
        setErrorMessage(detail);
      } finally {
        setIsSpawning(false);
      }
    },
    [workspaceId, selectedProfile, selectedCwd, customTitle, catalog]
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

  // Inicializa instância do @xterm/xterm e conecta o WebSocket da aba ativa
  useEffect(() => {
    const container = terminalHostRef.current;
    if (!container || !workspaceId || !activeSessionId) {
      setWsStatus("disconnected");
      return;
    }

    // Guard contra delegação de eventos do React 18 em composição IME / dead-keys (acentos PT-BR)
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

    // Sincroniza em tempo real caso o usuário alterne entre Tema Claro/Escuro ou mude as cores em /temas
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

    // Desativa interferências do navegador na textarea oculta do xterm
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

    // Atalhos de teclado customizados (Ctrl+Shift+C para copiar e Ctrl+Backspace para apagar palavra)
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

    // Filtra relatórios de mouse SGR (\x1b[<btn;col;rowM/m) e respostas automáticas de probes
    // geradas pelo xterm.js (DA1, DECRPM, OSC 10/11, XTVERSION) para não sujar o stdin da TUI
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

    // Fallback de composição dead-key / IME caso o xterm.js descarte acentos (ex.: ã, é, ç, ô)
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
  }, [workspaceId, activeSessionId, reconnectTrigger]);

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
      // Ignora caso permissão de clipboard negada pelo navegador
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
              <IconTerminal2 className="h-4 w-4" />
            </div>
            <div className="hidden sm:block">
              <span className="text-xs font-semibold text-foreground">Terminal</span>
            </div>
          </div>

          {sessions.map((sess) => {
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
            onClick={() => setIsNewModalOpen(true)}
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
        </div>
      </div>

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

      {/* Área Principal: Emulador @xterm/xterm ou Launchpad de Perfis */}
      {activeSessionId ? (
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
            <div className="mb-5 flex items-center gap-3">
              <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-primary/15 text-primary">
                <IconTerminal2 className="h-6 w-6" />
              </div>
              <div>
                <h2 className="text-base font-semibold text-foreground">
                  Central de Terminais PTY & Agentes (`agy1`)
                </h2>
                <p className="text-xs text-muted-foreground">
                  Sessões POSIX PTY persistentes com RingBuffer de 1 MiB, aceleração WebGL
                  (`@xterm/xterm`) e reconexão automática sem perda de estado.
                </p>
              </div>
            </div>

            {isLoading ? (
              <div className="py-8 text-center text-xs text-muted-foreground">
                Carregando catálogo de terminais...
              </div>
            ) : (
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                {(catalog?.profiles || []).map((prof) => {
                  const IconComp = getProfileIcon(prof.id);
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
                          {prof.default_cwd}
                        </span>
                        <Button
                          type="button"
                          size="sm"
                          disabled={isSpawning}
                          onClick={() =>
                            void handleSpawnSession(prof.id, prof.default_cwd, prof.label)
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
                <input
                  type="text"
                  value={customTitle}
                  onChange={(e) => setCustomTitle(e.target.value)}
                  placeholder="Ex.: Hermes Principal, Deploy CoreDebian..."
                  className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs text-foreground placeholder:text-muted-foreground focus:border-primary focus:outline-hidden"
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
