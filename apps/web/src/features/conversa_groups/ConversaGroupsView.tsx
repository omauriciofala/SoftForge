import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  IconAddressBook,
  IconBrandWhatsapp,
  IconCheck,
  IconChevronLeft,
  IconChevronUp,
  IconEdit,
  IconFilter,
  IconFolders,
  IconLayoutSidebarRightCollapse,
  IconLayoutSidebarRightExpand,
  IconLock,
  IconPhoto,
  IconPlus,
  IconRefresh,
  IconSearch,
  IconUsersGroup,
  IconX,
} from "@tabler/icons-react";
import {
  GroupParticipantPicker,
  normalizeBrWhatsAppDigits,
  type VerifiedGroupParticipant,
} from "./components/GroupParticipantPicker";
import {
  GroupContactDataModal,
  GroupQuickActionsPlusMenu,
  type GroupQuickSendActionItem,
} from "./components/GroupContactDataModal";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { ActionMenu, ActionMenuItem } from "@/components/ui/action-menu";
import { FichaAvatarHero } from "@/components/ui/avatar-lightbox-modal";
import { Button } from "@/components/ui/button";
import { ChatDocumentCard, isPdfDocument } from "@/components/ui/chat-document-card";
import { ChatMessageInfoModal } from "@/components/ui/chat-message-info-modal";
import {
  ChatMessageStatusTicks,
  computeGroupReceiptSummary,
  type GroupReceiptParticipantEntry,
  resolveAggregateAlbumStatus,
} from "@/components/ui/chat-message-status-ticks";
import {
  buildConversationGallery,
  ChatGalleryModal,
  ChatMediaLightbox,
  resolveChatDocumentMeta,
  type GalleryDocItem,
  type GalleryMediaItem,
} from "@/components/ui/chat-gallery-modal";
import { ChatPdfViewerModal } from "@/components/ui/chat-pdf-viewer-modal";
import {
  ChatImageMosaic,
  groupTimelineMessages,
  resolveChatMediaCaption,
} from "@/components/ui/chat-media-mosaic";
import { ClearableInput } from "@/components/ui/clearable-input";
import { ContactAvatar } from "@/components/ui/contact-avatar";
import {
  ContactPersonLinkIcon,
  getContactPersonAvatarRingClass,
} from "@/features/conversa_inbox/components/ContactPersonLinkIndicator";
import { EmptyState } from "@/components/ui/data-table-card";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { useRegisterShellDrawer } from "@/components/ui/shell-drawer-context";
import { Switch } from "@/components/ui/switch";
import { useIsMobile } from "@/core/mobile/useIsMobile";
import { useRouter } from "@/core/router";
import { useOptionalAuth } from "@/features/auth/AuthContext";
import { useMobileViewport } from "@/features/dashboard/MobileShell";
import {
  ChatConversationComposer,
  type ChatConversationComposerHandle,
} from "@/features/conversa_inbox/components/ChatConversationComposer";
import {
  buildMessageReplyPreviewText,
  buildParticipantLookup,
  ChatBubbleHoverMenu,
  ChatBubbleQuotedCard,
  type ClickableGroupSenderTarget,
  formatMessageCode,
  type GroupMentionParticipant,
  type QuotedReplyDraft,
  resolveClickableGroupSenderTarget,
  resolveCopyableMessageText,
  resolveGroupMessageSenderDisplayName,
  resolveGroupQuotedSenderDisplayName,
  useChatBubbleCopyFeedback,
} from "@/features/conversa_inbox/components/chatReplyAndMentionUtils";
import {
  buildForwardPayloadFromMessages,
  ForwardMessageModal,
  type ForwardablePayload,
} from "@/features/conversa_inbox/components/ForwardMessageModal";
import {
  ChatFormattedBody,
  type ChatBodyContactCardsConfig,
} from "@/features/conversa_inbox/components/ChatFormattedBody";
import { useChatFontSize } from "@/features/conversa_inbox/chatAccessibility";
import { ChatInsertContactModal } from "@/features/conversa_inbox/components/ChatInsertContactModal";
import {
  type DetectedMessageContact,
  extractMessageContacts,
  openOrCreateThreadForResolvedContact,
  type ResolvedMessageContact,
  resolveContactInDirectory,
  useChatContactDirectory,
} from "@/features/conversa_inbox/components/chatContactCards";
import {
  buildFirstMessageIdByDayMap,
  ChatBubbleTimestamp,
  ChatDateDivider,
  getMessageLocalDayKey,
} from "@/features/conversa_inbox/components/ChatDateDivider";
import {
  ChatAudioPlayer,
  type ChatAudioPlaybackHandle,
} from "@/features/conversa_inbox/components/ChatAudioPlayer";
import {
  buildFriendlyMediaFilename,
  ChatLastMessagePreview,
  downloadChatMediaFile,
  matchesLastMessageSearch,
} from "@/features/conversa_inbox/components/chatMediaPresentation";
import { ChatEmojiStickerPopover } from "@/features/conversa_inbox/components/ChatEmojiStickerPopover";
import {
  ChatMessageReactionsBar,
  countMessageReactions,
  normalizeMessageReactions,
} from "@/features/conversa_inbox/components/ChatMessageReactions";
import {
  ChatStickerSaveToPackModal,
  type ChatStickerSaveToPackTarget,
} from "@/features/conversa_inbox/components/ChatStickerSaveToPackModal";
import {
  conversaStickersKeys,
  reactToGroupMessage,
  setStickerFavorite,
} from "@/features/conversa_inbox/conversaStickersApi";
import { useExclusiveMediaPlayback } from "@/features/conversa_inbox/components/exclusiveMediaPlayback";
import {
  getChatBubbleSurfaceClass,
  getChatStorageChipClass,
} from "@/features/conversa_inbox/components/chatBubbleStyles";
import { AttachmentModal } from "@/features/storage/AttachmentModal";
import { type StoredFileItem, withAuthMediaUrl } from "@/features/storage/types";
import {
  CONVERSA_FAVORITES_CHANGED_EVENT,
  type ConversaFavoriteFolder,
  conversaFavoritesApi,
  conversaFavoritesKeys,
  notifyConversaFavoritesChanged,
  useOptionalQueryClient,
} from "@/features/conversa_favorites/conversaFavoritesApi";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { cn } from "@/lib/utils";
import { GROUP_POLL_TAIL_LIMIT, mergeGroupMessagesTail } from "./groupMessagesTail";

// customShellLayout: true (definido em ./meta.ts)
export { FEATURE_META } from "./meta";

const MESSAGE_WINDOW_STEP = 80;

interface ConversaGroupItem {
  id: string;
  workspace_id: string;
  group_jid: string;
  instance_name: string;
  subject: string;
  slug?: string;
  description?: string | null;
  participant_count: number;
  is_monitored: boolean;
  is_announce?: boolean;
  me_is_admin?: boolean;
  is_participant?: boolean;
  can_send_messages?: boolean;
  send_restriction_reason?: "admins_only" | "not_participant" | null;
  unread_count: number;
  last_message_at?: string | null;
  last_message_preview?: string | null;
  last_message_direction?: "inbound" | "outbound" | string | null;
  last_message_status?: string | null;
  favorite_folder_id?: string | null;
  favorite_folder_name?: string | null;
  favorite_folder_slug?: string | null;
}

type GroupSendRestrictionReason = "admins_only" | "not_participant" | null;

function resolveGroupSendPermission(group: ConversaGroupItem | null): {
  canSend: boolean;
  reason: GroupSendRestrictionReason;
  isParticipant: boolean;
} {
  if (!group) {
    return { canSend: true, reason: null, isParticipant: true };
  }
  const isParticipant = group.is_participant !== false;
  if (!isParticipant || group.send_restriction_reason === "not_participant") {
    return { canSend: false, reason: "not_participant", isParticipant: false };
  }
  if (
    group.can_send_messages === false ||
    group.send_restriction_reason === "admins_only" ||
    (group.is_announce === true && group.me_is_admin !== true)
  ) {
    return { canSend: false, reason: "admins_only", isParticipant: true };
  }
  return { canSend: true, reason: null, isParticipant: true };
}

function matchesGroupRef(
  group: Pick<ConversaGroupItem, "id" | "group_jid" | "slug">,
  ref: string | null | undefined
): boolean {
  const clean = ref?.trim();
  if (!clean) return false;
  const cleanLower = clean.toLowerCase();
  return (
    group.id === clean ||
    group.group_jid === clean ||
    Boolean(group.slug && group.slug.toLowerCase() === cleanLower)
  );
}

interface ConversaGroupMessageItem {
  id: string;
  code?: string | null;
  group_id: string;
  sender_jid: string;
  sender_name: string;
  sender_phone?: string | null;
  direction: "inbound" | "outbound";
  message_type: string;
  body: string;
  caption?: string | null;
  album_id?: string | null;
  media_url?: string | null;
  media_mime_type?: string | null;
  media_filename?: string | null;
  media_thumbnail_url?: string | null;
  media_page_count?: number | null;
  media_file_size_bytes?: number | null;
  stored_file_id?: string | null;
  stored_file_code?: string | null;
  media_deleted?: boolean;
  quoted_message_id?: string | null;
  quoted_participant?: string | null;
  quoted_sender_name?: string | null;
  quoted_text?: string | null;
  external_id?: string | null;
  status?: string;
  delivered_at?: string | null;
  read_at?: string | null;
  played_at?: string | null;
  receipts_json?: Record<string, GroupReceiptParticipantEntry> | null;
  reactions_json?: Record<string, unknown> | null;
  metadata_json?: Record<string, unknown> | null;
  transcription_text?: string | null;
  transcription_status?: string | null;
  transcription_provider?: string | null;
  transcription_model?: string | null;
  transcription_error?: string | null;
  transcribed_at?: string | null;
  created_at: string;
}

type GroupStatusTabFilter = "open" | "unread";

function formatShortTime(iso?: string | null): string {
  if (!iso) return "";
  try {
    const dt = new Date(iso);
    const now = new Date();
    const sameDay =
      dt.getFullYear() === now.getFullYear() &&
      dt.getMonth() === now.getMonth() &&
      dt.getDate() === now.getDate();
    if (sameDay) {
      return dt.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
    }
    return dt.toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" });
  } catch {
    return "";
  }
}

function buildGroupsSignature(items: ConversaGroupItem[]): string {
  if (items.length === 0) return "0";
  return items
    .map(
      (g) =>
        `${g.id}:${g.unread_count}:${g.last_message_at || ""}:${g.last_message_preview || ""}:${g.last_message_direction || ""}:${g.last_message_status || ""}:${g.subject}:${g.participant_count}:${g.is_monitored ? 1 : 0}:${g.is_announce ? 1 : 0}:${g.me_is_admin ? 1 : 0}:${g.is_participant === false ? 0 : 1}:${g.can_send_messages === false ? 0 : 1}:${g.send_restriction_reason || ""}:${g.favorite_folder_id || ""}`
    )
    .join("|");
}

function buildGroupMessagesSignature(items: ConversaGroupMessageItem[]): string {
  if (items.length === 0) return "0";
  const first = items[0];
  const last = items[items.length - 1];
  const transcribedCount = items.filter(
    (m) => Boolean(m.transcription_status && m.transcription_status !== "none")
  ).length;
  const receiptsTotal = items.reduce(
    (acc, m) => acc + Object.keys(m.receipts_json || {}).length,
    0
  );
  const reactionsTotal = items.reduce(
    (acc, m) => acc + countMessageReactions(m.reactions_json),
    0
  );
  const statusDigest = items.reduce(
    (acc, m) => {
      if (m.status === "delivered") acc.d += 1;
      else if (m.status === "read") acc.r += 1;
      else if (m.status === "played") acc.p += 1;
      else if (m.status === "failed") acc.f += 1;
      return acc;
    },
    { d: 0, r: 0, p: 0, f: 0 }
  );
  const tail = items
    .slice(-20)
    .map(
      (m) =>
        `${m.id}:${m.code || ""}:${m.status || "sent"}:${m.delivered_at || ""}:${m.read_at || ""}:${m.played_at || ""}:${Object.keys(m.receipts_json || {}).length}:${countMessageReactions(m.reactions_json)}:${JSON.stringify(m.reactions_json || {})}:${m.media_deleted ? 1 : 0}:${m.stored_file_code || ""}:${m.media_url || ""}:${m.media_thumbnail_url || ""}:${m.media_page_count ?? ""}:${m.quoted_message_id || ""}:${m.body.slice(0, 64)}:${Object.keys(m.metadata_json || {}).length}:${m.transcription_status || ""}:${(m.transcription_text || "").slice(0, 32)}`
    )
    .join(",");
  return `${items.length}|${transcribedCount}|${receiptsTotal}|${reactionsTotal}|${statusDigest.d}:${statusDigest.r}:${statusDigest.p}:${statusDigest.f}|${first.id}|${last.id}|${tail}`;
}

interface GroupListItemsProps {
  workspaceId: string;
  loadingGroups: boolean;
  groups: ConversaGroupItem[];
  selectedGroupId: string | null;
  onSelectGroup: (groupId: string) => void;
  favoriteMode?: boolean;
  canAddFavoriteItem?: boolean;
  onOpenAddFavoriteItem?: () => void;
}

const GroupListItems: React.FC<GroupListItemsProps> = React.memo(
  ({
    workspaceId,
    loadingGroups,
    groups,
    selectedGroupId,
    onSelectGroup,
    favoriteMode = false,
    canAddFavoriteItem = false,
    onOpenAddFavoriteItem,
  }) => {
    if (loadingGroups && groups.length === 0) {
      return (
        <div className="p-6 text-center text-xs text-muted-foreground">
          Carregando grupos...
        </div>
      );
    }
    if (groups.length === 0) {
      return (
        <div className="p-6">
          {favoriteMode ? (
            <EmptyState
              icon={<IconUsersGroup className="h-5 w-5" />}
              title="Nenhum grupo nesta pasta"
              description="Adicione grupos do WhatsApp para acompanhar mensagens rapidamente."
              action={
                canAddFavoriteItem && onOpenAddFavoriteItem ? (
                  <Button
                    type="button"
                    size="sm"
                    onClick={onOpenAddFavoriteItem}
                    data-testid="conversa-favorites-empty-add-group-btn"
                  >
                    <IconPlus size={14} className="mr-1" />
                    Adicionar
                  </Button>
                ) : undefined
              }
            />
          ) : (
            <EmptyState
              icon={<IconUsersGroup className="h-5 w-5" />}
              title="Nenhum grupo encontrado"
              description="Ajuste o filtro acima ou sincronize sua instância de WhatsApp."
            />
          )}
        </div>
      );
    }

    return (
      <>
        {groups.map((g) => {
          const isSelected = g.id === selectedGroupId;
          return (
            <button
              key={g.id}
              type="button"
              onClick={() => onSelectGroup(g.id)}
              className={cn(
                "w-full text-left px-3 py-2.5 transition-colors flex items-start gap-2.5",
                isSelected
                  ? "bg-primary/10 border-l-2 border-l-primary"
                  : "hover:bg-muted/50"
              )}
            >
              <div className="relative shrink-0 mt-0.5">
                <ContactAvatar
                  workspaceId={workspaceId}
                  name={g.subject}
                  seed={g.group_jid}
                  avatarTarget={g.group_jid}
                  size="md"
                  shape="rounded"
                  isSelected={isSelected}
                />
                <div className="absolute -bottom-1 -right-1 h-4 w-4 rounded-md bg-card border border-border flex items-center justify-center shadow-2xs">
                  <IconBrandWhatsapp className="h-3 w-3 text-emerald-600" />
                </div>
              </div>

              <div className="min-w-0 flex-1">
                <div className="flex items-center justify-between gap-1.5">
                  <span
                    className={cn(
                      "text-[13px] truncate",
                      isSelected || g.unread_count > 0
                        ? "font-semibold text-foreground"
                        : "font-medium text-foreground/90"
                    )}
                  >
                    {g.subject}
                  </span>
                  <span className="text-[10px] font-mono text-muted-foreground shrink-0">
                    {formatShortTime(g.last_message_at)}
                  </span>
                </div>

                <p
                  className={cn(
                    "text-xs truncate mt-0.5 flex items-center gap-1 min-w-0",
                    g.unread_count > 0
                      ? "text-foreground font-medium"
                      : "text-muted-foreground"
                  )}
                >
                  {g.last_message_direction === "outbound" && g.last_message_status && (
                    <ChatMessageStatusTicks
                      status={g.last_message_status}
                      size="xs"
                    />
                  )}
                  <span className="truncate min-w-0">
                    <ChatLastMessagePreview
                      preview={g.last_message_preview}
                      fallback={g.group_jid}
                    />
                  </span>
                </p>

                <div className="flex items-center justify-between gap-2 mt-1 text-[10px]">
                  <div className="flex items-center gap-1.5 text-muted-foreground truncate">
                    <span>{g.participant_count} membros</span>
                    <span>·</span>
                    <span className="truncate">{g.instance_name}</span>
                    {!g.is_monitored && (
                      <>
                        <span>·</span>
                        <span className="text-amber-600 dark:text-amber-400 font-medium">
                          Arquivado
                        </span>
                      </>
                    )}
                  </div>

                  {g.unread_count > 0 && (
                    <span className="font-mono font-bold text-primary shrink-0">
                      {g.unread_count} nova(s)
                    </span>
                  )}
                </div>
              </div>
            </button>
          );
        })}
      </>
    );
  }
);
GroupListItems.displayName = "GroupListItems";

