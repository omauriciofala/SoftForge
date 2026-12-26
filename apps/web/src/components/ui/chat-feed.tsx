import React, {
  createContext,
  forwardRef,
  useCallback,
  useContext,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
} from "react";
import {
  IconAccessible,
  IconArrowDown,
  IconCheck,
  IconMinus,
  IconPlus,
  IconRotateClockwise,
} from "@tabler/icons-react";
import { cn } from "@/lib/utils";
import { Button } from "./button";
import {
  ChatMessageStatusTicks,
  type GroupReceiptSummary,
} from "./chat-message-status-ticks";
import {
  DEFAULT_CHAT_FONT_SIZE,
  MAX_CHAT_FONT_SIZE,
  MIN_CHAT_FONT_SIZE,
  decreaseChatFontSize,
  increaseChatFontSize,
  resetChatFontSize,
  useChatFontSize,
} from "./chat-accessibility";

const WEEKDAYS_PT = ["Dom", "Seg", "Ter", "Qua", "Qui", "Sex", "Sáb"] as const;
const MS_PER_DAY = 86_400_000;

/**
 * Classes canônicas das bolhas de chat:
 * - Mensagens de saída (usuário/operador) em pastel suave compatível com White-Labeling
 *   (`bg-primary/10` + borda sutil + texto escuro), garantindo contraste em claro e escuro.
 * - Mensagens de entrada (assistente/contato) em superfície de card neutra (`bg-card`).
 */
export function getChatBubbleSurfaceClass(isOutbound: boolean): string {
  return isOutbound
    ? "bg-primary/10 dark:bg-primary/20 border border-primary/25 dark:border-primary/35 text-foreground rounded-tr-xs"
    : "bg-card border border-border text-foreground rounded-tl-xs";
}

/**
 * Retorna a chave de dia civil local (`YYYY-MM-DD`) alinhada ao carimbo local
 * exibido nos balões das mensagens para garantir virada exata às 00:00 locais.
 */
