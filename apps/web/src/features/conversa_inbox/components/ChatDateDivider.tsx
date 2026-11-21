import React from "react";
import { cn } from "@/lib/utils";

const WEEKDAYS_PT = ["Dom", "Seg", "Ter", "Qua", "Qui", "Sex", "Sáb"] as const;
const MS_PER_DAY = 86_400_000;

/**
 * Retorna a chave de dia civil local (`YYYY-MM-DD`) alinhada ao `toLocaleTimeString`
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
  className?: string;
}

/** Carimbo DD/MM/AA - HH:MM no rodapé do balão; quando clicado, salta à 1ª mensagem do dia. */
export const ChatBubbleTimestamp: React.FC<ChatBubbleTimestampProps> = React.memo(
  ({ isoDate, firstDayMessageId, onJumpToFirstOfDay, className }) => {
    const formatted = formatChatBubbleTimestamp(isoDate);
    if (!formatted) return null;

    if (firstDayMessageId && onJumpToFirstOfDay) {
      return (
        <div className={cn("flex justify-end", className)}>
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
        </div>
      );
    }

    return (
      <div className={cn("text-[10px] opacity-75 text-right font-mono", className)}>
        {formatted}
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
