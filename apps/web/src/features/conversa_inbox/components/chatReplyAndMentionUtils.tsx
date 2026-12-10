import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  IconArrowBackUp,
  IconArrowForwardUp,
  IconCopy,
  IconDownload,
  IconFolders,
  IconHash,
  IconInfoCircle,
  IconStar,
  IconStarFilled,
  IconSticker,
  IconUserPlus,
  IconX,
} from "@tabler/icons-react";
import { ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { ChevronActionMenu } from "@/components/ui/chevron-action-menu";
import { ContactAvatar } from "@/components/ui/contact-avatar";
import { resolveChatMediaCaption } from "@/components/ui/chat-media-mosaic";
import { type DetectedMessageContact } from "@/features/conversa_inbox/components/chatContactCards";
import { ChatQuickReactionRow } from "@/features/conversa_inbox/components/ChatMessageReactions";
import { cn } from "@/lib/utils";

export interface GroupMentionParticipant {
  jid: string;
  contact_id?: string | null;
  mention_token: string;
  lid_token?: string | null;
  phone?: string | null;
  display_name: string;
  person_id?: string | null;
  person_name?: string | null;
  person_profile_name?: string | null;
  organization_person_id?: string | null;
  organization_person_name?: string | null;
  is_admin?: boolean;
  is_super_admin?: boolean;
  is_me?: boolean;
  can_mention?: boolean;
}

export interface SelectedGroupMention {
  label: string;
  jid: string;
  mention_token: string;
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

export function formatMessageCode(msg: {
  id: string;
  code?: string | null;
  status?: string | null;
}): string {
  const cleanCode = (msg.code || "").trim().toUpperCase();
  if (cleanCode) return cleanCode;
  if (msg.status === "pending" || msg.id.startsWith("opt-") || msg.id.startsWith("temp")) {
    return "";
  }
  const cleanHex = msg.id.replace(/[^a-zA-Z0-9]/g, "").slice(0, 6).toUpperCase();
  return cleanHex ? `MSG-${cleanHex}` : "";
}

export interface CopyableMessageParams {
  messageType?: string | null;
  body?: string | null;
  caption?: string | null;
  sharedCaption?: string | null;
  docCaption?: string | null;
  transcriptionStatus?: string | null;
  transcriptionText?: string | null;
}

export function resolveCopyableMessageText(params: CopyableMessageParams): string | null {
  if (params.sharedCaption !== undefined && params.sharedCaption !== null) {
    const cleanShared = params.sharedCaption.trim();
    return cleanShared || null;
  }

  const mtype = (params.messageType || "text").toLowerCase();
  if (mtype === "sticker") {
    return null;
  }
  if (mtype === "audio") {
    const cleanTx = (params.transcriptionText || "").trim();
    return params.transcriptionStatus === "completed" && cleanTx ? cleanTx : null;
  }
  if (mtype === "document") {
    const cleanDoc = (params.docCaption || params.caption || "").trim();
    return cleanDoc || null;
  }
  if (mtype === "image" || mtype === "video") {
    const resolved = resolveChatMediaCaption({
      body: params.body || "",
      caption: params.caption ?? null,
    });
    return resolved ? resolved.trim() : null;
  }
  const cleanBody = (params.body || "").trim();
  return cleanBody || null;
}

export async function copyTextToClipboard(text: string): Promise<boolean> {
  if (!text) return false;
  try {
    if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // fallback abaixo
  }
  if (typeof document === "undefined") return false;
  try {
    const textarea = document.createElement("textarea");
    textarea.value = text;
    textarea.setAttribute("readonly", "");
    textarea.style.position = "fixed";
    textarea.style.opacity = "0";
    document.body.appendChild(textarea);
    textarea.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(textarea);
    return ok;
  } catch {
    return false;
  }
}

export interface ChatBubbleCopyFeedbackState {
  id: string;
  label: string;
}

export function useChatBubbleCopyFeedback(durationMs = 2000) {
  const [copiedFeedback, setCopiedFeedback] = useState<ChatBubbleCopyFeedbackState | null>(
    null
  );
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
      }
    };
  }, []);

  const triggerFeedback = useCallback(
    async (msgId: string, textToCopy: string, label: string) => {
      const ok = await copyTextToClipboard(textToCopy);
      if (!ok) return;
      setCopiedFeedback({ id: msgId, label });
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
      }
      timerRef.current = window.setTimeout(() => {
        setCopiedFeedback((curr) => (curr?.id === msgId ? null : curr));
      }, durationMs);
    },
    [durationMs]
  );

  const copyMessageText = useCallback(
    (msgId: string, text: string) => {
      void triggerFeedback(msgId, text, "Copiada");
    },
    [triggerFeedback]
  );

  const copyMessageId = useCallback(
    (msgId: string, code: string) => {
      void triggerFeedback(msgId, code, "ID copiado");
    },
    [triggerFeedback]
  );

  const getFeedbackLabel = useCallback(
    (msgId: string): string | null => {
      return copiedFeedback?.id === msgId ? copiedFeedback.label : null;
    },
    [copiedFeedback]
  );

  return {
    copiedFeedback,
    copyMessageText,
    copyMessageId,
    getFeedbackLabel,
  };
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
    const hayProfile = normalizeSearchToken(p.person_profile_name || "");
    const hayPhone = (p.phone || "").replace(/\D+/g, "");
    const hayToken = (p.mention_token || "").toLowerCase();
    return (
      hayName.includes(normQuery) ||
      (hayPerson && hayPerson.includes(normQuery)) ||
      (hayProfile && hayProfile.includes(normQuery)) ||
      (digitsQuery.length > 0 && hayPhone.includes(digitsQuery)) ||
      hayToken.includes(normQuery)
    );
  });
}

