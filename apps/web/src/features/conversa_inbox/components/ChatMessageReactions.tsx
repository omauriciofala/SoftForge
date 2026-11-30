import React, { useEffect, useMemo, useRef, useState } from "react";
import { IconPlus, IconTrash } from "@tabler/icons-react";
import { ActionMenuContext } from "@/components/ui/action-menu";
import type { GroupMentionParticipant } from "@/features/conversa_inbox/components/chatReplyAndMentionUtils";
import { cn } from "@/lib/utils";

export const QUICK_REACTION_EMOJIS = ["👍", "❤️", "😂", "😮", "😢", "🙏"] as const;

export interface NormalizedReactionEntry {
  senderKey: string;
  emoji: string;
  senderName?: string;
  senderJid?: string;
  senderPhone?: string;
  isFromMe: boolean;
}

export function normalizeMessageReactions(
  raw: Record<string, unknown> | null | undefined
): NormalizedReactionEntry[] {
  if (!raw || typeof raw !== "object") return [];
  const entries: NormalizedReactionEntry[] = [];
  for (const [key, value] of Object.entries(raw)) {
    if (typeof value === "string") {
      const em = value.trim();
      if (em) {
        entries.push({
          senderKey: key,
          emoji: em,
          isFromMe: key === "me",
        });
      }
      continue;
    }
    if (value && typeof value === "object") {
      const obj = value as Record<string, unknown>;
      const em = typeof obj.emoji === "string" ? obj.emoji.trim() : "";
      if (!em) continue;
      entries.push({
        senderKey: key,
        emoji: em,
        senderName: typeof obj.sender_name === "string" ? obj.sender_name : undefined,
        senderJid: typeof obj.sender_jid === "string" ? obj.sender_jid : undefined,
        senderPhone: typeof obj.sender_phone === "string" ? obj.sender_phone : undefined,
        isFromMe: Boolean(obj.is_from_me) || key === "me",
      });
    }
  }
  return entries;
}

export function countMessageReactions(raw: Record<string, unknown> | null | undefined): number {
  return normalizeMessageReactions(raw).length;
}

function resolveReactorDisplayName(
  entry: NormalizedReactionEntry,
  participantLookup?: Map<string, GroupMentionParticipant>,
  fallbackPeerName?: string
): string {
  if (entry.isFromMe) return "Você";
  if (entry.senderName?.trim()) return entry.senderName.trim();
  if (participantLookup) {
    const candidates = [entry.senderJid, entry.senderPhone, entry.senderKey];
    for (const c of candidates) {
      if (!c) continue;
      const clean = c.trim().toLowerCase();
      const digits = clean.replace(/\D+/g, "");
      const found =
        participantLookup.get(clean) ||
        (digits ? participantLookup.get(digits) : undefined);
      if (found?.display_name) return found.display_name;
    }
  }
  if (entry.senderPhone?.trim()) return entry.senderPhone.trim();
  if (fallbackPeerName?.trim()) return fallbackPeerName.trim();
  return entry.senderKey || "Participante";
}

export interface ChatQuickReactionRowProps {
  onSelectEmoji: (emoji: string) => void;
  onOpenMore?: () => void;
  activeMyEmoji?: string | null;
}

export const ChatQuickReactionRow: React.FC<ChatQuickReactionRowProps> = ({
  onSelectEmoji,
  onOpenMore,
  activeMyEmoji,
}) => {
  const { closeMenu } = React.useContext(ActionMenuContext);
  return (
    <div
      className="flex items-center gap-0.5 px-1.5 py-1 border-b border-border/60 mb-1"
      data-testid="chat-quick-reaction-row"
    >
      {QUICK_REACTION_EMOJIS.map((em) => {
        const isSelected = activeMyEmoji === em;
        return (
          <button
            key={em}
            type="button"
            onClick={() => {
              onSelectEmoji(isSelected ? "" : em);
              closeMenu();
            }}
            title={isSelected ? `Remover reação ${em}` : `Reagir com ${em}`}
            aria-label={`Reagir com ${em}`}
            className={cn(
              "h-7 w-7 rounded-full flex items-center justify-center text-sm transition-transform hover:scale-110",
              isSelected ? "bg-primary/15 ring-1 ring-primary/40" : "hover:bg-muted"
            )}
          >
            {em}
          </button>
        );
      })}
      {onOpenMore && (
        <button
          type="button"
          onClick={() => {
            closeMenu();
            onOpenMore();
          }}
          title="Mais emojis para reagir"
          aria-label="Mais emojis para reagir"
          data-testid="chat-quick-reaction-more-btn"
          className="h-7 w-7 rounded-full flex items-center justify-center text-muted-foreground hover:bg-muted hover:text-foreground transition-colors"
        >
          <IconPlus size={14} />
        </button>
      )}
    </div>
  );
};

