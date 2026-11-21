import React, { useEffect, useRef, useState } from "react";
import {
  IconArrowBackUp,
  IconArrowForwardUp,
  IconChevronDown,
  IconDownload,
  IconUserPlus,
  IconX,
} from "@tabler/icons-react";
import { ContactAvatar } from "@/components/ui/contact-avatar";
import { resolveChatMediaCaption } from "@/components/ui/chat-media-mosaic";
import { type DetectedMessageContact } from "@/features/conversa_inbox/components/chatContactCards";
import { cn } from "@/lib/utils";

export interface GroupMentionParticipant {
  jid: string;
  mention_token: string;
  lid_token?: string | null;
  phone?: string | null;
  display_name: string;
  person_name?: string | null;
  is_admin?: boolean;
  is_super_admin?: boolean;
  is_me?: boolean;
  can_mention?: boolean;
}

export interface ActiveMentionQuery {
  start: number;
  end: number;
  query: string;
}

export interface QuotedReplyDraft {
  messageId: string;
  externalId?: string | null;
  senderName: string;
  quotedParticipant?: string | null;
  previewText: string;
  mediaType?: string;
}

export interface ReplyableMessageShape {
  id: string;
  external_id?: string | null;
  direction: "inbound" | "outbound";
  sender_name?: string | null;
  sender_jid?: string | null;
  message_type: string;
  body: string;
  caption?: string | null;
  media_filename?: string | null;
}

export function buildMessageReplyPreviewText(msg: ReplyableMessageShape): string {
  const mtype = (msg.message_type || "text").toLowerCase();
  const body = (msg.body || "").trim();
  const caption = resolveChatMediaCaption({
    body: msg.body,
    caption: msg.caption,
  });

  if (mtype === "image") {
    return caption ? `📷 ${caption}` : "📷 Foto";
  }
  if (mtype === "video") {
    return caption ? `🎥 ${caption}` : "🎥 Vídeo";
  }
  if (mtype === "audio") {
    return "🎵 Áudio";
  }
  if (mtype === "document") {
    const label = msg.media_filename?.trim() || (body && body !== "[document]" ? body : "Documento");
    return `📄 ${label}`;
  }
  return body.slice(0, 200) || "[mensagem]";
}

/**
 * Detecta se o cursor está dentro de uma menção `@consulta` (estilo WhatsApp Web).
 * Só ativa quando `@` está no início do texto ou precedido por espaço/quebra de linha.
 */
export function detectActiveMentionQuery(
  text: string,
  caretIndex: number
): ActiveMentionQuery | null {
  if (!text || caretIndex <= 0) return null;
  const clampedCaret = Math.min(caretIndex, text.length);
  const beforeCaret = text.slice(0, clampedCaret);
  const atIdx = beforeCaret.lastIndexOf("@");
  if (atIdx < 0) return null;

  if (atIdx > 0 && !/\s/.test(beforeCaret[atIdx - 1])) {
    return null;
  }

  const query = beforeCaret.slice(atIdx + 1);
  if (/[\r\n]/.test(query) || query.length > 48) {
    return null;
  }
  return {
    start: atIdx,
    end: clampedCaret,
    query,
  };
}