export function getMessageLocalDayKey(isoDate: string | null | undefined): string {
  if (!isoDate) return "";
  const d = new Date(isoDate);
  if (Number.isNaN(d.getTime())) return "";
  const year = d.getFullYear();
  const month = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

/**
 * Formata o carimbo de data e hora exibido dentro dos balões de mensagem:
 * `DD/MM/AA - HH:MM` no fuso civil local.
 */
export function formatChatBubbleTimestamp(isoDate: string | null | undefined): string {
  if (!isoDate) return "";
  const d = new Date(isoDate);
  if (Number.isNaN(d.getTime())) return "";
  const dd = String(d.getDate()).padStart(2, "0");
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  const yy = String(d.getFullYear()).slice(-2);
  const hh = String(d.getHours()).padStart(2, "0");
  const min = String(d.getMinutes()).padStart(2, "0");
  return `${dd}/${mm}/${yy} - ${hh}:${min}`;
}

/**
 * Formata o rótulo da linha separadora diária:
 * - `Hoje · DD/MM/AAAA`
 * - `Ontem · DD/MM/AAAA`
 * - `Seg · DD/MM/AAAA` (dias anteriores)
 */
export function formatChatDateDividerLabel(
  isoDate: string | null | undefined,
  now: Date = new Date()
): string {
  if (!isoDate) return "";
  const d = new Date(isoDate);
  if (Number.isNaN(d.getTime())) return "";

  const dd = String(d.getDate()).padStart(2, "0");
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  const yyyy = String(d.getFullYear());
  const datePart = `${dd}/${mm}/${yyyy}`;

  const todayStart = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const msgDayStart = new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const diffDays = Math.round((todayStart - msgDayStart) / MS_PER_DAY);

  if (diffDays === 0) return `Hoje · ${datePart}`;
  if (diffDays === 1) return `Ontem · ${datePart}`;
  return `${WEEKDAYS_PT[d.getDay()]} · ${datePart}`;
}

export function buildFirstMessageIdByDayMap<
  T extends { id: string; created_at: string | null | undefined }
>(messages: readonly T[]): Map<string, string> {
  const map = new Map<string, string>();
  for (const msg of messages) {
    const dayKey = getMessageLocalDayKey(msg.created_at);
    if (dayKey && !map.has(dayKey)) {
      map.set(dayKey, msg.id);
    }
  }
  return map;
}

export interface ChatBubbleTimestampProps {
  isoDate: string | null | undefined;
  firstDayMessageId?: string;
  onJumpToFirstOfDay?: (messageId: string) => void;
  direction?: "inbound" | "outbound";
  status?: string | null;
  deliveredAt?: string | null;
  readAt?: string | null;
  playedAt?: string | null;
  isAudio?: boolean;
  groupReceiptSummary?: GroupReceiptSummary | null;
  errorMessage?: string | null;
  onClickStatus?: () => void;
  messageCode?: string | null;
  messageCodeTitle?: string;
  onCopyMessageCode?: () => void;
  copiedFeedbackLabel?: string | null;
  className?: string;
}

/** Carimbo MSG-XXXXXX · DD/MM/AA - HH:MM no rodapé do balão (com ticks opcionais em mensagens outbound). */
export const ChatBubbleTimestamp: React.FC<ChatBubbleTimestampProps> = React.memo(
  ({
    isoDate,
    firstDayMessageId,
    onJumpToFirstOfDay,
    direction,
    status,
    deliveredAt,
    readAt,
    playedAt,
    isAudio,
    groupReceiptSummary,
    errorMessage,
    onClickStatus,
    messageCode,
    messageCodeTitle,
    onCopyMessageCode,
    copiedFeedbackLabel,
    className,
  }) => {
    const formatted = formatChatBubbleTimestamp(isoDate);
    const [localIdCopied, setLocalIdCopied] = useState(false);
    const localCopyTimerRef = useRef<number | null>(null);

    useEffect(() => {
      return () => {
        if (localCopyTimerRef.current !== null) {
          window.clearTimeout(localCopyTimerRef.current);
        }
      };
    }, []);

    if (!formatted) return null;

    const cleanCode = (messageCode || "").trim();
    const showTicks = direction === "outbound" && Boolean(status);
    const ticksNode = showTicks ? (
      <ChatMessageStatusTicks
        status={status}
        deliveredAt={deliveredAt}
        readAt={readAt}
        playedAt={playedAt}
        isAudio={isAudio}
        groupReceiptSummary={groupReceiptSummary}
        errorMessage={errorMessage}
        size="xs"
        onClick={
          onClickStatus
            ? (e) => {
                e.stopPropagation();
                onClickStatus();
              }
            : undefined
        }
      />
    ) : null;

    const handleStampCopy = (e: React.MouseEvent<HTMLButtonElement>) => {
      e.stopPropagation();
      if (!cleanCode) return;
      if (onCopyMessageCode) {
        onCopyMessageCode();
      } else if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) {
        void navigator.clipboard.writeText(cleanCode);
      }
      setLocalIdCopied(true);
      if (localCopyTimerRef.current !== null) {
        window.clearTimeout(localCopyTimerRef.current);
      }
      localCopyTimerRef.current = window.setTimeout(() => {
        setLocalIdCopied(false);
      }, 2000);
    };

    const idStampNode = cleanCode ? (
      <>
        <button
          type="button"
          data-testid="chat-bubble-id-stamp"
          onClick={handleStampCopy}
          title={messageCodeTitle || `Copiar ID ${cleanCode}`}
          aria-label={`Copiar ID da mensagem ${cleanCode}`}
          className="inline-flex items-center gap-0.5 text-[10px] font-mono opacity-65 hover:opacity-100 hover:underline focus-visible:opacity-100 focus-visible:outline-none cursor-pointer transition-opacity"
        >
          {localIdCopied && (
            <IconCheck size={10} className="text-emerald-600 dark:text-emerald-400 shrink-0" />
          )}
          <span>{cleanCode}</span>
        </button>
        <span aria-hidden="true" className="text-[10px] opacity-45 select-none">
          ·
        </span>
      </>
    ) : null;

    const feedbackNode = copiedFeedbackLabel ? (
      <span
        data-testid="chat-bubble-copy-feedback"
        className="inline-flex items-center gap-0.5 text-[10px] font-medium text-emerald-600 dark:text-emerald-400 mr-0.5"
      >
        <IconCheck size={10} className="shrink-0" />
        <span>{copiedFeedbackLabel}</span>
      </span>
    ) : null;

    const timeNode =
      firstDayMessageId && onJumpToFirstOfDay ? (
        <button
          type="button"
          data-testid="chat-bubble-timestamp-btn"
          onClick={(e) => {
            e.stopPropagation();
            onJumpToFirstOfDay(firstDayMessageId);
          }}
          title="Ir para a primeira mensagem deste dia"
          aria-label={`Data e hora ${formatted} — Ir para a primeira mensagem deste dia`}
          className="text-[10px] opacity-75 hover:opacity-100 hover:underline focus-visible:opacity-100 focus-visible:underline focus-visible:outline-none font-mono cursor-pointer transition-opacity text-right"
        >
          {formatted}
        </button>
      ) : (
        <span className="text-[10px] opacity-75 font-mono">{formatted}</span>
      );

    if (!cleanCode && !copiedFeedbackLabel && !ticksNode && !(firstDayMessageId && onJumpToFirstOfDay)) {
      return (
        <div className={cn("text-[10px] opacity-75 text-right font-mono", className)}>
          {formatted}
        </div>
      );
    }

    return (
      <div className={cn("flex items-center justify-end gap-1 flex-wrap", className)}>
        {feedbackNode}
        {idStampNode}
        {timeNode}
        {ticksNode}
      </div>
    );
  }
);
ChatBubbleTimestamp.displayName = "ChatBubbleTimestamp";

