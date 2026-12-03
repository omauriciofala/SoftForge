import React, {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
} from "react";
import { FitAddon } from "@xterm/addon-fit";
import { WebLinksAddon } from "@xterm/addon-web-links";
import { WebglAddon } from "@xterm/addon-webgl";
import { Terminal } from "@xterm/xterm";
import "@xterm/xterm/css/xterm.css";
import {
  IconCheck,
  IconClipboard,
  IconCopy,
  IconPlugConnected,
  IconSwitchHorizontal,
  IconTerminal2,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { refreshAccessTokenSilently } from "@/lib/api-client";
import { cn } from "@/lib/utils";
import {
  ACTIVE_SPINNER_RE,
  type TerminalActivityState,
  type TerminalProfileType,
  type TerminalSessionItem,
  decodeBase64Utf8,
  detectWaitingForInteraction,
  encodeUtf8Base64,
  getProfileLabel,
  resolveXtermThemeFromDom,
  stripAnsiForActivity,
} from "../terminalUtils";

export type EmbeddedTerminalWsStatus = "disconnected" | "connecting" | "connected";

export interface EmbeddedTerminalPaneHandle {
  sendRawInput: (raw: string) => void;
  copySelection: () => Promise<boolean>;
  pasteClipboard: () => Promise<boolean>;
  fit: () => void;
  focus: () => void;
  reconnect: () => void;
  getSelection: () => string;
  getDimensions: () => { cols: number; rows: number } | null;
}

export interface EmbeddedTerminalPaneProps {
  workspaceId: string;
  sessionId: string | null;
  profile?: TerminalProfileType;
  className?: string;
  containerClassName?: string;
  active?: boolean;
  showCompactToolbar?: boolean;
  agentLabel?: string;
  agentIcon?: React.ReactNode;
  pid?: number | null;
  cwd?: string | null;
  isAlive?: boolean;
  fontSize?: number;
  onChangeAgent?: () => void;
  changeAgentLabel?: string;
  onStatusChange?: (status: EmbeddedTerminalWsStatus) => void;
  onActivityChange?: (sessionId: string, state: TerminalActivityState) => void;
  onSessionMeta?: (session: TerminalSessionItem) => void;
  onExit?: (sessionId: string, exitCode: number) => void;
  onFocusChange?: (focused: boolean) => void;
}

interface InternalActivityMeta {
  lastOutputAt: number;
  lastEnterAt: number;
  tailSinceEnter: string;
  latchedWaiting: boolean;
}

export const EmbeddedTerminalPane = forwardRef<
  EmbeddedTerminalPaneHandle,
  EmbeddedTerminalPaneProps
>(
  (
    {
      workspaceId,
      sessionId,
      profile = "host_bash",
      className,
      containerClassName,
      active = true,
      showCompactToolbar = false,
      agentLabel,
      agentIcon,
      pid,
      cwd,
      isAlive = true,
      fontSize = 13.5,
      onChangeAgent,
      changeAgentLabel = "Trocar Agente",
      onStatusChange,
      onActivityChange,
      onSessionMeta,
      onExit,
      onFocusChange,
    },
    ref
  ) => {
    const containerRef = useRef<HTMLDivElement | null>(null);
    const xtermRef = useRef<Terminal | null>(null);
    const fitAddonRef = useRef<FitAddon | null>(null);
    const wsRef = useRef<WebSocket | null>(null);
    const reconnectCounterRef = useRef<number>(0);

    const [wsStatus, setWsStatus] = useState<EmbeddedTerminalWsStatus>("disconnected");
    const [activityState, setActivityState] = useState<TerminalActivityState>("idle");
    const [reconnectTrigger, setReconnectTrigger] = useState<number>(0);
    const [copiedFeedback, setCopiedFeedback] = useState(false);
    const [pastedFeedback, setPastedFeedback] = useState(false);

    const activeRef = useRef<boolean>(active);
    activeRef.current = active;

    const profileRef = useRef<TerminalProfileType>(profile);
    profileRef.current = profile;

    const onStatusChangeRef = useRef(onStatusChange);
    onStatusChangeRef.current = onStatusChange;

    const onActivityChangeRef = useRef(onActivityChange);
    onActivityChangeRef.current = onActivityChange;

    const onSessionMetaRef = useRef(onSessionMeta);
    onSessionMetaRef.current = onSessionMeta;

    const onExitRef = useRef(onExit);
    onExitRef.current = onExit;

    const onFocusChangeRef = useRef(onFocusChange);
    onFocusChangeRef.current = onFocusChange;

    const activityMetaMapRef = useRef<Record<string, InternalActivityMeta>>({});

    const getActivityMeta = useCallback((sid: string): InternalActivityMeta => {
      if (!activityMetaMapRef.current[sid]) {
        activityMetaMapRef.current[sid] = {
          lastOutputAt: 0,
          lastEnterAt: 0,
          tailSinceEnter: "",
          latchedWaiting: false,
        };
      }
      return activityMetaMapRef.current[sid];
    }, []);

    const publishActivityState = useCallback(
      (sid: string, next: TerminalActivityState) => {
        setActivityState(next);
        onActivityChangeRef.current?.(sid, next);
      },
      []
    );

    const publishWsStatus = useCallback((next: EmbeddedTerminalWsStatus) => {
      setWsStatus(next);
      onStatusChangeRef.current?.(next);
    }, []);

    const sendRawInput = useCallback(
      (raw: string) => {
        const ws = wsRef.current;
        if (!raw || !ws || ws.readyState !== WebSocket.OPEN) return;
        if (sessionId) {
          const meta = getActivityMeta(sessionId);
          if (raw.includes("\r") || raw.includes("\n")) {
            meta.lastEnterAt = Date.now();
            meta.tailSinceEnter = "";
            meta.latchedWaiting = false;
            publishActivityState(sessionId, "working");
          } else if (meta.latchedWaiting) {
            meta.latchedWaiting = false;
            publishActivityState(sessionId, "working");
          }
        }
        ws.send(
          JSON.stringify({
            type: "input",
            data_b64: encodeUtf8Base64(raw),
          })
        );
        xtermRef.current?.focus();
      },
      [sessionId, getActivityMeta, publishActivityState]
    );

    const copySelection = useCallback(async (): Promise<boolean> => {
      const sel = xtermRef.current?.getSelection() || "";
      if (!sel) return false;
      try {
        await navigator.clipboard.writeText(sel);
        setCopiedFeedback(true);
        window.setTimeout(() => setCopiedFeedback(false), 1800);
        xtermRef.current?.focus();
        return true;
      } catch {
        return false;
      }
    }, []);

    const pasteClipboard = useCallback(async (): Promise<boolean> => {
      try {
        const text = await navigator.clipboard.readText();
        if (text) {
          sendRawInput(text);
          setPastedFeedback(true);
          window.setTimeout(() => setPastedFeedback(false), 1800);
          xtermRef.current?.focus();
          return true;
        }
        xtermRef.current?.focus();
        return false;
      } catch {
        return false;
      }
    }, [sendRawInput]);

    const fit = useCallback(() => {
      try {
        fitAddonRef.current?.fit();
      } catch {
        // Ignora
      }
    }, []);

    const focus = useCallback(() => {
      xtermRef.current?.focus();
    }, []);

    const reconnect = useCallback(() => {
      setReconnectTrigger((n) => n + 1);
    }, []);

    const getSelection = useCallback(
      () => xtermRef.current?.getSelection() || "",
      []
    );

    const getDimensions = useCallback(() => {
      const term = xtermRef.current;
      if (!term) return null;
      return { cols: term.cols, rows: term.rows };
    }, []);

    useImperativeHandle(
      ref,
      () => ({
        sendRawInput,
        copySelection,
        pasteClipboard,
        fit,
        focus,
        reconnect,
        getSelection,
        getDimensions,
      }),
      [
        sendRawInput,
        copySelection,
        pasteClipboard,
        fit,
        focus,
        reconnect,
        getSelection,
        getDimensions,
      ]
    );

    useEffect(() => {
      const container = containerRef.current;
      if (!container || !workspaceId || !sessionId) {
        publishWsStatus("disconnected");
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
        fontSize,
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

      const textarea = term.textarea;
      if (textarea) {
        textarea.setAttribute("autocomplete", "off");
        textarea.setAttribute("autocorrect", "off");
        textarea.setAttribute("autocapitalize", "off");
        textarea.setAttribute("spellcheck", "false");
      }

      const onTextareaFocus = () => onFocusChangeRef.current?.(true);
      const onTextareaBlur = () => onFocusChangeRef.current?.(false);
      const onContainerFocusIn = () => onFocusChangeRef.current?.(true);
      const onContainerFocusOut = (e: FocusEvent) => {
        const nextTarget = e.relatedTarget as Node | null;
        if (!nextTarget || !container.contains(nextTarget)) {
          onFocusChangeRef.current?.(false);
        }
      };
      textarea?.addEventListener("focus", onTextareaFocus);
      textarea?.addEventListener("blur", onTextareaBlur);
      container.addEventListener("focusin", onContainerFocusIn);
      container.addEventListener("focusout", onContainerFocusOut);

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

      const token =
        typeof window !== "undefined"
          ? window.localStorage.getItem("softforge_access_token") || ""
          : "";
      const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
      const host = window.location.host;
      const query = new URLSearchParams({
        cols: String(lastSentCols),
        rows: String(lastSentRows),
      });
      if (token) {
        query.set("token", token);
      }

      const wsUrl = `${protocol}//${host}/api/v1/workspaces/${workspaceId}/terminal/sessions/${sessionId}/ws?${query.toString()}`;
      publishWsStatus("connecting");
      const ws = new WebSocket(wsUrl);
      wsRef.current = ws;

      let outputSettleTimer: number | null = null;
      let currentSessionProfile: TerminalProfileType = profileRef.current;

      const scheduleOutputSettleCheck = (delayMs = 950) => {
        if (outputSettleTimer !== null) {
          window.clearTimeout(outputSettleTimer);
        }
        outputSettleTimer = window.setTimeout(() => {
          outputSettleTimer = null;
          const meta = getActivityMeta(sessionId);
          const elapsedSinceOutput = Date.now() - meta.lastOutputAt;
          if (detectWaitingForInteraction(meta.tailSinceEnter, currentSessionProfile)) {
            meta.latchedWaiting = true;
            publishActivityState(sessionId, "waiting_input");
            return;
          }
          if (
            ACTIVE_SPINNER_RE.test(meta.tailSinceEnter.slice(-400)) &&
            elapsedSinceOutput < 8000
          ) {
            publishActivityState(sessionId, "working");
            scheduleOutputSettleCheck(1100);
            return;
          }
          meta.latchedWaiting = false;
          publishActivityState(sessionId, "idle");
        }, delayMs);
      };

      const sendInputOverWs = (text: string) => {
        if (!text || ws.readyState !== WebSocket.OPEN) return;
        const meta = getActivityMeta(sessionId);
        if (text.includes("\r") || text.includes("\n")) {
          meta.lastEnterAt = Date.now();
          meta.tailSinceEnter = "";
          meta.latchedWaiting = false;
          publishActivityState(sessionId, "working");
          scheduleOutputSettleCheck(2200);
        } else if (meta.latchedWaiting) {
          meta.latchedWaiting = false;
          publishActivityState(sessionId, "working");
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
        if (
          event.ctrlKey &&
          !event.shiftKey &&
          !event.altKey &&
          event.key === "Backspace"
        ) {
          event.preventDefault();
          sendInputOverWs("\x17");
          return false;
        }
        return true;
      });

      ws.onopen = () => {
        reconnectCounterRef.current = 0;
        publishWsStatus("connected");
        if (activeRef.current) {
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
        }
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
              currentSessionProfile = msg.session.profile;
              onSessionMetaRef.current?.(msg.session);
            }
            const replayClean = stripAnsiForActivity(rawReplay);
            const meta = getActivityMeta(sessionId);
            meta.tailSinceEnter = replayClean.slice(-1400);
            if (
              detectWaitingForInteraction(meta.tailSinceEnter, currentSessionProfile)
            ) {
              meta.latchedWaiting = true;
              publishActivityState(sessionId, "waiting_input");
            } else {
              meta.latchedWaiting = false;
              publishActivityState(sessionId, "idle");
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
              const meta = getActivityMeta(sessionId);
              meta.lastOutputAt = Date.now();
              meta.tailSinceEnter = (meta.tailSinceEnter + "\n" + cleanChunk).slice(
                -1800
              );
              publishActivityState(sessionId, "working");
              scheduleOutputSettleCheck(950);
            }
          } else if (msg.type === "exit") {
            sessionExitedNormally = true;
            const code = msg.exit_code ?? 0;
            term.writeln(`\r\n\x1b[33m[Processo encerrado com código ${code}]\x1b[0m`);
            publishActivityState(sessionId, "idle");
            onExitRef.current?.(sessionId, code);
          } else if (msg.type === "error") {
            term.writeln(
              `\r\n\x1b[31m[Erro: ${msg.message || "Falha no canal PTY"}]\x1b[0m`
            );
          }
        } catch {
          // Ignora frames malformados
        }
      };

      ws.onclose = () => {
        publishWsStatus("disconnected");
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
        publishWsStatus("disconnected");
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
        if (
          ws.readyState === WebSocket.OPEN &&
          (cols !== lastSentCols || rows !== lastSentRows)
        ) {
          lastSentCols = cols;
          lastSentRows = rows;
          ws.send(JSON.stringify({ type: "resize", cols, rows }));
        }
      });

      let resizeRaf: number | null = null;
      const resizeObserver = new ResizeObserver(() => {
        if (!activeRef.current) return;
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
        if (!activeRef.current) return;
        const activeEl = document.activeElement;
        if (
          !activeEl ||
          activeEl === document.body ||
          activeEl === document.documentElement ||
          container.contains(activeEl)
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
        onFocusChangeRef.current?.(false);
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
        textarea?.removeEventListener("focus", onTextareaFocus);
        textarea?.removeEventListener("blur", onTextareaBlur);
        container.removeEventListener("focusin", onContainerFocusIn);
        container.removeEventListener("focusout", onContainerFocusOut);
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
    }, [workspaceId, sessionId, reconnectTrigger, getActivityMeta, publishActivityState, publishWsStatus]);

    useEffect(() => {
      if (!active || !sessionId) return;
      const raf = window.requestAnimationFrame(() => {
        try {
          fitAddonRef.current?.fit();
          xtermRef.current?.scrollToBottom();
          xtermRef.current?.focus();
        } catch {
          // Ignora
        }
      });
      return () => window.cancelAnimationFrame(raf);
    }, [active, sessionId]);

    useEffect(() => {
      const term = xtermRef.current;
      if (!term) return;
      if (term.options.fontSize !== fontSize) {
        term.options.fontSize = fontSize;
        try {
          fitAddonRef.current?.fit();
        } catch {
          // Ignora
        }
      }
    }, [fontSize]);

    const resolvedAgentLabel = agentLabel || getProfileLabel(profile);
    const statusDotClass = !isAlive
      ? "bg-muted-foreground/50"
      : wsStatus !== "connected"
        ? "bg-amber-500 animate-pulse"
        : activityState === "working"
          ? "bg-amber-500 animate-pulse"
          : activityState === "waiting_input"
            ? "bg-red-500 animate-pulse"
            : "bg-emerald-500";
    const statusLabel = !isAlive
      ? "Encerrado"
      : wsStatus === "connecting"
        ? "Conectando..."
        : wsStatus === "disconnected"
          ? "Desconectado"
          : activityState === "working"
            ? "Trabalhando"
            : activityState === "waiting_input"
              ? "Aguardando interação"
              : "Liberado";

    return (
      <div className={cn("flex h-full min-h-0 flex-1 flex-col", className)}>
        {showCompactToolbar && (
          <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-border bg-card px-3 py-1.5">
            <div className="flex min-w-0 items-center gap-2 text-xs">
              <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-primary/12 text-primary">
                {agentIcon || <IconTerminal2 size={14} stroke={1.8} />}
              </span>
              <span className="truncate font-semibold text-foreground">
                {resolvedAgentLabel}
              </span>
              <span className="inline-flex items-center gap-1.5 text-[11px] text-muted-foreground">
                <span className={cn("h-2 w-2 rounded-full", statusDotClass)} />
                <span>{statusLabel}</span>
              </span>
              {cwd && (
                <span
                  className="hidden truncate font-mono text-[11px] text-muted-foreground lg:inline max-w-[260px]"
                  title={pid ? `PID ${pid} • ${cwd}` : cwd}
                >
                  {cwd}
                </span>
              )}
            </div>

            <div className="flex items-center gap-1">
              <Button
                type="button"
                size="sm"
                variant="ghost"
                onClick={() => void copySelection()}
                className="h-7 w-7 p-0 text-muted-foreground hover:bg-muted hover:text-foreground"
                title="Copiar texto selecionado"
                aria-label="Copiar texto selecionado"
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
                onClick={() => void pasteClipboard()}
                className="h-7 w-7 p-0 text-muted-foreground hover:bg-muted hover:text-foreground"
                title="Colar da área de transferência"
                aria-label="Colar da área de transferência"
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
                onClick={reconnect}
                className="h-7 w-7 p-0 text-muted-foreground hover:bg-muted hover:text-foreground"
                title="Reconectar sessão"
                aria-label="Reconectar sessão"
              >
                <IconPlugConnected className="h-3.5 w-3.5" />
              </Button>
              {onChangeAgent && (
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={onChangeAgent}
                  className="ml-1 h-7 gap-1 px-2 text-[11px]"
                >
                  <IconSwitchHorizontal className="h-3.5 w-3.5" />
                  <span>{changeAgentLabel}</span>
                </Button>
              )}
            </div>
          </div>
        )}

        <div
          className={cn(
            "relative flex-1 min-h-0 h-full w-full overflow-hidden",
            containerClassName
          )}
          onMouseDown={() => {
            if (!xtermRef.current?.hasSelection()) {
              xtermRef.current?.focus();
            }
          }}
        >
          <div
            ref={containerRef}
            data-testid="embedded-terminal-xterm-host"
            className="h-full w-full p-2 [&_.xterm]:h-full [&_.xterm]:w-full [&_.xterm-viewport]:!overflow-y-auto"
          />
        </div>
      </div>
    );
  }
);

EmbeddedTerminalPane.displayName = "EmbeddedTerminalPane";