function escapeRegExp(literal: string): string {
  return literal.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

export function pruneSelectedGroupMentions(
  text: string,
  selected: SelectedGroupMention[]
): SelectedGroupMention[] {
  if (!text || selected.length === 0) return [];
  const countsByLabel = new Map<string, number>();
  const totalMatchesByLabel = new Map<string, number>();
  const kept: SelectedGroupMention[] = [];

  for (const item of selected) {
    const cleanLabel = (item.label || "").trim();
    const norm = cleanLabel.toLowerCase();
    if (!norm || !item.mention_token?.trim()) continue;
    if (!totalMatchesByLabel.has(norm)) {
      const regex = new RegExp(
        `(^|[\\s([{"'])@${escapeRegExp(cleanLabel)}(?=$|[\\s.,!?;:\\)\\]}"'])`,
        "gi"
      );
      let count = 0;
      while (regex.exec(text) !== null) {
        count += 1;
      }
      totalMatchesByLabel.set(norm, count);
    }
    const maxAllowed = totalMatchesByLabel.get(norm) || 0;
    const used = countsByLabel.get(norm) || 0;
    if (used < maxAllowed) {
      countsByLabel.set(norm, used + 1);
      kept.push(item);
    }
  }
  return kept;
}

/**
 * Converte ocorrências visuais `@Nome do Participante` para `@<mention_token>` + `mentioned_jids`
 * exigidos pelo protocolo WhatsApp (`ContextInfo.MentionedJID`) no envio ao Gateway.
 * Quando `selectedMentions` é informado pelo composer, preserva exatamente o participante
 * selecionado mesmo em casos de empate de apelidos no grupo.
 */
export function compileGroupMentionsForSend(
  text: string,
  participants: GroupMentionParticipant[],
  selectedMentions?: SelectedGroupMention[]
): { body: string; mentionedJids: string[] } {
  const mentionableParticipants = participants.filter(
    (p) =>
      p &&
      p.can_mention !== false &&
      !p.is_me &&
      (p.display_name || "").trim() &&
      (p.mention_token || "").trim()
  );
  const validSelected = (selectedMentions || []).filter(
    (s) => s && (s.label || "").trim() && (s.mention_token || "").trim()
  );

  if (!text || (mentionableParticipants.length === 0 && validSelected.length === 0)) {
    return { body: text, mentionedJids: [] };
  }

  const selectedQueues = new Map<string, SelectedGroupMention[]>();
  for (const item of validSelected) {
    const key = item.label.trim().toLowerCase();
    const queue = selectedQueues.get(key) || [];
    queue.push(item);
    selectedQueues.set(key, queue);
  }

  const participantByLabel = new Map<string, GroupMentionParticipant>();
  for (const p of mentionableParticipants) {
    const key = (p.display_name || "").trim().toLowerCase();
    if (key && !participantByLabel.has(key)) {
      participantByLabel.set(key, p);
    }
  }

  const allLabelsMap = new Map<string, string>();
  for (const p of mentionableParticipants) {
    const lbl = (p.display_name || "").trim();
    const key = lbl.toLowerCase();
    if (lbl && !allLabelsMap.has(key)) {
      allLabelsMap.set(key, lbl);
    }
  }
  for (const s of validSelected) {
    const lbl = s.label.trim();
    const key = lbl.toLowerCase();
    if (lbl && !allLabelsMap.has(key)) {
      allLabelsMap.set(key, lbl);
    }
  }

  const orderedLabels = Array.from(allLabelsMap.values()).sort(
    (a, b) => b.length - a.length
  );
  if (orderedLabels.length === 0) {
    return { body: text, mentionedJids: [] };
  }

  const pattern = orderedLabels.map((lbl) => escapeRegExp(lbl)).join("|");
  const combinedRegex = new RegExp(
    `(^|[\\s([{"'])@(${pattern})(?=$|[\\s.,!?;:\\)\\]}"'])`,
    "gi"
  );

  const jidSet = new Set<string>();
  const compiled = text.replace(
    combinedRegex,
    (fullMatch: string, prefix: string, matchedLabel: string) => {
      const key = matchedLabel.trim().toLowerCase();
      const queue = selectedQueues.get(key);
      if (queue && queue.length > 0) {
        const chosen = queue.shift()!;
        if ((chosen.jid || "").trim()) {
          jidSet.add(chosen.jid.trim());
        }
        return `${prefix}@${chosen.mention_token.trim()}`;
      }
      const fallback = participantByLabel.get(key);
      if (fallback) {
        if ((fallback.jid || "").trim()) {
          jidSet.add(fallback.jid.trim());
        }
        return `${prefix}@${(fallback.mention_token || "").trim()}`;
      }
      return fullMatch;
    }
  );

  return {
    body: compiled,
    mentionedJids: Array.from(jidSet),
  };
}

export function buildParticipantLookup(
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

function matchParticipantByJidOrPhone(
  lookup: Map<string, GroupMentionParticipant>,
  jid?: string | null,
  phone?: string | null
): GroupMentionParticipant | undefined {
  const jidToken = (jid || "").split("@")[0]?.split(":")[0]?.trim().toLowerCase() || "";
  const phoneDigits = (phone || "").replace(/\D+/g, "");
  const phoneVariants = [phoneDigits];
  if (phoneDigits.length >= 10 && phoneDigits.length <= 11) {
    phoneVariants.push(`55${phoneDigits}`);
  } else if (phoneDigits.startsWith("55") && phoneDigits.length >= 12) {
    phoneVariants.push(phoneDigits.slice(2));
  }
  for (const key of [jidToken, ...phoneVariants]) {
    if (!key) continue;
    const matched = lookup.get(key);
    if (matched) return matched;
  }
  return undefined;
}

export function resolveGroupMessageSenderDisplayName(
  msg: {
    direction?: string;
    sender_jid?: string | null;
    sender_phone?: string | null;
    sender_name?: string | null;
  },
  participantLookup: Map<string, GroupMentionParticipant>
): string {
  const fallback =
    (msg.sender_name || "").trim() ||
    (msg.direction === "outbound" ? "Você" : "Participante");
  if (msg.direction === "outbound") {
    return fallback;
  }
  const matched = matchParticipantByJidOrPhone(
    participantLookup,
    msg.sender_jid,
    msg.sender_phone
  );
  if (matched && (matched.display_name || "").trim()) {
    return matched.display_name.trim();
  }
  return fallback;
}

export function resolveGroupQuotedSenderDisplayName(
  quotedParticipant: string | null | undefined,
  quotedSenderName: string | null | undefined,
  participantLookup: Map<string, GroupMentionParticipant>
): string | null | undefined {
  const cleanQuoted = (quotedParticipant || "").trim();
  if (!cleanQuoted || cleanQuoted === "self") {
    return quotedSenderName;
  }
  const matched = matchParticipantByJidOrPhone(participantLookup, cleanQuoted, null);
  if (matched && (matched.display_name || "").trim()) {
    return matched.display_name.trim();
  }
  return quotedSenderName;
}

export interface ClickableGroupSenderTarget {
  key: string;
  contactId: string | null;
  senderJid: string | null;
  senderPhone: string | null;
  displayName: string;
}

export function resolveClickableGroupSenderTarget(
  msg: {
    direction?: string;
    sender_jid?: string | null;
    sender_phone?: string | null;
    sender_name?: string | null;
  },
  participantLookup: Map<string, GroupMentionParticipant>,
  canStartDirectChat: boolean
): ClickableGroupSenderTarget | null {
  if (!canStartDirectChat || msg.direction === "outbound") {
    return null;
  }

  const rawJid = (msg.sender_jid || "").trim();
  const rawJidLow = rawJid.toLowerCase();
  const jidUserToken = (rawJid.split("@")[0]?.split(":")[0] || "").trim();
  const jidTokenLow = jidUserToken.toLowerCase();

  if (
    jidTokenLow === "operator" ||
    jidTokenLow === "system" ||
    jidTokenLow === "unknown"
  ) {
    return null;
  }

  const matched = matchParticipantByJidOrPhone(
    participantLookup,
    msg.sender_jid,
    msg.sender_phone
  );
  if (matched?.is_me) {
    return null;
  }

  const contactId = matched?.contact_id || null;
  const msgPhoneDigits = (msg.sender_phone || "").replace(/\D+/g, "");
  const matchedPhoneDigits = (matched?.phone || "").replace(/\D+/g, "");
  const jidDigits =
    !rawJidLow.endsWith("@lid") && !rawJidLow.endsWith("@g.us")
      ? jidUserToken.replace(/\D+/g, "")
      : "";
  const matchedJidLow = (matched?.jid || "").trim().toLowerCase();
  const matchedTokenDigits =
    matched && !matchedJidLow.endsWith("@lid") && !matchedJidLow.endsWith("@g.us")
      ? (matched.mention_token || "").replace(/\D+/g, "")
      : "";

  const resolvedPhone =
    msgPhoneDigits.length >= 8
      ? msgPhoneDigits
      : matchedPhoneDigits.length >= 8
        ? matchedPhoneDigits
        : jidDigits.length >= 8
          ? jidDigits
          : matchedTokenDigits.length >= 8
            ? matchedTokenDigits
            : null;

  if (!contactId && !resolvedPhone) {
    return null;
  }

  const displayName = resolveGroupMessageSenderDisplayName(msg, participantLookup);
  const senderJid = rawJid || matched?.jid || null;
  const key = contactId || resolvedPhone || senderJid || displayName;

  return {
    key,
    contactId,
    senderJid,
    senderPhone: resolvedPhone,
    displayName,
  };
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
    const personDiff =
      matched.person_name &&
      matched.person_name.trim() !== matched.display_name.trim()
        ? matched.person_name.trim()
        : null;
    const tooltip = [matched.display_name, personDiff, matched.phone]
      .filter(Boolean)
      .join(" · ");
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
        const personDiff =
          p.person_name && p.person_name.trim() !== p.display_name.trim()
            ? p.person_name.trim()
            : null;
        const secondary = [personDiff, p.phone].filter(Boolean).join(" · ");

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
    "w-full text-left rounded-lg border-l-4 px-2.5 py-1.5 text-[length:calc(var(--sf-chat-font-size,13px)*0.88)] transition-colors",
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
  onReply?: () => void;
  onCopyMessage?: () => void;
  onCopyMessageId?: () => void;
  onForward?: () => void;
  onDownload?: () => void;
  onOpenStorageStudio?: () => void;
  onShowMessageInfo?: () => void;
  onReactEmoji?: (emoji: string) => void;
  activeMyReaction?: string | null;
  onOpenReactionPicker?: () => void;
  onToggleStickerFavorite?: () => void;
  isStickerFavorite?: boolean;
  onSaveStickerToPack?: () => void;
  unregisteredContacts?: DetectedMessageContact[];
  onInsertContact?: (contact: DetectedMessageContact) => void;
  isOutbound: boolean;
  surface?: "default" | "media";
}

export const ChatBubbleHoverMenu: React.FC<ChatBubbleHoverMenuProps> = ({
  onReply,
  onCopyMessage,
  onCopyMessageId,
  onForward,
  onDownload,
  onOpenStorageStudio,
  onShowMessageInfo,
  onReactEmoji,
  activeMyReaction,
  onOpenReactionPicker,
  onToggleStickerFavorite,
  isStickerFavorite = false,
  onSaveStickerToPack,
  unregisteredContacts,
  onInsertContact,
  isOutbound,
  surface = "default",
}) => {
  const hasInsertContacts = Boolean(
    unregisteredContacts && unregisteredContacts.length > 0 && onInsertContact
  );
  if (
    !onReply &&
    !onCopyMessage &&
    !onCopyMessageId &&
    !onForward &&
    !onDownload &&
    !onOpenStorageStudio &&
    !onShowMessageInfo &&
    !onReactEmoji &&
    !onToggleStickerFavorite &&
    !onSaveStickerToPack &&
    !hasInsertContacts
  ) {
    return null;
  }

  return (
    <ChevronActionMenu
      align="right"
      side="bottom"
      hoverGroup="bubble"
      placement="corner"
      title="Opções da mensagem"
      surface={surface}
      tone={isOutbound ? "outbound" : "default"}
      triggerTestId="chat-bubble-menu-btn"
    >
      {onReactEmoji && (
        <ChatQuickReactionRow
          onSelectEmoji={onReactEmoji}
          onOpenMore={onOpenReactionPicker}
          activeMyEmoji={activeMyReaction}
        />
      )}
      {onReply && (
        <ActionMenuItem
          icon={<IconArrowBackUp size={14} className="text-primary" />}
          label="Responder"
          onClick={onReply}
          data-testid="chat-bubble-reply-action"
        />
      )}
      {onCopyMessage && (
        <ActionMenuItem
          icon={<IconCopy size={14} className="text-primary" />}
          label="Copiar mensagem"
          onClick={onCopyMessage}
          data-testid="chat-bubble-copy-action"
        />
      )}
      {onCopyMessageId && (
        <ActionMenuItem
          icon={<IconHash size={14} className="text-primary" />}
          label="Copiar ID"
          onClick={onCopyMessageId}
          data-testid="chat-bubble-copy-id-action"
        />
      )}
      {onToggleStickerFavorite && (
        <ActionMenuItem
          icon={
            isStickerFavorite ? (
              <IconStarFilled size={14} className="text-amber-500" />
            ) : (
              <IconStar size={14} className="text-primary" />
            )
          }
          label={isStickerFavorite ? "Remover favorita" : "Favoritar figurinha"}
          onClick={onToggleStickerFavorite}
          data-testid="chat-bubble-sticker-favorite-action"
        />
      )}
      {onSaveStickerToPack && (
        <ActionMenuItem
          icon={<IconSticker size={14} className="text-primary" />}
          label="Adicionar ao pacote"
          onClick={onSaveStickerToPack}
          data-testid="chat-bubble-sticker-save-pack-action"
        />
      )}
      {onForward && (
        <ActionMenuItem
          icon={<IconArrowForwardUp size={14} className="text-primary" />}
          label="Encaminhar"
          onClick={onForward}
          data-testid="chat-bubble-forward-action"
        />
      )}
      {onDownload && (
        <ActionMenuItem
          icon={<IconDownload size={14} className="text-primary" />}
          label="Baixar"
          onClick={onDownload}
          data-testid="chat-bubble-download-action"
        />
      )}
      {onOpenStorageStudio && (
        <ActionMenuItem
          icon={<IconFolders size={14} className="text-primary" />}
          label="Arquivos"
          onClick={onOpenStorageStudio}
          data-testid="chat-bubble-storage-action"
        />
      )}
      {onShowMessageInfo && (
        <ActionMenuItem
          icon={<IconInfoCircle size={14} className="text-primary" />}
          label="Dados"
          onClick={onShowMessageInfo}
          data-testid="chat-bubble-info-action"
        />
      )}
      {hasInsertContacts && (
        <>
          {(onReply ||
            onCopyMessage ||
            onCopyMessageId ||
            onForward ||
            onDownload ||
            onOpenStorageStudio ||
            onShowMessageInfo) && (
            <ActionMenuSeparator />
          )}
          {unregisteredContacts!.map((contact, idx) => (
            <ActionMenuItem
              key={contact.phoneKey}
              icon={<IconUserPlus size={14} className="text-primary" />}
              label={
                unregisteredContacts!.length === 1
                  ? "Inserir contato"
                  : `Inserir: ${contact.extractedName || contact.formattedPhone}`
              }
              onClick={() => onInsertContact!(contact)}
              data-testid={
                idx === 0
                  ? "chat-bubble-insert-contact-action"
                  : `chat-bubble-insert-contact-action-${contact.phoneKey}`
              }
            />
          ))}
        </>
      )}
    </ChevronActionMenu>
  );
};