export interface ChatDateDividerProps {
  isoDate: string;
  className?: string;
}

/** Separador horizontal discreto de dia civil no feed de conversas. */
export const ChatDateDivider: React.FC<ChatDateDividerProps> = React.memo(
  ({ isoDate, className }) => {
    const label = formatChatDateDividerLabel(isoDate);
    if (!label) return null;

    return (
      <div
        role="separator"
        aria-label={`Mensagens de ${label}`}
        data-testid="chat-date-divider"
        className={cn("flex items-center gap-3 py-2 select-none", className)}
      >
        <div className="h-px flex-1 bg-border/60" />
        <span className="text-[11px] font-medium text-muted-foreground tracking-tight shrink-0">
          {label}
        </span>
        <div className="h-px flex-1 bg-border/60" />
      </div>
    );
  }
);
ChatDateDivider.displayName = "ChatDateDivider";

export interface ChatFontAccessibilityControlProps {
  description?: string;
}

/** Controle compartilhado de tamanho de fonte do chat (11px–20px, padrão 13px). */
export const ChatFontAccessibilityControl: React.FC<ChatFontAccessibilityControlProps> = ({
  description = "Preferência pessoal compartilhada entre Chat IA, Inbox e Grupos.",
}) => {
  const fontSize = useChatFontSize();
  const isDefault = fontSize === DEFAULT_CHAT_FONT_SIZE;

  return (
    <div className="space-y-2" data-testid="drawer-accessibility-section">
      <div className="font-bold uppercase tracking-wider text-[10px] text-muted-foreground flex items-center gap-1.5 px-0.5">
        <IconAccessible size={13} className="text-primary" />
        <span>Acessibilidade</span>
      </div>

      <div className="rounded-lg border border-border bg-background p-3 space-y-2.5 shadow-2xs">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <div className="font-semibold text-foreground">Tamanho da fonte do chat</div>
            <p className="text-[11px] text-muted-foreground">{description}</p>
          </div>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            data-testid="chat-font-reset-btn"
            disabled={isDefault}
            onClick={() => resetChatFontSize()}
            title="Restaurar tamanho padrão (13px)"
            className="h-6 px-2 text-[11px] gap-1 shrink-0 text-muted-foreground hover:text-foreground"
          >
            <IconRotateClockwise size={12} />
            <span>Restaurar</span>
          </Button>
        </div>

        <div className="flex items-center justify-between gap-2">
          <div className="inline-flex items-center rounded-md border border-border bg-muted/20 p-0.5">
            <Button
              type="button"
              variant="ghost"
              size="sm"
              data-testid="chat-font-decrease-btn"
              aria-label="Diminuir tamanho da fonte do chat"
              disabled={fontSize <= MIN_CHAT_FONT_SIZE}
              onClick={() => decreaseChatFontSize()}
              className="h-7 px-2 text-xs gap-0.5"
            >
              <span className="font-semibold">A</span>
              <IconMinus size={11} />
            </Button>

            <span
              data-testid="chat-font-size-value"
              className="min-w-[52px] text-center font-mono text-xs font-semibold tabular-nums text-foreground px-1.5"
            >
              {fontSize}px
            </span>

            <Button
              type="button"
              variant="ghost"
              size="sm"
              data-testid="chat-font-increase-btn"
              aria-label="Aumentar tamanho da fonte do chat"
              disabled={fontSize >= MAX_CHAT_FONT_SIZE}
              onClick={() => increaseChatFontSize()}
              className="h-7 px-2 text-xs gap-0.5"
            >
              <span className="font-semibold">A</span>
              <IconPlus size={11} />
            </Button>
          </div>

          <span className="font-mono text-[10px] text-muted-foreground">
            {MIN_CHAT_FONT_SIZE}px – {MAX_CHAT_FONT_SIZE}px
          </span>
        </div>

        <div
          className="rounded-md border border-border/70 bg-muted/30 px-2.5 py-1.5 text-foreground leading-relaxed"
          style={{ fontSize: `${fontSize}px` }}
        >
          Exemplo de mensagem no chat.
        </div>
      </div>
    </div>
  );
};

