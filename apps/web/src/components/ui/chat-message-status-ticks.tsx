import React from "react";
import {
  IconAlertCircle,
  IconCheck,
  IconChecks,
  IconClock,
} from "@tabler/icons-react";
import { cn } from "@/lib/utils";

export type ChatMessageDeliveryStatus =
  | "pending"
  | "sent"
  | "delivered"
  | "read"
  | "played"
  | "failed";

export interface GroupReceiptParticipantEntry {
  jid?: string;
  phone?: string | null;
  name?: string | null;
  delivered_at?: string | null;
  read_at?: string | null;
  played_at?: string | null;
}

export interface GroupReceiptSummary {
  expectedCount: number;
  deliveredCount: number;
  readCount: number;
  playedCount: number;
  pendingCount: number;
}

const STATUS_RANK: Record<ChatMessageDeliveryStatus, number> = {
  failed: -1,
  pending: 0,
  sent: 1,
  delivered: 2,
  read: 3,
  played: 4,
};

export function normalizeDeliveryStatus(
  raw?: string | null
): ChatMessageDeliveryStatus {
  const norm = (raw || "").trim().toLowerCase();
  if (
    norm === "pending" ||
    norm === "sent" ||
    norm === "delivered" ||
    norm === "read" ||
    norm === "played" ||
    norm === "failed"
  ) {
    return norm;
  }
  return "sent";
}

/**
 * Em álbuns agrupados (`image_album`), exibe o menor estágio de entrega/leitura
 * entre as mídias do grupo (ou `failed` se qualquer item falhou).
 */
export function resolveAggregateAlbumStatus(
  statuses: readonly (string | null | undefined)[]
): ChatMessageDeliveryStatus {
  if (statuses.length === 0) return "sent";
  let lowest: ChatMessageDeliveryStatus | null = null;
  for (const raw of statuses) {
    const norm = normalizeDeliveryStatus(raw);
    if (norm === "failed") return "failed";
    if (lowest === null || STATUS_RANK[norm] < STATUS_RANK[lowest]) {
      lowest = norm;
    }
  }
  return lowest ?? "sent";
}

export function computeGroupReceiptSummary(
  receiptsJson?: Record<string, GroupReceiptParticipantEntry> | null,
  participantCount?: number | null
): GroupReceiptSummary {
  const expectedCount = Math.max((participantCount ?? 1) - 1, 1);
  const entries = receiptsJson ? Object.values(receiptsJson) : [];
  let deliveredCount = 0;
  let readCount = 0;
  let playedCount = 0;

  for (const entry of entries) {
    if (!entry || typeof entry !== "object") continue;
    const isPlayed = Boolean(entry.played_at);
    const isRead = Boolean(entry.read_at) || isPlayed;
    const isDelivered = Boolean(entry.delivered_at) || isRead;
    if (isDelivered) deliveredCount += 1;
    if (isRead) readCount += 1;
    if (isPlayed) playedCount += 1;
  }

  return {
    expectedCount,
    deliveredCount,
    readCount,
    playedCount,
    pendingCount: Math.max(expectedCount - deliveredCount, 0),
  };
}

export function formatReceiptDateTime(iso?: string | null): string | null {
  if (!iso) return null;
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return null;
  const dd = String(dt.getDate()).padStart(2, "0");
  const mm = String(dt.getMonth() + 1).padStart(2, "0");
  const yy = String(dt.getFullYear()).slice(-2);
  const hh = String(dt.getHours()).padStart(2, "0");
  const min = String(dt.getMinutes()).padStart(2, "0");
  return `${dd}/${mm}/${yy} ${hh}:${min}`;
}

