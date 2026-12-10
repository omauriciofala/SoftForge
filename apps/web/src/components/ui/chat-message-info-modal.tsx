import React, { useEffect, useMemo, useRef, useState } from "react";
import { IconCheck, IconChecks, IconCopy, IconInfoCircle } from "@tabler/icons-react";
import { formatChatBubbleTimestamp } from "./chat-feed";
import {
  ChatMessageStatusTicks,
  computeGroupReceiptSummary,
  formatReceiptDateTime,
  type GroupReceiptParticipantEntry,
  normalizeDeliveryStatus,
} from "./chat-message-status-ticks";
import { Modal } from "./modal";

export interface ChatMessageInfoModalProps {
  open: boolean;
  onClose: () => void;
  mode: "direct" | "group";
  previewText: string;
  sentAt: string | null | undefined;
  messageCode?: string | null;
  status?: string | null;
  deliveredAt?: string | null;
  readAt?: string | null;
  playedAt?: string | null;
  isAudio?: boolean;
  errorMessage?: string | null;
  groupParticipantCount?: number | null;
  groupReceipts?: Record<string, GroupReceiptParticipantEntry> | null;
  resolveParticipantLabel?: (
    key: string,
    entry: GroupReceiptParticipantEntry
  ) => string | null | undefined;
}

interface ResolvedReceiptPerson {
  key: string;
  label: string;
  secondary: string | null;
  deliveredAt: string | null;
  readAt: string | null;
  playedAt: string | null;
}

function defaultParticipantLabel(
  key: string,
  entry: GroupReceiptParticipantEntry
): string {
  const cleanName = (entry.name || "").trim();
  if (cleanName) return cleanName;
  const cleanPhone = (entry.phone || "").trim();
  if (cleanPhone) return cleanPhone;
  return key.split("@")[0]?.split(":")[0] || key;
}

/**
 * Modal enxuto padrão "Dados da mensagem" estilo WhatsApp Web:
 * - Modo `direct`: horários exatos de Ouvida (se áudio), Lida e Entregue.
 * - Modo `group`: seções por estado (Ouvida por, Lida por, Entregue para e Pendente).
 */