const HighlightedMessageContext = createContext<string | null>(null);

export interface ChatFeedBubbleProps {
  surface: "outbound" | "inbound";
  messageId?: string;
  highlighted?: boolean;
  footerLeft?: React.ReactNode;
  timestamp?: string | null;
  firstDayMessageId?: string;
  onJumpToFirstOfDay?: (messageId: string) => void;
  maxWidthClassName?: string;
  className?: string;
  testId?: string;
  children: React.ReactNode;
}

/**
 * Bolha canônica de chat (sem avatar repetido):
 * - `outbound` (usuário): direita, fundo pastel suave `bg-primary/10`.
 * - `inbound` (assistente): esquerda, superfície `bg-card`.
 */
export const ChatFeedBubble: React.FC<ChatFeedBubbleProps> = ({
  surface,
  messageId,
  highlighted = false,
  footerLeft,
  timestamp,
  firstDayMessageId,
  onJumpToFirstOfDay,
  maxWidthClassName = "max-w-[85%] lg:max-w-[75%]",
  className,
  testId,
  children,
}) => {
  const isOutbound = surface === "outbound";
  const contextHighlightedId = useContext(HighlightedMessageContext);
  const isHighlighted = highlighted || (Boolean(messageId) && contextHighlightedId === messageId);
  const hasTimestamp = Boolean(formatChatBubbleTimestamp(timestamp));
  const hasFooter = Boolean(footerLeft) || hasTimestamp;

  return (
    <div
      data-chat-message-id={messageId}
      data-testid={testId}
      className={cn("flex", isOutbound ? "justify-end" : "justify-start")}
    >
      <div
        className={cn(
          "rounded-2xl px-4 py-2.5 shadow-2xs space-y-1.5 transition-shadow",
          maxWidthClassName,
          getChatBubbleSurfaceClass(isOutbound),
          isHighlighted && "ring-2 ring-primary/60",
          className
        )}
      >
        <div className="min-w-0 break-words">{children}</div>

        {hasFooter && (
          <div
            className={cn(
              "flex items-center gap-3 text-[10px] text-muted-foreground",
              footerLeft
                ? "justify-between pt-1.5 border-t border-border/50"
                : "justify-end pt-0.5"
            )}
          >
            {footerLeft && <div className="flex items-center gap-3 min-w-0">{footerLeft}</div>}
            {hasTimestamp && (
              <ChatBubbleTimestamp
                isoDate={timestamp}
                firstDayMessageId={firstDayMessageId}
                onJumpToFirstOfDay={onJumpToFirstOfDay}
                className="shrink-0"
              />
            )}
          </div>
        )}
      </div>
    </div>
  );
};

export interface ChatFeedHandle {
  scrollToBottom: (behavior?: ScrollBehavior) => void;
  jumpToMessage: (messageId: string) => void;
}

export interface ChatFeedProps {
  children?: React.ReactNode;
  isEmpty?: boolean;
  emptyState?: React.ReactNode;
  isLoading?: boolean;
  loadingState?: React.ReactNode;
  scrollKey?: string | number;
  followTrigger?: string | number;
  bottomThresholdPx?: number;
  jumpToBottomLabel?: string;
  wrapperClassName?: string;
  className?: string;
  contentClassName?: string;
  testId?: string;
}

/**
 * Container canônico de feed rolável para chats:
 * - Aplica `--sf-chat-font-size` da preferência compartilhada (11px–20px).
 * - Auto-scroll inteligente: acompanha novas mensagens/streaming apenas quando próximo do fundo
 *   e exibe botão flutuante discreto `"Ir para o final"` quando o usuário rola para ler histórico.
 */