interface GroupMessageTimelineProps {
  loadingMessages: boolean;
  totalCount: number;
  hiddenCount: number;
  allMessages: ConversaGroupMessageItem[];
  visibleMessages: ConversaGroupMessageItem[];
  participants: GroupMentionParticipant[];
  groupParticipantCount: number;
  highlightedMsgId: string | null;
  mediaIndexByMessageId: Map<string, number>;
  groupSubject?: string | null;
  contactCards?: ChatBodyContactCardsConfig;
  onLoadOlderMessages: () => void;
  onOpenLightbox: (index: number) => void;
  onOpenStoredFileStudio: (fileCodeOrId: string) => void;
  onOpenPdfViewer: (msg: ConversaGroupMessageItem) => void;
  onShowMessageInfo: (msg: ConversaGroupMessageItem) => void;
  onReplyMessage: (msg: ConversaGroupMessageItem) => void;
  onForwardMessage: (msgs: ConversaGroupMessageItem[]) => void;
  onJumpToMessage: (messageId: string) => void;
  transcribingIds: Record<string, boolean>;
  transcriptionErrorsById: Record<string, string>;
  onTranscribeMessage: (messageId: string, force?: boolean) => void;
  onConfigureProviders: () => void;
  canStartDirectChat: boolean;
  canSendMessages: boolean;
  canReactMessages: boolean;
  openingDirectChatKey: string | null;
  onOpenSenderDirectChat: (target: ClickableGroupSenderTarget) => void;
  canMutateStickersAndReactions: boolean;
  favoriteStickerIds: Set<string>;
  onReactMessage: (msg: ConversaGroupMessageItem, emoji: string) => void;
  onOpenReactionPicker: (msg: ConversaGroupMessageItem) => void;
  onToggleStickerFavorite: (storedFileId: string, nextFavorite: boolean) => void;
  onSaveStickerToPack: (msg: ConversaGroupMessageItem) => void;
}

const GroupMessageTimeline: React.FC<GroupMessageTimelineProps> = React.memo(
  ({
    loadingMessages,
    totalCount,
    hiddenCount,
    allMessages,
    visibleMessages,
    participants,
    groupParticipantCount,
    highlightedMsgId,
    mediaIndexByMessageId,
    groupSubject,
    contactCards,
    onLoadOlderMessages,
    onOpenLightbox,
    onOpenStoredFileStudio,
    onOpenPdfViewer,
    onShowMessageInfo,
    onReplyMessage,
    onForwardMessage,
    onJumpToMessage,
    transcribingIds,
    transcriptionErrorsById,
    onTranscribeMessage,
    onConfigureProviders,
    canStartDirectChat,
    canSendMessages,
    canReactMessages,
    openingDirectChatKey,
    onOpenSenderDirectChat,
    canMutateStickersAndReactions,
    favoriteStickerIds,
    onReactMessage,
    onOpenReactionPicker,
    onToggleStickerFavorite,
    onSaveStickerToPack,
  }) => {
    const audioHandlesRef = useRef<Map<string, ChatAudioPlaybackHandle>>(new Map());
    const { copyMessageText, copyMessageId, getFeedbackLabel } = useChatBubbleCopyFeedback();
    const registerAudioHandle = useCallback(
      (msgId: string, handle: ChatAudioPlaybackHandle | null) => {
        if (handle) {
          audioHandlesRef.current.set(msgId, handle);
        } else {
          audioHandlesRef.current.delete(msgId);
        }
      },
      []
    );

    const nextAutoPlayAudioById = useMemo(() => {
      const map = new Map<string, string>();
      for (let i = 0; i < visibleMessages.length - 1; i += 1) {
        const curr = visibleMessages[i];
        const next = visibleMessages[i + 1];
        const currAuthor = (curr.sender_jid || curr.sender_name || "").trim();
        const nextAuthor = (next.sender_jid || next.sender_name || "").trim();
        if (
          curr.message_type === "audio" &&
          curr.media_url &&
          !curr.media_deleted &&
          next.message_type === "audio" &&
          next.media_url &&
          !next.media_deleted &&
          curr.direction === next.direction &&
          currAuthor === nextAuthor
        ) {
          map.set(curr.id, next.id);
        }
      }
      return map;
    }, [visibleMessages]);

    const msgIdByRef = useMemo(() => {
      const map = new Map<string, string>();
      for (const item of allMessages) {
        map.set(item.id, item.id);
        if (item.external_id) {
          map.set(item.external_id, item.id);
        }
      }
      return map;
    }, [allMessages]);

    const firstMsgIdByDay = useMemo(
      () => buildFirstMessageIdByDayMap(allMessages),
      [allMessages]
    );

    const participantLookup = useMemo(
      () => buildParticipantLookup(participants),
      [participants]
    );

    if (loadingMessages && totalCount === 0) {
      return (
        <div className="text-center text-xs text-muted-foreground py-12">
          Carregando mensagens do grupo...
        </div>
      );
    }
    if (totalCount === 0) {
      return (
        <div className="text-center text-xs text-muted-foreground py-12">
          Nenhuma mensagem registrada neste grupo ainda.
        </div>
      );
    }

    return (
      <>
        {hiddenCount > 0 && (
          <div className="flex justify-center pb-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={onLoadOlderMessages}
              className="h-7 px-3 text-[11px] gap-1.5 rounded-full bg-card shadow-2xs"
            >
              <IconChevronUp size={13} />
              <span>
                Carregar mensagens anteriores (+
                {Math.min(MESSAGE_WINDOW_STEP, hiddenCount)} de {hiddenCount} restantes)
              </span>
            </Button>
          </div>
        )}

        {groupTimelineMessages(visibleMessages, getMessageLocalDayKey).map((entry) => {
          if (entry.kind === "image_album") {
            const primary = entry.primaryMessage;
            const isOutbound = primary.direction === "outbound";
            const isAlbumHighlighted = entry.messages.some(
              (child) => child.id === highlightedMsgId
            );
            const studioChildren = entry.messages.filter(
              (child) => child.stored_file_id && !child.media_deleted
            );
            const albumDirectTarget = resolveClickableGroupSenderTarget(
              primary,
              participantLookup,
              canStartDirectChat
            );
            const albumUnregisteredContacts =
              contactCards && entry.sharedCaption
                ? extractMessageContacts(entry.sharedCaption).filter(
                    (c) => !resolveContactInDirectory(c, contactCards.directory).existsInBase
                  )
                : [];
            const albumCode = formatMessageCode(primary);
            const albumCodesList = entry.messages.map(formatMessageCode).filter(Boolean);
            const albumCodeTitle =
              albumCodesList.length > 1
                ? `Copiar ID ${albumCode} (álbum: ${albumCodesList.join(", ")})`
                : albumCode
                  ? `Copiar ID ${albumCode}`
                  : undefined;
            const albumCopyText = resolveCopyableMessageText({
              messageType: "image",
              sharedCaption: entry.sharedCaption,
            });

            return (
              <React.Fragment key={primary.id}>
                {entry.showDateDivider && <ChatDateDivider isoDate={primary.created_at} />}
                <div
                  id={`chat-msg-${primary.id}`}
                  className={cn(
                    "flex rounded-2xl transition-all duration-300",
                    isOutbound ? "justify-end" : "justify-start",
                    isAlbumHighlighted && "ring-2 ring-primary bg-primary/10 p-1.5 -m-1.5"
                  )}
                >
                  {entry.messages.slice(1).map((child) => (
                    <span key={child.id} id={`chat-msg-${child.id}`} className="sr-only" aria-hidden="true" />
                  ))}
                  <div
                    className={cn(
                      "group/bubble relative max-w-[82%] lg:max-w-[68%] rounded-2xl px-4 py-2.5 text-xs space-y-1.5 shadow-2xs",
                      getChatBubbleSurfaceClass(isOutbound)
                    )}
                  >
                    <ChatBubbleHoverMenu
                      onReply={canSendMessages ? () => onReplyMessage(primary) : undefined}
                      onCopyMessage={
                        albumCopyText
                          ? () => copyMessageText(primary.id, albumCopyText)
                          : undefined
                      }
                      onCopyMessageId={
                        albumCode ? () => copyMessageId(primary.id, albumCode) : undefined
                      }
                      onForward={
                        entry.messages.some((c) => !c.media_deleted)
                          ? () => onForwardMessage(entry.messages.filter((c) => !c.media_deleted))
                          : undefined
                      }
                      onOpenStorageStudio={
                        studioChildren.length > 0
                          ? () =>
                              onOpenStoredFileStudio(
                                studioChildren[0].stored_file_code ||
                                  studioChildren[0].stored_file_id!
                              )
                          : undefined
                      }
                      onShowMessageInfo={
                        isOutbound ? () => onShowMessageInfo(entry.lastMessage) : undefined
                      }
                      unregisteredContacts={albumUnregisteredContacts}
                      onInsertContact={contactCards?.onInsertContact}
                      isOutbound={isOutbound}
                      surface={!primary.media_deleted ? "media" : "default"}
                    />
                    <div className="font-semibold text-[11px] opacity-85 pr-5">
                      {albumDirectTarget ? (
                        <button
                          type="button"
                          disabled={openingDirectChatKey !== null}
                          onClick={() => onOpenSenderDirectChat(albumDirectTarget)}
                          title={`Conversar com ${albumDirectTarget.displayName}`}
                          className="inline-flex items-center gap-1 text-left font-semibold hover:underline focus-visible:outline-none focus-visible:underline cursor-pointer disabled:opacity-60 disabled:cursor-wait"
                        >
                          <span>{albumDirectTarget.displayName}</span>
                        </button>
                      ) : (
                        resolveGroupMessageSenderDisplayName(primary, participantLookup)
                      )}
                    </div>
                    {(primary.quoted_message_id || primary.quoted_text) && (
                      <ChatBubbleQuotedCard
                        quotedSenderName={resolveGroupQuotedSenderDisplayName(
                          primary.quoted_participant,
                          primary.quoted_sender_name,
                          participantLookup
                        )}
                        quotedText={primary.quoted_text}
                        isOutbound={isOutbound}
                        onClick={
                          primary.quoted_message_id && msgIdByRef.get(primary.quoted_message_id)
                            ? () =>
                                onJumpToMessage(
                                  msgIdByRef.get(primary.quoted_message_id!)!
                                )
                            : undefined
                        }
                      />
                    )}
                    <ChatImageMosaic
                      items={entry.messages.map((child, childIdx) => ({
                        id: child.id,
                        mediaUrl: child.media_url!,
                        alt:
                          entry.sharedCaption ||
                          child.media_filename ||
                          `Imagem ${childIdx + 1} do álbum`,
                        storedFileCode: child.stored_file_code,
                      }))}
                      onSelectMessage={(clickedMsgId) => {
                        const targetMsg = entry.messages.find((x) => x.id === clickedMsgId);
                        const lbIdx = mediaIndexByMessageId.get(clickedMsgId);
                        if (typeof lbIdx === "number") {
                          onOpenLightbox(lbIdx);
                        } else if (targetMsg?.media_url) {
                          window.open(
                            withAuthMediaUrl(targetMsg.media_url),
                            "_blank",
                            "noopener,noreferrer"
                          );
                        }
                      }}
                    />
                    {studioChildren.length > 0 && (
                      <div className="flex flex-wrap justify-end gap-1 pt-0.5">
                        {studioChildren.map((child) => (
                          <button
                            key={child.id}
                            type="button"
                            onClick={() =>
                              onOpenStoredFileStudio(
                                child.stored_file_code || child.stored_file_id!
                              )
                            }
                            className={cn(
                              "inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-mono transition-colors",
                              getChatStorageChipClass(isOutbound)
                            )}
                            title="Abrir no Estúdio de Arquivos (ARQ-XXXX, Link Externo, Pastas, Pessoas)"
                          >
                            <IconFolders size={11} />
                            <span>{child.stored_file_code || "Arquivos"}</span>
                          </button>
                        ))}
                      </div>
                    )}
                    {entry.sharedCaption && (
                      <ChatFormattedBody
                        text={entry.sharedCaption}
                        isOutbound={isOutbound}
                        participants={participants}
                        contactCards={contactCards}
                      />
                    )}
                    <ChatBubbleTimestamp
                      isoDate={entry.lastMessage.created_at}
                      firstDayMessageId={firstMsgIdByDay.get(
                        getMessageLocalDayKey(entry.lastMessage.created_at)
                      )}
                      onJumpToFirstOfDay={onJumpToMessage}
                      direction={primary.direction}
                      status={
                        isOutbound
                          ? resolveAggregateAlbumStatus(
                              entry.messages.map((c) => c.status || "sent")
                            )
                          : entry.lastMessage.status
                      }
                      deliveredAt={entry.lastMessage.delivered_at}
                      readAt={entry.lastMessage.read_at}
                      playedAt={entry.lastMessage.played_at}
                      groupReceiptSummary={
                        isOutbound
                          ? computeGroupReceiptSummary(
                              entry.lastMessage.receipts_json,
                              groupParticipantCount
                            )
                          : undefined
                      }
                      onClickStatus={
                        isOutbound ? () => onShowMessageInfo(entry.lastMessage) : undefined
                      }
                      messageCode={albumCode || null}
                      messageCodeTitle={albumCodeTitle}
                      onCopyMessageCode={
                        albumCode ? () => copyMessageId(primary.id, albumCode) : undefined
                      }
                      copiedFeedbackLabel={getFeedbackLabel(primary.id)}
                    />
                  </div>
                </div>
              </React.Fragment>
            );
          }

          const m = entry.message;
          const isOutbound = m.direction === "outbound";
          const isDoc = m.message_type === "document";
          const isSticker =
            m.message_type === "sticker" && Boolean(m.media_url) && !m.media_deleted;
          const docMeta = isDoc
            ? resolveChatDocumentMeta(
                m.body,
                m.media_url,
                m.media_mime_type,
                m.media_filename,
                m.caption
              )
            : null;
          const singleMediaCaption = !isDoc
            ? m.message_type === "text" || m.message_type === "template"
              ? (m.body || "").trim()
              : resolveChatMediaCaption(m)
            : null;
          const shouldRenderBodyText = isDoc
            ? Boolean(docMeta?.caption)
            : m.message_type === "sticker"
              ? false
              : Boolean(singleMediaCaption);
          const bodyTextForContacts = shouldRenderBodyText
            ? ((isDoc ? docMeta?.caption : singleMediaCaption) || "")
            : "";
          const msgUnregisteredContacts =
            contactCards && bodyTextForContacts
              ? extractMessageContacts(bodyTextForContacts).filter(
                  (c) => !resolveContactInDirectory(c, contactCards.directory).existsInBase
                )
              : [];

          const hasTopVisualMedia =
            !m.media_deleted &&
            ((m.message_type === "image" && Boolean(m.media_url)) ||
              (isDoc &&
                Boolean(docMeta) &&
                isPdfDocument(docMeta?.ext, m.media_mime_type) &&
                Boolean(m.media_thumbnail_url)));
          const canReactThisMessage =
            canMutateStickersAndReactions &&
            canReactMessages &&
            Boolean(m.external_id && !m.external_id.startsWith("grp_"));
          const myReactionEmoji =
            normalizeMessageReactions(m.reactions_json).find((r) => r.isFromMe)?.emoji || null;
          const isStickerFav = Boolean(
            m.stored_file_id && favoriteStickerIds.has(m.stored_file_id)
          );
          const msgCode = formatMessageCode(m);
          const msgCopyText = resolveCopyableMessageText({
            messageType: m.message_type,
            body: m.body,
            caption: singleMediaCaption,
            docCaption: docMeta?.caption,
            transcriptionStatus: m.transcription_status,
            transcriptionText: m.transcription_text,
          });

          return (
            <React.Fragment key={m.id}>
              {entry.showDateDivider && <ChatDateDivider isoDate={m.created_at} />}
              <div
                id={`chat-msg-${m.id}`}
                className={cn(
                  "flex rounded-2xl transition-all duration-300",
                  isOutbound ? "justify-end" : "justify-start",
                  highlightedMsgId === m.id &&
                    "ring-2 ring-primary bg-primary/10 p-1.5 -m-1.5"
                )}
              >
              <div className={cn("flex flex-col max-w-[82%] lg:max-w-[68%]", isOutbound ? "items-end" : "items-start")}>
              <div
                className={cn(
                  "group/bubble relative w-full rounded-2xl text-xs space-y-1.5 shadow-2xs",
                  isSticker
                    ? "px-3 py-2 bg-card/90 text-foreground border border-border/60"
                    : cn("px-4 py-2.5", getChatBubbleSurfaceClass(isOutbound))
                )}
              >
                <ChatBubbleHoverMenu
                  onReply={canSendMessages ? () => onReplyMessage(m) : undefined}
                  onCopyMessage={
                    msgCopyText ? () => copyMessageText(m.id, msgCopyText) : undefined
                  }
                  onCopyMessageId={msgCode ? () => copyMessageId(m.id, msgCode) : undefined}
                  onForward={!m.media_deleted ? () => onForwardMessage([m]) : undefined}
                  onReactEmoji={
                    canReactThisMessage ? (emoji) => onReactMessage(m, emoji) : undefined
                  }
                  activeMyReaction={myReactionEmoji}
                  onOpenReactionPicker={
                    canReactThisMessage ? () => onOpenReactionPicker(m) : undefined
                  }
                  onToggleStickerFavorite={
                    canMutateStickersAndReactions &&
                    m.message_type === "sticker" &&
                    m.stored_file_id &&
                    !m.media_deleted
                      ? () => onToggleStickerFavorite(m.stored_file_id!, !isStickerFav)
                      : undefined
                  }
                  isStickerFavorite={isStickerFav}
                  onSaveStickerToPack={
                    canMutateStickersAndReactions &&
                    m.message_type === "sticker" &&
                    m.stored_file_id &&
                    m.media_url &&
                    !m.media_deleted
                      ? () => onSaveStickerToPack(m)
                      : undefined
                  }
                  onDownload={
                    m.media_url &&
                    !m.media_deleted &&
                    ["audio", "image", "video", "document", "sticker"].includes(m.message_type)
                      ? () => {
                          void downloadChatMediaFile(
                            m.media_url!,
                            buildFriendlyMediaFilename({
                              mediaType: m.message_type,
                              contactName:
                                resolveGroupMessageSenderDisplayName(m, participantLookup) ||
                                groupSubject,
                              createdAt: m.created_at,
                              mediaFilename: m.media_filename,
                              mediaMimeType: m.media_mime_type,
                              mediaUrl: m.media_url,
                            })
                          );
                        }
                      : undefined
                  }
                  onOpenStorageStudio={
                    m.stored_file_id && !m.media_deleted
                      ? () =>
                          onOpenStoredFileStudio(
                            m.stored_file_code || m.stored_file_id!
                          )
                      : undefined
                  }
                  onShowMessageInfo={
                    isOutbound && m.status !== "pending"
                      ? () => onShowMessageInfo(m)
                      : undefined
                  }
                  unregisteredContacts={msgUnregisteredContacts}
                  onInsertContact={contactCards?.onInsertContact}
                  isOutbound={isOutbound}
                  surface={hasTopVisualMedia ? "media" : "default"}
                />
                {(() => {
                  const directTarget = resolveClickableGroupSenderTarget(
                    m,
                    participantLookup,
                    canStartDirectChat
                  );
                  return (
                    <div className="font-semibold text-[11px] opacity-85 pr-5">
                      {directTarget ? (
                        <button
                          type="button"
                          disabled={openingDirectChatKey !== null}
                          onClick={() => onOpenSenderDirectChat(directTarget)}
                          title={`Conversar com ${directTarget.displayName}`}
                          className="inline-flex items-center gap-1 text-left font-semibold hover:underline focus-visible:outline-none focus-visible:underline cursor-pointer disabled:opacity-60 disabled:cursor-wait"
                        >
                          <span>{directTarget.displayName}</span>
                        </button>
                      ) : (
                        resolveGroupMessageSenderDisplayName(m, participantLookup)
                      )}
                    </div>
                  );
                })()}
                {(m.quoted_message_id || m.quoted_text) && (
                  <ChatBubbleQuotedCard
                    quotedSenderName={resolveGroupQuotedSenderDisplayName(
                      m.quoted_participant,
                      m.quoted_sender_name,
                      participantLookup
                    )}
                    quotedText={m.quoted_text}
                    isOutbound={isOutbound}
                    onClick={
                      m.quoted_message_id && msgIdByRef.get(m.quoted_message_id)
                        ? () => onJumpToMessage(msgIdByRef.get(m.quoted_message_id!)!)
                        : undefined
                    }
                  />
                )}
                {m.media_deleted ? (
                  <div className="rounded-lg border border-dashed border-border/60 bg-muted/30 px-2.5 py-1.5 text-[11px] italic opacity-80 my-1">
                    Arquivo removido da biblioteca de Arquivos
                    {m.stored_file_code ? ` (${m.stored_file_code})` : ""}
                  </div>
                ) : (
                  <>
                    {m.media_url && m.message_type === "audio" && (
                      <ChatAudioPlayer
                        messageId={m.id}
                        src={withAuthMediaUrl(m.media_url)}
                        direction={m.direction}
                        isPlayedByRecipient={isOutbound && m.status === "played"}
                        registerHandle={registerAudioHandle}
                        onEndedSequence={(activeRate) => {
                          const nextId = nextAutoPlayAudioById.get(m.id);
                          if (nextId) {
                            audioHandlesRef.current.get(nextId)?.playFromSequence(activeRate);
                          }
                        }}
                        transcriptionText={m.transcription_text}
                        transcriptionStatus={m.transcription_status}
                        transcriptionError={transcriptionErrorsById[m.id] || m.transcription_error}
                        transcriptionModel={m.transcription_model}
                        isTranscribing={Boolean(transcribingIds[m.id])}
                        onTranscribe={(force) => onTranscribeMessage(m.id, force)}
                        onConfigureProviders={onConfigureProviders}
                      />
                    )}
                    {m.media_url && m.message_type === "image" && (
                      <button
                        type="button"
                        onClick={() => {
                          const idx = mediaIndexByMessageId.get(m.id);
                          if (typeof idx === "number") {
                            onOpenLightbox(idx);
                          } else {
                            window.open(
                              withAuthMediaUrl(m.media_url),
                              "_blank",
                              "noopener,noreferrer"
                            );
                          }
                        }}
                        title="Ampliar imagem na Galeria (Lightbox)"
                        className="block text-left group cursor-zoom-in"
                      >
                        <img
                          src={withAuthMediaUrl(m.media_url)}
                          alt={singleMediaCaption || m.media_filename || "Imagem"}
                          loading="lazy"
                          className="max-h-64 rounded-lg object-cover my-1 border border-border/30 group-hover:opacity-95 transition-opacity"
                        />
                      </button>
                    )}
                    {m.media_url && m.message_type === "sticker" && (
                      <div className="my-1 flex justify-center">
                        <img
                          src={withAuthMediaUrl(m.media_url)}
                          alt="Figurinha"
                          loading="lazy"
                          data-testid={`chat-sticker-img-${m.id}`}
                          className="h-36 w-36 sm:h-40 sm:w-40 object-contain select-none"
                        />
                      </div>
                    )}
                    {m.media_url && m.message_type === "video" && (
                      <video
                        controls
                        src={withAuthMediaUrl(m.media_url)}
                        className="max-h-64 rounded-lg my-1"
                      />
                    )}
                  </>
                )}
                {isDoc && docMeta && !m.media_deleted && (
                  <ChatDocumentCard
                    title={docMeta.displayTitle}
                    ext={docMeta.ext}
                    mimeType={m.media_mime_type}
                    mediaUrl={m.media_url}
                    thumbnailUrl={m.media_thumbnail_url}
                    pageCount={m.media_page_count}
                    fileSizeBytes={m.media_file_size_bytes}
                    storedFileCode={m.stored_file_code}
                    isOutbound={isOutbound}
                    onClick={() => {
                      if (isPdfDocument(docMeta.ext, m.media_mime_type) && m.media_url) {
                        onOpenPdfViewer(m);
                        return;
                      }
                      if (m.stored_file_id) {
                        onOpenStoredFileStudio(m.stored_file_code || m.stored_file_id);
                        return;
                      }
                      if (m.media_url) {
                        void downloadChatMediaFile(
                          m.media_url,
                          buildFriendlyMediaFilename({
                            mediaType: m.message_type,
                            contactName:
                              resolveGroupMessageSenderDisplayName(m, participantLookup) ||
                              groupSubject,
                            createdAt: m.created_at,
                            mediaFilename: m.media_filename,
                            mediaMimeType: m.media_mime_type,
                            mediaUrl: m.media_url,
                          })
                        );
                      }
                    }}
                  />
                )}
                {m.stored_file_id && !m.media_deleted && (
                  <div className="flex justify-end pt-0.5">
                    <button
                      type="button"
                      onClick={() =>
                        onOpenStoredFileStudio(m.stored_file_code || m.stored_file_id!)
                      }
                      className={cn(
                        "inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-mono transition-colors",
                        getChatStorageChipClass(isOutbound)
                      )}
                      title="Abrir no Estúdio de Arquivos (ARQ-XXXX, Link Externo, Pastas, Pessoas)"
                    >
                      <IconFolders size={11} />
                      <span>{m.stored_file_code || "Arquivos"}</span>
                    </button>
                  </div>
                )}
                {shouldRenderBodyText && (
                  <ChatFormattedBody
                    text={bodyTextForContacts}
                    isOutbound={isOutbound}
                    participants={participants}
                    contactCards={contactCards}
                  />
                )}
                <ChatBubbleTimestamp
                  isoDate={m.created_at}
                  firstDayMessageId={firstMsgIdByDay.get(getMessageLocalDayKey(m.created_at))}
                  onJumpToFirstOfDay={onJumpToMessage}
                  direction={m.direction}
                  status={m.status || "sent"}
                  deliveredAt={m.delivered_at}
                  readAt={m.read_at}
                  playedAt={m.played_at}
                  isAudio={m.message_type === "audio"}
                  groupReceiptSummary={
                    isOutbound && m.status !== "pending"
                      ? computeGroupReceiptSummary(m.receipts_json, groupParticipantCount)
                      : undefined
                  }
                  onClickStatus={
                    isOutbound && m.status !== "pending"
                      ? () => onShowMessageInfo(m)
                      : undefined
                  }
                  messageCode={msgCode || null}
                  onCopyMessageCode={msgCode ? () => copyMessageId(m.id, msgCode) : undefined}
                  copiedFeedbackLabel={getFeedbackLabel(m.id)}
                />
              </div>
              <ChatMessageReactionsBar
                reactionsJson={m.reactions_json}
                isOutbound={isOutbound}
                participantLookup={participantLookup}
                fallbackPeerName={resolveGroupMessageSenderDisplayName(m, participantLookup)}
                onToggleMyReaction={
                  canReactThisMessage ? (emoji) => onReactMessage(m, emoji) : undefined
                }
              />
              </div>
              </div>
            </React.Fragment>
          );
        })}
      </>
    );
  }
);
GroupMessageTimeline.displayName = "GroupMessageTimeline";