export function buildMessageReceiptTooltip({
  status,
  deliveredAt,
  readAt,
  playedAt,
  isAudio = false,
  groupReceiptSummary,
  errorMessage,
}: {
  status?: string | null;
  deliveredAt?: string | null;
  readAt?: string | null;
  playedAt?: string | null;
  isAudio?: boolean;
  groupReceiptSummary?: GroupReceiptSummary | null;
  errorMessage?: string | null;
}): string {
  const norm = normalizeDeliveryStatus(status);
  if (norm === "failed") {
    return (errorMessage || "").trim() || "Falha no envio";
  }
  if (norm === "pending") {
    return "Enviando...";
  }

  if (groupReceiptSummary) {
    const parts: string[] = [];
    if (isAudio && groupReceiptSummary.playedCount > 0) {
      parts.push(
        `Ouvido por ${groupReceiptSummary.playedCount} de ${groupReceiptSummary.expectedCount}`
      );
    }
    parts.push(
      `Lido por ${groupReceiptSummary.readCount} de ${groupReceiptSummary.expectedCount}`
    );
    parts.push(
      `Entregue para ${groupReceiptSummary.deliveredCount} de ${groupReceiptSummary.expectedCount}`
    );
    return parts.join(" · ");
  }

  const timeParts: string[] = [];
  const playedFmt = formatReceiptDateTime(playedAt);
  const readFmt = formatReceiptDateTime(readAt);
  const deliveredFmt = formatReceiptDateTime(deliveredAt);

  if (playedFmt && (isAudio || norm === "played")) {
    timeParts.push(`Ouvida ${playedFmt}`);
  }
  if (readFmt) {
    timeParts.push(`Lida ${readFmt}`);
  }
  if (deliveredFmt) {
    timeParts.push(`Entregue ${deliveredFmt}`);
  }
  if (timeParts.length > 0) {
    return timeParts.join(" · ");
  }

  switch (norm) {
    case "played":
      return "Ouvida";
    case "read":
      return "Lida";
    case "delivered":
      return "Entregue";
    default:
      return "Enviada";
  }
}

export interface ChatMessageStatusTicksProps {
  status?: string | null;
  deliveredAt?: string | null;
  readAt?: string | null;
  playedAt?: string | null;
  isAudio?: boolean;
  groupReceiptSummary?: GroupReceiptSummary | null;
  errorMessage?: string | null;
  size?: "xs" | "sm";
  tone?: "default" | "on-dark";
  className?: string;
  onClick?: (e: React.MouseEvent<HTMLButtonElement>) => void;
}

/**
 * Indicador canônico estilo WhatsApp Web para status de mensagens outbound:
 * - `pending`: relógio cinza
 * - `sent`: 1 traço cinza (`✓`)
 * - `delivered`: 2 traços cinza (`✓✓`)
 * - `read` / `played`: 2 traços azuis (`✓✓` azul vivo)
 * - `failed`: alerta vermelho
 */
export const ChatMessageStatusTicks: React.FC<ChatMessageStatusTicksProps> = React.memo(
  ({
    status,
    deliveredAt,
    readAt,
    playedAt,
    isAudio = false,
    groupReceiptSummary,
    errorMessage,
    size = "sm",
    tone = "default",
    className,
    onClick,
  }) => {
    const norm = normalizeDeliveryStatus(status);
    const iconSize = size === "xs" ? 13 : 14;
    const tooltip = buildMessageReceiptTooltip({
      status: norm,
      deliveredAt,
      readAt,
      playedAt,
      isAudio,
      groupReceiptSummary,
      errorMessage,
    });

    const isOnDark = tone === "on-dark";
    let colorClass = isOnDark ? "text-white/80" : "text-muted-foreground";
    let icon: React.ReactNode;

    if (norm === "failed") {
      colorClass = isOnDark ? "text-rose-200" : "text-destructive";
      icon = <IconAlertCircle size={iconSize} stroke={2} aria-hidden="true" />;
    } else if (norm === "pending") {
      colorClass = isOnDark ? "text-white/75" : "text-muted-foreground";
      icon = <IconClock size={iconSize} stroke={2} aria-hidden="true" />;
    } else if (norm === "read" || norm === "played") {
      colorClass = isOnDark
        ? "text-sky-200"
        : "text-sky-500 dark:text-sky-400";
      icon = <IconChecks size={iconSize} stroke={2.1} aria-hidden="true" />;
    } else if (norm === "delivered") {
      colorClass = isOnDark ? "text-white/80" : "text-muted-foreground";
      icon = <IconChecks size={iconSize} stroke={2} aria-hidden="true" />;
    } else {
      colorClass = isOnDark ? "text-white/80" : "text-muted-foreground";
      icon = <IconCheck size={iconSize} stroke={2} aria-hidden="true" />;
    }

    const baseClasses = cn(
      "inline-flex items-center justify-center shrink-0 leading-none transition-colors",
      colorClass,
      className
    );

    if (onClick) {
      return (
        <button
          type="button"
          onClick={onClick}
          data-testid="chat-message-status-ticks"
          data-status={norm}
          title={tooltip}
          aria-label={tooltip}
          className={cn(
            baseClasses,
            "rounded hover:opacity-100 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-primary cursor-pointer"
          )}
        >
          {icon}
        </button>
      );
    }

    return (
      <span
        data-testid="chat-message-status-ticks"
        data-status={norm}
        title={tooltip}
        aria-label={tooltip}
        className={baseClasses}
      >
        {icon}
      </span>
    );
  }
);
ChatMessageStatusTicks.displayName = "ChatMessageStatusTicks";