export interface ChatMessageReactionsBarProps {
  reactionsJson: Record<string, unknown> | null | undefined;
  isOutbound: boolean;
  participantLookup?: Map<string, GroupMentionParticipant>;
  fallbackPeerName?: string;
  onToggleMyReaction?: (emoji: string) => void;
}

export const ChatMessageReactionsBar: React.FC<ChatMessageReactionsBarProps> = ({
  reactionsJson,
  isOutbound,
  participantLookup,
  fallbackPeerName,
  onToggleMyReaction,
}) => {
  const [detailsOpen, setDetailsOpen] = useState(false);
  const popoverRef = useRef<HTMLDivElement | null>(null);

  const entries = useMemo(() => normalizeMessageReactions(reactionsJson), [reactionsJson]);

  const grouped = useMemo(() => {
    const map = new Map<
      string,
      { emoji: string; items: NormalizedReactionEntry[]; includesMe: boolean }
    >();
    for (const item of entries) {
      const bucket = map.get(item.emoji) || {
        emoji: item.emoji,
        items: [],
        includesMe: false,
      };
      bucket.items.push(item);
      if (item.isFromMe) bucket.includesMe = true;
      map.set(item.emoji, bucket);
    }
    return Array.from(map.values());
  }, [entries]);

  useEffect(() => {
    if (!detailsOpen) return;
    const handleOutside = (ev: MouseEvent) => {
      if (popoverRef.current && !popoverRef.current.contains(ev.target as Node)) {
        setDetailsOpen(false);
      }
    };
    const handleKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") {
        setDetailsOpen(false);
      }
    };
    document.addEventListener("mousedown", handleOutside);
    window.addEventListener("keydown", handleKey);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      window.removeEventListener("keydown", handleKey);
    };
  }, [detailsOpen]);

  if (grouped.length === 0) return null;

  return (
    <div
      ref={popoverRef}
      className={cn(
        "relative flex flex-wrap items-center gap-1 pt-0.5",
        isOutbound ? "justify-end" : "justify-start"
      )}
      data-testid="chat-message-reactions-bar"
    >
      {grouped.map((g) => (
        <button
          key={g.emoji}
          type="button"
          onClick={() => setDetailsOpen((prev) => !prev)}
          title={`${g.items.length} ${g.items.length === 1 ? "reação" : "reações"}`}
          className={cn(
            "inline-flex items-center gap-1 rounded-full border px-1.5 py-0.5 text-[11px] leading-none shadow-2xs transition-colors",
            g.includesMe
              ? "border-primary/45 bg-primary/10 text-foreground"
              : "border-border bg-card text-foreground hover:bg-muted/70"
          )}
        >
          <span>{g.emoji}</span>
          {g.items.length > 1 && (
            <span className="text-[10px] font-medium text-muted-foreground">
              {g.items.length}
            </span>
          )}
        </button>
      ))}

      {detailsOpen && (
        <div
          role="dialog"
          aria-label="Detalhes das reações"
          data-testid="chat-reactions-details-popover"
          className={cn(
            "absolute bottom-full mb-1.5 z-40 w-60 rounded-lg border border-border bg-card p-2 shadow-lg space-y-1.5",
            isOutbound ? "right-0" : "left-0"
          )}
        >
          <div className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground px-1">
            Reações ({entries.length})
          </div>
          <div className="max-h-44 overflow-y-auto divide-y divide-border/50">
            {entries.map((entry) => {
              const label = resolveReactorDisplayName(
                entry,
                participantLookup,
                fallbackPeerName
              );
              return (
                <div
                  key={`${entry.senderKey}-${entry.emoji}`}
                  className="flex items-center justify-between gap-2 py-1.5 px-1 text-xs"
                >
                  <div className="min-w-0 flex-1 truncate text-foreground">{label}</div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <span className="text-sm">{entry.emoji}</span>
                    {entry.isFromMe && onToggleMyReaction && (
                      <button
                        type="button"
                        onClick={() => {
                          onToggleMyReaction("");
                          setDetailsOpen(false);
                        }}
                        title="Remover minha reação"
                        aria-label="Remover minha reação"
                        className="p-0.5 rounded text-muted-foreground hover:text-destructive hover:bg-muted"
                      >
                        <IconTrash size={12} />
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
};