export interface ConversaGroupsViewProps {
  favoriteFolder?: ConversaFavoriteFolder;
}

export const ConversaGroupsView: React.FC<ConversaGroupsViewProps> = ({
  favoriteFolder,
}) => {
  const { activeWorkspace } = useWorkspaces();
  const auth = useOptionalAuth();
  const operatorName = auth?.user?.full_name?.trim() || undefined;
  const { pathname, search, navigate } = useRouter();
  const navigateRef = useRef(navigate);
  navigateRef.current = navigate;
  const queryClient = useOptionalQueryClient();
  const isFavoriteMode = Boolean(favoriteFolder);
  const favoriteFolderId = favoriteFolder?.id ?? null;
  const safePathname =
    pathname ||
    (favoriteFolderId
      ? `/crm/favoritos/${encodeURIComponent(favoriteFolder?.slug || favoriteFolderId)}`
      : "/crm/grupos");
  const safePathnameRef = useRef(safePathname);
  safePathnameRef.current = safePathname;
  const searchRef = useRef(search);
  searchRef.current = search;
  const canEditFavorites = Boolean(
    activeWorkspace && activeWorkspace.role !== "viewer"
  );
  const isMobile = useIsMobile();
  const { setMobileFullscreen } = useMobileViewport();
  const isMobileRef = useRef(isMobile);
  isMobileRef.current = isMobile;
  useExclusiveMediaPlayback();

  const [groups, setGroups] = useState<ConversaGroupItem[]>([]);
  const [selectedGroupId, setSelectedGroupId] = useState<string | null>(() => {
    if (typeof window === "undefined") return null;
    const rawParam = new URLSearchParams(search || "").get("group") || "";
    return /^[0-9a-f]{8}-[0-9a-f]{4}-/i.test(rawParam) ? rawParam : null;
  });
  const [studioFile, setStudioFile] = useState<StoredFileItem | null>(null);
  const [studioOpen, setStudioOpen] = useState(false);

  const groupsSigRef = useRef<string>("");
  const messagesSigRef = useRef<string>("");
  const groupsRef = useRef<ConversaGroupItem[]>([]);
  groupsRef.current = groups;
  const selectedGroupIdRef = useRef<string | null>(selectedGroupId);
  selectedGroupIdRef.current = selectedGroupId;
  const pendingQueryGroupRef = useRef<string | null>(
    new URLSearchParams(search || "").get("group")?.trim() || null
  );

  useEffect(() => {
    const gParam = new URLSearchParams(search || "").get("group")?.trim() || null;
    if (!gParam) {
      pendingQueryGroupRef.current = null;
      return;
    }
    setStatusFilter("open");
    const matched = groupsRef.current.find((g) => matchesGroupRef(g, gParam));
    if (matched) {
      pendingQueryGroupRef.current = null;
      if (!matched.is_monitored) {
        setIncludeArchived(true);
      }
      setSelectedGroupId(matched.id);
    } else {
      pendingQueryGroupRef.current = gParam;
      if (/^[0-9a-f]{8}-[0-9a-f]{4}-/i.test(gParam)) {
        setSelectedGroupId(gParam);
      }
    }
  }, [search]);

  useEffect(() => {
    const rawParam = new URLSearchParams(search || "").get("group")?.trim();
    if (!rawParam || groups.length === 0) return;
    const matched = groups.find((g) => matchesGroupRef(g, rawParam));
    if (!matched?.slug || rawParam === matched.slug) return;
    const params = new URLSearchParams(search || "");
    params.set("group", matched.slug);
    navigateRef.current(`${safePathname}?${params.toString()}`, { replace: true });
  }, [groups, search, safePathname]);

  const handleSelectGroup = useCallback((groupId: string) => {
    setSelectedGroupId(groupId);
    const matched = groupsRef.current.find((g) => g.id === groupId);
    if (matched?.slug) {
      const params = new URLSearchParams(searchRef.current || "");
      params.set("group", matched.slug);
      const qs = params.toString();
      navigateRef.current(
        qs ? `${safePathnameRef.current}?${qs}` : safePathnameRef.current,
        { replace: true }
      );
    }
  }, []);

  const handleOpenStoredFileStudio = useCallback(
    async (fileCodeOrId: string) => {
      if (!activeWorkspace || !fileCodeOrId) return;
      try {
        const res = await AXIOS_INSTANCE.get<StoredFileItem>(
          `/api/v1/workspaces/${activeWorkspace.id}/storage/by-code/${encodeURIComponent(fileCodeOrId)}`
        );
        setStudioFile(res.data);
        setStudioOpen(true);
      } catch {
        // ignore
      }
    },
    [activeWorkspace]
  );

  const [messages, setMessages] = useState<ConversaGroupMessageItem[]>([]);
  const messagesRef = useRef<ConversaGroupMessageItem[]>(messages);
  messagesRef.current = messages;
  const [pendingMessages, setPendingMessages] = useState<ConversaGroupMessageItem[]>([]);
  const [messageInfoTarget, setMessageInfoTarget] = useState<ConversaGroupMessageItem | null>(null);
  const [participants, setParticipants] = useState<GroupMentionParticipant[]>([]);
  const [loadingParticipants, setLoadingParticipants] = useState(false);
  const [replyTarget, setReplyTarget] = useState<QuotedReplyDraft | null>(null);
  const [forwardPayload, setForwardPayload] = useState<ForwardablePayload | null>(null);
  const [pdfViewerTarget, setPdfViewerTarget] = useState<ConversaGroupMessageItem | null>(null);
  const [insertContactDraft, setInsertContactDraft] =
    useState<DetectedMessageContact | null>(null);
  const [isRenameGroupOpen, setIsRenameGroupOpen] = useState(false);
  const [renameSubject, setRenameSubject] = useState("");
  const [renamingGroup, setRenamingGroup] = useState(false);
  const [renameError, setRenameError] = useState<string | null>(null);
  const [visibleMessageCount, setVisibleMessageCount] = useState<number>(MESSAGE_WINDOW_STEP);
  const [loadingGroups, setLoadingGroups] = useState(false);
  const [loadingMessages, setLoadingMessages] = useState(false);

  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<GroupStatusTabFilter>("open");
  const [showAdvancedFilters, setShowAdvancedFilters] = useState(false);
  const [includeArchived, setIncludeArchived] = useState(false);
  const includeArchivedRef = useRef<boolean>(false);
  includeArchivedRef.current = includeArchived;
  const [instanceFilter, setInstanceFilter] = useState<string>("all");
  const [transcribingIds, setTranscribingIds] = useState<Record<string, boolean>>({});
  const [transcriptionErrorsById, setTranscriptionErrorsById] = useState<Record<string, string>>(
    {}
  );
  const [remoteSearchMatchIds, setRemoteSearchMatchIds] = useState<Set<string> | null>(null);
  const groupsSearchSnapshotRef = useRef<ConversaGroupItem[]>([]);
  groupsSearchSnapshotRef.current = groups;
  const [instancesList, setInstancesList] = useState<
    Array<{
      id: string;
      name: string;
      status?: string;
      is_active?: boolean;
      settings?: {
        read_receipt_mode?: string;
        view_read_delay_seconds?: number;
      };
    }>
  >([]);
  const chatFontSize = useChatFontSize();

  useRegisterShellDrawer(
    activeWorkspace
      ? {
          sliceId: "conversa_groups",
          sliceLabel: "Grupos de WhatsApp",
          sliceSlug: "crm/grupos",
          allowAllRoles: true,
          title:
            activeWorkspace.role === "owner"
              ? "Painel de Operações: Grupos (Exclusivo Owner)"
              : "Acessibilidade e Configurações de Grupos",
          ariaLabel:
            activeWorkspace.role === "owner"
              ? "Painel de Operações de Grupos"
              : "Acessibilidade e Configurações de Grupos",
        }
      : null
  );

  // Pastas de Favoritos + vínculo 1:N na Ficha + modal "+ Adicionar"
  const [favoriteGroupFolders, setFavoriteGroupFolders] = useState<ConversaFavoriteFolder[]>([]);
  const [savingFavoriteFolder, setSavingFavoriteFolder] = useState(false);
  const [favoriteFolderError, setFavoriteFolderError] = useState<string | null>(null);
  const [isAddToFolderOpen, setIsAddToFolderOpen] = useState(false);
  const [pickerGroups, setPickerGroups] = useState<ConversaGroupItem[]>([]);
  const [loadingPickerGroups, setLoadingPickerGroups] = useState(false);
  const [pickerSearch, setPickerSearch] = useState("");
  const [assigningPickerGroupIds, setAssigningPickerGroupIds] = useState<string[]>([]);
  const [addedPickerGroupsCount, setAddedPickerGroupsCount] = useState(0);
  const [pickerError, setPickerError] = useState<string | null>(null);

  // Right Ficha do Grupo Panel (Retrátil — inicia fechado como no WhatsApp Web)
  const [isFichaOpen, setIsFichaOpen] = useState<boolean>(false);

  const toggleFichaPanel = useCallback(() => {
    setIsFichaOpen((prev) => !prev);
  }, []);

  // Create group modal + Add participants in Drawer + drag overlay + composer ref
  const [isCreateGroupOpen, setIsCreateGroupOpen] = useState(false);
  const [newSubject, setNewSubject] = useState("");
  const [createParticipants, setCreateParticipants] = useState<VerifiedGroupParticipant[]>([]);
  const [selectedCreateInstance, setSelectedCreateInstance] = useState("");
  const [checkingCreateParticipant, setCheckingCreateParticipant] = useState(false);
  const [createGroupError, setCreateGroupError] = useState<string | null>(null);
  const [creatingGroup, setCreatingGroup] = useState(false);

  const [isAddParticipantsOpen, setIsAddParticipantsOpen] = useState(false);
  const [drawerAddParticipants, setDrawerAddParticipants] = useState<VerifiedGroupParticipant[]>(
    []
  );
  const [checkingDrawerParticipant, setCheckingDrawerParticipant] = useState(false);
  const [addingParticipants, setAddingParticipants] = useState(false);
  const [addParticipantsError, setAddParticipantsError] = useState<string | null>(null);
  const [addParticipantsNotice, setAddParticipantsNotice] = useState<string | null>(null);
  const [isDraggingOverChat, setIsDraggingOverChat] = useState<boolean>(false);
  const [isContactDataModalOpen, setIsContactDataModalOpen] = useState(false);
  const composerRef = useRef<ChatConversationComposerHandle>(null);

  // Group Gallery Modal + Media Lightbox + Jump-to-Message highlight
  const [isGalleryOpen, setIsGalleryOpen] = useState(false);
  const [lightboxIndex, setLightboxIndex] = useState<number | null>(null);
  const [highlightedMsgId, setHighlightedMsgId] = useState<string | null>(null);
  const highlightTimeoutRef = useRef<number | null>(null);
  const [openingDirectChatKey, setOpeningDirectChatKey] = useState<string | null>(null);
  const [directChatError, setDirectChatError] = useState<string | null>(null);
  const [reactionPickerTarget, setReactionPickerTarget] =
    useState<ConversaGroupMessageItem | null>(null);
  const [saveStickerTarget, setSaveStickerTarget] =
    useState<ChatStickerSaveToPackTarget | null>(null);
  const [favoriteStickerIds, setFavoriteStickerIds] = useState<Set<string>>(() => new Set());

  const messagesEndRef = useRef<HTMLDivElement>(null);
  const messagesContainerRef = useRef<HTMLDivElement>(null);
  const isPrependingHistoryRef = useRef<boolean>(false);
  const prevScrollHeightRef = useRef<number>(0);
  const prevScrollTopRef = useRef<number>(0);
  const skipNextAutoScrollBottomRef = useRef<boolean>(false);
  const lastRenderedGroupIdRef = useRef<string | null>(null);
  const lastTailMessageIdRef = useRef<string | null>(null);

  const fetchFavoriteGroupFolders = useCallback(async () => {
    if (!activeWorkspace) {
      setFavoriteGroupFolders([]);
      return;
    }
    try {
      const folders = await conversaFavoritesApi.listFolders(activeWorkspace.id);
      setFavoriteGroupFolders(folders.filter((f) => f.target_type === "group"));
    } catch {
      setFavoriteGroupFolders([]);
    }
  }, [activeWorkspace]);

  useEffect(() => {
    void fetchFavoriteGroupFolders();
    if (!activeWorkspace || typeof window === "undefined") return;
    const handleChanged = (event: Event) => {
      const detail = (event as CustomEvent<{ workspaceId?: string }>).detail;
      if (detail?.workspaceId && detail.workspaceId !== activeWorkspace.id) return;
      void fetchFavoriteGroupFolders();
    };
    window.addEventListener(CONVERSA_FAVORITES_CHANGED_EVENT, handleChanged);
    return () => {
      window.removeEventListener(CONVERSA_FAVORITES_CHANGED_EVENT, handleChanged);
    };
  }, [activeWorkspace, fetchFavoriteGroupFolders]);

  const fetchGroups = useCallback(
    async (opts?: { silent?: boolean; force?: boolean }) => {
      if (!activeWorkspace) return;
      if (!opts?.silent) setLoadingGroups(true);
      try {
        const endpoint = favoriteFolderId
          ? `/api/v1/workspaces/${activeWorkspace.id}/conversa/groups?favorite_folder_id=${encodeURIComponent(favoriteFolderId)}`
          : `/api/v1/workspaces/${activeWorkspace.id}/conversa/groups`;
        const res = await AXIOS_INSTANCE.get<ConversaGroupItem[]>(endpoint);
        const nextSig = buildGroupsSignature(res.data);
        if (opts?.force || nextSig !== groupsSigRef.current) {
          groupsSigRef.current = nextSig;
          setGroups(res.data);
        }
        const pendingParam = pendingQueryGroupRef.current;
        if (pendingParam) {
          pendingQueryGroupRef.current = null;
          const matchedFromQuery = res.data.find((g) => matchesGroupRef(g, pendingParam));
          if (matchedFromQuery) {
            if (!matchedFromQuery.is_monitored && !favoriteFolderId) {
              setIncludeArchived(true);
            }
            setStatusFilter("open");
            setSelectedGroupId(matchedFromQuery.id);
            return;
          }
          if (!favoriteFolderId) {
            try {
              const allRes = await AXIOS_INSTANCE.get<ConversaGroupItem[]>(
                `/api/v1/workspaces/${activeWorkspace.id}/conversa/groups?include_favorites=true`
              );
              const favMatch = Array.isArray(allRes.data)
                ? allRes.data.find((g) => matchesGroupRef(g, pendingParam))
                : undefined;
              if (favMatch?.favorite_folder_id) {
                const targetFolderRef =
                  favMatch.favorite_folder_slug || favMatch.favorite_folder_id;
                const targetGroupRef = favMatch.slug || favMatch.id;
                navigateRef.current(
                  `/crm/favoritos/${encodeURIComponent(targetFolderRef)}?group=${encodeURIComponent(targetGroupRef)}`,
                  { replace: true }
                );
                return;
              }
            } catch {
              // fallback silencioso
            }
          }
        }
        setSelectedGroupId((curr) => {
          const allowArchived = Boolean(favoriteFolderId) || includeArchivedRef.current;
          if (
            curr &&
            res.data.some((g) => g.id === curr && (allowArchived || g.is_monitored))
          ) {
            return curr;
          }
          if (isMobileRef.current) return null;
          if (res.data.length === 0) return null;
          const firstVisible = allowArchived
            ? res.data[0]
            : res.data.find((g) => g.is_monitored);
          return firstVisible ? firstVisible.id : null;
        });
      } catch (err) {
        console.error("Erro ao carregar grupos de WhatsApp:", err);
      } finally {
        if (!opts?.silent) setLoadingGroups(false);
      }
    },
    [activeWorkspace, favoriteFolderId]
  );

  useEffect(() => {
    groupsSigRef.current = "";
    void fetchGroups({ force: true });
  }, [fetchGroups]);

  const fetchGroupsRef = useRef(fetchGroups);
  fetchGroupsRef.current = fetchGroups;

  useEffect(() => {
    if (!activeWorkspace) return;
    let cancelled = false;
    AXIOS_INSTANCE.get<
      Array<{
        id: string;
        name: string;
        status?: string;
        is_active?: boolean;
        settings?: {
          read_receipt_mode?: string;
          view_read_delay_seconds?: number;
        };
      }>
    >(`/api/v1/workspaces/${activeWorkspace.id}/whatsapp/instances`)
      .then((res) => {
        if (!cancelled && Array.isArray(res.data)) {
          setInstancesList(res.data);
        }
      })
      .catch(() => {
        // ignore
      });
    return () => {
      cancelled = true;
    };
  }, [activeWorkspace]);

  useEffect(() => {
    if (!isFavoriteMode && !includeArchived && selectedGroupId) {
      const current = groupsRef.current.find((g) => g.id === selectedGroupId);
      if (current && !current.is_monitored) {
        const firstOpen = groupsRef.current.find((g) => g.is_monitored);
        setSelectedGroupId(firstOpen ? firstOpen.id : null);
      }
    }
  }, [isFavoriteMode, includeArchived, selectedGroupId]);

  const fetchGroupMessages = useCallback(
    async (groupId: string, opts?: { silent?: boolean; force?: boolean }) => {
      if (!activeWorkspace) return;
      if (!opts?.silent) setLoadingMessages(true);
      try {
        // Polling silencioso busca só a cauda recente; carga inicial e forçada trazem o histórico todo.
        const tailOnly = Boolean(opts?.silent && !opts?.force && messagesRef.current.length > 0);
        const res = await AXIOS_INSTANCE.get<ConversaGroupMessageItem[]>(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/groups/${groupId}/messages`,
          tailOnly ? { params: { limit: GROUP_POLL_TAIL_LIMIT } } : undefined
        );
        if (selectedGroupIdRef.current !== groupId) return;
        const nextItems = tailOnly ? mergeGroupMessagesTail(messagesRef.current, res.data) : res.data;
        const nextSig = buildGroupMessagesSignature(nextItems);
        if (opts?.force || nextSig !== messagesSigRef.current) {
          messagesSigRef.current = nextSig;
          setMessages(nextItems);
        }
      } catch (err) {
        console.error("Erro ao carregar mensagens do grupo:", err);
      } finally {
        if (!opts?.silent && selectedGroupIdRef.current === groupId) {
          setLoadingMessages(false);
        }
      }
    },
    [activeWorkspace]
  );

  const fetchGroupParticipants = useCallback(
    async (groupId: string) => {
      if (!activeWorkspace) return;
      setLoadingParticipants(true);
      try {
        const res = await AXIOS_INSTANCE.get<GroupMentionParticipant[]>(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/groups/${groupId}/participants`
        );
        if (selectedGroupIdRef.current !== groupId) return;
        const validParticipants = Array.isArray(res.data)
          ? res.data.filter(
              (p): p is GroupMentionParticipant =>
                Boolean(p) &&
                typeof p.jid === "string" &&
                typeof p.mention_token === "string" &&
                typeof p.display_name === "string"
            )
          : [];
        setParticipants(validParticipants);
        if (validParticipants.length > 0) {
          void fetchGroupsRef.current({ silent: true });
        }
      } catch {
        if (selectedGroupIdRef.current === groupId) {
          setParticipants([]);
        }
      } finally {
        if (selectedGroupIdRef.current === groupId) {
          setLoadingParticipants(false);
        }
      }
    },
    [activeWorkspace]
  );

  // Reseta a timeline APENAS quando selectedGroupId muda (nunca em polling de groups!)
  useEffect(() => {
    setIsGalleryOpen(false);
    setLightboxIndex(null);
    setHighlightedMsgId(null);
    setIsDraggingOverChat(false);
    setReplyTarget(null);
    setInsertContactDraft(null);
    setIsRenameGroupOpen(false);
    setRenameError(null);
    setIsAddParticipantsOpen(false);
    setDrawerAddParticipants([]);
    setAddParticipantsError(null);
    setAddParticipantsNotice(null);
    setDirectChatError(null);
    setParticipants([]);
    setVisibleMessageCount(MESSAGE_WINDOW_STEP);
    messagesSigRef.current = "";
    lastTailMessageIdRef.current = null;
    setMessages([]);
    if (selectedGroupId) {
      void fetchGroupMessages(selectedGroupId, { force: true });
      void fetchGroupParticipants(selectedGroupId);
    }
  }, [selectedGroupId, fetchGroupMessages, fetchGroupParticipants]);

  const hiddenMessagesCount = Math.max(0, messages.length - visibleMessageCount);
  const visibleMessages = useMemo(
    () =>
      hiddenMessagesCount > 0
        ? messages.slice(messages.length - visibleMessageCount)
        : messages,
    [messages, hiddenMessagesCount, visibleMessageCount]
  );

  const displayedMessages = useMemo(() => {
    const activePending = pendingMessages.filter((pm) => pm.group_id === selectedGroupId);
    return activePending.length > 0 ? [...visibleMessages, ...activePending] : visibleMessages;
  }, [visibleMessages, pendingMessages, selectedGroupId]);

  const handleLoadOlderMessages = useCallback(() => {
    const container = messagesContainerRef.current;
    if (container) {
      prevScrollHeightRef.current = container.scrollHeight;
      prevScrollTopRef.current = container.scrollTop;
      isPrependingHistoryRef.current = true;
    }
    setVisibleMessageCount((prev) => prev + MESSAGE_WINDOW_STEP);
  }, []);

  useLayoutEffect(() => {
    const container = messagesContainerRef.current;
    if (!container) return;

    if (isPrependingHistoryRef.current) {
      isPrependingHistoryRef.current = false;
      const delta = container.scrollHeight - prevScrollHeightRef.current;
      container.scrollTop = Math.max(0, prevScrollTopRef.current + delta);
      return;
    }

    if (skipNextAutoScrollBottomRef.current) {
      skipNextAutoScrollBottomRef.current = false;
      return;
    }

    const tailId = messages.length > 0 ? messages[messages.length - 1].id : null;
    const groupChanged = lastRenderedGroupIdRef.current !== selectedGroupId;
    const tailChanged = tailId !== lastTailMessageIdRef.current;

    lastRenderedGroupIdRef.current = selectedGroupId;
    lastTailMessageIdRef.current = tailId;

    if (groupChanged || tailChanged) {
      container.scrollTop = container.scrollHeight;
    }
  }, [visibleMessages, messages, selectedGroupId]);

  useEffect(() => {
    const timer = window.setInterval(() => {
      void fetchGroups({ silent: true });
      if (selectedGroupId) {
        void fetchGroupMessages(selectedGroupId, { silent: true });
      }
    }, 5000);
    return () => window.clearInterval(timer);
  }, [fetchGroups, fetchGroupMessages, selectedGroupId]);

  const instanceFilterOptions = useMemo(() => {
    const names = Array.from(
      new Set(
        groups
          .map((g) => g.instance_name?.trim())
          .filter((name): name is string => Boolean(name))
      )
    ).sort((a, b) => a.localeCompare(b, "pt-BR"));
    return [
      { value: "all", label: "Todas as instâncias" },
      ...names.map((name) => ({ value: name, label: name })),
    ];
  }, [groups]);

  const counts = useMemo(() => {
    const byInstance =
      instanceFilter === "all"
        ? groups
        : groups.filter((g) => g.instance_name === instanceFilter);
    const activeBase =
      isFavoriteMode || includeArchived
        ? byInstance
        : byInstance.filter((g) => g.is_monitored);
    return {
      open: activeBase.length,
      unread: activeBase.filter((g) => g.unread_count > 0).length,
      archived: byInstance.filter((g) => !g.is_monitored).length,
    };
  }, [groups, isFavoriteMode, includeArchived, instanceFilter]);

  const globalMonitoredUnread = useMemo(
    () => groups.filter((g) => g.is_monitored && g.unread_count > 0).length,
    [groups]
  );

  useEffect(() => {
    if (!activeWorkspace || loadingGroups || isFavoriteMode) return;
    if (typeof window !== "undefined") {
      window.dispatchEvent(
        new CustomEvent("softforge:conversa-unread-changed", {
          detail: {
            workspaceId: activeWorkspace.id,
            groupsUnread: globalMonitoredUnread,
          },
        })
      );
    }
  }, [activeWorkspace, loadingGroups, isFavoriteMode, globalMonitoredUnread]);

  const handleConfigureProviders = useCallback(() => {
    navigate("/ia/provedores");
  }, [navigate]);

  const handleTranscribeMessage = useCallback(
    async (messageId: string, force = false) => {
      if (!activeWorkspace || !selectedGroupId) return;
      setTranscribingIds((prev) => ({ ...prev, [messageId]: true }));
      setTranscriptionErrorsById((prev) => {
        const next = { ...prev };
        delete next[messageId];
        return next;
      });
      try {
        const res = await AXIOS_INSTANCE.post<ConversaGroupMessageItem>(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/groups/${selectedGroupId}/messages/${messageId}/transcribe`,
          { force }
        );
        const updated = res.data;
        messagesSigRef.current = "";
        setMessages((prev) => prev.map((m) => (m.id === messageId ? { ...m, ...updated } : m)));
        if (updated.transcription_error) {
          setTranscriptionErrorsById((prev) => ({
            ...prev,
            [messageId]: updated.transcription_error || "",
          }));
        }
      } catch (err: unknown) {
        const axiosErr = err as { response?: { data?: { detail?: string; message?: string } } };
        const detail =
          axiosErr?.response?.data?.detail ||
          axiosErr?.response?.data?.message ||
          "Falha ao transcrever áudio. Verifique a configuração em /ia/provedores.";
        setTranscriptionErrorsById((prev) => ({ ...prev, [messageId]: detail }));
      } finally {
        setTranscribingIds((prev) => ({ ...prev, [messageId]: false }));
      }
    },
    [activeWorkspace, selectedGroupId]
  );

  useEffect(() => {
    const cleanQ = searchQuery.trim();
    if (!activeWorkspace || cleanQ.length < 2) {
      setRemoteSearchMatchIds(null);
      return;
    }
    let cancelled = false;
    const timer = window.setTimeout(async () => {
      try {
        const params = new URLSearchParams();
        params.set("q", cleanQ);
        if (favoriteFolderId) {
          params.set("favorite_folder_id", favoriteFolderId);
        }
        const res = await AXIOS_INSTANCE.get<ConversaGroupItem[]>(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/groups?${params.toString()}`
        );
        if (cancelled || !Array.isArray(res.data)) return;
        const currentGroups = groupsSearchSnapshotRef.current;
        const localIds = new Set(currentGroups.map((g) => g.id));
        const looksFiltered =
          res.data.length === 0 ||
          res.data.length < currentGroups.length ||
          currentGroups.length === 1 ||
          res.data.some((item) => !localIds.has(item.id));
        setRemoteSearchMatchIds(looksFiltered ? new Set(res.data.map((g) => g.id)) : null);
      } catch {
        if (!cancelled) setRemoteSearchMatchIds(null);
      }
    }, 300);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [activeWorkspace, searchQuery, favoriteFolderId]);

  const filteredGroups = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    const activeLoadedTranscriptionMatch =
      Boolean(q) &&
      Boolean(selectedGroupId) &&
      messages.some((m) => (m.transcription_text || "").toLowerCase().includes(q));
    return groups.filter((g) => {
      if (!isFavoriteMode && !includeArchived && !g.is_monitored) return false;
      if (statusFilter === "unread" && g.unread_count <= 0) return false;
      if (instanceFilter !== "all" && g.instance_name !== instanceFilter) {
        return false;
      }
      if (!q) return true;
      return (
        g.subject.toLowerCase().includes(q) ||
        g.group_jid.toLowerCase().includes(q) ||
        g.instance_name.toLowerCase().includes(q) ||
        matchesLastMessageSearch(g.last_message_preview, q) ||
        (g.id === selectedGroupId && activeLoadedTranscriptionMatch) ||
        (remoteSearchMatchIds !== null && remoteSearchMatchIds.has(g.id))
      );
    });
  }, [
    groups,
    isFavoriteMode,
    searchQuery,
    statusFilter,
    includeArchived,
    instanceFilter,
    selectedGroupId,
    messages,
    remoteSearchMatchIds,
  ]);

  const activeGroup = useMemo(
    () => groups.find((g) => g.id === selectedGroupId) || null,
    [groups, selectedGroupId]
  );

  const activeGroupPermission = useMemo(
    () => resolveGroupSendPermission(activeGroup),
    [activeGroup]
  );

  useEffect(() => {
    if (!activeGroupPermission.canSend) {
      setReplyTarget(null);
      setIsDraggingOverChat(false);
      setIsContactDataModalOpen(false);
    }
  }, [activeGroupPermission.canSend]);

  useEffect(() => {
    setIsContactDataModalOpen(false);
  }, [selectedGroupId]);

  const groupQuickSendActions = useMemo<GroupQuickSendActionItem[]>(
    () => [
      {
        id: "contact_data",
        label: "Dados de Contato",
        icon: <IconAddressBook className="h-4 w-4" />,
        onSelect: () => setIsContactDataModalOpen(true),
      },
    ],
    []
  );

  useEffect(() => {
    setMobileFullscreen(Boolean(isMobile && activeGroup));
    return () => setMobileFullscreen(false);
  }, [isMobile, activeGroup, setMobileFullscreen]);

  const groupReadConfig = useMemo(() => {
    const preferred =
      (activeGroup?.instance_name
        ? instancesList.find(
            (i) =>
              i.name?.trim().toLowerCase() ===
              activeGroup.instance_name.trim().toLowerCase()
          )
        : undefined) ||
      instancesList.find(
        (i) => i.is_active !== false && i.status === "connected"
      ) ||
      instancesList.find((i) => i.is_active !== false) ||
      instancesList[0];
    return {
      mode: preferred?.settings?.read_receipt_mode || "on_view",
      viewDelaySeconds:
        typeof preferred?.settings?.view_read_delay_seconds === "number"
          ? preferred.settings.view_read_delay_seconds
          : 3,
    };
  }, [instancesList, activeGroup?.instance_name]);

  // Marca grupo como lido (e limpa balão verde no celular) após o tempo configurado de visualização
  useEffect(() => {
    if (
      !activeWorkspace ||
      !activeGroup ||
      activeGroup.unread_count <= 0 ||
      groupReadConfig.mode === "on_reply_or_close"
    ) {
      return;
    }
    const targetGroupId = activeGroup.id;
    const workspaceId = activeWorkspace.id;
    const delayMs = Math.max(0, groupReadConfig.viewDelaySeconds) * 1000;
    const timer = window.setTimeout(() => {
      void AXIOS_INSTANCE.patch(
        `/api/v1/workspaces/${workspaceId}/conversa/groups/${targetGroupId}`,
        { mark_as_read: true }
      )
        .then(() => {
          setGroups((prev) => {
            const next = prev.map((g) =>
              g.id === targetGroupId ? { ...g, unread_count: 0 } : g
            );
            groupsSigRef.current = buildGroupsSignature(next);
            return next;
          });
          notifyConversaFavoritesChanged(workspaceId);
          void queryClient?.invalidateQueries({
            queryKey: conversaFavoritesKeys.workspace(workspaceId),
          });
        })
        .catch(() => {
          // non-blocking read sync
        });
    }, delayMs);
    return () => {
      window.clearTimeout(timer);
    };
  }, [
    activeWorkspace,
    activeGroup,
    groupReadConfig.mode,
    groupReadConfig.viewDelaySeconds,
    queryClient,
  ]);

  const gallery = useMemo(
    () =>
      buildConversationGallery(
        messages,
        activeGroup?.subject || "Participante"
      ),
    [messages, activeGroup?.subject]
  );

  const mediaIndexByMessageId = useMemo(() => {
    const map = new Map<string, number>();
    gallery.mediaItems.forEach((item, idx) => {
      map.set(item.messageId, idx);
    });
    return map;
  }, [gallery.mediaItems]);

  const hasDetectedContacts = useMemo(
    () =>
      visibleMessages.some(
        (m) =>
          extractMessageContacts(m.caption).length > 0 ||
          extractMessageContacts(m.body).length > 0
      ),
    [visibleMessages]
  );

  const { directory: contactDirectory, upsertSavedContact, refreshDirectory } =
    useChatContactDirectory(activeWorkspace?.id, hasDetectedContacts);

  const canStartDirectChat = Boolean(
    activeWorkspace && activeWorkspace.role !== "viewer"
  );

  const handleOpenSenderDirectChat = useCallback(
    async (target: ClickableGroupSenderTarget) => {
      if (!activeWorkspace || !activeGroup || openingDirectChatKey !== null) return;
      setOpeningDirectChatKey(target.key);
      setDirectChatError(null);
      try {
        const res = await AXIOS_INSTANCE.post<{ id: string; code?: string }>(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/groups/${activeGroup.id}/open-direct-chat`,
          {
            contact_id: target.contactId,
            sender_jid: target.senderJid,
            sender_phone: target.senderPhone,
            sender_name: target.displayName,
          }
        );
        if (res.data?.id) {
          navigate(`/crm/inbox?thread=${encodeURIComponent(res.data.code || res.data.id)}`);
        }
      } catch (err) {
        console.error("Erro ao abrir conversa direta a partir do grupo:", err);
        setDirectChatError(
          `Não foi possível abrir a conversa direta com ${target.displayName}.`
        );
      } finally {
        setOpeningDirectChatKey(null);
      }
    },
    [activeWorkspace, activeGroup, openingDirectChatKey, navigate]
  );

  const handleOpenContactConversation = useCallback(
    async (resolved: ResolvedMessageContact) => {
      if (!activeWorkspace) return;
      try {
        await openOrCreateThreadForResolvedContact({
          workspaceId: activeWorkspace.id,
          resolved,
          defaultChannel: "whatsapp",
          upsertSavedContact,
          onNavigateThread: (threadId) => {
            navigate(`/crm/inbox?thread=${threadId}`);
          },
        });
      } catch (err) {
        console.error("Erro ao abrir conversa 1:1 do contato:", err);
      }
    },
    [activeWorkspace, upsertSavedContact, navigate]
  );

  const contactCardsConfig = useMemo<ChatBodyContactCardsConfig>(
    () => ({
      workspaceId: activeWorkspace?.id,
      directory: contactDirectory,
      onOpenConversation: (resolved) => {
        void handleOpenContactConversation(resolved);
      },
      onInsertContact: (contact) => {
        setInsertContactDraft(contact);
      },
    }),
    [activeWorkspace?.id, contactDirectory, handleOpenContactConversation]
  );

  const handleJumpToMessage = useCallback(
    (messageId: string) => {
      if (!messageId) return;
      const targetIdx = messages.findIndex((m) => m.id === messageId);
      if (targetIdx >= 0) {
        const needed = messages.length - targetIdx + 12;
        setVisibleMessageCount((curr) => {
          if (needed > curr) {
            skipNextAutoScrollBottomRef.current = true;
            return needed;
          }
          return curr;
        });
      }
      setHighlightedMsgId(messageId);
      if (highlightTimeoutRef.current) {
        window.clearTimeout(highlightTimeoutRef.current);
      }
      window.setTimeout(() => {
        const el = document.getElementById(`chat-msg-${messageId}`);
        if (el) {
          el.scrollIntoView({ behavior: "smooth", block: "center" });
        }
      }, 80);
      highlightTimeoutRef.current = window.setTimeout(() => {
        setHighlightedMsgId((curr) => (curr === messageId ? null : curr));
      }, 3200);
    },
    [messages]
  );

  const participantLookup = useMemo(
    () => buildParticipantLookup(participants),
    [participants]
  );

  const handleSelectReplyMessage = useCallback(
    (msg: ConversaGroupMessageItem) => {
      const targetAuthor = resolveGroupMessageSenderDisplayName(msg, participantLookup);
      setReplyTarget({
        messageId: msg.id,
        externalId: msg.external_id || msg.id,
        senderName: targetAuthor,
        quotedParticipant: msg.direction === "outbound" ? "self" : msg.sender_jid,
        previewText: buildMessageReplyPreviewText(msg),
        mediaType: msg.message_type,
      });
      composerRef.current?.focusInput();
    },
    [participantLookup]
  );

  const handleOpenForwardMessages = useCallback((msgs: ConversaGroupMessageItem[]) => {
    const built = buildForwardPayloadFromMessages(msgs);
    if (built) {
      setForwardPayload(built);
    }
  }, []);

  const handleReactMessage = useCallback(
    async (msg: ConversaGroupMessageItem, emoji: string) => {
      if (!activeWorkspace || !selectedGroupIdRef.current) return;
      const groupId = selectedGroupIdRef.current;
      const prevReactions = msg.reactions_json || {};
      const nextReactions: Record<string, unknown> = { ...prevReactions };
      if (emoji) {
        nextReactions.me = {
          emoji,
          sender_name: operatorName || "Você",
          is_from_me: true,
          updated_at: new Date().toISOString(),
        };
      } else {
        delete nextReactions.me;
      }

      setMessages((prev) =>
        prev.map((item) =>
          item.id === msg.id ? { ...item, reactions_json: nextReactions } : item
        )
      );

      try {
        const res = await reactToGroupMessage(activeWorkspace.id, groupId, msg.id, emoji);
        setMessages((prev) =>
          prev.map((item) =>
            item.id === msg.id ? { ...item, reactions_json: res.reactions_json } : item
          )
        );
      } catch {
        setMessages((prev) =>
          prev.map((item) =>
            item.id === msg.id ? { ...item, reactions_json: prevReactions } : item
          )
        );
      }
    },
    [activeWorkspace, operatorName]
  );

  const handleToggleTimelineStickerFavorite = useCallback(
    async (storedFileId: string, nextFavorite: boolean) => {
      if (!activeWorkspace) return;
      setFavoriteStickerIds((prev) => {
        const next = new Set(prev);
        if (nextFavorite) next.add(storedFileId);
        else next.delete(storedFileId);
        return next;
      });
      try {
        await setStickerFavorite(activeWorkspace.id, storedFileId, nextFavorite);
        if (queryClient) {
          void queryClient.invalidateQueries({
            queryKey: conversaStickersKeys.library(activeWorkspace.id),
          });
        }
      } catch {
        setFavoriteStickerIds((prev) => {
          const next = new Set(prev);
          if (nextFavorite) next.delete(storedFileId);
          else next.add(storedFileId);
          return next;
        });
      }
    },
    [activeWorkspace, queryClient]
  );

  const handleOpenForwardByMessageId = useCallback(
    (messageId: string) => {
      const target = messages.find((m) => m.id === messageId);
      if (target && !target.media_deleted) {
        const built = buildForwardPayloadFromMessages([target]);
        if (built) {
          setForwardPayload(built);
        }
      }
    },
    [messages]
  );

  const handleOpenRenameGroup = useCallback(() => {
    const target = groupsRef.current.find((g) => g.id === selectedGroupIdRef.current);
    if (!target) return;
    setRenameSubject(target.subject);
    setRenameError(null);
    setIsRenameGroupOpen(true);
  }, []);

  const handleSaveRenameGroup = async (e: React.FormEvent) => {
    e.preventDefault();
    const targetId = selectedGroupIdRef.current;
    const clean = renameSubject.trim();
    if (!activeWorkspace || !targetId || !clean) return;
    setRenamingGroup(true);
    setRenameError(null);
    try {
      const res = await AXIOS_INSTANCE.patch<ConversaGroupItem>(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/groups/${targetId}`,
        { subject: clean }
      );
      setGroups((prev) => {
        const next = prev.map((g) => (g.id === targetId ? res.data : g));
        groupsSigRef.current = buildGroupsSignature(next);
        return next;
      });
      if (res.data?.slug) {
        const curParams = new URLSearchParams(searchRef.current || "");
        if (curParams.has("group")) {
          curParams.set("group", res.data.slug);
          navigateRef.current(
            `${safePathnameRef.current}?${curParams.toString()}`,
            { replace: true }
          );
        }
      }
      setIsRenameGroupOpen(false);
    } catch (err: unknown) {
      const respData = (
        err as { response?: { data?: { message?: unknown; error?: { message?: unknown } } } }
      )?.response?.data;
      const apiMsg = respData?.message ?? respData?.error?.message;
      setRenameError(
        typeof apiMsg === "string" && apiMsg.trim()
          ? apiMsg.trim()
          : "Não foi possível renomear o grupo."
      );
    } finally {
      setRenamingGroup(false);
    }
  };

  const connectedInstances = useMemo(
    () => instancesList.filter((i) => i.is_active !== false && i.status === "connected"),
    [instancesList]
  );

  const effectiveCreateInstance = useMemo(() => {
    if (
      connectedInstances.length > 1 &&
      selectedCreateInstance &&
      connectedInstances.some((i) => i.name === selectedCreateInstance)
    ) {
      return selectedCreateInstance;
    }
    return connectedInstances[0]?.name || "";
  }, [connectedInstances, selectedCreateInstance]);

  const existingGroupParticipantPhones = useMemo(() => {
    const out: string[] = [];
    for (const p of participants) {
      if (p.phone) {
        out.push(normalizeBrWhatsAppDigits(p.phone) || p.phone);
      }
      const tokenDigits = (p.mention_token || "").replace(/\D+/g, "");
      if (tokenDigits.length >= 8) {
        out.push(normalizeBrWhatsAppDigits(tokenDigits) || tokenDigits);
      }
    }
    return out;
  }, [participants]);

  const handleOpenCreateGroup = useCallback(() => {
    setNewSubject("");
    setCreateParticipants([]);
    setCreateGroupError(null);
    setSelectedCreateInstance((prev) =>
      prev && connectedInstances.some((i) => i.name === prev)
        ? prev
        : connectedInstances[0]?.name || ""
    );
    setIsCreateGroupOpen(true);
  }, [connectedInstances]);

  const extractApiError = (err: unknown, fallback: string): string => {
    const respData = (
      err as { response?: { data?: { message?: unknown; error?: { message?: unknown } } } }
    )?.response?.data;
    const apiMsg = respData?.message ?? respData?.error?.message;
    return typeof apiMsg === "string" && apiMsg.trim() ? apiMsg.trim() : fallback;
  };

  const handleCreateGroup = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !newSubject.trim() || createParticipants.length === 0) return;
    setCreatingGroup(true);
    setCreateGroupError(null);
    try {
      const res = await AXIOS_INSTANCE.post<ConversaGroupItem>(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/groups/create-whatsapp`,
        {
          subject: newSubject.trim(),
          instance_name: effectiveCreateInstance || undefined,
          participants: createParticipants.map((p) => ({
            phone: p.phone,
            name: p.name,
          })),
        }
      );
      setIsCreateGroupOpen(false);
      setNewSubject("");
      setCreateParticipants([]);
      await fetchGroups({ force: true });
      setSelectedGroupId(res.data.id);
      if (res.data?.slug) {
        const params = new URLSearchParams(searchRef.current || "");
        params.set("group", res.data.slug);
        navigateRef.current(`${safePathnameRef.current}?${params.toString()}`, {
          replace: true,
        });
      }
    } catch (err: unknown) {
      setCreateGroupError(
        extractApiError(err, "Não foi possível criar o grupo no WhatsApp.")
      );
    } finally {
      setCreatingGroup(false);
    }
  };

  const handleAddGroupParticipants = async () => {
    const targetGroupId = selectedGroupIdRef.current;
    if (!activeWorkspace || !targetGroupId || drawerAddParticipants.length === 0) return;
    setAddingParticipants(true);
    setAddParticipantsError(null);
    setAddParticipantsNotice(null);
    try {
      const res = await AXIOS_INSTANCE.post<{
        added_jids?: string[];
        failed?: Array<{ name?: string | null; phone?: string | null; reason: string }>;
        participants?: GroupMentionParticipant[];
      }>(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/groups/${targetGroupId}/participants`,
        {
          participants: drawerAddParticipants.map((p) => ({
            phone: p.phone,
            name: p.name,
          })),
        }
      );

      const nextParts = Array.isArray(res.data?.participants) ? res.data.participants : [];
      if (nextParts.length > 0) {
        setParticipants(nextParts);
        setGroups((prev) => {
          const next = prev.map((g) =>
            g.id === targetGroupId
              ? { ...g, participant_count: nextParts.length }
              : g
          );
          groupsSigRef.current = buildGroupsSignature(next);
          return next;
        });
      } else {
        await fetchGroupParticipants(targetGroupId);
      }

      const addedList = Array.isArray(res.data?.added_jids) ? res.data.added_jids : [];
      const failedList = Array.isArray(res.data?.failed) ? res.data.failed : [];
      setDrawerAddParticipants([]);

      if (failedList.length > 0) {
        const failedSummary = failedList
          .map((f) => `${f.name || f.phone || "Contato"}: ${f.reason}`)
          .join(" ");
        if (addedList.length === 0) {
          setAddParticipantsError(failedSummary);
          return;
        }
        setAddParticipantsNotice(
          `${addedList.length} participante(s) adicionado(s). ${failedSummary}`
        );
      }

      setIsAddParticipantsOpen(false);
      await fetchGroups({ silent: true, force: true });
    } catch (err: unknown) {
      setAddParticipantsError(
        extractApiError(
          err,
          "Não foi possível adicionar os participantes ao grupo no momento."
        )
      );
    } finally {
      setAddingParticipants(false);
    }
  };

  const handleCloseGroup = async (group: ConversaGroupItem) => {
    if (!activeWorkspace) return;
    const closingId = group.id;
    try {
      await AXIOS_INSTANCE.patch(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/groups/${closingId}`,
        { is_monitored: false, mark_as_read: true }
      );
      const updatedAll = groups.map((g) =>
        g.id === closingId ? { ...g, is_monitored: false, unread_count: 0 } : g
      );
      setGroups(updatedAll);
      groupsSigRef.current = buildGroupsSignature(updatedAll);
      if (!includeArchived) {
        const remainingOpen = filteredGroups.filter(
          (g) => g.id !== closingId && g.is_monitored
        );
        setSelectedGroupId(remainingOpen[0]?.id || null);
        if (remainingOpen.length === 0) {
          setMessages([]);
        }
      }
      notifyConversaFavoritesChanged(activeWorkspace.id);
      void queryClient?.invalidateQueries({
        queryKey: conversaFavoritesKeys.workspace(activeWorkspace.id),
      });
      await fetchGroups({ silent: true, force: true });
    } catch (err) {
      console.error("Erro ao encerrar conversa do grupo:", err);
    }
  };

  const handleReopenGroup = async (group: ConversaGroupItem) => {
    if (!activeWorkspace) return;
    try {
      await AXIOS_INSTANCE.patch(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/groups/${group.id}`,
        { is_monitored: true, mark_as_read: true }
      );
      const updatedAll = groups.map((g) =>
        g.id === group.id ? { ...g, is_monitored: true, unread_count: 0 } : g
      );
      setGroups(updatedAll);
      groupsSigRef.current = buildGroupsSignature(updatedAll);
      notifyConversaFavoritesChanged(activeWorkspace.id);
      void queryClient?.invalidateQueries({
        queryKey: conversaFavoritesKeys.workspace(activeWorkspace.id),
      });
      await fetchGroups({ silent: true, force: true });
    } catch (err) {
      console.error("Erro ao reabrir grupo:", err);
    }
  };

  const groupFavoriteOptions = useMemo(() => {
    const opts = [
      { value: "__none__", label: "Nenhum (exibir em Grupos)" },
      ...favoriteGroupFolders.map((f) => ({
        value: f.id,
        label: f.name,
      })),
    ];
    if (
      activeGroup?.favorite_folder_id &&
      !favoriteGroupFolders.some((f) => f.id === activeGroup.favorite_folder_id)
    ) {
      opts.push({
        value: activeGroup.favorite_folder_id,
        label: activeGroup.favorite_folder_name || "Pasta de Favoritos",
      });
    }
    return opts;
  }, [
    favoriteGroupFolders,
    activeGroup?.favorite_folder_id,
    activeGroup?.favorite_folder_name,
  ]);

  const handleChangeGroupFavoriteFolder = async (
    group: ConversaGroupItem,
    nextVal: string
  ) => {
    if (!activeWorkspace || !canEditFavorites || savingFavoriteFolder) return;
    const nextFolderId = !nextVal || nextVal === "__none__" ? null : nextVal;
    if ((group.favorite_folder_id || null) === nextFolderId) return;
    setSavingFavoriteFolder(true);
    setFavoriteFolderError(null);
    try {
      const res = await AXIOS_INSTANCE.patch<ConversaGroupItem>(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/groups/${group.id}`,
        { favorite_folder_id: nextFolderId }
      );
      const updated = res.data;
      const shouldRemoveFromList =
        (!isFavoriteMode && nextFolderId !== null) ||
        (isFavoriteMode && nextFolderId !== favoriteFolderId);
      if (shouldRemoveFromList) {
        const nextGroups = groupsRef.current.filter((g) => g.id !== group.id);
        setGroups(nextGroups);
        groupsSigRef.current = buildGroupsSignature(nextGroups);
        if (selectedGroupIdRef.current === group.id) {
          const remaining = filteredGroups.filter((g) => g.id !== group.id);
          const nextSelected = remaining[0]?.id || nextGroups[0]?.id || null;
          setSelectedGroupId(nextSelected);
          if (!nextSelected) {
            setMessages([]);
          }
        }
      } else {
        const nextGroups = groupsRef.current.map((g) =>
          g.id === group.id ? { ...g, ...updated } : g
        );
        setGroups(nextGroups);
        groupsSigRef.current = buildGroupsSignature(nextGroups);
      }
      notifyConversaFavoritesChanged(activeWorkspace.id);
      void queryClient?.invalidateQueries({
        queryKey: conversaFavoritesKeys.workspace(activeWorkspace.id),
      });
      await fetchGroups({ silent: true, force: true });
    } catch (err) {
      setFavoriteFolderError(
        extractApiError(err, "Não foi possível atualizar a pasta de favoritos.")
      );
    } finally {
      setSavingFavoriteFolder(false);
    }
  };

  const handleOpenAddGroupToFolder = useCallback(async () => {
    if (!activeWorkspace || !favoriteFolderId || !canEditFavorites) return;
    setPickerSearch("");
    setPickerError(null);
    setAssigningPickerGroupIds([]);
    setAddedPickerGroupsCount(0);
    setIsAddToFolderOpen(true);
    setLoadingPickerGroups(true);
    try {
      const res = await AXIOS_INSTANCE.get<ConversaGroupItem[]>(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/groups?include_favorites=true`
      );
      setPickerGroups(Array.isArray(res.data) ? res.data : []);
    } catch (err) {
      setPickerGroups([]);
      setPickerError(
        extractApiError(err, "Não foi possível carregar os grupos disponíveis.")
      );
    } finally {
      setLoadingPickerGroups(false);
    }
  }, [activeWorkspace, favoriteFolderId, canEditFavorites]);

  const handleAssignPickerGroup = async (groupId: string) => {
    if (!activeWorkspace || !favoriteFolderId || assigningPickerGroupIds.includes(groupId)) {
      return;
    }
    setAssigningPickerGroupIds((prev) => (prev.includes(groupId) ? prev : [...prev, groupId]));
    setPickerError(null);
    try {
      await conversaFavoritesApi.assignItem(
        activeWorkspace.id,
        favoriteFolderId,
        groupId
      );
      setPickerGroups((prev) =>
        prev.map((g) =>
          g.id === groupId
            ? {
                ...g,
                favorite_folder_id: favoriteFolderId,
                favorite_folder_name: favoriteFolder?.name ?? g.favorite_folder_name,
              }
            : g
        )
      );
      setAddedPickerGroupsCount((prev) => prev + 1);
      notifyConversaFavoritesChanged(activeWorkspace.id);
      void queryClient?.invalidateQueries({
        queryKey: conversaFavoritesKeys.workspace(activeWorkspace.id),
      });
      await fetchGroups({ silent: true, force: true });
      setSelectedGroupId((curr) => curr || groupId);
    } catch (err) {
      setPickerError(
        extractApiError(err, "Não foi possível adicionar o grupo à pasta.")
      );
    } finally {
      setAssigningPickerGroupIds((prev) => prev.filter((id) => id !== groupId));
    }
  };

  const filteredPickerGroups = useMemo(() => {
    const available = pickerGroups.filter(
      (g) => g.favorite_folder_id !== favoriteFolderId
    );
    const q = pickerSearch.trim().toLowerCase();
    if (!q) return available;
    return available.filter(
      (g) =>
        g.subject.toLowerCase().includes(q) ||
        g.group_jid.toLowerCase().includes(q) ||
        g.instance_name.toLowerCase().includes(q)
    );
  }, [pickerGroups, pickerSearch, favoriteFolderId]);

  const handleAfterGroupMessageSent = useCallback(async () => {
    const gid = selectedGroupIdRef.current;
    if (gid) {
      await fetchGroupMessages(gid, { silent: true, force: true });
    }
    if (activeWorkspace) {
      notifyConversaFavoritesChanged(activeWorkspace.id);
      void queryClient?.invalidateQueries({
        queryKey: conversaFavoritesKeys.workspace(activeWorkspace.id),
      });
    }
    await fetchGroups({ silent: true, force: true });
  }, [activeWorkspace, fetchGroupMessages, fetchGroups, queryClient]);

  const handleSaveGroupMediaDetails = useCallback(
    async (
      item: GalleryMediaItem,
      payload: { caption: string; metadata_json: Record<string, unknown> }
    ) => {
      if (!activeWorkspace || !selectedGroupIdRef.current) return;
      const groupId = selectedGroupIdRef.current;
      const res = await AXIOS_INSTANCE.patch<ConversaGroupMessageItem>(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/groups/${groupId}/messages/${item.messageId}`,
        payload
      );
      setMessages((prev) => {
        const next = prev.map((m) => (m.id === item.messageId ? res.data : m));
        messagesSigRef.current = buildGroupMessagesSignature(next);
        return next;
      });
    },
    [activeWorkspace]
  );

  if (!activeWorkspace) {
    return (
      <div className="p-8 text-center text-sm text-muted-foreground">
        Selecione um workspace para gerenciar os Grupos de WhatsApp.
      </div>
    );
  }

  return (
    <div
      className={cn(
        "flex-1 flex h-full min-h-0 w-full min-w-0 overflow-hidden bg-background",
        isMobile && activeGroup && "max-md:h-dvh"
      )}
    >
      {/* =====================================================================
          COLUNA 1 (SUB-SIDEBAR ESQUERDA): LISTA DE GRUPOS DE WHATSAPP
         ===================================================================== */}
      <aside
        aria-label="Sub-sidebar de grupos de WhatsApp"
        className={cn(
          "w-full md:w-80 lg:w-[340px] h-full border-r border-border bg-muted/20 dark:bg-card/40 flex flex-col shrink-0 z-10",
          activeGroup && "max-md:hidden"
        )}
      >
        <div className="p-2.5 border-b border-border bg-card/50 space-y-2 shrink-0">
          <div className="flex items-center justify-between gap-1.5">
            <div className="flex items-center gap-1.5 min-w-0">
              <span className="text-xs font-bold tracking-tight text-foreground truncate">
                {favoriteFolder ? favoriteFolder.name : "Grupos de WhatsApp"}
              </span>
              <span className="text-[11px] font-mono text-muted-foreground">
                ({filteredGroups.length})
              </span>
            </div>

            <div className="flex items-center gap-1 shrink-0">
              {!isFavoriteMode ? (
                <Button
                  type="button"
                  variant={isCreateGroupOpen ? "default" : "outline"}
                  size="sm"
                  data-testid="conversa-groups-new-btn"
                  onClick={handleOpenCreateGroup}
                  title="Criar novo grupo no WhatsApp"
                  className="h-7 px-2.5 text-[11px]"
                >
                  <span>Novo</span>
                </Button>
              ) : canEditFavorites ? (
                <Button
                  type="button"
                  variant={isAddToFolderOpen ? "default" : "outline"}
                  size="sm"
                  data-testid="conversa-favorites-add-group-btn"
                  onClick={() => void handleOpenAddGroupToFolder()}
                  title="Adicionar grupo à pasta de favoritos"
                  className="h-7 px-2 text-[11px] gap-1"
                >
                  <IconPlus size={13} />
                  <span>Adicionar</span>
                </Button>
              ) : null}
              <Button
                type="button"
                variant={showAdvancedFilters ? "default" : "outline"}
                size="sm"
                onClick={() => setShowAdvancedFilters((prev) => !prev)}
                title={
                  isFavoriteMode
                    ? "Filtrar por instância"
                    : "Filtrar por instância ou grupos arquivados"
                }
                aria-label="Filtros avançados"
                className="h-7 w-7 p-0"
              >
                <IconFilter size={13} />
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => void fetchGroups({ force: true })}
                title="Atualizar grupos"
                aria-label="Atualizar grupos"
                className="h-7 w-7 p-0"
              >
                <IconRefresh size={13} />
              </Button>
            </div>
          </div>

          <ClearableInput
            placeholder="Buscar assunto, JID ou instância..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            onClear={() => setSearchQuery("")}
            leftIcon={<IconSearch size={13} />}
            className="h-8 text-xs"
          />

          {/* Abas Rápidas de Grupos Ativos (paridade total com Caixa de Entrada) */}
          <div className="grid grid-cols-2 gap-1 rounded-lg bg-muted/60 p-0.5 text-[11px]">
            {(
              [
                {
                  id: "open",
                  label: isFavoriteMode
                    ? `Favoritos (${counts.open})`
                    : `Ativos (${counts.open})`,
                },
                { id: "unread", label: `Não lidos (${counts.unread})` },
              ] as Array<{ id: GroupStatusTabFilter; label: string }>
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setStatusFilter(tab.id)}
                className={cn(
                  "rounded-md py-1 font-medium transition-colors truncate px-1",
                  statusFilter === tab.id
                    ? "bg-background text-foreground shadow-2xs font-semibold"
                    : "text-muted-foreground hover:text-foreground"
                )}
              >
                {tab.label}
              </button>
            ))}
          </div>

          {/* Filtros Avançados Retráteis (Instância + Arquivados) */}
          {showAdvancedFilters && (
            <div className="pt-1.5 border-t border-border/60 space-y-2">
              {instanceFilterOptions.length > 2 && (
                <SearchableSelect
                  options={instanceFilterOptions}
                  value={instanceFilter}
                  onChange={setInstanceFilter}
                  placeholder="Filtrar instância"
                />
              )}
              {!isFavoriteMode && (
                <div className="flex items-center justify-between text-xs text-muted-foreground px-0.5">
                  <span>Incluir grupos arquivados ({counts.archived})</span>
                  <Switch
                    checked={includeArchived}
                    onCheckedChange={setIncludeArchived}
                    aria-label="Incluir grupos arquivados"
                  />
                </div>
              )}
            </div>
          )}
        </div>

        {/* Lista Rolável 100% Altura de Grupos (Memoizada) */}
        <div className="flex-1 overflow-y-auto divide-y divide-border/50 min-h-0">
          <GroupListItems
            workspaceId={activeWorkspace.id}
            loadingGroups={loadingGroups}
            groups={filteredGroups}
            selectedGroupId={selectedGroupId}
            onSelectGroup={handleSelectGroup}
            favoriteMode={isFavoriteMode}
            canAddFavoriteItem={canEditFavorites}
            onOpenAddFavoriteItem={() => void handleOpenAddGroupToFolder()}
          />
        </div>
      </aside>

      {/* =====================================================================
          COLUNA 2 (CANVAS CENTRAL 100% ALTURA): TIMELINE DO GRUPO + COMPOSER ISOLADO
         ===================================================================== */}
      <section
        onDragOver={(e) => {
          if (!activeGroup || !activeGroupPermission.canSend) return;
          if (Array.from(e.dataTransfer?.types || []).includes("Files")) {
            e.preventDefault();
            if (!isDraggingOverChat) setIsDraggingOverChat(true);
          }
        }}
        onDragLeave={(e) => {
          const nextTarget = e.relatedTarget as Node | null;
          if (!nextTarget || !e.currentTarget.contains(nextTarget)) {
            setIsDraggingOverChat(false);
          }
        }}
        onDrop={(e) => {
          if (!activeGroup || !activeGroupPermission.canSend) return;
          if (e.dataTransfer?.files?.length) {
            e.preventDefault();
            setIsDraggingOverChat(false);
            composerRef.current?.enqueueDroppedFiles(Array.from(e.dataTransfer.files));
          } else {
            setIsDraggingOverChat(false);
          }
        }}
        className={cn(
          "relative flex-1 flex flex-col h-full min-w-0 bg-background overflow-hidden",
          isMobile && activeGroup && "max-md:h-dvh",
          !activeGroup && "max-md:hidden"
        )}
      >
        {!activeGroup ? (
          <div className="relative flex-1 flex flex-col items-center justify-center p-8 text-center">
            <div className="h-12 w-12 rounded-2xl bg-primary/10 text-primary border border-primary/20 flex items-center justify-center mb-3">
              <IconUsersGroup className="h-6 w-6" />
            </div>
            <h2 className="text-base font-semibold text-foreground">
              Selecione um grupo na sub-sidebar
            </h2>
            <p className="text-xs text-muted-foreground max-w-sm mt-1">
              Escolha um grupo de WhatsApp à esquerda para acompanhar os participantes e o histórico de mensagens em tempo real.
            </p>
          </div>
        ) : (
          <>
            <header className="max-md:pt-safe border-b border-border bg-card/60 shrink-0">
              <div className="min-h-14 py-1.5 px-2.5 md:px-4 flex items-center justify-between gap-2 md:gap-3">
              <div className="flex flex-1 items-center gap-2 md:gap-2.5 min-w-0">
                <button
                  type="button"
                  onClick={() => {
                    setSelectedGroupId(null);
                    setIsFichaOpen(false);
                  }}
                  className="md:hidden h-10 w-10 flex items-center justify-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground shrink-0"
                  aria-label="Voltar para a lista de grupos"
                >
                  <IconChevronLeft size={20} />
                </button>

                <button
                  type="button"
                  onClick={() => setIsFichaOpen(true)}
                  title="Clique para abrir a Ficha do Grupo"
                  aria-label={`Abrir Ficha do grupo ${activeGroup.subject}`}
                  className="flex flex-1 items-center gap-2 md:gap-2.5 min-w-0 text-left rounded-md py-1 pr-1.5 md:pr-2 -ml-1 pl-1 hover:bg-muted/60 transition-colors cursor-pointer"
                >
                  <ContactAvatar
                    workspaceId={activeWorkspace.id}
                    name={activeGroup.subject}
                    seed={activeGroup.group_jid}
                    avatarTarget={activeGroup.group_jid}
                    size="md"
                    shape="rounded"
                  />

                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5">
                      <IconBrandWhatsapp className="h-4 w-4 text-emerald-600 shrink-0" />
                      <h2 className="text-sm font-semibold text-foreground truncate">
                        {activeGroup.subject}
                      </h2>
                    </div>
                    <p className="text-[11px] text-muted-foreground truncate">
                      <span className="font-mono">{activeGroup.group_jid}</span> · Instância:{" "}
                      <span className="font-medium text-foreground">
                        {activeGroup.instance_name}
                      </span>{" "}
                      · {activeGroup.participant_count} participantes
                    </p>
                  </div>
                </button>
              </div>

              <div className="hidden md:flex items-center gap-2 shrink-0">
                {activeGroupPermission.canSend && (
                  <GroupQuickActionsPlusMenu actions={groupQuickSendActions} />
                )}

                {!isFavoriteMode && !activeGroup.favorite_folder_id && (
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() =>
                      activeGroup.is_monitored
                        ? void handleCloseGroup(activeGroup)
                        : void handleReopenGroup(activeGroup)
                    }
                    title={
                      activeGroup.is_monitored
                        ? "Encerrar conversa do grupo, marcar mensagens como lidas e arquivar até nova interação"
                        : "Reabrir conversa do grupo para a lista Ativos"
                    }
                    className="h-8 text-xs"
                  >
                    <IconCheck className="mr-1 h-3.5 w-3.5" />
                    {activeGroup.is_monitored ? "Encerrar" : "Reabrir"}
                  </Button>
                )}

                <Button
                  type="button"
                  variant={isFichaOpen ? "default" : "outline"}
                  size="sm"
                  onClick={toggleFichaPanel}
                  title={
                    isFichaOpen
                      ? "Ocultar Ficha do Grupo"
                      : "Mostrar Ficha do Grupo"
                  }
                  aria-label="Alternar painel da Ficha do Grupo"
                  className="h-8 px-2.5 text-xs gap-1.5"
                >
                  {isFichaOpen ? (
                    <IconLayoutSidebarRightCollapse size={15} />
                  ) : (
                    <IconLayoutSidebarRightExpand size={15} />
                  )}
                  <span className="hidden md:inline">Ficha</span>
                </Button>
              </div>

              {/* Menu Mobile Estilo WhatsApp: ações condensadas em [⋮] liberando largura para o nome do grupo */}
              <div
                data-testid="groups-mobile-header-menu"
                className="flex md:hidden items-center shrink-0"
              >
                <ActionMenu align="right" title="Ações do grupo">
                  {activeGroupPermission.canSend &&
                    groupQuickSendActions.map((action) => (
                      <ActionMenuItem
                        key={action.id}
                        icon={action.icon}
                        onClick={action.onSelect}
                      >
                        {action.label}
                      </ActionMenuItem>
                    ))}
                  <ActionMenuItem
                    icon={
                      isFichaOpen ? (
                        <IconLayoutSidebarRightCollapse className="h-4 w-4" />
                      ) : (
                        <IconLayoutSidebarRightExpand className="h-4 w-4" />
                      )
                    }
                    onClick={toggleFichaPanel}
                  >
                    {isFichaOpen ? "Ocultar Ficha" : "Ver Ficha"}
                  </ActionMenuItem>
                  {!isFavoriteMode && !activeGroup.favorite_folder_id && (
                    <ActionMenuItem
                      icon={<IconCheck className="h-4 w-4" />}
                      onClick={() =>
                        activeGroup.is_monitored
                          ? void handleCloseGroup(activeGroup)
                          : void handleReopenGroup(activeGroup)
                      }
                    >
                      {activeGroup.is_monitored ? "Encerrar grupo" : "Reabrir grupo"}
                    </ActionMenuItem>
                  )}
                </ActionMenu>
              </div>
              </div>
            </header>

            {isDraggingOverChat && (
              <div className="pointer-events-none absolute inset-x-3 top-16 bottom-3 z-30 rounded-2xl border-2 border-dashed border-primary bg-background/85 backdrop-blur-xs flex flex-col items-center justify-center p-6 text-center shadow-lg">
                <IconPhoto className="h-9 w-9 text-primary mb-2" />
                <p className="text-sm font-semibold text-foreground">
                  Solte o(s) arquivo(s) aqui para pré-visualizar no grupo
                </p>
                <p className="text-xs text-muted-foreground mt-0.5">
                  Imagens, vídeos, áudios e documentos até 25 MB
                </p>
              </div>
            )}

            <div className="relative flex-1 min-h-0 flex flex-col overflow-hidden">
              <div
                ref={messagesContainerRef}
                data-chat-font-size={chatFontSize}
                style={{ "--sf-chat-font-size": `${chatFontSize}px` } as React.CSSProperties}
                className="flex-1 overflow-y-auto p-4 md:p-6 space-y-3 bg-muted/10 min-h-0"
              >
                <GroupMessageTimeline
                  loadingMessages={loadingMessages}
                  totalCount={messages.length}
                  hiddenCount={hiddenMessagesCount}
                  allMessages={messages}
                  visibleMessages={displayedMessages}
                  participants={participants}
                  groupParticipantCount={activeGroup?.participant_count ?? 1}
                  highlightedMsgId={highlightedMsgId}
                  mediaIndexByMessageId={mediaIndexByMessageId}
                  groupSubject={activeGroup?.subject}
                  contactCards={contactCardsConfig}
                  onLoadOlderMessages={handleLoadOlderMessages}
                  onOpenLightbox={setLightboxIndex}
                  onOpenStoredFileStudio={handleOpenStoredFileStudio}
                  onOpenPdfViewer={setPdfViewerTarget}
                  onShowMessageInfo={setMessageInfoTarget}
                  onReplyMessage={handleSelectReplyMessage}
                  onForwardMessage={handleOpenForwardMessages}
                  onJumpToMessage={handleJumpToMessage}
                  transcribingIds={transcribingIds}
                  transcriptionErrorsById={transcriptionErrorsById}
                  onTranscribeMessage={handleTranscribeMessage}
                  onConfigureProviders={handleConfigureProviders}
                  canStartDirectChat={canStartDirectChat}
                  canSendMessages={activeGroupPermission.canSend}
                  canReactMessages={activeGroupPermission.isParticipant}
                  openingDirectChatKey={openingDirectChatKey}
                  onOpenSenderDirectChat={(target) => void handleOpenSenderDirectChat(target)}
                  canMutateStickersAndReactions={canEditFavorites}
                  favoriteStickerIds={favoriteStickerIds}
                  onReactMessage={(msg, emoji) => void handleReactMessage(msg, emoji)}
                  onOpenReactionPicker={(msg) => setReactionPickerTarget(msg)}
                  onToggleStickerFavorite={(sfId, nextFav) =>
                    void handleToggleTimelineStickerFavorite(sfId, nextFav)
                  }
                  onSaveStickerToPack={(msg) => {
                    if (msg.stored_file_id && msg.media_url) {
                      setSaveStickerTarget({
                        storedFileId: msg.stored_file_id,
                        mediaUrl: msg.media_url,
                      });
                    }
                  }}
                />
                <div ref={messagesEndRef} />
              </div>

              {directChatError && (
                <div
                  role="alert"
                  className="mx-4 mb-2 rounded-md border border-destructive/40 bg-destructive/10 px-3 py-1.5 text-xs text-destructive flex items-center justify-between gap-2"
                >
                  <span>{directChatError}</span>
                  <button
                    type="button"
                    onClick={() => setDirectChatError(null)}
                    className="text-destructive/80 hover:text-destructive"
                    aria-label="Dispensar alerta de conversa direta"
                  >
                    <IconX size={13} />
                  </button>
                </div>
              )}

              <div className="shrink-0 max-md:pb-safe [&_textarea]:max-md:text-base [&_input]:max-md:text-base">
                {activeGroupPermission.canSend ? (
                  <ChatConversationComposer
                    ref={composerRef}
                    workspaceId={activeWorkspace.id}
                    entityKey={activeGroup.id}
                    postMessagesUrl={`/api/v1/workspaces/${activeWorkspace.id}/conversa/groups/${activeGroup.id}/messages`}
                    mentionParticipants={participants}
                    templateContext={{
                      contactName: activeGroup.subject || null,
                      workspaceName: activeWorkspace.name || null,
                      agentName: operatorName || null,
                    }}
                    replyTarget={replyTarget}
                    canManageStickers={canEditFavorites}
                    onCancelReply={() => setReplyTarget(null)}
                    onOptimisticSendStart={({ tempId, body, createdAt }) => {
                      const gid = selectedGroupIdRef.current;
                      if (!gid) return;
                      setPendingMessages((prev) => [
                        ...prev,
                        {
                          id: tempId,
                          group_id: gid,
                          sender_jid: "operator@softforge",
                          sender_name: operatorName || "Operador",
                          direction: "outbound",
                          message_type: "text",
                          body,
                          status: "pending",
                          created_at: createdAt,
                        },
                      ]);
                    }}
                    onOptimisticSendEnd={(tempId) => {
                      setPendingMessages((prev) => prev.filter((pm) => pm.id !== tempId));
                    }}
                    onMessageSent={handleAfterGroupMessageSent}
                  />
                ) : (
                  <div
                    data-testid="group-send-restricted-banner"
                    role="status"
                    className="flex items-center justify-center gap-2 border-t border-border bg-muted/40 px-4 py-3.5 text-center text-xs text-muted-foreground"
                  >
                    <IconLock size={15} stroke={1.8} className="shrink-0 text-muted-foreground" />
                    <span>
                      {activeGroupPermission.reason === "not_participant"
                        ? "Você não pode enviar mensagens porque não participa mais deste grupo."
                        : "Somente administradores podem enviar mensagens neste grupo."}
                    </span>
                  </div>
                )}
              </div>
            </div>

            <ChatGalleryModal
              open={isGalleryOpen}
              onClose={() => setIsGalleryOpen(false)}
              title={activeGroup.subject}
              mediaItems={gallery.mediaItems}
              audioItems={gallery.audioItems}
              docItems={gallery.docItems}
              linkItems={gallery.linkItems}
              onSelectMedia={(index: number) => {
                setIsGalleryOpen(false);
                setLightboxIndex(index);
              }}
              onOpenDocument={(doc: GalleryDocItem) => {
                const matched = messages.find((item) => item.id === doc.messageId);
                if (isPdfDocument(doc.ext, doc.mimeType) && doc.url) {
                  setIsGalleryOpen(false);
                  if (matched) {
                    setPdfViewerTarget(matched);
                  }
                  return;
                }
                if (doc.storedFileId) {
                  setIsGalleryOpen(false);
                  void handleOpenStoredFileStudio(doc.storedFileCode || doc.storedFileId);
                  return;
                }
                if (doc.url) {
                  void downloadChatMediaFile(doc.url, doc.fileName);
                }
              }}
              onJumpToMessage={handleJumpToMessage}
              onForwardMessage={handleOpenForwardByMessageId}
            />

            {lightboxIndex !== null && gallery.mediaItems.length > 0 && (
              <ChatMediaLightbox
                items={gallery.mediaItems}
                activeIndex={lightboxIndex}
                onClose={() => setLightboxIndex(null)}
                onChangeIndex={setLightboxIndex}
                onJumpToMessage={handleJumpToMessage}
                onForwardMessage={handleOpenForwardByMessageId}
                onSaveMediaDetails={handleSaveGroupMediaDetails}
                onOpenStoredFileStudio={(fileCodeOrId) => {
                  setLightboxIndex(null);
                  void handleOpenStoredFileStudio(fileCodeOrId);
                }}
                onOpenGalleryGrid={() => {
                  setLightboxIndex(null);
                  setIsGalleryOpen(true);
                }}
              />
            )}
          </>
        )}
      </section>

      {/* =====================================================================
          COLUNA 3 (PAINEL DIREITO RETRÁTIL): FICHA DO GRUPO (ESTILO WHATSAPP WEB)
         ===================================================================== */}
      {isFichaOpen && activeGroup && (
        <aside
          aria-label="Ficha do Grupo"
          className="w-80 h-full border-l border-border bg-card/40 flex flex-col shrink-0 overflow-hidden max-xl:fixed max-xl:right-0 max-xl:top-[var(--sf-shell-top-offset,48px)] max-xl:bottom-0 max-xl:z-30 max-xl:bg-card max-xl:shadow-xl max-md:inset-0 max-md:w-full max-md:top-0 max-md:z-50 max-md:bg-background max-md:pt-safe max-md:pb-safe"
        >
          <div className="h-14 px-4 border-b border-border flex items-center justify-between shrink-0 bg-card/60">
            <div className="flex items-center gap-2 min-w-0">
              <IconUsersGroup className="h-4 w-4 text-primary shrink-0" />
              <span className="text-xs font-bold tracking-tight text-foreground truncate">
                Dados do Grupo
              </span>
            </div>
            <button
              type="button"
              onClick={toggleFichaPanel}
              title="Fechar painel da Ficha do Grupo"
              aria-label="Fechar painel da Ficha do Grupo"
              className="h-9 w-9 flex items-center justify-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              <IconX size={16} />
            </button>
          </div>

          <div className="flex-1 overflow-y-auto px-3.5 py-3 space-y-3 min-h-0">
            {/* Hero Estilo WhatsApp Web: Avatar Acima do Nome + Zoom Lightbox */}
            <div className="flex flex-col items-center text-center pb-2.5 border-b border-border/60">
              <FichaAvatarHero
                entityKey={activeGroup.id}
                workspaceId={activeWorkspace.id}
                name={activeGroup.subject}
                seed={activeGroup.group_jid}
                avatarTarget={activeGroup.group_jid}
                subtitle={activeGroup.group_jid}
                zoomLabel={`Ampliar foto do grupo ${activeGroup.subject}`}
                staticLabel={`Avatar do grupo ${activeGroup.subject}`}
                zoomTitle="Clique para ampliar a foto do grupo"
                emptyTitle="Grupo sem foto de perfil disponível"
              />

              <h3 className="mt-2 text-sm sm:text-base font-bold text-foreground leading-tight break-words max-w-full">
                {activeGroup.subject}
              </h3>
              <p className="mt-0.5 text-xs text-muted-foreground">
                Grupo · {activeGroup.participant_count} participantes
              </p>
              <p className="mt-0.5 text-[11px] font-mono text-muted-foreground/80 break-all">
                {activeGroup.group_jid}
              </p>

              <div
                role="toolbar"
                aria-label="Ações rápidas do grupo"
                data-testid="group-ficha-toolbar"
                className="mt-2 inline-flex items-center gap-0.5 rounded-lg border border-border bg-card p-0.5 shadow-2xs"
              >
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  data-testid="group-ficha-rename-btn"
                  onClick={handleOpenRenameGroup}
                  title="Renomear Grupo"
                  aria-label="Renomear Grupo"
                  className="h-7 w-7 p-0 text-muted-foreground hover:text-primary"
                >
                  <IconEdit size={15} />
                </Button>

                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  data-testid="group-ficha-gallery-btn"
                  onClick={() => setIsGalleryOpen(true)}
                  title={
                    gallery.totalCount > 0
                      ? `Galeria deste grupo (${gallery.totalCount})`
                      : "Galeria deste grupo"
                  }
                  aria-label="Abrir galeria pela Ficha"
                  className="h-7 w-7 p-0 text-muted-foreground hover:text-primary"
                >
                  <IconPhoto size={15} />
                </Button>
              </div>
            </div>

            {activeGroup.description && activeGroup.description.trim() && (
              <div className="space-y-1.5 border-b border-border/60 pb-3">
                <div className="text-xs font-semibold text-foreground">
                  Descrição do Grupo
                </div>
                <p className="text-xs text-muted-foreground whitespace-pre-wrap break-words leading-relaxed">
                  {activeGroup.description}
                </p>
              </div>
            )}

            <div className="space-y-2.5 text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="text-muted-foreground">Instância WhatsApp:</span>
                <span className="font-mono font-medium text-foreground truncate">
                  {activeGroup.instance_name}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="text-muted-foreground">Mensagens sincronizadas:</span>
                <span className="font-mono font-medium text-foreground">
                  {messages.length}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="text-muted-foreground">Mídias, docs e links:</span>
                <button
                  type="button"
                  onClick={() => setIsGalleryOpen(true)}
                  className="font-mono font-semibold text-primary hover:underline cursor-pointer"
                >
                  {gallery.totalCount} item(ns)
                </button>
              </div>
              <div
                data-testid="group-ficha-send-permission"
                className="flex items-center justify-between gap-2"
              >
                <span className="text-muted-foreground">Envio de mensagens:</span>
                <span className="font-medium text-foreground">
                  {!activeGroupPermission.isParticipant
                    ? "Você não participa mais"
                    : activeGroup.is_announce
                      ? "Somente administradores"
                      : "Todos os participantes"}
                </span>
              </div>
              {!isFavoriteMode && !activeGroup.favorite_folder_id && (
                <div className="pt-2 border-t border-border/60 flex items-center justify-between gap-2">
                  <div>
                    <div className="font-semibold text-foreground">
                      Conversa ativa na sub-sidebar
                    </div>
                    <div className="text-[11px] text-muted-foreground">
                      Exibir na aba Ativos (desligar encerra e arquiva o grupo)
                    </div>
                  </div>
                  <Switch
                    checked={activeGroup.is_monitored}
                    onCheckedChange={() =>
                      activeGroup.is_monitored
                        ? void handleCloseGroup(activeGroup)
                        : void handleReopenGroup(activeGroup)
                    }
                    aria-label="Monitorar grupo na sub-sidebar ativa"
                  />
                </div>
              )}

              <div
                data-testid="group-ficha-favorite-section"
                className="pt-2.5 border-t border-border/60 space-y-1.5"
              >
                <div className="font-semibold text-foreground">
                  Pasta de Favoritos
                </div>
                <SearchableSelect
                  options={groupFavoriteOptions}
                  value={activeGroup.favorite_folder_id || "__none__"}
                  onChange={(val) =>
                    void handleChangeGroupFavoriteFolder(activeGroup, val)
                  }
                  clearable={false}
                  disabled={!canEditFavorites || savingFavoriteFolder}
                  placeholder="Nenhum (exibir em Grupos)"
                />
                {favoriteFolderError && (
                  <p role="alert" className="text-[11px] text-destructive">
                    {favoriteFolderError}
                  </p>
                )}
              </div>

              <div
                data-testid="group-ficha-participants"
                className="pt-3 border-t border-border/60 space-y-2"
              >
                <div className="flex items-center justify-between gap-2 text-xs font-semibold text-foreground">
                  <div className="flex items-center gap-1.5 min-w-0">
                    <span>Participantes</span>
                    <span className="font-mono text-[11px] text-muted-foreground">
                      ({participants.length})
                    </span>
                  </div>
                  <Button
                    type="button"
                    variant={isAddParticipantsOpen ? "default" : "outline"}
                    size="sm"
                    data-testid="group-ficha-add-participants-btn"
                    onClick={() => {
                      setIsAddParticipantsOpen((prev) => !prev);
                      setDrawerAddParticipants([]);
                      setAddParticipantsError(null);
                      setAddParticipantsNotice(null);
                    }}
                    className="h-6 px-2 text-[11px]"
                  >
                    Adicionar
                  </Button>
                </div>

                {addParticipantsNotice && (
                  <div
                    role="status"
                    data-testid="group-ficha-add-participants-notice"
                    className="rounded-md border border-border bg-muted/60 px-2.5 py-1.5 text-[11px] text-foreground"
                  >
                    {addParticipantsNotice}
                  </div>
                )}

                {isAddParticipantsOpen && (
                  <div className="rounded-lg border border-border bg-muted/25 p-2.5 space-y-2">
                    <GroupParticipantPicker
                      workspaceId={activeWorkspace.id}
                      instanceName={activeGroup.instance_name}
                      selected={drawerAddParticipants}
                      onChange={setDrawerAddParticipants}
                      excludePhones={existingGroupParticipantPhones}
                      compact
                      disabled={addingParticipants}
                      onCheckingChange={setCheckingDrawerParticipant}
                      searchPlaceholder="Buscar contato para adicionar..."
                    />

                    {addParticipantsError && (
                      <div
                        role="alert"
                        data-testid="group-ficha-add-participants-error"
                        className="rounded-md border border-destructive/30 bg-destructive/10 px-2.5 py-1.5 text-[11px] text-destructive"
                      >
                        {addParticipantsError}
                      </div>
                    )}

                    <div className="flex items-center justify-end gap-1.5">
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => {
                          setIsAddParticipantsOpen(false);
                          setDrawerAddParticipants([]);
                          setAddParticipantsError(null);
                        }}
                        disabled={addingParticipants}
                        className="h-7 px-2.5 text-[11px]"
                      >
                        Cancelar
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        data-testid="group-ficha-confirm-add-btn"
                        onClick={() => void handleAddGroupParticipants()}
                        disabled={
                          addingParticipants ||
                          checkingDrawerParticipant ||
                          drawerAddParticipants.length === 0
                        }
                        className="h-7 px-2.5 text-[11px]"
                      >
                        {addingParticipants ? "Adicionando..." : "Adicionar"}
                      </Button>
                    </div>
                  </div>
                )}

                {loadingParticipants && participants.length === 0 ? (
                  <p className="text-[11px] text-muted-foreground py-2">
                    Carregando participantes...
                  </p>
                ) : participants.length === 0 ? (
                  <p className="text-[11px] text-muted-foreground py-1">
                    Nenhum participante sincronizado ainda.
                  </p>
                ) : (
                  <div className="divide-y divide-border/50 rounded-lg border border-border/60 bg-card max-h-72 overflow-y-auto">
                    {participants.map((p) => {
                      const personDiff =
                        p.person_name && p.person_name.trim() !== p.display_name.trim()
                          ? p.person_name.trim()
                          : null;
                      const participantMeta = [personDiff, p.phone].filter(Boolean).join(" · ");
                      return (
                        <div
                          key={`${p.jid}-${p.mention_token}`}
                          className="flex items-center justify-between gap-2 px-2.5 py-2"
                        >
                          <div className="flex items-center gap-2 min-w-0">
                            <ContactAvatar
                              workspaceId={activeWorkspace.id}
                              name={p.display_name}
                              seed={p.jid || p.mention_token}
                              avatarTarget={p.phone || p.jid}
                              size="sm"
                              className={getContactPersonAvatarRingClass({
                                personId: p.person_id,
                                personName: p.person_name,
                                organizationPersonId: p.organization_person_id,
                                organizationPersonName: p.organization_person_name,
                              })}
                            />
                            <div className="min-w-0">
                              <div className="flex items-center gap-1 min-w-0">
                                <span className="text-xs font-medium text-foreground truncate">
                                  {p.display_name}
                                </span>
                                <ContactPersonLinkIcon
                                  size={13}
                                  personId={p.person_id}
                                  personName={p.person_name}
                                  organizationPersonId={p.organization_person_id}
                                  organizationPersonName={p.organization_person_name}
                                />
                              </div>
                              {participantMeta ? (
                                <div className="text-[10px] font-mono text-muted-foreground truncate">
                                  {participantMeta}
                                </div>
                              ) : null}
                            </div>
                          </div>
                          <div className="flex items-center gap-1 shrink-0">
                            {p.is_me && (
                              <span className="text-[10px] font-medium px-1.5 py-0.5 rounded bg-primary/10 text-primary">
                                Você
                              </span>
                            )}
                            {(p.is_super_admin || p.is_admin) && (
                              <span className="text-[10px] font-medium px-1.5 py-0.5 rounded bg-emerald-500/10 text-emerald-700 dark:text-emerald-300">
                                {p.is_super_admin ? "Super Admin" : "Admin"}
                              </span>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            </div>
          </div>
        </aside>
      )}

      <Modal
        open={isRenameGroupOpen}
        onClose={() => setIsRenameGroupOpen(false)}
        title="Renomear Grupo"
        size="sm"
        footer={
          <div className="flex items-center justify-end gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setIsRenameGroupOpen(false)}
              disabled={renamingGroup}
            >
              Cancelar
            </Button>
            <Button
              type="submit"
              form="rename-conversa-group-form"
              size="sm"
              disabled={renamingGroup || !renameSubject.trim()}
            >
              {renamingGroup ? "Salvando..." : "Salvar"}
            </Button>
          </div>
        }
      >
        <form
          id="rename-conversa-group-form"
          onSubmit={handleSaveRenameGroup}
          className="space-y-3"
        >
          {renameError ? (
            <div
              role="alert"
              className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
            >
              {renameError}
            </div>
          ) : null}

          <div className="space-y-1">
            <label
              htmlFor="rename-group-subject-input"
              className="text-xs font-normal text-muted-foreground"
            >
              Nome do grupo no WhatsApp *
            </label>
            <ClearableInput
              id="rename-group-subject-input"
              placeholder="Ex: Equipe Comercial"
              value={renameSubject}
              onChange={(e) => setRenameSubject(e.target.value)}
              onClear={() => setRenameSubject("")}
              maxLength={100}
              required
            />
          </div>
        </form>
      </Modal>

      <Modal
        open={isCreateGroupOpen}
        onClose={() => {
          if (!creatingGroup) setIsCreateGroupOpen(false);
        }}
        title="Criar Grupo"
        size="sm"
        footer={
          <div className="flex items-center justify-end gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setIsCreateGroupOpen(false)}
              disabled={creatingGroup}
            >
              Cancelar
            </Button>
            <Button
              type="submit"
              form="create-whatsapp-group-form"
              size="sm"
              data-testid="create-group-submit-btn"
              disabled={
                creatingGroup ||
                checkingCreateParticipant ||
                !newSubject.trim() ||
                createParticipants.length === 0
              }
            >
              {creatingGroup ? "Criando..." : "Criar Grupo"}
            </Button>
          </div>
        }
      >
        <form
          id="create-whatsapp-group-form"
          onSubmit={handleCreateGroup}
          className="space-y-3"
        >
          {createGroupError && (
            <div
              role="alert"
              data-testid="create-group-error"
              className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
            >
              {createGroupError}
            </div>
          )}

          <div className="space-y-1">
            <label
              htmlFor="create-group-subject-input"
              className="text-xs font-normal text-muted-foreground"
            >
              Nome do Grupo *
            </label>
            <ClearableInput
              id="create-group-subject-input"
              placeholder="Ex: Equipe Comercial"
              value={newSubject}
              onChange={(e) => setNewSubject(e.target.value)}
              onClear={() => setNewSubject("")}
              maxLength={100}
              disabled={creatingGroup}
              required
            />
          </div>

          <div className="space-y-1">
            <span className="text-xs font-normal text-muted-foreground">
              Contato *
            </span>
            <GroupParticipantPicker
              workspaceId={activeWorkspace.id}
              instanceName={effectiveCreateInstance}
              selected={createParticipants}
              onChange={setCreateParticipants}
              disabled={creatingGroup}
              onCheckingChange={setCheckingCreateParticipant}
            />
          </div>

          {connectedInstances.length > 1 && (
            <div className="space-y-1">
              <span className="text-xs font-normal text-muted-foreground">
                Instância WhatsApp
              </span>
              <SearchableSelect
                options={connectedInstances.map((i) => ({
                  value: i.name,
                  label: i.name,
                }))}
                value={effectiveCreateInstance}
                onChange={setSelectedCreateInstance}
                placeholder="Selecionar instância"
              />
            </div>
          )}
        </form>
      </Modal>

      <AttachmentModal
        open={studioOpen}
        onClose={() => {
          setStudioOpen(false);
          setStudioFile(null);
        }}
        workspaceId={activeWorkspace.id}
        initialFile={studioFile}
        onSaved={(saved) => {
          setStudioFile(saved);
          if (selectedGroupId) void fetchGroupMessages(selectedGroupId, { force: true });
        }}
        onDeleted={() => {
          setStudioOpen(false);
          setStudioFile(null);
          if (selectedGroupId) void fetchGroupMessages(selectedGroupId, { force: true });
        }}
      />

      <ChatInsertContactModal
        open={Boolean(insertContactDraft)}
        workspaceId={activeWorkspace.id}
        defaultChannel="whatsapp"
        draft={insertContactDraft}
        existingPersons={contactDirectory.persons}
        onClose={() => setInsertContactDraft(null)}
        onSaved={(saved) => {
          upsertSavedContact(saved);
          setInsertContactDraft(null);
          void refreshDirectory();
        }}
      />

      <ForwardMessageModal
        open={Boolean(forwardPayload)}
        workspaceId={activeWorkspace.id}
        payload={forwardPayload}
        onClose={() => setForwardPayload(null)}
        onForwarded={() => {
          void handleAfterGroupMessageSent();
        }}
      />

      {activeGroup && (
        <GroupContactDataModal
          open={isContactDataModalOpen && activeGroupPermission.canSend}
          onClose={() => setIsContactDataModalOpen(false)}
          workspaceId={activeWorkspace.id}
          groupId={activeGroup.id}
          groupName={activeGroup.subject}
          operatorName={operatorName}
          onInsertDraft={(text) => {
            composerRef.current?.insertText(text);
            composerRef.current?.focusInput();
          }}
          onSentMessage={handleAfterGroupMessageSent}
        />
      )}

      {pdfViewerTarget && (() => {
        const viewerMeta = resolveChatDocumentMeta(
          pdfViewerTarget.body,
          pdfViewerTarget.media_url,
          pdfViewerTarget.media_mime_type,
          pdfViewerTarget.media_filename,
          pdfViewerTarget.caption
        );
        return (
          <ChatPdfViewerModal
            open
            onClose={() => setPdfViewerTarget(null)}
            url={pdfViewerTarget.media_url || null}
            fileName={viewerMeta.displayTitle}
            pageCount={pdfViewerTarget.media_page_count}
            fileSizeBytes={pdfViewerTarget.media_file_size_bytes}
            onDownload={
              pdfViewerTarget.media_url
                ? () => {
                    void downloadChatMediaFile(
                      pdfViewerTarget.media_url!,
                      buildFriendlyMediaFilename({
                        mediaType: pdfViewerTarget.message_type,
                        contactName:
                          resolveGroupMessageSenderDisplayName(
                            pdfViewerTarget,
                            participantLookup
                          ) || activeGroup?.subject,
                        createdAt: pdfViewerTarget.created_at,
                        mediaFilename: pdfViewerTarget.media_filename,
                        mediaMimeType: pdfViewerTarget.media_mime_type,
                        mediaUrl: pdfViewerTarget.media_url,
                      })
                    );
                  }
                : undefined
            }
            onForward={
              !pdfViewerTarget.media_deleted
                ? () => handleOpenForwardMessages([pdfViewerTarget])
                : undefined
            }
          />
        );
      })()}

      <ChatMessageInfoModal
        open={Boolean(messageInfoTarget)}
        onClose={() => setMessageInfoTarget(null)}
        mode="group"
        previewText={
          messageInfoTarget ? buildMessageReplyPreviewText(messageInfoTarget) : ""
        }
        sentAt={messageInfoTarget?.created_at}
        messageCode={messageInfoTarget ? formatMessageCode(messageInfoTarget) : null}
        status={messageInfoTarget?.status}
        deliveredAt={messageInfoTarget?.delivered_at}
        readAt={messageInfoTarget?.read_at}
        playedAt={messageInfoTarget?.played_at}
        isAudio={messageInfoTarget?.message_type === "audio"}
        groupParticipantCount={activeGroup?.participant_count ?? 1}
        groupReceipts={messageInfoTarget?.receipts_json}
        resolveParticipantLabel={(key, entry) => {
          const tok = key.split("@")[0]?.split(":")[0]?.trim().toLowerCase() || "";
          const phoneDigits = (entry.phone || "").replace(/\D+/g, "");
          const matched =
            (tok ? participantLookup.get(tok) : undefined) ||
            (phoneDigits ? participantLookup.get(phoneDigits) : undefined);
          return matched?.display_name || entry.name || entry.phone || null;
        }}
      />

      {isFavoriteMode && (
        <Modal
          open={isAddToFolderOpen}
          onClose={() => {
            if (assigningPickerGroupIds.length === 0) setIsAddToFolderOpen(false);
          }}
          title="Adicionar Grupo à Pasta"
          subtitle={
            favoriteFolder
              ? `Vincular grupos em ${favoriteFolder.name}.`
              : undefined
          }
          size="md"
          subHeader={
            <ClearableInput
              placeholder="Buscar grupo por assunto, JID ou instância..."
              value={pickerSearch}
              onChange={(e) => setPickerSearch(e.target.value)}
              onClear={() => setPickerSearch("")}
              leftIcon={<IconSearch size={14} />}
              className="h-8 text-xs"
            />
          }
          footer={
            <div className="flex w-full items-center justify-between gap-3">
              <span
                className="text-xs text-muted-foreground"
                data-testid="favorite-picker-added-groups-count"
              >
                {addedPickerGroupsCount > 0
                  ? addedPickerGroupsCount === 1
                    ? "1 grupo adicionado"
                    : `${addedPickerGroupsCount} grupos adicionados`
                  : ""}
              </span>
              <Button
                type="button"
                variant={addedPickerGroupsCount > 0 ? "default" : "outline"}
                size="sm"
                onClick={() => setIsAddToFolderOpen(false)}
                disabled={assigningPickerGroupIds.length > 0}
              >
                {addedPickerGroupsCount > 0 ? "Concluir" : "Fechar"}
              </Button>
            </div>
          }
        >
          <div className="space-y-2">
            {pickerError && (
              <div
                role="alert"
                className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
              >
                {pickerError}
              </div>
            )}
            {loadingPickerGroups ? (
              <div className="py-8 text-center text-xs text-muted-foreground">
                Carregando grupos do workspace...
              </div>
            ) : filteredPickerGroups.length === 0 ? (
              <div className="py-8 text-center text-xs text-muted-foreground">
                {pickerSearch.trim()
                  ? "Nenhum grupo encontrado."
                  : "Todos os grupos disponíveis já estão nesta pasta."}
              </div>
            ) : (
              <div className="divide-y divide-border/60 rounded-lg border border-border/60">
                {filteredPickerGroups.map((g) => {
                  const isAssigning = assigningPickerGroupIds.includes(g.id);
                  return (
                    <div
                      key={g.id}
                      className="flex items-center justify-between gap-3 px-3 py-2.5"
                    >
                      <div className="min-w-0">
                        <div className="text-xs font-semibold text-foreground truncate">
                          {g.subject}
                        </div>
                        <div className="text-[11px] text-muted-foreground truncate">
                          <span className="font-mono">{g.group_jid}</span> ·{" "}
                          {g.instance_name}
                          {g.favorite_folder_name
                            ? ` · Em: ${g.favorite_folder_name}`
                            : ""}
                        </div>
                      </div>
                      <Button
                        type="button"
                        size="sm"
                        variant="default"
                        disabled={isAssigning}
                        data-testid={`favorite-picker-add-group-${g.id}`}
                        onClick={() => void handleAssignPickerGroup(g.id)}
                        className="h-7 px-2.5 text-xs shrink-0"
                      >
                        {isAssigning ? "Adicionando..." : "Adicionar"}
                      </Button>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </Modal>
      )}

      {activeWorkspace && (
        <ChatStickerSaveToPackModal
          open={Boolean(saveStickerTarget)}
          onClose={() => setSaveStickerTarget(null)}
          workspaceId={activeWorkspace.id}
          target={saveStickerTarget}
        />
      )}

      {activeWorkspace && (
        <Modal
          open={Boolean(reactionPickerTarget)}
          onClose={() => setReactionPickerTarget(null)}
          title="Reagir à mensagem"
          size="sm"
        >
          <ChatEmojiStickerPopover
            open={Boolean(reactionPickerTarget)}
            onClose={() => setReactionPickerTarget(null)}
            workspaceId={activeWorkspace.id}
            mode="emoji-only"
            recentScopeKey={activeWorkspace.id}
            onSelectEmoji={(emoji) => {
              if (reactionPickerTarget) {
                void handleReactMessage(reactionPickerTarget, emoji);
              }
              setReactionPickerTarget(null);
            }}
            className="static w-full border-0 shadow-none mb-0"
          />
        </Modal>
      )}
    </div>
  );
};
export default ConversaGroupsView;