function normalizeSearchToken(raw: string): string {
  return (raw || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase();
}

export function filterMentionParticipants(
  participants: GroupMentionParticipant[],
  query: string
): GroupMentionParticipant[] {
  const mentionable = participants.filter(
    (p) => p && typeof p.display_name === "string" && p.can_mention !== false && !p.is_me
  );
  if (!query) return mentionable;
  const normQuery = normalizeSearchToken(query);
  const digitsQuery = query.replace(/\D+/g, "");
  return mentionable.filter((p) => {
    const hayName = normalizeSearchToken(p.display_name || "");
    const hayPerson = normalizeSearchToken(p.person_name || "");
    const hayPhone = (p.phone || "").replace(/\D+/g, "");
    const hayToken = (p.mention_token || "").toLowerCase();
    return (
      hayName.includes(normQuery) ||
      (hayPerson && hayPerson.includes(normQuery)) ||
      (digitsQuery.length > 0 && hayPhone.includes(digitsQuery)) ||
      hayToken.includes(normQuery)
    );
  });
}

function escapeRegExp(literal: string): string {
  return literal.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/**
 * Converte ocorrências visuais `@Nome do Participante` para `@<mention_token>` + `mentioned_jids`
 * exigidos pelo protocolo WhatsApp (`ContextInfo.MentionedJID`) no envio ao Gateway.
 */
export function compileGroupMentionsForSend(
  text: string,
  participants: GroupMentionParticipant[]
): { body: string; mentionedJids: string[] } {
  if (!text || participants.length === 0) {
    return { body: text, mentionedJids: [] };
  }

  const ordered = [...participants]
    .filter(
      (p) =>
        p &&
        p.can_mention !== false &&
        !p.is_me &&
        (p.display_name || "").trim() &&
        (p.mention_token || "").trim()
    )
    .sort((a, b) => (b.display_name || "").trim().length - (a.display_name || "").trim().length);

  if (ordered.length === 0) {
    return { body: text, mentionedJids: [] };
  }

  let compiled = text;
  const jidSet = new Set<string>();

  for (const p of ordered) {
    const escapedName = escapeRegExp((p.display_name || "").trim());
    const regex = new RegExp(`(^|[\\s([{"'])@${escapedName}(?=$|[\\s.,!?;:\\)\\]}"'])`, "gi");
    compiled = compiled.replace(regex, (_match, prefix: string) => {
      if ((p.jid || "").trim()) {
        jidSet.add(p.jid.trim());
      }
      return `${prefix}@${(p.mention_token || "").trim()}`;
    });
  }

  return {
    body: compiled,
    mentionedJids: Array.from(jidSet),
  };
}

function buildParticipantLookup(
  participants: GroupMentionParticipant[]
): Map<string, GroupMentionParticipant> {
  const map = new Map<string, GroupMentionParticipant>();
  for (const p of participants) {
    if (!p || typeof p.display_name !== "string") continue;
    const keys = [
      p.mention_token || "",
      p.lid_token || "",
      p.phone || "",
      (p.phone || "").replace(/\D+/g, ""),
      (p.jid || "").split("@")[0]?.split(":")[0] || "",
    ];
    for (const rawKey of keys) {
      const clean = rawKey.trim().toLowerCase();
      if (clean && !map.has(clean)) {
        map.set(clean, p);
      }
    }
  }
  return map;
}

/**
 * Converte tokens `@<digits/lid>` em chips legíveis `@Nome` com tooltip informativo (sem navegação).
 */
export function renderTextWithGroupMentions(
  text: string,
  participants: GroupMentionParticipant[],
  isOutbound: boolean
): React.ReactNode {
  if (!text) return text;
  if (participants.length === 0) return text;

  const lookup = buildParticipantLookup(participants);
  const regex = /(^|[\s([{"'])@([0-9]{6,22})(?=$|[\s.,!?;:)\]}"'])/g;
  const nodes: React.ReactNode[] = [];
  let lastIndex = 0;
  let match: RegExpExecArray | null = null;
  let chunkKey = 0;

  while ((match = regex.exec(text)) !== null) {
    const fullMatchStart = match.index;
    const prefix = match[1] || "";
    const token = match[2];
    const matched = lookup.get(token.toLowerCase());
    if (!matched) continue;

    if (fullMatchStart > lastIndex) {
      nodes.push(text.slice(lastIndex, fullMatchStart));
    }
    if (prefix) {
      nodes.push(prefix);
    }
    const tooltip = [matched.display_name, matched.phone].filter(Boolean).join(" · ");
    nodes.push(
      <span
        key={`mention-${chunkKey}`}
        title={tooltip}
        data-testid="group-mention-chip"
        className={cn(
          "inline font-semibold rounded px-1 py-0.5 cursor-default",
          isOutbound
            ? "bg-primary/15 dark:bg-primary/25 text-primary"
            : "bg-primary/15 text-primary"
        )}
      >
        @{matched.display_name}
      </span>
    );
    chunkKey += 1;
    lastIndex = fullMatchStart + match[0].length;
  }

  if (nodes.length === 0) {
    return text;
  }
  if (lastIndex < text.length) {
    nodes.push(text.slice(lastIndex));
  }
  return nodes;
}

export interface ChatMentionAutocompletePopoverProps {
  workspaceId?: string;
  participants: GroupMentionParticipant[];
  activeIndex: number;
  onSelect: (participant: GroupMentionParticipant) => void;
  onHoverIndex?: (index: number) => void;
}

export const ChatMentionAutocompletePopover: React.FC<ChatMentionAutocompletePopoverProps> = ({
  workspaceId,
  participants,
  activeIndex,
  onSelect,
  onHoverIndex,
}) => {
  if (participants.length === 0) return null;

  return (
    <div
      role="listbox"
      aria-label="Mencionar participante do grupo"
      data-testid="group-mention-popover"
      className="absolute left-0 right-0 bottom-full mb-1.5 z-40 max-h-56 overflow-y-auto rounded-lg border border-border bg-card shadow-lg divide-y divide-border/50"
    >
      {participants.map((p, idx) => {
        const isActive = idx === activeIndex;
        const secondary =
          p.person_name && p.person_name.trim() !== p.display_name.trim()
            ? p.person_name
            : p.phone;

        return (
          <button
            key={`${p.jid}-${p.mention_token}`}
            type="button"
            role="option"
            aria-selected={isActive}
            onMouseEnter={() => onHoverIndex?.(idx)}
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => onSelect(p)}
            className={cn(
              "w-full text-left px-3 py-2 flex items-center justify-between gap-2.5 text-xs transition-colors",
              isActive ? "bg-primary/10 text-foreground" : "hover:bg-muted/60 text-foreground"
            )}
          >
            <div className="flex items-center gap-2.5 min-w-0">
              <ContactAvatar
                workspaceId={workspaceId}
                name={p.display_name}
                seed={p.jid || p.mention_token}
                avatarTarget={p.phone || p.jid}
                size="sm"
              />
              <div className="min-w-0">
                <div className="font-semibold truncate">{p.display_name}</div>
                {secondary ? (
                  <div className="text-[11px] font-mono text-muted-foreground truncate">
                    {secondary}
                  </div>
                ) : null}
              </div>
            </div>
            {(p.is_super_admin || p.is_admin) && (
              <span className="text-[10px] font-medium px-1.5 py-0.5 rounded bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 shrink-0">
                {p.is_super_admin ? "Super Admin" : "Admin"}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
};

export interface ChatReplyComposerBannerProps {
  reply: QuotedReplyDraft;
  onCancel: () => void;
}

export const ChatReplyComposerBanner: React.FC<ChatReplyComposerBannerProps> = ({
  reply,
  onCancel,
}) => {
  return (
    <div
      role="status"
      aria-label="Respondendo mensagem"
      data-testid="chat-reply-banner"
      className="flex items-start justify-between gap-2 rounded-lg border border-border border-l-4 border-l-primary bg-muted/50 px-3 py-2"
    >
      <div className="min-w-0 flex-1">
        <div className="text-[11px] font-semibold text-primary truncate">
          {reply.senderName}
        </div>
        <div className="text-xs text-muted-foreground truncate">
          {reply.previewText}
        </div>
      </div>
      <button
        type="button"
        onClick={onCancel}
        data-testid="chat-reply-cancel-btn"
        title="Cancelar resposta (Esc)"
        aria-label="Cancelar resposta"
        className="p-1 rounded text-muted-foreground hover:bg-muted hover:text-foreground transition-colors shrink-0"
      >
        <IconX size={14} />
      </button>
    </div>
  );
};

export interface ChatBubbleQuotedCardProps {
  quotedSenderName?: string | null;
  quotedText?: string | null;
  isOutbound: boolean;
  onClick?: () => void;
}

export const ChatBubbleQuotedCard: React.FC<ChatBubbleQuotedCardProps> = ({
  quotedSenderName,
  quotedText,
  isOutbound,
  onClick,
}) => {
  const author = (quotedSenderName || "").trim() || "Mensagem respondida";
  const snippet = (quotedText || "").trim() || "[mensagem]";
  const sharedClass = cn(
    "w-full text-left rounded-lg border-l-4 px-2.5 py-1.5 text-[11px] transition-colors",
    isOutbound
      ? "bg-background/80 dark:bg-background/50 border-l-primary text-foreground"
      : "bg-muted/70 border-l-primary text-foreground",
    onClick &&
      (isOutbound
        ? "hover:bg-background cursor-pointer"
        : "hover:bg-muted cursor-pointer")
  );

  if (onClick) {
    return (
      <button
        type="button"
        onClick={onClick}
        data-testid="chat-bubble-quoted-card"
        title="Ir para a mensagem respondida"
        className={sharedClass}
      >
        <div className="font-semibold truncate">{author}</div>
        <div className="opacity-85 line-clamp-2 break-words">{snippet}</div>
      </button>
    );
  }

  return (
    <div data-testid="chat-bubble-quoted-card" className={sharedClass}>
      <div className="font-semibold truncate">{author}</div>
      <div className="opacity-85 line-clamp-2 break-words">{snippet}</div>
    </div>
  );
};

export interface ChatBubbleHoverMenuProps {
  onReply: () => void;
  onForward?: () => void;
  onDownload?: () => void;
  unregisteredContacts?: DetectedMessageContact[];
  onInsertContact?: (contact: DetectedMessageContact) => void;
  isOutbound: boolean;
}

export const ChatBubbleHoverMenu: React.FC<ChatBubbleHoverMenuProps> = ({
  onReply,
  onForward,
  onDownload,
  unregisteredContacts,
  onInsertContact,
  isOutbound,
}) => {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const handleOutside = (ev: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(ev.target as Node)) {
        setOpen(false);
      }
    };
    const handleKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", handleOutside);
    window.addEventListener("keydown", handleKey);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      window.removeEventListener("keydown", handleKey);
    };
  }, [open]);

  return (
    <div
      ref={rootRef}
      data-open={open ? "true" : "false"}
      className={cn(
        "absolute top-1.5 right-1.5 z-20 transition-opacity",
        open
          ? "opacity-100"
          : "opacity-0 group-hover/bubble:opacity-100 focus-within:opacity-100"
      )}
    >
      <button
        type="button"
        onClick={(e) => {
          e.stopPropagation();
          setOpen((prev) => !prev);
        }}
        data-testid="chat-bubble-menu-btn"
        aria-label="Opções da mensagem"
        aria-haspopup="menu"
        aria-expanded={open}
        title="Opções da mensagem"
        className={cn(
          "h-5 w-5 rounded-md flex items-center justify-center shadow-2xs transition-colors",
          isOutbound
            ? "bg-card/90 border border-primary/25 text-muted-foreground hover:text-foreground hover:bg-card"
            : "bg-card/90 border border-border/70 text-muted-foreground hover:text-foreground hover:bg-muted"
        )}
      >
        <IconChevronDown size={13} stroke={2.2} />
      </button>

      {open && (
        <div
          role="menu"
          className="absolute right-0 mt-1 min-w-[9.5rem] max-w-[15rem] w-max rounded-md border border-border bg-card text-foreground shadow-lg py-1 z-30"
        >
          <button
            type="button"
            role="menuitem"
            onClick={(e) => {
              e.stopPropagation();
              setOpen(false);
              onReply();
            }}
            data-testid="chat-bubble-reply-action"
            className="w-full px-3 py-1.5 text-left text-xs flex items-center gap-2 hover:bg-muted transition-colors"
          >
            <IconArrowBackUp size={14} className="text-primary shrink-0" />
            <span>Responder</span>
          </button>
          {onForward && (
            <button
              type="button"
              role="menuitem"
              onClick={(e) => {
                e.stopPropagation();
                setOpen(false);
                onForward();
              }}
              data-testid="chat-bubble-forward-action"
              className="w-full px-3 py-1.5 text-left text-xs flex items-center gap-2 hover:bg-muted transition-colors"
            >
              <IconArrowForwardUp size={14} className="text-primary shrink-0" />
              <span>Encaminhar</span>
            </button>
          )}
          {onDownload && (
            <button
              type="button"
              role="menuitem"
              onClick={(e) => {
                e.stopPropagation();
                setOpen(false);
                onDownload();
              }}
              data-testid="chat-bubble-download-action"
              className="w-full px-3 py-1.5 text-left text-xs flex items-center gap-2 hover:bg-muted transition-colors"
            >
              <IconDownload size={14} className="text-primary shrink-0" />
              <span>Baixar</span>
            </button>
          )}
          {unregisteredContacts &&
            unregisteredContacts.length > 0 &&
            onInsertContact &&
            unregisteredContacts.map((contact, idx) => (
              <button
                key={contact.phoneKey}
                type="button"
                role="menuitem"
                onClick={(e) => {
                  e.stopPropagation();
                  setOpen(false);
                  onInsertContact(contact);
                }}
                data-testid={
                  idx === 0
                    ? "chat-bubble-insert-contact-action"
                    : `chat-bubble-insert-contact-action-${contact.phoneKey}`
                }
                className="w-full px-3 py-1.5 text-left text-xs flex items-center gap-2 hover:bg-muted transition-colors"
              >
                <IconUserPlus size={14} className="text-primary shrink-0" />
                <span className="truncate">
                  {unregisteredContacts.length === 1
                    ? "Inserir contato"
                    : `Inserir: ${contact.extractedName || contact.formattedPhone}`}
                </span>
              </button>
            ))}
        </div>
      )}
    </div>
  );
};