export const ChatFeed = forwardRef<ChatFeedHandle, ChatFeedProps>(
  (
    {
      children,
      isEmpty = false,
      emptyState,
      isLoading = false,
      loadingState,
      scrollKey,
      followTrigger,
      bottomThresholdPx = 80,
      jumpToBottomLabel = "Ir para o final",
      wrapperClassName,
      className,
      contentClassName,
      testId = "chat-feed-scroll-container",
    },
    ref
  ) => {
    const chatFontSize = useChatFontSize();
    const scrollRef = useRef<HTMLDivElement | null>(null);
    const isAtBottomRef = useRef(true);
    const prevScrollKeyRef = useRef(scrollKey);
    const highlightTimerRef = useRef<number | null>(null);
    const [showJumpToBottom, setShowJumpToBottom] = useState(false);
    const [highlightedMessageId, setHighlightedMessageId] = useState<string | null>(null);

    const scrollToBottom = useCallback((behavior: ScrollBehavior = "auto") => {
      isAtBottomRef.current = true;
      setShowJumpToBottom(false);
      const el = scrollRef.current;
      if (!el) return;
      if (behavior === "smooth" && typeof el.scrollTo === "function") {
        el.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
      }
      el.scrollTop = el.scrollHeight;
    }, []);

    const jumpToMessage = useCallback((messageId: string) => {
      const container = scrollRef.current;
      if (!container || !messageId) return;
      const escaped =
        typeof CSS !== "undefined" && typeof CSS.escape === "function"
          ? CSS.escape(messageId)
          : messageId.replace(/\\/g, "\\\\").replace(/"/g, '\\"');
      const target = container.querySelector<HTMLElement>(`[data-chat-message-id="${escaped}"]`);
      if (target && typeof target.scrollIntoView === "function") {
        target.scrollIntoView({ behavior: "smooth", block: "center" });
      }
      setHighlightedMessageId(messageId);
      if (highlightTimerRef.current !== null && typeof window !== "undefined") {
        window.clearTimeout(highlightTimerRef.current);
      }
      if (typeof window !== "undefined") {
        highlightTimerRef.current = window.setTimeout(() => {
          setHighlightedMessageId((curr) => (curr === messageId ? null : curr));
        }, 1600);
      }
    }, []);

    useImperativeHandle(
      ref,
      () => ({
        scrollToBottom,
        jumpToMessage,
      }),
      [scrollToBottom, jumpToMessage]
    );

    useEffect(() => {
      return () => {
        if (highlightTimerRef.current !== null && typeof window !== "undefined") {
          window.clearTimeout(highlightTimerRef.current);
        }
      };
    }, []);

    useEffect(() => {
      if (prevScrollKeyRef.current !== scrollKey) {
        prevScrollKeyRef.current = scrollKey;
        isAtBottomRef.current = true;
        setShowJumpToBottom(false);
        const el = scrollRef.current;
        if (el) {
          el.scrollTop = el.scrollHeight;
        }
      }
    }, [scrollKey]);

    useEffect(() => {
      if (!isAtBottomRef.current) return;
      const el = scrollRef.current;
      if (el) {
        el.scrollTop = el.scrollHeight;
      }
    }, [followTrigger]);

    const handleScroll = () => {
      const el = scrollRef.current;
      if (!el) return;
      const distance = el.scrollHeight - el.scrollTop - el.clientHeight;
      const nearBottom = distance <= bottomThresholdPx;
      isAtBottomRef.current = nearBottom;
      setShowJumpToBottom((prev) => (prev === !nearBottom ? prev : !nearBottom));
    };

    return (
      <div
        className={cn(
          "relative flex-1 min-h-0 flex flex-col overflow-hidden bg-muted/10",
          wrapperClassName
        )}
      >
        <div
          ref={scrollRef}
          data-testid={testId}
          onScroll={handleScroll}
          style={{ "--sf-chat-font-size": `${chatFontSize}px` } as React.CSSProperties}
          className={cn("flex-1 min-h-0 overflow-y-auto px-4 py-4", className)}
        >
          <HighlightedMessageContext.Provider value={highlightedMessageId}>
            {isLoading ? (
              loadingState ?? (
                <div className="py-8 text-center text-xs text-muted-foreground">
                  Carregando mensagens...
                </div>
              )
            ) : isEmpty ? (
              emptyState ?? null
            ) : (
              <div className={cn("space-y-3", contentClassName)}>{children}</div>
            )}
          </HighlightedMessageContext.Provider>
        </div>

        {showJumpToBottom && (
          <div className="pointer-events-none absolute inset-x-0 bottom-3 z-20 flex justify-center">
            <Button
              type="button"
              size="sm"
              variant="secondary"
              data-testid="chat-feed-scroll-to-bottom-btn"
              aria-label={jumpToBottomLabel}
              onClick={() => scrollToBottom("smooth")}
              className="pointer-events-auto h-8 rounded-full border border-border bg-card/95 px-3 text-xs shadow-md backdrop-blur-xs gap-1.5"
            >
              <IconArrowDown size={14} />
              <span>{jumpToBottomLabel}</span>
            </Button>
          </div>
        )}
      </div>
    );
  }
);
ChatFeed.displayName = "ChatFeed";