export const ChatMessageInfoModal: React.FC<ChatMessageInfoModalProps> = ({
  open,
  onClose,
  mode,
  previewText,
  sentAt,
  messageCode,
  status,
  deliveredAt,
  readAt,
  playedAt,
  isAudio = false,
  errorMessage,
  groupParticipantCount,
  groupReceipts,
  resolveParticipantLabel,
}) => {
  const normStatus = normalizeDeliveryStatus(status);
  const [copiedId, setCopiedId] = useState(false);
  const copyTimerRef = useRef<number | null>(null);

  useEffect(() => {
    setCopiedId(false);
  }, [open, messageCode]);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current !== null) {
        window.clearTimeout(copyTimerRef.current);
      }
    };
  }, []);

  const cleanMessageCode = (messageCode || "").trim();
  const handleCopyMessageCode = () => {
    if (!cleanMessageCode) return;
    if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) {
      void navigator.clipboard.writeText(cleanMessageCode);
    }
    setCopiedId(true);
    if (copyTimerRef.current !== null) {
      window.clearTimeout(copyTimerRef.current);
    }
    copyTimerRef.current = window.setTimeout(() => {
      setCopiedId(false);
    }, 2000);
  };

  const summary = useMemo(
    () =>
      mode === "group"
        ? computeGroupReceiptSummary(groupReceipts, groupParticipantCount)
        : null,
    [mode, groupReceipts, groupParticipantCount]
  );

  const groupBuckets = useMemo(() => {
    const playedList: ResolvedReceiptPerson[] = [];
    const readList: ResolvedReceiptPerson[] = [];
    const deliveredList: ResolvedReceiptPerson[] = [];

    if (mode !== "group" || !groupReceipts) {
      return { playedList, readList, deliveredList };
    }

    for (const [key, entry] of Object.entries(groupReceipts)) {
      if (!entry || typeof entry !== "object") continue;
      const customLabel = resolveParticipantLabel?.(key, entry)?.trim();
      const label = customLabel || defaultParticipantLabel(key, entry);
      const secondary =
        entry.phone && entry.phone.trim() !== label ? entry.phone.trim() : null;

      const person: ResolvedReceiptPerson = {
        key,
        label,
        secondary,
        deliveredAt: entry.delivered_at || null,
        readAt: entry.read_at || null,
        playedAt: entry.played_at || null,
      };

      if (isAudio && person.playedAt) {
        playedList.push(person);
      } else if (person.readAt || person.playedAt) {
        readList.push(person);
      } else if (person.deliveredAt) {
        deliveredList.push(person);
      }
    }

    return { playedList, readList, deliveredList };
  }, [mode, groupReceipts, resolveParticipantLabel, isAudio]);

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Dados da mensagem"
      subtitle={formatChatBubbleTimestamp(sentAt) || undefined}
      icon={<IconInfoCircle size={18} className="text-primary" />}
      size="sm"
      closeOnBackdrop
    >
      <div data-testid="chat-message-info-modal" className="space-y-4">
        <div className="rounded-xl border border-primary/25 bg-primary/10 px-3.5 py-2.5 text-xs text-foreground space-y-1">
          <p className="whitespace-pre-wrap break-words line-clamp-4 leading-relaxed">
            {previewText || "[mensagem]"}
          </p>
          <div className="flex items-center justify-between gap-2 text-[10px] font-mono text-muted-foreground">
            {cleanMessageCode ? (
              <button
                type="button"
                data-testid="msg-info-copy-id-btn"
                onClick={handleCopyMessageCode}
                title={`Copiar ID ${cleanMessageCode}`}
                aria-label={`Copiar ID da mensagem ${cleanMessageCode}`}
                className="inline-flex items-center gap-1 rounded border border-border/70 bg-background/70 px-1.5 py-0.5 text-[10px] font-mono text-foreground hover:bg-background transition-colors cursor-pointer"
              >
                {copiedId ? (
                  <IconCheck size={11} className="text-emerald-600 dark:text-emerald-400" />
                ) : (
                  <IconCopy size={11} className="text-muted-foreground" />
                )}
                <span>{copiedId ? "ID copiado" : cleanMessageCode}</span>
              </button>
            ) : (
              <span />
            )}
            <div className="flex items-center gap-1.5">
              <span>{formatChatBubbleTimestamp(sentAt)}</span>
              <ChatMessageStatusTicks
                status={normStatus}
                deliveredAt={deliveredAt}
                readAt={readAt}
                playedAt={playedAt}
                isAudio={isAudio}
                groupReceiptSummary={summary}
                errorMessage={errorMessage}
                size="xs"
              />
            </div>
          </div>
        </div>

        {normStatus === "failed" && (
          <div className="rounded-lg border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive">
            {errorMessage || "Falha no envio pelo gateway WhatsApp."}
          </div>
        )}

        {mode === "direct" ? (
          <div className="divide-y divide-border rounded-lg border border-border bg-card text-xs">
            {(isAudio || playedAt) && (
              <div
                data-testid="msg-info-played-row"
                className="flex items-center justify-between gap-3 px-3.5 py-2.5"
              >
                <div className="flex items-center gap-2 font-medium text-foreground">
                  <IconChecks
                    size={15}
                    className="text-sky-500 dark:text-sky-400 shrink-0"
                  />
                  <span>Ouvida</span>
                </div>
                <span className="font-mono text-muted-foreground">
                  {formatReceiptDateTime(playedAt) || "—"}
                </span>
              </div>
            )}

            <div
              data-testid="msg-info-read-row"
              className="flex items-center justify-between gap-3 px-3.5 py-2.5"
            >
              <div className="flex items-center gap-2 font-medium text-foreground">
                <IconChecks
                  size={15}
                  className="text-sky-500 dark:text-sky-400 shrink-0"
                />
                <span>Lida</span>
              </div>
              <span className="font-mono text-muted-foreground">
                {formatReceiptDateTime(readAt) || "—"}
              </span>
            </div>

            <div
              data-testid="msg-info-delivered-row"
              className="flex items-center justify-between gap-3 px-3.5 py-2.5"
            >
              <div className="flex items-center gap-2 font-medium text-foreground">
                <IconChecks
                  size={15}
                  className="text-muted-foreground shrink-0"
                />
                <span>Entregue</span>
              </div>
              <span className="font-mono text-muted-foreground">
                {formatReceiptDateTime(deliveredAt) || "—"}
              </span>
            </div>
          </div>
        ) : (
          <div className="space-y-3 text-xs">
            {isAudio && (
              <div
                data-testid="msg-info-played-section"
                className="rounded-lg border border-border bg-card overflow-hidden"
              >
                <div className="px-3.5 py-2 border-b border-border bg-muted/30 font-semibold text-foreground flex items-center gap-2">
                  <IconChecks
                    size={14}
                    className="text-sky-500 dark:text-sky-400 shrink-0"
                  />
                  <span>Ouvida por ({groupBuckets.playedList.length})</span>
                </div>
                {groupBuckets.playedList.length === 0 ? (
                  <p className="px-3.5 py-2.5 text-muted-foreground italic">
                    Nenhum participante reproduziu este áudio ainda.
                  </p>
                ) : (
                  <ul className="divide-y divide-border/60">
                    {groupBuckets.playedList.map((person) => (
                      <li
                        key={person.key}
                        className="flex items-center justify-between gap-2 px-3.5 py-2"
                      >
                        <div className="min-w-0">
                          <div className="font-medium text-foreground truncate">
                            {person.label}
                          </div>
                          {person.secondary && (
                            <div className="text-[11px] font-mono text-muted-foreground">
                              {person.secondary}
                            </div>
                          )}
                        </div>
                        <span className="font-mono text-[11px] text-muted-foreground shrink-0">
                          {formatReceiptDateTime(person.playedAt) || "—"}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}

            <div
              data-testid="msg-info-read-section"
              className="rounded-lg border border-border bg-card overflow-hidden"
            >
              <div className="px-3.5 py-2 border-b border-border bg-muted/30 font-semibold text-foreground flex items-center gap-2">
                <IconChecks
                  size={14}
                  className="text-sky-500 dark:text-sky-400 shrink-0"
                />
                <span>Lida por ({groupBuckets.readList.length})</span>
              </div>
              {groupBuckets.readList.length === 0 ? (
                <p className="px-3.5 py-2.5 text-muted-foreground italic">
                  Nenhum participante visualizou ainda.
                </p>
              ) : (
                <ul className="divide-y divide-border/60">
                  {groupBuckets.readList.map((person) => (
                    <li
                      key={person.key}
                      className="flex items-center justify-between gap-2 px-3.5 py-2"
                    >
                      <div className="min-w-0">
                        <div className="font-medium text-foreground truncate">
                          {person.label}
                        </div>
                        {person.secondary && (
                          <div className="text-[11px] font-mono text-muted-foreground">
                            {person.secondary}
                          </div>
                        )}
                      </div>
                      <span className="font-mono text-[11px] text-muted-foreground shrink-0">
                        {formatReceiptDateTime(person.readAt || person.playedAt) || "—"}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div
              data-testid="msg-info-delivered-section"
              className="rounded-lg border border-border bg-card overflow-hidden"
            >
              <div className="px-3.5 py-2 border-b border-border bg-muted/30 font-semibold text-foreground flex items-center gap-2">
                <IconChecks
                  size={14}
                  className="text-muted-foreground shrink-0"
                />
                <span>Entregue para ({groupBuckets.deliveredList.length})</span>
              </div>
              {groupBuckets.deliveredList.length === 0 ? (
                <p className="px-3.5 py-2.5 text-muted-foreground italic">
                  {summary && summary.readCount + summary.playedCount > 0
                    ? "Todos que receberam já leram esta mensagem."
                    : "Aguardando confirmação de entrega nos aparelhos."}
                </p>
              ) : (
                <ul className="divide-y divide-border/60">
                  {groupBuckets.deliveredList.map((person) => (
                    <li
                      key={person.key}
                      className="flex items-center justify-between gap-2 px-3.5 py-2"
                    >
                      <div className="min-w-0">
                        <div className="font-medium text-foreground truncate">
                          {person.label}
                        </div>
                        {person.secondary && (
                          <div className="text-[11px] font-mono text-muted-foreground">
                            {person.secondary}
                          </div>
                        )}
                      </div>
                      <span className="font-mono text-[11px] text-muted-foreground shrink-0">
                        {formatReceiptDateTime(person.deliveredAt) || "—"}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            {summary && summary.pendingCount > 0 && (
              <div
                data-testid="msg-info-pending-section"
                className="rounded-lg border border-border/70 bg-muted/20 px-3.5 py-2 text-muted-foreground flex items-center justify-between"
              >
                <span className="font-medium">Pendente ({summary.pendingCount})</span>
                <span>{summary.pendingCount} participante(s) pendente(s)</span>
              </div>
            )}
          </div>
        )}
      </div>
    </Modal>
  );
};
ChatMessageInfoModal.displayName = "ChatMessageInfoModal";
