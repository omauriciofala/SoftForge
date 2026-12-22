import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  IconArrowsMaximize,
  IconBrandFacebook,
  IconBrandInstagram,
  IconBrandWhatsapp,
  IconCheck,
  IconChevronLeft,
  IconChevronUp,
  IconClock,
  IconCopy,
  IconCurrencyDollar,
  IconExternalLink,
  IconFilter,
  IconFolders,
  IconHistory,
  IconInbox,
  IconLayoutSidebarRightCollapse,
  IconLayoutSidebarRightExpand,
  IconLink,
  IconMessagePlus,
  IconPhoneCall,
  IconPhoto,
  IconPlus,
  IconRefresh,
  IconRobot,
  IconSearch,
  IconSend,
  IconSettings,
  IconTemplate,
  IconUser,
  IconUsers,
  IconX,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { FichaAvatarHero } from "@/components/ui/avatar-lightbox-modal";
import { Button } from "@/components/ui/button";
import { ChatDocumentCard, isPdfDocument } from "@/components/ui/chat-document-card";
import { ChatMessageInfoModal } from "@/components/ui/chat-message-info-modal";
import {
  ChatMessageStatusTicks,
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
import { EmptyState } from "@/components/ui/data-table-card";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { SliceSettingsDrawer } from "@/components/ui/slice-settings-drawer";
import { Switch } from "@/components/ui/switch";
import { useIsMobile } from "@/core/mobile/useIsMobile";
import { useRouter } from "@/core/router";
import { useMobileViewport } from "@/features/dashboard/MobileShell";
import {
  ChatConversationComposer,
  type ChatConversationComposerHandle,
} from "@/features/conversa_inbox/components/ChatConversationComposer";
import { ContactFinancialModal } from "@/features/conversa_inbox/components/ContactFinancialModal";
import {
  ContactPersonLinkIcon,
  getContactPersonAvatarRingClass,
} from "@/features/conversa_inbox/components/ContactPersonLinkIndicator";
import { ContactQualifiedCityField } from "@/features/conversa_inbox/components/ContactQualifiedCityField";
import { ConversaThreadAuditModal } from "@/features/conversa_conversas/ConversaThreadAuditModal";
import {
  buildFirstMessageIdByDayMap,
  ChatBubbleTimestamp,
  ChatDateDivider,
  getMessageLocalDayKey,
} from "@/features/conversa_inbox/components/ChatDateDivider";
import {
  ChatFormattedBody,
  type ChatBodyContactCardsConfig,
} from "@/features/conversa_inbox/components/ChatFormattedBody";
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
  buildMessageReplyPreviewText,
  ChatBubbleHoverMenu,
  ChatBubbleQuotedCard,
  formatMessageCode,
  type QuotedReplyDraft,
  resolveCopyableMessageText,
  useChatBubbleCopyFeedback,
} from "@/features/conversa_inbox/components/chatReplyAndMentionUtils";
import {
  buildForwardPayloadFromMessages,
  ForwardMessageModal,
  type ForwardablePayload,
} from "@/features/conversa_inbox/components/ForwardMessageModal";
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
  reactToThreadMessage,
  setStickerFavorite,
} from "@/features/conversa_inbox/conversaStickersApi";
import { useExclusiveMediaPlayback } from "@/features/conversa_inbox/components/exclusiveMediaPlayback";
import {
  subscribeConversaAgentConfigUpdated,
  useChatFontSize,
} from "@/features/conversa_inbox/chatAccessibility";
import {
  getChatBubbleSurfaceClass,
  getChatStorageChipClass,
} from "@/features/conversa_inbox/components/chatBubbleStyles";
import {
  ConversaContactEditModal,
  type ConversaContactItem,
} from "@/features/conversa_contacts/components/ConversaContactEditModal";
import { AutoCadastroInviteModal } from "@/features/pessoas_todas/components/AutoCadastroInviteModal";
import { PersonFormModal } from "@/features/pessoas_todas/components/PersonFormModal";
import { AttachmentModal } from "@/features/storage/AttachmentModal";
import { type StoredFileItem, withAuthMediaUrl } from "@/features/storage/types";
import {
  CONVERSA_FAVORITES_CHANGED_EVENT,
  type ConversaFavoriteContactItem,
  type ConversaFavoriteFolder,
  conversaFavoritesApi,
  conversaFavoritesKeys,
  notifyConversaFavoritesChanged,
  useOptionalQueryClient,
} from "@/features/conversa_favorites/conversaFavoritesApi";
import { useSafeCurrentAgentName } from "@/features/conversa_inbox/conversaMessageTemplatesApi";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { useVoiceCallsState } from "./voice/voiceCallsStore";
import { PreCallPopover } from "./components/PreCallPopover";
import { cn } from "@/lib/utils";

// customShellLayout: true (definido em ./meta.ts)
export { FEATURE_META } from "./meta";

const MESSAGE_WINDOW_STEP = 80;

interface ConversaThreadItem {
  id: string;
  code?: string;
  workspace_id: string;
  contact_id: string;
  contact_name: string;
  contact_slug?: string;
  contact_wa_identity: string;
  contact_phone?: string | null;
  contact_person_id?: string | null;
  contact_person_name?: string | null;
  contact_organization_person_id?: string | null;
  contact_organization_person_name?: string | null;
  channel: string;
  status: string;
  unread_count: number;
  is_test: boolean;
  ai_paused: boolean;
  window_open: boolean;
  last_inbound_at?: string | null;
  last_message_at?: string | null;
  last_message_preview?: string | null;
  last_message_direction?: "inbound" | "outbound" | string | null;
  last_message_status?: string | null;
  started_at?: string | null;
  closed_at?: string | null;
  messages_count?: number;
  contact_favorite_folder_id?: string | null;
  contact_favorite_folder_name?: string | null;
  contact_favorite_folder_slug?: string | null;
  has_thread?: boolean;
}

function normalizeThreadCodeRef(raw: string | null | undefined): string | null {
  const trimmed = raw?.trim();
  if (!trimmed) return null;
  const upper = trimmed.toUpperCase();
  if (upper.startsWith("CNV-")) return upper;
  if (/^[A-F0-9]{4,8}$/.test(upper)) return `CNV-${upper}`;
  return null;
}

function matchesThreadRef(
  thread: Pick<ConversaThreadItem, "id" | "code">,
  ref: string | null | undefined
): boolean {
  const clean = ref?.trim();
  if (!clean) return false;
  if (thread.id === clean) return true;
  const normRef = normalizeThreadCodeRef(clean);
  const normThreadCode = normalizeThreadCodeRef(thread.code);
  return Boolean(normRef && normThreadCode && normRef === normThreadCode);
}

interface ConversaThreadMessageItem {
  id: string;
  code?: string | null;
  thread_id: string;
  direction: "inbound" | "outbound";
  sender_type: string;
  sender_name?: string | null;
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
  quoted_sender_name?: string | null;
  quoted_text?: string | null;
  external_id?: string | null;
  reactions_json?: Record<string, unknown> | null;
  metadata_json?: Record<string, unknown> | null;
  template_name?: string | null;
  status: string;
  delivered_at?: string | null;
  read_at?: string | null;
  played_at?: string | null;
  transcription_text?: string | null;
  transcription_status?: string | null;
  transcription_provider?: string | null;
  transcription_model?: string | null;
  transcription_error?: string | null;
  transcribed_at?: string | null;
  created_at: string;
}

interface ConversaTemplateItem {
  id: string;
  name: string;
  category: string;
  language: string;
  body_text: string;
  status: string;
}

type StatusTabFilter = "open" | "unread";

const CHANNEL_FILTER_OPTIONS: SearchableOption[] = [
  { value: "all", label: "Todos os canais" },
  { value: "whatsapp", label: "WhatsApp (QR Code)" },
  { value: "whatsapp_cloud", label: "WhatsApp Cloud API (Oficial)" },
  { value: "instagram", label: "Instagram Direct" },
  { value: "messenger", label: "Facebook Messenger" },
];

const CHANNEL_CREATE_OPTIONS: SearchableOption[] = [
  { value: "whatsapp", label: "WhatsApp (QR Code)" },
  { value: "whatsapp_cloud", label: "WhatsApp Cloud API (Oficial)" },
  { value: "instagram", label: "Instagram Direct" },
  { value: "messenger", label: "Facebook Messenger" },
];

function hasOfficial24hWindow(channel: string): boolean {
  return channel === "whatsapp_cloud";
}

function renderChannelIcon(channel: string, className = "h-3.5 w-3.5") {
  if (channel === "instagram") {
    return <IconBrandInstagram className={cn(className, "text-pink-600 shrink-0")} />;
  }
  if (channel === "messenger") {
    return <IconBrandFacebook className={cn(className, "text-blue-600 shrink-0")} />;
  }
  return <IconBrandWhatsapp className={cn(className, "text-emerald-600 shrink-0")} />;
}

function formatChannelLabel(channel: string): string {
  switch (channel) {
    case "whatsapp":
      return "WhatsApp";
    case "whatsapp_cloud":
      return "WhatsApp Cloud";
    case "instagram":
      return "Instagram";
    case "messenger":
      return "Messenger";
    default:
      return channel;
  }
}

function formatShortTime(iso?: string | null): string {
  if (!iso) return "";
  try {
    const dt = new Date(iso);
    const now = new Date();
    const sameDay =
      dt.getDate() === now.getDate() &&
      dt.getMonth() === now.getMonth() &&
      dt.getFullYear() === now.getFullYear();
    if (sameDay) {
      return dt.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
    }
    return dt.toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" });
  } catch {
    return "";
  }
}

function formatThreadCodeLabel(thread: { id: string; code?: string }): string {
  if (thread.code && thread.code.trim()) return thread.code.trim().toUpperCase();
  return `CNV-${thread.id.replace(/-/g, "").slice(0, 4).toUpperCase()}`;
}

function isSyntheticThreadId(threadId?: string | null): boolean {
  return Boolean(threadId && threadId.startsWith("contact:"));
}

function mapFavoriteContactToThreadItem(
  workspaceId: string,
  item: ConversaFavoriteContactItem
): ConversaThreadItem {
  return {
    id: item.thread_id || `contact:${item.contact_id}`,
    code: item.thread_code || undefined,
    workspace_id: workspaceId,
    contact_id: item.contact_id,
    contact_name: item.contact_name,
    contact_slug: item.contact_slug,
    contact_wa_identity: item.contact_wa_identity,
    contact_phone: item.contact_phone ?? null,
    contact_person_id: item.contact_person_id ?? null,
    contact_person_name: item.contact_person_name ?? null,
    contact_organization_person_id: item.contact_organization_person_id ?? null,
    contact_organization_person_name: item.contact_organization_person_name ?? null,
    channel: item.channel,
    status: item.status,
    unread_count: item.unread_count,
    is_test: false,
    ai_paused: item.ai_paused,
    window_open: item.window_open,
    last_inbound_at: item.last_inbound_at ?? null,
    last_message_at: item.last_message_at ?? null,
    last_message_preview: item.last_message_preview ?? null,
    last_message_direction: item.last_message_direction ?? null,
    last_message_status: item.last_message_status ?? null,
    started_at: item.started_at ?? null,
    closed_at: item.closed_at ?? null,
    messages_count: item.messages_count ?? 0,
    contact_favorite_folder_id: item.contact_favorite_folder_id ?? null,
    contact_favorite_folder_name: item.contact_favorite_folder_name ?? null,
    contact_favorite_folder_slug: item.contact_favorite_folder_slug ?? null,
    has_thread: Boolean(item.thread_id),
  };
}

function buildThreadsSignature(items: ConversaThreadItem[]): string {
  if (items.length === 0) return "0";
  return items
    .map(
      (t) =>
        `${t.id}:${t.unread_count}:${t.last_message_at || ""}:${t.last_message_preview || ""}:${t.last_message_direction || ""}:${t.last_message_status || ""}:${t.contact_name}:${t.contact_person_id || ""}:${t.contact_person_name || ""}:${t.contact_organization_person_id || ""}:${t.contact_organization_person_name || ""}:${t.ai_paused ? 1 : 0}:${t.window_open ? 1 : 0}:${t.status}:${t.closed_at || ""}:${t.has_thread === false ? 0 : 1}:${t.contact_favorite_folder_id || ""}`
    )
    .join("|");
}

function buildMessagesSignature(items: ConversaThreadMessageItem[]): string {
  if (items.length === 0) return "0";
  const first = items[0];
  const last = items[items.length - 1];
  const transcribedCount = items.filter(
    (m) => Boolean(m.transcription_status && m.transcription_status !== "none")
  ).length;
  const deliveredCount = items.filter((m) => m.status === "delivered").length;
  const readCount = items.filter((m) => m.status === "read").length;
  const playedCount = items.filter((m) => m.status === "played").length;
  const failedCount = items.filter((m) => m.status === "failed").length;
  const reactionsTotal = items.reduce(
    (acc, m) => acc + countMessageReactions(m.reactions_json),
    0
  );
  const tail = items
    .slice(-20)
    .map(
      (m) =>
        `${m.id}:${m.code || ""}:${m.status}:${m.delivered_at || ""}:${m.read_at || ""}:${m.played_at || ""}:${countMessageReactions(m.reactions_json)}:${JSON.stringify(m.reactions_json || {})}:${m.media_deleted ? 1 : 0}:${m.stored_file_code || ""}:${m.media_url || ""}:${m.media_thumbnail_url || ""}:${m.media_page_count ?? ""}:${m.quoted_message_id || ""}:${m.body.slice(0, 64)}:${Object.keys(m.metadata_json || {}).length}:${m.transcription_status || ""}:${(m.transcription_text || "").slice(0, 32)}`
    )
    .join(",");
  return `${items.length}|${transcribedCount}|${reactionsTotal}|${deliveredCount}:${readCount}:${playedCount}:${failedCount}|${first.id}|${last.id}|${tail}`;
}

interface InboxThreadListItemsProps {
  workspaceId: string;
  loadingThreads: boolean;
  threads: ConversaThreadItem[];
  selectedThreadId: string | null;
  globalAiEnabled: boolean;
  onSelectThread: (threadId: string) => void;
  favoriteMode?: boolean;
  canAddFavoriteItem?: boolean;
  onOpenAddFavoriteItem?: () => void;
}

const InboxThreadListItems: React.FC<InboxThreadListItemsProps> = React.memo(
  ({
    workspaceId,
    loadingThreads,
    threads,
    selectedThreadId,
    globalAiEnabled,
    onSelectThread,
    favoriteMode = false,
    canAddFavoriteItem = false,
    onOpenAddFavoriteItem,
  }) => {
    if (loadingThreads && threads.length === 0) {
      return (
        <div className="p-6 text-center text-xs text-muted-foreground">
          Carregando conversas...
        </div>
      );
    }
    if (threads.length === 0) {
      return (
        <div className="p-6">
          {favoriteMode ? (
            <EmptyState
              icon={<IconInbox className="h-5 w-5" />}
              title="Nenhum contato nesta pasta"
              description="Adicione contatos para acompanhar e retomar conversas com acesso rápido."
              action={
                canAddFavoriteItem && onOpenAddFavoriteItem ? (
                  <Button
                    type="button"
                    size="sm"
                    onClick={onOpenAddFavoriteItem}
                    data-testid="conversa-favorites-empty-add-contact-btn"
                  >
                    <IconPlus size={14} className="mr-1" />
                    Adicionar
                  </Button>
                ) : undefined
              }
            />
          ) : (
            <EmptyState
              icon={<IconInbox className="h-5 w-5" />}
              title="Nenhuma conversa encontrada"
              description="Ajuste o filtro acima ou sincronize sua instância de WhatsApp."
            />
          )}
        </div>
      );
    }

    return (
      <>
        {threads.map((t) => {
          const isSelected = t.id === selectedThreadId;
          const isClosedThread =
            t.status === "resolved" || Boolean(t.closed_at);
          return (
            <button
              key={t.id}
              type="button"
              onClick={() => onSelectThread(t.id)}
              className={cn(
                "w-full text-left px-3 py-2.5 transition-colors flex items-start gap-2.5",
                isSelected
                  ? "bg-primary/10 border-l-2 border-l-primary"
                  : "hover:bg-muted/50"
              )}
            >
              {/* Avatar + Ícone do Canal */}
              <div className="relative shrink-0 mt-0.5">
                <ContactAvatar
                  workspaceId={workspaceId}
                  name={t.contact_name}
                  seed={t.contact_phone || t.contact_wa_identity || t.contact_id}
                  avatarTarget={t.contact_phone || t.contact_wa_identity}
                  size="md"
                  shape="rounded"
                  isSelected={isSelected}
                  className={getContactPersonAvatarRingClass({
                    personId: t.contact_person_id,
                    personName: t.contact_person_name,
                    organizationPersonId: t.contact_organization_person_id,
                    organizationPersonName: t.contact_organization_person_name,
                  })}
                />
                <div className="absolute -bottom-1 -right-1 h-4 w-4 rounded-md bg-card border border-border flex items-center justify-center shadow-2xs">
                  {renderChannelIcon(t.channel, "h-3 w-3")}
                </div>
              </div>

              {/* Corpo do Item na Sub-Sidebar (mantido enxuto sem 2ª linha de Pessoa) */}
              <div className="min-w-0 flex-1">
                <div className="flex items-center justify-between gap-1.5">
                  <span className="flex items-center gap-1 min-w-0">
                    <span
                      className={cn(
                        "text-[13px] truncate",
                        isSelected || t.unread_count > 0
                          ? "font-semibold text-foreground"
                          : "font-medium text-foreground/90"
                      )}
                    >
                      {t.contact_name}
                    </span>
                    <ContactPersonLinkIcon
                      size={13}
                      personId={t.contact_person_id}
                      personName={t.contact_person_name}
                      organizationPersonId={t.contact_organization_person_id}
                      organizationPersonName={t.contact_organization_person_name}
                    />
                  </span>
                  <span className="text-[10px] font-mono text-muted-foreground shrink-0">
                    {formatShortTime(t.last_message_at)}
                  </span>
                </div>

                <p
                  className={cn(
                    "text-xs truncate mt-0.5 flex items-center gap-1 min-w-0",
                    t.unread_count > 0
                      ? "text-foreground font-medium"
                      : "text-muted-foreground"
                  )}
                >
                  {t.last_message_direction === "outbound" && t.last_message_status && (
                    <ChatMessageStatusTicks
                      status={t.last_message_status}
                      size="xs"
                    />
                  )}
                  <span className="truncate min-w-0">
                    <ChatLastMessagePreview
                      preview={t.last_message_preview}
                      fallback="Sem mensagens ainda"
                    />
                  </span>
                </p>

                <div className="flex items-center justify-between gap-2 mt-1 text-[10px]">
                  <div className="flex items-center gap-1.5 text-muted-foreground truncate">
                    <span className="font-mono">
                      {t.has_thread === false
                        ? "Sem conversa"
                        : formatThreadCodeLabel(t)}
                    </span>
                    <span>·</span>
                    <span>{formatChannelLabel(t.channel)}</span>
                    {isClosedThread && (
                      <>
                        <span>·</span>
                        <span className="font-medium text-amber-700 dark:text-amber-300">
                          Encerrado
                        </span>
                      </>
                    )}
                    {hasOfficial24hWindow(t.channel) && (
                      <>
                        <span>·</span>
                        <span
                          className={cn(
                            "font-medium",
                            t.window_open
                              ? "text-emerald-600 dark:text-emerald-400"
                              : "text-amber-600 dark:text-amber-400"
                          )}
                        >
                          {t.window_open ? "24h aberta" : "24h fechada"}
                        </span>
                      </>
                    )}
                    {globalAiEnabled && t.ai_paused && (
                      <>
                        <span>·</span>
                        <span className="text-amber-600 dark:text-amber-400">
                          IA desligada
                        </span>
                      </>
                    )}
                  </div>

                  {t.unread_count > 0 && (
                    <span className="font-mono font-bold text-primary shrink-0">
                      {t.unread_count} nova(s)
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
InboxThreadListItems.displayName = "InboxThreadListItems";

interface InboxMessageTimelineProps {
  loadingMessages: boolean;
  totalCount: number;
  hiddenCount: number;
  allMessages: ConversaThreadMessageItem[];
  visibleMessages: ConversaThreadMessageItem[];
  highlightedMsgId: string | null;
  mediaIndexByMessageId: Map<string, number>;
  contactName?: string | null;
  contactCards?: ChatBodyContactCardsConfig;
  onLoadOlderMessages: () => void;
  onOpenLightbox: (index: number) => void;
  onOpenStoredFileStudio: (fileCodeOrId: string) => void;
  onOpenPdfViewer: (msg: ConversaThreadMessageItem) => void;
  onShowMessageInfo: (msg: ConversaThreadMessageItem) => void;
  onReplyMessage: (msg: ConversaThreadMessageItem) => void;
  onForwardMessage: (msgs: ConversaThreadMessageItem[]) => void;
  onJumpToMessage: (messageId: string) => void;
  transcribingIds: Record<string, boolean>;
  transcriptionErrorsById: Record<string, string>;
  onTranscribeMessage: (messageId: string, force?: boolean) => void;
  onConfigureProviders: () => void;
  canMutateStickersAndReactions: boolean;
  favoriteStickerIds: Set<string>;
  onReactMessage: (msg: ConversaThreadMessageItem, emoji: string) => void;
  onOpenReactionPicker: (msg: ConversaThreadMessageItem) => void;
  onToggleStickerFavorite: (storedFileId: string, nextFavorite: boolean) => void;
  onSaveStickerToPack: (msg: ConversaThreadMessageItem) => void;
  onCallAgain?: () => void;
}

const InboxMessageTimeline: React.FC<InboxMessageTimelineProps> = React.memo(
  ({
    loadingMessages,
    totalCount,
    hiddenCount,
    allMessages,
    visibleMessages,
    highlightedMsgId,
    mediaIndexByMessageId,
    contactName,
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
    canMutateStickersAndReactions,
    favoriteStickerIds,
    onReactMessage,
    onOpenReactionPicker,
    onToggleStickerFavorite,
    onSaveStickerToPack,
    onCallAgain,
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
        if (
          curr.message_type === "audio" &&
          curr.media_url &&
          !curr.media_deleted &&
          next.message_type === "audio" &&
          next.media_url &&
          !next.media_deleted &&
          curr.direction === next.direction &&
          curr.sender_type === next.sender_type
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

    if (loadingMessages && totalCount === 0) {
      return (
        <div className="text-center text-xs text-muted-foreground py-12">
          Carregando histórico de mensagens...
        </div>
      );
    }
    if (totalCount === 0) {
      return (
        <div className="text-center text-xs text-muted-foreground py-12">
          Nenhuma mensagem registrada nesta conversa.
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
                      onReply={() => onReplyMessage(primary)}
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
                    {(primary.quoted_message_id || primary.quoted_text) && (
                      <ChatBubbleQuotedCard
                        quotedSenderName={primary.quoted_sender_name}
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
                          ? resolveAggregateAlbumStatus(entry.messages.map((c) => c.status))
                          : entry.lastMessage.status
                      }
                      deliveredAt={entry.lastMessage.delivered_at}
                      readAt={entry.lastMessage.read_at}
                      playedAt={entry.lastMessage.played_at}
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
            Boolean(m.external_id && !/^(out|in|grp|sim)_/.test(m.external_id));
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
                  onReply={() => onReplyMessage(m)}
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
                              contactName,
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
                {(m.quoted_message_id || m.quoted_text) && (
                  <ChatBubbleQuotedCard
                    quotedSenderName={m.quoted_sender_name}
                    quotedText={m.quoted_text}
                    isOutbound={isOutbound}
                    onClick={
                      m.quoted_message_id && msgIdByRef.get(m.quoted_message_id)
                        ? () => onJumpToMessage(msgIdByRef.get(m.quoted_message_id!)!)
                        : undefined
                    }
                  />
                )}
                {m.message_type === "template" && (
                  <div className="flex items-center gap-1 text-[10px] opacity-85 font-semibold">
                    <IconTemplate className="h-3 w-3" />
                    <span>HSM: {m.template_name || "template"}</span>
                  </div>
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
                            contactName,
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
                    contactCards={contactCards}
                  />
                )}
                {onCallAgain &&
                ((typeof m.external_id === "string" &&
                  m.external_id.startsWith("voice_call:")) ||
                  m.sender_name === "Sistema de Voz" ||
                  (m.sender_type === "system" &&
                    typeof m.body === "string" &&
                    m.body.startsWith("📞 Chamada de voz"))) ? (
                  <div className="pt-0.5">
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      data-testid="timeline-call-again-button"
                      onClick={onCallAgain}
                      className="h-6 gap-1 px-2 text-[11px]"
                    >
                      <IconPhoneCall className="h-3 w-3" stroke={1.75} />
                      Ligar novamente
                    </Button>
                  </div>
                ) : null}
                <ChatBubbleTimestamp
                  isoDate={m.created_at}
                  firstDayMessageId={firstMsgIdByDay.get(getMessageLocalDayKey(m.created_at))}
                  onJumpToFirstOfDay={onJumpToMessage}
                  direction={m.direction}
                  status={m.status}
                  deliveredAt={m.delivered_at}
                  readAt={m.read_at}
                  playedAt={m.played_at}
                  isAudio={m.message_type === "audio"}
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
                fallbackPeerName={contactName || "Contato"}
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
InboxMessageTimeline.displayName = "InboxMessageTimeline";

export interface ConversaInboxViewProps {
  favoriteFolder?: ConversaFavoriteFolder;
}

export const ConversaInboxView: React.FC<ConversaInboxViewProps> = ({
  favoriteFolder,
}) => {
  const { activeWorkspace } = useWorkspaces();
  const safeAgentName = useSafeCurrentAgentName();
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
      : "/crm/inbox");
  const safePathnameRef = useRef(safePathname);
  safePathnameRef.current = safePathname;
  const searchRef = useRef(search);
  searchRef.current = search;
  const canEditFavorites = Boolean(
    activeWorkspace && activeWorkspace.role !== "viewer"
  );
  useExclusiveMediaPlayback();
  const voiceState = useVoiceCallsState();
  const [preCallOpen, setPreCallOpen] = useState(false);

  const [threads, setThreads] = useState<ConversaThreadItem[]>([]);
  const [activeContact, setActiveContact] = useState<ConversaContactItem | null>(null);
  const [templates, setTemplates] = useState<ConversaTemplateItem[]>([]);
  const [selectedThreadId, setSelectedThreadId] = useState<string | null>(() => {
    if (typeof window === "undefined") return null;
    const rawParam = new URLSearchParams(search || "").get("thread")?.trim() || "";
    return /^[0-9a-f]{8}-[0-9a-f]{4}-/i.test(rawParam) ? rawParam : null;
  });
  const [studioFile, setStudioFile] = useState<StoredFileItem | null>(null);
  const [studioOpen, setStudioOpen] = useState(false);
  const [pdfViewerTarget, setPdfViewerTarget] = useState<ConversaThreadMessageItem | null>(null);

  const threadsSigRef = useRef<string>("");
  const messagesSigRef = useRef<string>("");
  const selectedThreadIdRef = useRef<string | null>(selectedThreadId);
  selectedThreadIdRef.current = selectedThreadId;
  const selectedContactIdRef = useRef<string | null>(null);
  const pendingQueryThreadRef = useRef<string | null>(
    new URLSearchParams(search || "").get("thread")?.trim() || null
  );

  useEffect(() => {
    const tParam = new URLSearchParams(search || "").get("thread")?.trim() || null;
    if (!tParam) {
      pendingQueryThreadRef.current = null;
      return;
    }
    setStatusFilter("open");
    const matched = threadsRef.current.find((t) => matchesThreadRef(t, tParam));
    if (matched) {
      pendingQueryThreadRef.current = null;
      selectedContactIdRef.current = matched.contact_id;
      setSelectedThreadId(matched.id);
    } else {
      pendingQueryThreadRef.current = tParam;
      if (/^[0-9a-f]{8}-[0-9a-f]{4}-/i.test(tParam)) {
        setSelectedThreadId(tParam);
      }
    }
  }, [search]);

  useEffect(() => {
    const rawThread = new URLSearchParams(search || "").get("thread")?.trim();
    if (!rawThread || threads.length === 0) return;
    const matched = threads.find((t) => matchesThreadRef(t, rawThread));
    if (!matched || isSyntheticThreadId(matched.id) || !matched.code || rawThread === matched.code) {
      return;
    }
    const params = new URLSearchParams(search || "");
    params.set("thread", matched.code);
    navigateRef.current(`${safePathname}?${params.toString()}`, { replace: true });
  }, [threads, search, safePathname]);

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

  const [messages, setMessages] = useState<ConversaThreadMessageItem[]>([]);
  const [pendingMessages, setPendingMessages] = useState<ConversaThreadMessageItem[]>([]);
  const [messageInfoTarget, setMessageInfoTarget] = useState<ConversaThreadMessageItem | null>(null);
  const [visibleMessageCount, setVisibleMessageCount] = useState<number>(MESSAGE_WINDOW_STEP);
  const [loadingThreads, setLoadingThreads] = useState(false);
  const [loadingMessages, setLoadingMessages] = useState(false);

  // Sub-Sidebar Filters
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<StatusTabFilter>("open");
  const [channelFilter, setChannelFilter] = useState("all");
  const [includeTests, setIncludeTests] = useState(false);
  const [showAdvancedFilters, setShowAdvancedFilters] = useState(false);
  const [isSliceDrawerOpen, setIsSliceDrawerOpen] = useState(false);
  const chatFontSize = useChatFontSize();

  // Pastas de Favoritos + vínculo 1:N na Ficha + modal "+ Adicionar"
  const [favoriteContactFolders, setFavoriteContactFolders] = useState<ConversaFavoriteFolder[]>([]);
  const [savingFavoriteFolder, setSavingFavoriteFolder] = useState(false);
  const [favoriteFolderError, setFavoriteFolderError] = useState<string | null>(null);
  const [isAddToFolderOpen, setIsAddToFolderOpen] = useState(false);
  const [pickerContacts, setPickerContacts] = useState<ConversaContactItem[]>([]);
  const [loadingPickerContacts, setLoadingPickerContacts] = useState(false);
  const [pickerSearch, setPickerSearch] = useState("");
  const [assigningPickerContactIds, setAssigningPickerContactIds] = useState<string[]>([]);
  const [addedPickerContactIds, setAddedPickerContactIds] = useState<string[]>([]);
  const [pickerError, setPickerError] = useState<string | null>(null);

  const [globalAiEnabled, setGlobalAiEnabled] = useState(true);
  const [togglingAi, setTogglingAi] = useState(false);

  useEffect(() => {
    if (!activeWorkspace) return;
    let cancelled = false;
    setGlobalAiEnabled(true);
    AXIOS_INSTANCE.get<{ is_enabled?: boolean }>(
      `/api/v1/workspaces/${activeWorkspace.id}/conversa/agent/config`
    )
      .then((res) => {
        if (cancelled) return;
        if (typeof res?.data?.is_enabled === "boolean") {
          setGlobalAiEnabled(res.data.is_enabled);
        }
      })
      .catch(() => {
        // Mantém fallback ligado para compatibilidade quando endpoint ainda não respondeu
      });

    const unsubscribe = subscribeConversaAgentConfigUpdated((enabled) => {
      if (!cancelled) setGlobalAiEnabled(enabled);
    });
    return () => {
      cancelled = true;
      unsubscribe();
    };
  }, [activeWorkspace]);
  const [transcribingIds, setTranscribingIds] = useState<Record<string, boolean>>({});
  const [transcriptionErrorsById, setTranscriptionErrorsById] = useState<Record<string, string>>(
    {}
  );
  const [remoteSearchMatchIds, setRemoteSearchMatchIds] = useState<Set<string> | null>(null);
  const threadsRef = useRef<ConversaThreadItem[]>([]);
  threadsRef.current = threads;

  // Right Ficha Panel (Retrátil — inicia fechado como no WhatsApp Web)
  const [isFichaOpen, setIsFichaOpen] = useState<boolean>(false);
  const isMobile = useIsMobile();
  const { setMobileFullscreen } = useMobileViewport();
  const isMobileRef = useRef(isMobile);
  isMobileRef.current = isMobile;
  const [isEditContactOpen, setIsEditContactOpen] = useState<boolean>(false);
  const [isAutoCadastroOpen, setIsAutoCadastroOpen] = useState<boolean>(false);
  const [editingLinkedPersonId, setEditingLinkedPersonId] = useState<string | null>(null);
  const [isFinancialModalOpen, setIsFinancialModalOpen] = useState<boolean>(false);
  const [financialOverdueCount, setFinancialOverdueCount] = useState<number>(0);
  const [financialSummaryVersion, setFinancialSummaryVersion] = useState<number>(0);
  const [fullscreenAuditThreadRef, setFullscreenAuditThreadRef] = useState<string | null>(null);

  // Message composer + HSM 24h template state
  const [selectedTemplateId, setSelectedTemplateId] = useState("");
  const [sendingMsg, setSendingMsg] = useState(false);
  const [replyTarget, setReplyTarget] = useState<QuotedReplyDraft | null>(null);
  const [forwardPayload, setForwardPayload] = useState<ForwardablePayload | null>(null);
  const [insertContactDraft, setInsertContactDraft] =
    useState<DetectedMessageContact | null>(null);
  const activeThreadContactNameRef = useRef<string>("Contato");
  const [templateError, setTemplateError] = useState<string | null>(null);
  const [isDraggingOverChat, setIsDraggingOverChat] = useState<boolean>(false);
  const composerRef = useRef<ChatConversationComposerHandle>(null);

  // Simulate inbound modal (apenas em ambiente de desenvolvimento dev-*/localhost)
  const isDevEnvironment =
    typeof window !== "undefined" &&
    (window.location.hostname.startsWith("dev-") ||
      window.location.hostname === "localhost" ||
      window.location.hostname === "127.0.0.1");
  const [showInboundForm, setShowInboundForm] = useState(false);
  const [inboundChannel, setInboundChannel] = useState("whatsapp");
  const [inboundPhone, setInboundPhone] = useState("");
  const [inboundPushName, setInboundPushName] = useState("");
  const [inboundContent, setInboundContent] = useState("");

  const [copiedRefType, setCopiedRefType] = useState<"code" | "link" | null>(null);

  // Conversation Gallery Modal + Media Lightbox + Jump-to-Message highlight
  const [isGalleryOpen, setIsGalleryOpen] = useState(false);
  const [lightboxIndex, setLightboxIndex] = useState<number | null>(null);
  const [highlightedMsgId, setHighlightedMsgId] = useState<string | null>(null);
  const highlightTimeoutRef = useRef<number | null>(null);
  const [reactionPickerTarget, setReactionPickerTarget] =
    useState<ConversaThreadMessageItem | null>(null);
  const [saveStickerTarget, setSaveStickerTarget] =
    useState<ChatStickerSaveToPackTarget | null>(null);
  const [favoriteStickerIds, setFavoriteStickerIds] = useState<Set<string>>(() => new Set());

  const messagesEndRef = useRef<HTMLDivElement>(null);
  const messagesContainerRef = useRef<HTMLDivElement>(null);
  const isPrependingHistoryRef = useRef<boolean>(false);
  const prevScrollHeightRef = useRef<number>(0);
  const prevScrollTopRef = useRef<number>(0);
  const skipNextAutoScrollBottomRef = useRef<boolean>(false);
  const lastRenderedThreadIdRef = useRef<string | null>(null);
  const lastTailMessageIdRef = useRef<string | null>(null);

  const toggleFichaPanel = useCallback(() => {
    setIsFichaOpen((prev) => !prev);
  }, []);

  const [inboxReadConfig, setInboxReadConfig] = useState<{
    mode: string;
    viewDelaySeconds: number;
  }>({ mode: "on_view", viewDelaySeconds: 3 });

  // Carrega templates HSM e preferência de leitura das conexões WhatsApp uma vez por workspace
  useEffect(() => {
    if (!activeWorkspace) return;
    let cancelled = false;
    AXIOS_INSTANCE.get<ConversaTemplateItem[]>(
      `/api/v1/workspaces/${activeWorkspace.id}/conversa/templates`
    )
      .then((res) => {
        if (!cancelled) setTemplates(Array.isArray(res.data) ? res.data : []);
      })
      .catch(() => {
        // ignore
      });
    AXIOS_INSTANCE.get<
      Array<{
        status?: string;
        is_active?: boolean;
        settings?: {
          read_receipt_mode?: string;
          view_read_delay_seconds?: number;
        };
      }>
    >(`/api/v1/workspaces/${activeWorkspace.id}/whatsapp/instances`)
      .then((res) => {
        if (cancelled) return;
        const list = Array.isArray(res.data) ? res.data : [];
        const preferred =
          list.find((i) => i.is_active !== false && i.status === "connected") ||
          list.find((i) => i.is_active !== false) ||
          list[0];
        if (preferred?.settings) {
          setInboxReadConfig({
            mode: preferred.settings.read_receipt_mode || "on_view",
            viewDelaySeconds:
              typeof preferred.settings.view_read_delay_seconds === "number"
                ? preferred.settings.view_read_delay_seconds
                : 3,
          });
        }
      })
      .catch(() => {
        // ignore
      });
    return () => {
      cancelled = true;
    };
  }, [activeWorkspace]);

  const fetchFavoriteContactFolders = useCallback(async () => {
    if (!activeWorkspace) {
      setFavoriteContactFolders([]);
      return;
    }
    try {
      const folders = await conversaFavoritesApi.listFolders(activeWorkspace.id);
      setFavoriteContactFolders(folders.filter((f) => f.target_type === "contact"));
    } catch {
      setFavoriteContactFolders([]);
    }
  }, [activeWorkspace]);

  useEffect(() => {
    void fetchFavoriteContactFolders();
    if (!activeWorkspace || typeof window === "undefined") return;
    const handleChanged = (event: Event) => {
      const detail = (event as CustomEvent<{ workspaceId?: string }>).detail;
      if (detail?.workspaceId && detail.workspaceId !== activeWorkspace.id) return;
      void fetchFavoriteContactFolders();
    };
    window.addEventListener(CONVERSA_FAVORITES_CHANGED_EVENT, handleChanged);
    return () => {
      window.removeEventListener(CONVERSA_FAVORITES_CHANGED_EVENT, handleChanged);
    };
  }, [activeWorkspace, fetchFavoriteContactFolders]);

  const fetchThreads = useCallback(
    async (opts?: { silent?: boolean; force?: boolean }) => {
      if (!activeWorkspace) return;
      if (!opts?.silent) setLoadingThreads(true);
      try {
        if (favoriteFolderId) {
          const favItems = await conversaFavoritesApi.listFolderContacts(
            activeWorkspace.id,
            favoriteFolderId
          );
          const mapped = favItems.map((item) =>
            mapFavoriteContactToThreadItem(activeWorkspace.id, item)
          );
          const nextSig = buildThreadsSignature(mapped);
          if (opts?.force || nextSig !== threadsSigRef.current) {
            threadsSigRef.current = nextSig;
            setThreads(mapped);
          }
          const pendingThread = pendingQueryThreadRef.current;
          if (pendingThread) {
            const matchedFromQuery = mapped.find((t) =>
              matchesThreadRef(t, pendingThread)
            );
            if (matchedFromQuery) {
              pendingQueryThreadRef.current = null;
              selectedContactIdRef.current = matchedFromQuery.contact_id;
              setSelectedThreadId(matchedFromQuery.id);
              return;
            }
          }
          setSelectedThreadId((curr) => {
            if (curr && mapped.some((t) => t.id === curr)) {
              return curr;
            }
            const prevContactId = selectedContactIdRef.current;
            if (prevContactId) {
              const matchedByContact = mapped.find(
                (t) => t.contact_id === prevContactId
              );
              if (matchedByContact) return matchedByContact.id;
            }
            if (isMobileRef.current) return null;
            return mapped[0]?.id || null;
          });
          return;
        }

        const params = new URLSearchParams();
        params.set("status", "open");
        if (channelFilter !== "all") params.set("channel", channelFilter);
        if (includeTests) params.set("include_tests", "true");

        const threadsRes = await AXIOS_INSTANCE.get<ConversaThreadItem[]>(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/threads?${params.toString()}`
        );
        const activeOnly = threadsRes.data.filter(
          (t) => t.status === "open" && !t.closed_at
        );
        const nextSig = buildThreadsSignature(activeOnly);
        if (opts?.force || nextSig !== threadsSigRef.current) {
          threadsSigRef.current = nextSig;
          setThreads(activeOnly);
        }

        const pendingThread = pendingQueryThreadRef.current;
        if (pendingThread) {
          pendingQueryThreadRef.current = null;
          const matchedFromQuery = activeOnly.find((t) =>
            matchesThreadRef(t, pendingThread)
          );
          if (matchedFromQuery) {
            selectedContactIdRef.current = matchedFromQuery.contact_id;
            setSelectedThreadId(matchedFromQuery.id);
            return;
          }
        }

        setSelectedThreadId((curr) => {
          if (curr && activeOnly.some((t) => t.id === curr)) {
            return curr;
          }
          if (isMobileRef.current) return null;
          return activeOnly[0]?.id || null;
        });
      } catch (err) {
        console.error("Erro ao carregar Caixa de Entrada:", err);
      } finally {
        if (!opts?.silent) setLoadingThreads(false);
      }
    },
    [activeWorkspace, favoriteFolderId, channelFilter, includeTests]
  );

  useEffect(() => {
    threadsSigRef.current = "";
    void fetchThreads({ force: true });
  }, [fetchThreads]);

  const activeContactIdRef = useRef<string | null>(null);

  const fetchActiveContact = useCallback(
    async (contactId: string) => {
      if (!activeWorkspace || !contactId) return;
      try {
        const res = await AXIOS_INSTANCE.get<
          ConversaContactItem | ConversaContactItem[]
        >(`/api/v1/workspaces/${activeWorkspace.id}/conversa/contacts/${contactId}`);
        if (activeContactIdRef.current !== contactId) return;
        const resolved = Array.isArray(res.data)
          ? res.data.find((c) => c.id === contactId) || null
          : res.data;
        setActiveContact(resolved);
      } catch {
        // ignore
      }
    },
    [activeWorkspace]
  );

  const fetchThreadMessages = useCallback(
    async (threadId: string, opts?: { silent?: boolean; force?: boolean }) => {
      if (!activeWorkspace || isSyntheticThreadId(threadId)) {
        messagesSigRef.current = "";
        setMessages([]);
        setLoadingMessages(false);
        return;
      }
      if (!opts?.silent) setLoadingMessages(true);
      try {
        const res = await AXIOS_INSTANCE.get<ConversaThreadMessageItem[]>(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/threads/${threadId}/messages`
        );
        if (selectedThreadIdRef.current !== threadId) return;
        const nextSig = buildMessagesSignature(res.data);
        if (opts?.force || nextSig !== messagesSigRef.current) {
          messagesSigRef.current = nextSig;
          setMessages(res.data);
        }
      } catch (err) {
        console.error("Erro ao carregar mensagens da conversa:", err);
      } finally {
        if (!opts?.silent && selectedThreadIdRef.current === threadId) {
          setLoadingMessages(false);
        }
      }
    },
    [activeWorkspace]
  );

  useEffect(() => {
    setIsGalleryOpen(false);
    setLightboxIndex(null);
    setHighlightedMsgId(null);
    setIsDraggingOverChat(false);
    setTemplateError(null);
    setReplyTarget(null);
    setInsertContactDraft(null);
    setVisibleMessageCount(MESSAGE_WINDOW_STEP);
    messagesSigRef.current = "";
    lastTailMessageIdRef.current = null;
    setMessages([]);
    if (selectedThreadId) {
      void fetchThreadMessages(selectedThreadId, { force: true });
    }
  }, [selectedThreadId, fetchThreadMessages]);

  const activeThread = useMemo(
    () => threads.find((t) => t.id === selectedThreadId) || null,
    [threads, selectedThreadId]
  );

  useEffect(() => {
    setMobileFullscreen(Boolean(isMobile && activeThread));
    return () => setMobileFullscreen(false);
  }, [isMobile, activeThread, setMobileFullscreen]);
  activeContactIdRef.current = activeThread?.contact_id ?? null;
  if (activeThread?.contact_id) {
    selectedContactIdRef.current = activeThread.contact_id;
  }
  activeThreadContactNameRef.current = activeThread?.contact_name || "Contato";

  const isOpenRealThread = Boolean(
    activeThread &&
      activeThread.has_thread !== false &&
      activeThread.status === "open" &&
      !activeThread.closed_at &&
      !isSyntheticThreadId(activeThread.id)
  );
  const isThreadClosedOrMissing = Boolean(activeThread && !isOpenRealThread);

  const handleSelectThread = useCallback((threadId: string) => {
    const matched = threadsRef.current.find((t) => t.id === threadId);
    selectedContactIdRef.current = matched?.contact_id ?? null;
    setSelectedThreadId(threadId);
    if (matched && !isSyntheticThreadId(matched.id) && matched.code) {
      const params = new URLSearchParams(searchRef.current || "");
      params.set("thread", matched.code);
      const qs = params.toString();
      navigateRef.current(
        qs ? `${safePathnameRef.current}?${qs}` : safePathnameRef.current,
        { replace: true }
      );
    }
  }, []);

  // Marca conversa como lida no Inbox (e limpa balão verde no celular) após o tempo configurado de visualização
  useEffect(() => {
    if (
      !activeWorkspace ||
      !activeThread ||
      !isOpenRealThread ||
      activeThread.unread_count <= 0 ||
      inboxReadConfig.mode === "on_reply_or_close"
    ) {
      return;
    }
    const targetThreadId = activeThread.id;
    const workspaceId = activeWorkspace.id;
    const delayMs = Math.max(0, inboxReadConfig.viewDelaySeconds) * 1000;
    const timer = window.setTimeout(() => {
      void AXIOS_INSTANCE.patch(
        `/api/v1/workspaces/${workspaceId}/conversa/threads/${targetThreadId}`,
        { mark_as_read: true }
      )
        .then(() => {
          setThreads((prev) => {
            const next = prev.map((t) =>
              t.id === targetThreadId ? { ...t, unread_count: 0 } : t
            );
            threadsSigRef.current = buildThreadsSignature(next);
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
    activeThread,
    isOpenRealThread,
    inboxReadConfig.mode,
    inboxReadConfig.viewDelaySeconds,
    queryClient,
  ]);

  useEffect(() => {
    if (!activeThread?.contact_id) {
      setActiveContact(null);
      return;
    }
    setActiveContact((curr) =>
      curr && curr.id === activeThread.contact_id ? curr : null
    );
    void fetchActiveContact(activeThread.contact_id);
  }, [
    activeThread?.contact_id,
    activeThread?.contact_name,
    activeThread?.contact_person_id,
    fetchActiveContact,
  ]);

  const hiddenMessagesCount = Math.max(0, messages.length - visibleMessageCount);
  const visibleMessages = useMemo(
    () =>
      hiddenMessagesCount > 0
        ? messages.slice(messages.length - visibleMessageCount)
        : messages,
    [messages, hiddenMessagesCount, visibleMessageCount]
  );

  const displayedMessages = useMemo(() => {
    const activePending = pendingMessages.filter((pm) => pm.thread_id === selectedThreadId);
    return activePending.length > 0 ? [...visibleMessages, ...activePending] : visibleMessages;
  }, [visibleMessages, pendingMessages, selectedThreadId]);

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
    const threadChanged = lastRenderedThreadIdRef.current !== selectedThreadId;
    const tailChanged = tailId !== lastTailMessageIdRef.current;

    lastRenderedThreadIdRef.current = selectedThreadId;
    lastTailMessageIdRef.current = tailId;

    if (threadChanged || tailChanged) {
      container.scrollTop = container.scrollHeight;
    }
  }, [visibleMessages, messages, selectedThreadId]);

  // Polling silencioso de 5s: não baixa os 2.532 contatos e não dispara re-render se nada mudou
  useEffect(() => {
    const timer = window.setInterval(() => {
      void fetchThreads({ silent: true });
      if (selectedThreadId) {
        void fetchThreadMessages(selectedThreadId, { silent: true });
      }
    }, 5000);
    return () => window.clearInterval(timer);
  }, [fetchThreads, fetchThreadMessages, selectedThreadId]);

  const handleConfigureProviders = useCallback(() => {
    navigate("/ia/provedores");
  }, [navigate]);

  const handleTranscribeMessage = useCallback(
    async (messageId: string, force = false) => {
      if (!activeWorkspace || !selectedThreadId) return;
      setTranscribingIds((prev) => ({ ...prev, [messageId]: true }));
      setTranscriptionErrorsById((prev) => {
        const next = { ...prev };
        delete next[messageId];
        return next;
      });
      try {
        const res = await AXIOS_INSTANCE.post<ConversaThreadMessageItem>(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/threads/${selectedThreadId}/messages/${messageId}/transcribe`,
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
    [activeWorkspace, selectedThreadId]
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
        if (favoriteFolderId) {
          const favMatches = await conversaFavoritesApi.listFolderContacts(
            activeWorkspace.id,
            favoriteFolderId,
            cleanQ
          );
          if (cancelled) return;
          setRemoteSearchMatchIds(
            new Set(favMatches.map((item) => item.thread_id || `contact:${item.contact_id}`))
          );
          return;
        }
        const params = new URLSearchParams();
        params.set("status", "open");
        params.set("q", cleanQ);
        if (channelFilter !== "all") params.set("channel", channelFilter);
        if (includeTests) params.set("include_tests", "true");
        const res = await AXIOS_INSTANCE.get<ConversaThreadItem[]>(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/threads?${params.toString()}`
        );
        if (cancelled || !Array.isArray(res.data)) return;
        const currentThreads = threadsRef.current;
        const localIds = new Set(currentThreads.map((t) => t.id));
        const looksFiltered =
          res.data.length === 0 ||
          res.data.length < currentThreads.length ||
          currentThreads.length === 1 ||
          res.data.some((item) => !localIds.has(item.id));
        setRemoteSearchMatchIds(looksFiltered ? new Set(res.data.map((t) => t.id)) : null);
      } catch {
        if (!cancelled) setRemoteSearchMatchIds(null);
      }
    }, 300);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [activeWorkspace, favoriteFolderId, searchQuery, channelFilter, includeTests]);

  const filteredThreads = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    const activeLoadedTranscriptionMatch =
      Boolean(q) &&
      Boolean(selectedThreadId) &&
      messages.some((m) => (m.transcription_text || "").toLowerCase().includes(q));
    return threads.filter((t) => {
      if (!isFavoriteMode && (t.status !== "open" || Boolean(t.closed_at))) {
        return false;
      }
      if (statusFilter === "unread" && t.unread_count <= 0) return false;
      if (!q) return true;
      const codeLower =
        t.has_thread === false ? "" : formatThreadCodeLabel(t).toLowerCase();
      return (
        codeLower.includes(q) ||
        t.contact_name.toLowerCase().includes(q) ||
        (t.contact_person_name && t.contact_person_name.toLowerCase().includes(q)) ||
        (t.contact_organization_person_name &&
          t.contact_organization_person_name.toLowerCase().includes(q)) ||
        (t.contact_phone && t.contact_phone.toLowerCase().includes(q)) ||
        matchesLastMessageSearch(t.last_message_preview, q) ||
        (t.id === selectedThreadId && activeLoadedTranscriptionMatch) ||
        (remoteSearchMatchIds !== null && remoteSearchMatchIds.has(t.id))
      );
    });
  }, [
    threads,
    isFavoriteMode,
    searchQuery,
    statusFilter,
    selectedThreadId,
    messages,
    remoteSearchMatchIds,
  ]);

  const counts = useMemo(() => {
    let open = 0;
    let unread = 0;
    for (const t of threads) {
      if (!isFavoriteMode && (t.status !== "open" || Boolean(t.closed_at))) {
        continue;
      }
      open += 1;
      if (t.unread_count > 0) unread += 1;
    }
    return { open, unread };
  }, [threads, isFavoriteMode]);

  useEffect(() => {
    if (
      isFavoriteMode ||
      !activeWorkspace ||
      loadingThreads ||
      channelFilter !== "all" ||
      includeTests
    ) {
      return;
    }
    if (typeof window !== "undefined") {
      window.dispatchEvent(
        new CustomEvent("softforge:conversa-unread-changed", {
          detail: {
            workspaceId: activeWorkspace.id,
            inboxUnread: counts.unread,
          },
        })
      );
    }
  }, [
    isFavoriteMode,
    activeWorkspace,
    loadingThreads,
    channelFilter,
    includeTests,
    counts.unread,
  ]);

  const linkedPersonId =
    (activeContact && activeContact.id === activeThread?.contact_id
      ? activeContact.person_id
      : null) ||
    activeThread?.contact_person_id ||
    null;

  const linkedPersonName =
    (activeContact && activeContact.id === activeThread?.contact_id
      ? activeContact.person_name
      : null) ||
    activeThread?.contact_person_name ||
    null;

  const linkedOrgId =
    (activeContact && activeContact.id === activeThread?.contact_id
      ? activeContact.organization_person_id
      : null) ||
    activeThread?.contact_organization_person_id ||
    null;

  const linkedOrgName =
    (activeContact && activeContact.id === activeThread?.contact_id
      ? activeContact.organization_person_name
      : null) ||
    activeThread?.contact_organization_person_name ||
    null;

  const headerSecondLine =
    linkedPersonName && linkedOrgName
      ? `${linkedPersonName} · ${linkedOrgName}`
      : linkedPersonName || linkedOrgName || null;

  useEffect(() => {
    if (!isFichaOpen || !linkedPersonId || !activeWorkspace?.id) {
      setFinancialOverdueCount(0);
      return;
    }
    let cancelled = false;
    AXIOS_INSTANCE.get<{ kpis?: { overdue_count?: number } }>(
      `/api/v1/workspaces/${activeWorkspace.id}/financas/person/${linkedPersonId}/overview?summary_only=true`
    )
      .then((res) => {
        if (!cancelled) {
          setFinancialOverdueCount(Number(res.data?.kpis?.overdue_count || 0));
        }
      })
      .catch(() => {
        if (!cancelled) {
          setFinancialOverdueCount(0);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [isFichaOpen, linkedPersonId, activeWorkspace?.id, financialSummaryVersion]);

  const gallery = useMemo(
    () =>
      buildConversationGallery(
        messages,
        activeThread?.contact_name || "Contato"
      ),
    [messages, activeThread?.contact_name]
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

  const handleOpenContactConversation = useCallback(
    async (resolved: ResolvedMessageContact) => {
      if (!activeWorkspace) return;
      try {
        await openOrCreateThreadForResolvedContact({
          workspaceId: activeWorkspace.id,
          resolved,
          defaultChannel: activeThread?.channel || "whatsapp",
          upsertSavedContact,
          onNavigateThread: (threadRef) => {
            void fetchThreads({ silent: true, force: true }).then(() => {
              const matched = threadsRef.current.find((t) => matchesThreadRef(t, threadRef));
              setSelectedThreadId(matched?.id || threadRef);
              navigate(`/crm/inbox?thread=${encodeURIComponent(threadRef)}`);
            });
          },
        });
      } catch (err) {
        console.error("Erro ao abrir conversa do contato:", err);
      }
    },
    [
      activeWorkspace,
      activeThread?.channel,
      upsertSavedContact,
      fetchThreads,
      navigate,
    ]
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

  const handleSelectReplyMessage = useCallback((msg: ConversaThreadMessageItem) => {
    const targetAuthor =
      msg.direction === "outbound"
        ? msg.sender_name || "Você"
        : activeThreadContactNameRef.current || msg.sender_name || "Contato";
    setReplyTarget({
      messageId: msg.id,
      externalId: msg.external_id || msg.id,
      senderName: targetAuthor,
      quotedParticipant: msg.direction === "outbound" ? "self" : undefined,
      previewText: buildMessageReplyPreviewText(msg),
      mediaType: msg.message_type,
    });
    composerRef.current?.focusInput();
  }, []);

  const handleOpenForwardMessages = useCallback((msgs: ConversaThreadMessageItem[]) => {
    const built = buildForwardPayloadFromMessages(msgs);
    if (built) {
      setForwardPayload(built);
    }
  }, []);

  const handleReactMessage = useCallback(
    async (msg: ConversaThreadMessageItem, emoji: string) => {
      if (!activeWorkspace || !selectedThreadIdRef.current) return;
      const threadId = selectedThreadIdRef.current;
      const prevReactions = msg.reactions_json || {};
      const nextReactions: Record<string, unknown> = { ...prevReactions };
      if (emoji) {
        nextReactions.me = {
          emoji,
          sender_name: "Você",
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
        const res = await reactToThreadMessage(activeWorkspace.id, threadId, msg.id, emoji);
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
    [activeWorkspace]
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

  const templateOptions: SearchableOption[] = useMemo(
    () =>
      templates.map((tpl) => ({
        value: tpl.id,
        label: `${tpl.name} (${tpl.language})`,
      })),
    [templates]
  );

  const ensureActiveOpenThreadId = useCallback(async (): Promise<string | null> => {
    if (!activeWorkspace || !activeThread) return null;
    if (
      activeThread.has_thread !== false &&
      activeThread.status === "open" &&
      !activeThread.closed_at &&
      !isSyntheticThreadId(activeThread.id)
    ) {
      return activeThread.id;
    }
    const prevThreadId = activeThread.id;
    const targetContactId = activeThread.contact_id;
    const res = await AXIOS_INSTANCE.post<ConversaThreadItem>(
      `/api/v1/workspaces/${activeWorkspace.id}/conversa/threads`,
      {
        contact_id: targetContactId,
        channel: activeThread.channel || "whatsapp",
      }
    );
    const reopened = res.data;
    selectedThreadIdRef.current = reopened.id;
    selectedContactIdRef.current = targetContactId;
    setPendingMessages((prev) =>
      prev.map((pm) =>
        pm.thread_id === prevThreadId ? { ...pm, thread_id: reopened.id } : pm
      )
    );
    setThreads((prev) => {
      const next = prev.map((t) =>
        t.contact_id === targetContactId
          ? {
              ...reopened,
              has_thread: true,
              contact_favorite_folder_id:
                t.contact_favorite_folder_id ??
                reopened.contact_favorite_folder_id ??
                favoriteFolderId,
              contact_favorite_folder_name:
                t.contact_favorite_folder_name ??
                reopened.contact_favorite_folder_name ??
                favoriteFolder?.name ??
                null,
            }
          : t
      );
      threadsSigRef.current = buildThreadsSignature(next);
      return next;
    });
    setSelectedThreadId(reopened.id);
    return reopened.id;
  }, [activeWorkspace, activeThread, favoriteFolderId, favoriteFolder?.name]);

  const handleAfterThreadMessageSent = useCallback(async () => {
    const tid = selectedThreadIdRef.current;
    if (tid && !isSyntheticThreadId(tid)) {
      await fetchThreadMessages(tid, { silent: true, force: true });
    }
    if (activeWorkspace) {
      notifyConversaFavoritesChanged(activeWorkspace.id);
      void queryClient?.invalidateQueries({
        queryKey: conversaFavoritesKeys.workspace(activeWorkspace.id),
      });
    }
    await fetchThreads({ silent: true, force: true });
  }, [activeWorkspace, fetchThreadMessages, fetchThreads, queryClient]);

  const handleSendTemplateMessage = async () => {
    if (!activeWorkspace || !activeThread || !selectedTemplateId) return;
    const tpl = templates.find((t) => t.id === selectedTemplateId);
    if (!tpl) return;
    setSendingMsg(true);
    setTemplateError(null);
    try {
      const targetThreadId = await ensureActiveOpenThreadId();
      if (!targetThreadId) return;
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/threads/${targetThreadId}/messages`,
        {
          body: tpl.body_text,
          message_type: "template",
          template_name: tpl.name,
        }
      );
      setSelectedTemplateId("");
      await fetchThreadMessages(targetThreadId, { silent: true, force: true });
      notifyConversaFavoritesChanged(activeWorkspace.id);
      void queryClient?.invalidateQueries({
        queryKey: conversaFavoritesKeys.workspace(activeWorkspace.id),
      });
      await fetchThreads({ silent: true, force: true });
    } catch (err: any) {
      setTemplateError(
        err?.response?.data?.error?.message || "Falha ao disparar modelo HSM."
      );
    } finally {
      setSendingMsg(false);
    }
  };

  const handleSimulateInbound = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !inboundPhone.trim() || !inboundContent.trim()) return;
    setSendingMsg(true);
    try {
      const res = await AXIOS_INSTANCE.post<ConversaThreadMessageItem>(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/inbound`,
        {
          channel: inboundChannel,
          wa_identity: inboundPhone.trim(),
          phone: inboundPhone.trim(),
          profile_name: inboundPushName.trim() || undefined,
          body: inboundContent.trim(),
        }
      );
      setShowInboundForm(false);
      setInboundPhone("");
      setInboundPushName("");
      setInboundContent("");
      await fetchThreads({ force: true });
      setSelectedThreadId(res.data.thread_id);
      await fetchThreadMessages(res.data.thread_id, { force: true });
    } catch (err) {
      console.error("Erro ao ingerir mensagem inbound:", err);
    } finally {
      setSendingMsg(false);
    }
  };

  const handleToggleThreadAi = async (enabled: boolean) => {
    if (
      !activeWorkspace ||
      activeWorkspace.role === "viewer" ||
      !activeThread ||
      !globalAiEnabled ||
      togglingAi
    ) {
      return;
    }
    const threadId = activeThread.id;
    const prevPaused = activeThread.ai_paused;
    const nextPaused = !enabled;

    setTogglingAi(true);
    setThreads((prev) => {
      const next = prev.map((t) =>
        t.id === threadId ? { ...t, ai_paused: nextPaused } : t
      );
      threadsSigRef.current = buildThreadsSignature(next);
      return next;
    });
    try {
      await AXIOS_INSTANCE.patch(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/threads/${threadId}`,
        { ai_paused: nextPaused }
      );
      await fetchThreads({ silent: true, force: true });
    } catch (err) {
      setThreads((prev) => {
        const reverted = prev.map((t) =>
          t.id === threadId ? { ...t, ai_paused: prevPaused } : t
        );
        threadsSigRef.current = buildThreadsSignature(reverted);
        return reverted;
      });
      console.error("Erro ao alternar IA na conversa:", err);
    } finally {
      setTogglingAi(false);
    }
  };

  const handleSaveMediaDetails = useCallback(
    async (
      item: GalleryMediaItem,
      payload: { caption: string; metadata_json: Record<string, unknown> }
    ) => {
      if (!activeWorkspace || !selectedThreadIdRef.current) return;
      const threadId = selectedThreadIdRef.current;
      const res = await AXIOS_INSTANCE.patch<ConversaThreadMessageItem>(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/threads/${threadId}/messages/${item.messageId}`,
        payload
      );
      setMessages((prev) => {
        const next = prev.map((m) => (m.id === item.messageId ? res.data : m));
        messagesSigRef.current = buildMessagesSignature(next);
        return next;
      });
    },
    [activeWorkspace]
  );

  const handleCloseThread = async () => {
    if (!activeWorkspace || !activeThread) return;
    const closingId = activeThread.id;
    const closingContactId = activeThread.contact_id;
    try {
      await AXIOS_INSTANCE.patch(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/threads/${closingId}`,
        { status: "resolved", mark_as_read: true }
      );
      const remaining = threads
        .filter((t) => t.id !== closingId)
        .map((t) => (t.contact_id === closingContactId ? { ...t, unread_count: 0 } : t));
      setThreads(remaining);
      threadsSigRef.current = buildThreadsSignature(remaining);
      setSelectedThreadId(remaining[0]?.id || null);
      if (remaining.length === 0) {
        setMessages([]);
      }
      notifyConversaFavoritesChanged(activeWorkspace.id);
      void queryClient?.invalidateQueries({
        queryKey: conversaFavoritesKeys.workspace(activeWorkspace.id),
      });
      await fetchThreads({ silent: true, force: true });
    } catch (err) {
      console.error("Erro ao encerrar conversa:", err);
    }
  };

  const contactFavoriteOptions = useMemo<SearchableOption[]>(() => {
    const opts: SearchableOption[] = [
      { value: "__none__", label: "Nenhum" },
      ...favoriteContactFolders.map((f) => ({
        value: f.id,
        label: f.name,
      })),
    ];
    const currFolderId =
      activeContact?.favorite_folder_id ||
      activeThread?.contact_favorite_folder_id;
    const currFolderName =
      activeContact?.favorite_folder_name ||
      activeThread?.contact_favorite_folder_name;
    if (
      currFolderId &&
      !favoriteContactFolders.some((f) => f.id === currFolderId)
    ) {
      opts.push({
        value: currFolderId,
        label: currFolderName || "Pasta de Favoritos",
      });
    }
    return opts;
  }, [
    favoriteContactFolders,
    activeContact?.favorite_folder_id,
    activeContact?.favorite_folder_name,
    activeThread?.contact_favorite_folder_id,
    activeThread?.contact_favorite_folder_name,
  ]);

  const handleChangeContactFavoriteFolder = async (
    contact: ConversaContactItem,
    nextVal: string
  ) => {
    if (!activeWorkspace || !canEditFavorites || savingFavoriteFolder) return;
    const nextFolderId = !nextVal || nextVal === "__none__" ? null : nextVal;
    if ((contact.favorite_folder_id || null) === nextFolderId) return;
    setSavingFavoriteFolder(true);
    setFavoriteFolderError(null);
    try {
      const res = await AXIOS_INSTANCE.patch<ConversaContactItem>(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/contacts/${contact.id}`,
        { favorite_folder_id: nextFolderId }
      );
      const updated = res.data;
      setActiveContact(updated);

      if (isFavoriteMode && nextFolderId !== favoriteFolderId) {
        const nextThreads = threadsRef.current.filter(
          (t) => t.contact_id !== contact.id
        );
        setThreads(nextThreads);
        threadsSigRef.current = buildThreadsSignature(nextThreads);
        if (activeThread?.contact_id === contact.id) {
          const remaining = filteredThreads.filter(
            (t) => t.contact_id !== contact.id
          );
          const nextSelected = remaining[0] || nextThreads[0] || null;
          selectedContactIdRef.current = nextSelected?.contact_id ?? null;
          setSelectedThreadId(nextSelected?.id || null);
          if (!nextSelected) {
            setMessages([]);
          }
        }
      } else {
        setThreads((prev) => {
          const next = prev.map((t) =>
            t.contact_id === contact.id
              ? {
                  ...t,
                  contact_favorite_folder_id: updated.favorite_folder_id ?? null,
                  contact_favorite_folder_name:
                    updated.favorite_folder_name ?? null,
                }
              : t
          );
          threadsSigRef.current = buildThreadsSignature(next);
          return next;
        });
      }

      notifyConversaFavoritesChanged(activeWorkspace.id);
      void queryClient?.invalidateQueries({
        queryKey: conversaFavoritesKeys.workspace(activeWorkspace.id),
      });
      await fetchThreads({ silent: true, force: true });
    } catch (err: unknown) {
      const resp = (
        err as {
          response?: {
            data?: { message?: unknown; error?: { message?: unknown }; detail?: unknown };
          };
        }
      )?.response;
      const msg =
        resp?.data?.error?.message ?? resp?.data?.message ?? resp?.data?.detail;
      setFavoriteFolderError(
        typeof msg === "string" && msg.trim()
          ? msg.trim()
          : "Não foi possível atualizar a pasta de favoritos."
      );
    } finally {
      setSavingFavoriteFolder(false);
    }
  };

  const handleOpenAddContactToFolder = useCallback(() => {
    if (!activeWorkspace || !favoriteFolderId || !canEditFavorites) return;
    setPickerSearch("");
    setPickerError(null);
    setAssigningPickerContactIds([]);
    setAddedPickerContactIds([]);
    setIsAddToFolderOpen(true);
  }, [activeWorkspace, favoriteFolderId, canEditFavorites]);

  useEffect(() => {
    if (!isFavoriteMode || !isAddToFolderOpen || !activeWorkspace) return;
    let cancelled = false;
    const cleanQ = pickerSearch.trim();
    const loadContacts = async () => {
      setLoadingPickerContacts(true);
      setPickerError(null);
      try {
        const qs =
          cleanQ.length >= 2 ? `?q=${encodeURIComponent(cleanQ)}` : "";
        const res = await AXIOS_INSTANCE.get<ConversaContactItem[]>(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/contacts${qs}`
        );
        if (!cancelled) {
          setPickerContacts(Array.isArray(res.data) ? res.data : []);
        }
      } catch {
        if (!cancelled) {
          setPickerContacts([]);
          setPickerError("Não foi possível carregar os contatos do workspace.");
        }
      } finally {
        if (!cancelled) {
          setLoadingPickerContacts(false);
        }
      }
    };

    const delayMs = cleanQ.length >= 2 ? 220 : 0;
    const timer = window.setTimeout(() => {
      void loadContacts();
    }, delayMs);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [isFavoriteMode, isAddToFolderOpen, activeWorkspace, pickerSearch]);

  const handleAssignPickerContact = async (contactId: string) => {
    if (!activeWorkspace || !favoriteFolderId || assigningPickerContactIds.includes(contactId)) {
      return;
    }
    setAssigningPickerContactIds((prev) =>
      prev.includes(contactId) ? prev : [...prev, contactId]
    );
    setPickerError(null);
    try {
      await conversaFavoritesApi.assignItem(
        activeWorkspace.id,
        favoriteFolderId,
        contactId
      );
      selectedContactIdRef.current = selectedContactIdRef.current || contactId;
      setPickerContacts((prev) =>
        prev.map((c) =>
          c.id === contactId
            ? {
                ...c,
                favorite_folder_id: favoriteFolderId,
                favorite_folder_name: favoriteFolder?.name ?? c.favorite_folder_name,
              }
            : c
        )
      );
      setAddedPickerContactIds((prev) =>
        prev.includes(contactId) ? prev : [...prev, contactId]
      );
      notifyConversaFavoritesChanged(activeWorkspace.id);
      void queryClient?.invalidateQueries({
        queryKey: conversaFavoritesKeys.workspace(activeWorkspace.id),
      });
      await fetchThreads({ silent: true, force: true });
    } catch {
      setPickerError("Não foi possível adicionar o contato à pasta.");
    } finally {
      setAssigningPickerContactIds((prev) => prev.filter((id) => id !== contactId));
    }
  };

  const filteredPickerContacts = useMemo(() => {
    const available = pickerContacts.filter(
      (c) =>
        c.favorite_folder_id !== favoriteFolderId &&
        !addedPickerContactIds.includes(c.id)
    );
    const q = pickerSearch.trim().toLowerCase();
    if (!q) return available;
    return available.filter(
      (c) =>
        c.name.toLowerCase().includes(q) ||
        (c.phone && c.phone.toLowerCase().includes(q)) ||
        c.wa_identity.toLowerCase().includes(q) ||
        (c.person_name && c.person_name.toLowerCase().includes(q))
    );
  }, [pickerContacts, pickerSearch, favoriteFolderId, addedPickerContactIds]);

  const copyThreadRef = useCallback((value: string, kind: "code" | "link") => {
    if (typeof navigator !== "undefined" && navigator.clipboard) {
      void navigator.clipboard.writeText(value);
    }
    setCopiedRefType(kind);
    window.setTimeout(() => {
      setCopiedRefType((curr) => (curr === kind ? null : curr));
    }, 2000);
  }, []);

  if (!activeWorkspace) {
    return (
      <div className="p-8 text-center text-sm text-muted-foreground">
        Selecione um workspace para acessar a Caixa de Entrada.
      </div>
    );
  }

  return (
    <div
      className={cn(
        "flex-1 flex h-full min-h-0 w-full min-w-0 overflow-hidden bg-background",
        isMobile && activeThread && "max-md:h-dvh"
      )}
    >
      {/* =====================================================================
          COLUNA 1 (SUB-SIDEBAR ESQUERDA): LISTA DE CONVERSAS COM CONTATOS
         ===================================================================== */}
      <aside
        aria-label="Sub-sidebar de conversas com contatos"
        className={cn(
          "w-full md:w-80 lg:w-[340px] h-full border-r border-border bg-muted/20 dark:bg-card/40 flex flex-col shrink-0 z-10",
          activeThread && "max-md:hidden"
        )}
      >
        {/* Topo da Sub-Sidebar: Busca, Abas de Status e Ações Rápidas */}
        <div className="p-2.5 border-b border-border bg-card/50 space-y-2 shrink-0">
          <div className="flex items-center justify-between gap-1.5">
            <div className="flex items-center gap-1.5 min-w-0">
              <span className="text-xs font-bold tracking-tight text-foreground truncate">
                {favoriteFolder ? favoriteFolder.name : "Conversas"}
              </span>
              <span className="text-[11px] font-mono text-muted-foreground">
                ({filteredThreads.length})
              </span>
            </div>

            <div className="flex items-center gap-1 shrink-0">
              {isFavoriteMode ? (
                canEditFavorites && (
                  <Button
                    type="button"
                    variant={isAddToFolderOpen ? "default" : "outline"}
                    size="sm"
                    data-testid="conversa-favorites-add-contact-btn"
                    onClick={handleOpenAddContactToFolder}
                    title="Adicionar contato à pasta de favoritos"
                    className="h-7 px-2 text-[11px] gap-1"
                  >
                    <IconPlus size={13} />
                    <span>Adicionar</span>
                  </Button>
                )
              ) : (
                <>
                  {isDevEnvironment && (
                    <Button
                      type="button"
                      variant={showInboundForm ? "default" : "outline"}
                      size="sm"
                      onClick={() => setShowInboundForm((prev) => !prev)}
                      title="Simular ou registrar mensagem recebida (Inbound)"
                      className="h-7 px-2 text-[11px] gap-1"
                    >
                      <IconMessagePlus size={13} />
                      <span>Inbound</span>
                    </Button>
                  )}
                  <Button
                    type="button"
                    variant={showAdvancedFilters ? "default" : "outline"}
                    size="sm"
                    onClick={() => setShowAdvancedFilters((prev) => !prev)}
                    title="Filtrar por canal ou conversas de teste"
                    aria-label="Filtros avançados"
                    className="h-7 w-7 p-0"
                  >
                    <IconFilter size={13} />
                  </Button>
                </>
              )}
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => void fetchThreads({ force: true })}
                title="Atualizar conversas"
                aria-label="Atualizar conversas"
                className="h-7 w-7 p-0"
              >
                <IconRefresh size={13} />
              </Button>
            </div>
          </div>

          <ClearableInput
            placeholder="Buscar contato, pessoa, CNV-XXXX, telefone ou trecho..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            onClear={() => setSearchQuery("")}
            leftIcon={<IconSearch size={13} />}
            className="h-8 text-xs"
          />

          {/* Abas Rápidas de Conversas Ativas */}
          <div className="grid grid-cols-2 gap-1 rounded-lg bg-muted/60 p-0.5 text-[11px]">
            {(
              [
                {
                  id: "open",
                  label: isFavoriteMode
                    ? `Favoritos (${counts.open})`
                    : `Ativas (${counts.open})`,
                },
                { id: "unread", label: `Não lidas (${counts.unread})` },
              ] as Array<{ id: StatusTabFilter; label: string }>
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

          {/* Filtros Avançados Retráteis (Canal + Testes) */}
          {!isFavoriteMode && showAdvancedFilters && (
            <div className="pt-1.5 border-t border-border/60 space-y-2">
              <SearchableSelect
                options={CHANNEL_FILTER_OPTIONS}
                value={channelFilter}
                onChange={setChannelFilter}
                placeholder="Filtrar canal"
              />
              <div className="flex items-center justify-between text-xs text-muted-foreground px-0.5">
                <span>Incluir conversas de teste</span>
                <Switch
                  checked={includeTests}
                  onCheckedChange={setIncludeTests}
                  aria-label="Incluir conversas de teste"
                />
              </div>
            </div>
          )}

          {/* Formulário Inline Compacto para Simular/Registrar Inbound (somente dev) */}
          {!isFavoriteMode && isDevEnvironment && showInboundForm && (
            <form
              onSubmit={handleSimulateInbound}
              className="pt-2 border-t border-primary/30 space-y-2 bg-primary/5 -mx-2.5 px-2.5 pb-2"
            >
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-semibold text-foreground">
                  Registrar Mensagem Inbound (24h)
                </span>
                <button
                  type="button"
                  onClick={() => setShowInboundForm(false)}
                  aria-label="Fechar formulário Inbound"
                  className="text-muted-foreground hover:text-foreground p-0.5"
                >
                  <IconX size={13} />
                </button>
              </div>
              <SearchableSelect
                options={CHANNEL_CREATE_OPTIONS}
                value={inboundChannel}
                onChange={setInboundChannel}
                placeholder="Canal"
              />
              <ClearableInput
                placeholder="Telefone / WA Identity (ex: 5511999998888)"
                value={inboundPhone}
                onChange={(e) => setInboundPhone(e.target.value)}
                onClear={() => setInboundPhone("")}
                className="h-7 text-xs"
              />
              <ClearableInput
                placeholder="Nome do contato (opcional)"
                value={inboundPushName}
                onChange={(e) => setInboundPushName(e.target.value)}
                onClear={() => setInboundPushName("")}
                className="h-7 text-xs"
              />
              <ClearableInput
                placeholder="Mensagem recebida..."
                value={inboundContent}
                onChange={(e) => setInboundContent(e.target.value)}
                onClear={() => setInboundContent("")}
                className="h-7 text-xs"
              />
              <Button type="submit" size="sm" className="w-full h-7 text-xs" disabled={sendingMsg}>
                <IconSend className="mr-1.5 h-3.5 w-3.5" />
                Registrar Inbound
              </Button>
            </form>
          )}
        </div>

        {/* Lista Rolável 100% Altura de Conversas (Memoizada) */}
        <div className="flex-1 overflow-y-auto divide-y divide-border/50 min-h-0">
          <InboxThreadListItems
            workspaceId={activeWorkspace.id}
            loadingThreads={loadingThreads}
            threads={filteredThreads}
            selectedThreadId={selectedThreadId}
            globalAiEnabled={globalAiEnabled}
            onSelectThread={handleSelectThread}
            favoriteMode={isFavoriteMode}
            canAddFavoriteItem={canEditFavorites}
            onOpenAddFavoriteItem={handleOpenAddContactToFolder}
          />
        </div>
      </aside>

      {/* =====================================================================
          COLUNA 2 (CANVAS CENTRAL 100% ALTURA): CHAT ATIVO + COMPOSER ISOLADO
         ===================================================================== */}
      <section
        onDragOver={(e) => {
          if (
            !activeThread ||
            (hasOfficial24hWindow(activeThread.channel) && !activeThread.window_open)
          ) {
            return;
          }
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
          if (
            !activeThread ||
            (hasOfficial24hWindow(activeThread.channel) && !activeThread.window_open)
          ) {
            return;
          }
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
          isMobile && activeThread && "max-md:h-dvh",
          !activeThread && "max-md:hidden"
        )}
      >
        {!activeThread ? (
          <div className="relative flex-1 flex flex-col items-center justify-center p-8 text-center">
            <div className="absolute top-4 right-6 z-10 flex items-center gap-2">
              <button
                type="button"
                onClick={() => setIsSliceDrawerOpen(true)}
                title={
                  activeWorkspace.role === "owner"
                    ? "Painel de Operações: Caixa de Entrada (Exclusivo Owner)"
                    : "Acessibilidade e Configurações da Caixa de Entrada"
                }
                aria-label={
                  activeWorkspace.role === "owner"
                    ? "Painel de Operações da Caixa de Entrada"
                    : "Acessibilidade e Configurações da Caixa de Entrada"
                }
                className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-border bg-card text-muted-foreground hover:text-primary hover:border-primary/40 transition-colors shadow-2xs"
              >
                <IconSettings size={16} stroke={1.8} />
              </button>
            </div>
            <div className="h-12 w-12 rounded-2xl bg-primary/10 text-primary border border-primary/20 flex items-center justify-center mb-3">
              <IconInbox className="h-6 w-6" />
            </div>
            <h2 className="text-base font-semibold text-foreground">
              Selecione uma conversa na sub-sidebar
            </h2>
            <p className="text-xs text-muted-foreground max-w-sm mt-1">
              Escolha um contato à esquerda para visualizar o histórico completo de mensagens, responder em tempo real e qualificar a ficha.
            </p>
          </div>
        ) : (
          <>
            {/* Header da Conversa Ativa */}
            <header className="max-md:pt-safe border-b border-border bg-card/60 shrink-0">
              <div className="min-h-14 py-1.5 px-2.5 md:px-4 flex items-center justify-between gap-2 md:gap-3">
              <div className="flex flex-1 items-center gap-2 md:gap-2.5 min-w-0">
                <button
                  type="button"
                  onClick={() => {
                    setSelectedThreadId(null);
                    setIsFichaOpen(false);
                  }}
                  className="md:hidden h-10 w-10 flex items-center justify-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground shrink-0"
                  aria-label="Voltar para a lista de conversas"
                >
                  <IconChevronLeft size={20} />
                </button>

                <button
                  type="button"
                  onClick={() => setIsFichaOpen(true)}
                  title="Clique para abrir a Ficha do Contato"
                  aria-label={`Abrir Ficha de ${activeThread.contact_name}`}
                  className="flex flex-1 items-center gap-2 md:gap-2.5 min-w-0 text-left rounded-md py-1 pr-1.5 md:pr-2 -ml-1 pl-1 hover:bg-muted/60 transition-colors cursor-pointer"
                >
                  <ContactAvatar
                    workspaceId={activeWorkspace.id}
                    name={activeThread.contact_name}
                    seed={
                      activeThread.contact_phone ||
                      activeThread.contact_wa_identity ||
                      activeThread.contact_id
                    }
                    avatarTarget={
                      activeThread.contact_phone || activeThread.contact_wa_identity
                    }
                    size="md"
                    shape="rounded"
                    className={getContactPersonAvatarRingClass({
                      personId: linkedPersonId,
                      personName: linkedPersonName,
                      organizationPersonId: linkedOrgId,
                      organizationPersonName: linkedOrgName,
                    })}
                  />

                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5 min-w-0">
                      {renderChannelIcon(activeThread.channel, "h-4 w-4")}
                      <h2 className="text-sm font-semibold text-foreground truncate">
                        {activeThread.contact_name}
                      </h2>
                      <ContactPersonLinkIcon
                        size={14}
                        personId={linkedPersonId}
                        personName={linkedPersonName}
                        organizationPersonId={linkedOrgId}
                        organizationPersonName={linkedOrgName}
                      />
                    </div>
                    {headerSecondLine ? (
                      <p
                        className="text-[11px] text-muted-foreground/85 truncate leading-tight"
                        data-testid="inbox-header-person-name"
                      >
                        {headerSecondLine}
                      </p>
                    ) : null}
                    <p className="text-[11px] text-muted-foreground truncate">
                      <span
                        className="font-mono font-medium text-foreground/90"
                        data-testid="inbox-header-thread-code"
                      >
                        {activeThread.has_thread === false
                          ? "Sem conversa ativa"
                          : formatThreadCodeLabel(activeThread)}
                      </span>
                      {" · "}
                      <span className="font-mono">
                        {activeThread.contact_phone || activeThread.contact_wa_identity}
                      </span>
                      {(activeThread.status === "resolved" ||
                        Boolean(activeThread.closed_at)) && (
                        <>
                          {" "}
                          ·{" "}
                          <span
                            data-testid="favorite-contact-closed-status"
                            className="font-semibold text-amber-700 dark:text-amber-300"
                          >
                            Encerrado
                          </span>
                        </>
                      )}
                      {activeThread.started_at && (
                        <>
                          {" "}
                          ·{" "}
                          <span>
                            Início:{" "}
                            {new Date(activeThread.started_at).toLocaleString("pt-BR", {
                              day: "2-digit",
                              month: "2-digit",
                              year: "numeric",
                              hour: "2-digit",
                              minute: "2-digit",
                            })}
                          </span>
                        </>
                      )}
                      {hasOfficial24hWindow(activeThread.channel) && (
                        <>
                          {" "}
                          ·{" "}
                          <span
                            className={cn(
                              "font-medium",
                              activeThread.window_open
                                ? "text-emerald-600 dark:text-emerald-400"
                                : "text-amber-600 dark:text-amber-400"
                            )}
                          >
                            {activeThread.window_open
                              ? "Janela 24h ativa"
                              : "Fora da janela de 24h (exige HSM)"}
                          </span>
                        </>
                      )}
                    </p>
                  </div>
                </button>
              </div>

              <div className="hidden md:flex items-center gap-2.5 shrink-0">
                {(() => {
                  const isViewerRole = activeWorkspace?.role === "viewer";
                  return (
                    <div
                      data-testid="inbox-thread-ai-toggle"
                      title={
                        isViewerRole
                          ? "Visualizadores não podem alterar a IA da conversa"
                          : !globalAiEnabled
                            ? "IA geral desligada no Painel de Operações"
                            : activeThread.ai_paused
                              ? "IA desligada nesta conversa (clique para ligar)"
                              : "IA ligada nesta conversa (clique para desligar)"
                      }
                      className="hidden sm:flex items-center gap-1.5 text-xs text-muted-foreground border border-border rounded-md px-2.5 py-1 bg-background"
                    >
                      <IconRobot
                        className={cn(
                          "h-3.5 w-3.5",
                          globalAiEnabled && !activeThread.ai_paused
                            ? "text-primary"
                            : "text-muted-foreground"
                        )}
                      />
                      <span className="font-medium text-foreground">IA</span>
                      <Switch
                        size="sm"
                        checked={globalAiEnabled && !activeThread.ai_paused}
                        disabled={
                          !globalAiEnabled ||
                          togglingAi ||
                          isViewerRole ||
                          !isOpenRealThread
                        }
                        onCheckedChange={handleToggleThreadAi}
                        aria-label={
                          isViewerRole
                            ? "Visualizadores não podem alterar a IA nesta conversa"
                            : globalAiEnabled
                              ? "Ligar ou desligar IA nesta conversa"
                              : "IA geral desligada no Painel de Operações"
                        }
                      />
                    </div>
                  );
                })()}

                {isOpenRealThread &&
                (activeThread.channel === "whatsapp" ||
                  activeThread.channel === "whatsapp_cloud") &&
                activeWorkspace?.role !== "viewer" &&
                activeWorkspace?.id ? (
                  <div className="relative">
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      data-testid="inbox-thread-call-button"
                      disabled={
                        Boolean(voiceState.activeCall) ||
                        voiceState.busyAction === "outbound"
                      }
                      onClick={() => setPreCallOpen((prev) => !prev)}
                      title={
                        voiceState.activeCall
                          ? "Você já está em uma chamada ativa"
                          : voiceState.voiceEnabled
                            ? "Preparar chamada de voz WhatsApp 1:1"
                            : "Abrir diagnóstico de chamadas de voz WhatsApp"
                      }
                      className="h-8 text-xs"
                    >
                      <IconPhoneCall className="mr-1 h-3.5 w-3.5" stroke={1.75} />
                      Ligar
                    </Button>
                    <PreCallPopover
                      open={preCallOpen}
                      onOpenChange={setPreCallOpen}
                      workspaceId={activeWorkspace.id}
                      threadId={activeThread.id}
                      contactName={activeContact?.name || activeThread.contact_name || "Contato"}
                      contactPhone={activeContact?.phone || activeThread.contact_phone || null}
                      onNavigateToWhatsAppSettings={() => navigate("/wpp")}
                    />
                  </div>
                ) : null}

                {!isFavoriteMode && (
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={handleCloseThread}
                    title="Encerrar atendimento e retirar da sub-sidebar ativa (consultável no Histórico do contato)"
                    className="h-8 text-xs"
                  >
                    <IconCheck className="mr-1 h-3.5 w-3.5" />
                    Encerrar
                  </Button>
                )}

                <Button
                  type="button"
                  variant={isFichaOpen ? "default" : "outline"}
                  size="sm"
                  onClick={toggleFichaPanel}
                  title={
                    isFichaOpen
                      ? "Ocultar Ficha de Qualificação do Contato"
                      : "Mostrar Ficha de Qualificação do Contato"
                  }
                  aria-label="Alternar painel da Ficha do Contato"
                  className="h-8 px-2.5 text-xs gap-1.5"
                >
                  {isFichaOpen ? (
                    <IconLayoutSidebarRightCollapse size={15} />
                  ) : (
                    <IconLayoutSidebarRightExpand size={15} />
                  )}
                  <span className="hidden lg:inline">Ficha</span>
                </Button>

                <button
                  type="button"
                  onClick={() => setIsSliceDrawerOpen(true)}
                  title={
                    activeWorkspace.role === "owner"
                      ? "Painel de Operações: Caixa de Entrada (Exclusivo Owner)"
                      : "Acessibilidade e Configurações da Caixa de Entrada"
                  }
                  aria-label={
                    activeWorkspace.role === "owner"
                      ? "Painel de Operações da Caixa de Entrada"
                      : "Acessibilidade e Configurações da Caixa de Entrada"
                  }
                  className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-border bg-card text-muted-foreground hover:text-primary hover:border-primary/40 transition-colors shadow-2xs"
                >
                  <IconSettings size={16} stroke={1.8} />
                </button>
              </div>

              {/* Menu Mobile Estilo WhatsApp: todas as ações em [⋮] liberando espaço para o nome */}
              <div
                data-testid="inbox-mobile-header-menu"
                className="flex md:hidden items-center shrink-0"
              >
                <ActionMenu align="right" title="Ações da conversa">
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
                  {globalAiEnabled &&
                    isOpenRealThread &&
                    activeWorkspace?.role !== "viewer" && (
                      <ActionMenuItem
                        icon={<IconRobot className="h-4 w-4" />}
                        disabled={togglingAi}
                        onClick={() => void handleToggleThreadAi(Boolean(activeThread.ai_paused))}
                      >
                        {activeThread.ai_paused ? "Ativar IA na conversa" : "Desativar IA na conversa"}
                      </ActionMenuItem>
                    )}
                  {!isFavoriteMode && (
                    <ActionMenuItem
                      icon={<IconCheck className="h-4 w-4" />}
                      onClick={handleCloseThread}
                    >
                      Encerrar conversa
                    </ActionMenuItem>
                  )}
                  <ActionMenuSeparator />
                  <ActionMenuItem
                    icon={<IconSettings className="h-4 w-4" />}
                    onClick={() => setIsSliceDrawerOpen(true)}
                  >
                    Configurações
                  </ActionMenuItem>
                </ActionMenu>
              </div>
              </div>
            </header>

            {isDraggingOverChat && (
              <div className="pointer-events-none absolute inset-x-3 top-16 bottom-3 z-30 rounded-2xl border-2 border-dashed border-primary bg-background/85 backdrop-blur-xs flex flex-col items-center justify-center p-6 text-center shadow-lg">
                <IconPhoto className="h-9 w-9 text-primary mb-2" />
                <p className="text-sm font-semibold text-foreground">
                  Solte o(s) arquivo(s) aqui para pré-visualizar
                </p>
                <p className="text-xs text-muted-foreground mt-0.5">
                  Imagens, vídeos, áudios e documentos até 25 MB
                </p>
              </div>
            )}

            {/* Área abaixo do Header: Timeline montada + Composer unificado compartilhado */}
            <div className="relative flex-1 min-h-0 flex flex-col overflow-hidden">
              <div
                ref={messagesContainerRef}
                data-chat-font-size={chatFontSize}
                style={{ "--sf-chat-font-size": `${chatFontSize}px` } as React.CSSProperties}
                className="flex-1 overflow-y-auto p-4 md:p-6 space-y-3 bg-muted/10 min-h-0"
              >
                <InboxMessageTimeline
                  loadingMessages={loadingMessages}
                  totalCount={messages.length}
                  hiddenCount={hiddenMessagesCount}
                  allMessages={messages}
                  visibleMessages={displayedMessages}
                  highlightedMsgId={highlightedMsgId}
                  mediaIndexByMessageId={mediaIndexByMessageId}
                  contactName={activeThread?.contact_name}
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
                  onCallAgain={
                    isOpenRealThread &&
                    (activeThread.channel === "whatsapp" ||
                      activeThread.channel === "whatsapp_cloud") &&
                    activeWorkspace?.role !== "viewer" &&
                    !voiceState.activeCall
                      ? () => setPreCallOpen(true)
                      : undefined
                  }
                />
                <div ref={messagesEndRef} />
              </div>

              <div className="shrink-0 max-md:pb-safe [&_textarea]:max-md:text-base [&_input]:max-md:text-base">
                <ChatConversationComposer
                  ref={composerRef}
                  workspaceId={activeWorkspace.id}
                  templateContext={{
                    contactName: activeContact?.name || activeThread?.contact_name || null,
                    workspaceName: activeWorkspace?.name || null,
                    agentName: safeAgentName || null,
                  }}
                entityKey={
                  isFavoriteMode
                    ? `contact:${activeThread.contact_id}`
                    : activeThread.id
                }
                postMessagesUrl={
                  isThreadClosedOrMissing
                    ? ""
                    : `/api/v1/workspaces/${activeWorkspace.id}/conversa/threads/${activeThread.id}/messages`
                }
                resolvePostMessagesUrl={
                  isThreadClosedOrMissing
                    ? async () => {
                        const targetId = await ensureActiveOpenThreadId();
                        return targetId
                          ? `/api/v1/workspaces/${activeWorkspace.id}/conversa/threads/${targetId}/messages`
                          : null;
                      }
                    : undefined
                }
                replyTarget={replyTarget}
                canManageStickers={canEditFavorites}
                onCancelReply={() => setReplyTarget(null)}
                onOptimisticSendStart={({ tempId, body, createdAt }) => {
                  const tid = selectedThreadIdRef.current;
                  if (!tid) return;
                  setPendingMessages((prev) => [
                    ...prev,
                    {
                      id: tempId,
                      thread_id: tid,
                      direction: "outbound",
                      sender_type: "operator",
                      sender_name: "Você",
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
                onMessageSent={handleAfterThreadMessageSent}
                externalError={templateError}
                onClearExternalError={() => setTemplateError(null)}
                blockedSlot={
                  hasOfficial24hWindow(activeThread.channel) && !activeThread.window_open ? (
                    <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 space-y-2">
                      <div className="flex items-center gap-2 text-xs font-medium text-amber-700 dark:text-amber-300">
                        <IconClock className="h-4 w-4 shrink-0" />
                        <span>
                          Janela de 24h fechada. Envie um Modelo HSM aprovado para retomar o contato.
                        </span>
                      </div>
                      <div className="flex items-center gap-2">
                        <div className="flex-1">
                          <SearchableSelect
                            options={templateOptions}
                            value={selectedTemplateId}
                            onChange={setSelectedTemplateId}
                            placeholder="Selecionar modelo HSM aprovado..."
                          />
                        </div>
                        <Button
                          size="sm"
                          disabled={!selectedTemplateId || sendingMsg}
                          onClick={handleSendTemplateMessage}
                        >
                          <IconTemplate className="mr-1.5 h-4 w-4" />
                          Disparar HSM
                        </Button>
                      </div>
                    </div>
                  ) : undefined
                }
              />
              </div>
            </div>

            <ChatGalleryModal
              open={isGalleryOpen}
              onClose={() => setIsGalleryOpen(false)}
              title={activeThread.contact_name}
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
                onSaveMediaDetails={handleSaveMediaDetails}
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
          COLUNA 3 (PAINEL DIREITO RETRÁTIL): FICHA DE QUALIFICAÇÃO DO CONTATO
         ===================================================================== */}
      {isFichaOpen && activeThread && (
        <aside
          aria-label="Ficha de Qualificação do Contato"
          className="w-80 h-full border-l border-border bg-card/40 flex flex-col shrink-0 overflow-hidden max-xl:fixed max-xl:right-0 max-xl:top-[var(--sf-shell-top-offset,48px)] max-xl:bottom-0 max-xl:z-30 max-xl:bg-card max-xl:shadow-xl max-md:inset-0 max-md:w-full max-md:top-0 max-md:z-50 max-md:bg-background max-md:pt-safe max-md:pb-safe"
        >
          <div className="h-14 px-4 border-b border-border flex items-center justify-between shrink-0 bg-card/60">
            <div className="flex items-center gap-2 min-w-0">
              <IconUser className="h-4 w-4 text-primary shrink-0" />
              <span className="text-xs font-bold tracking-tight text-foreground truncate">
                Ficha de Qualificação
              </span>
            </div>
            <button
              type="button"
              onClick={toggleFichaPanel}
              title="Fechar painel da Ficha"
              aria-label="Fechar painel da Ficha"
              className="h-9 w-9 flex items-center justify-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              <IconX size={16} />
            </button>
          </div>

          <div className="flex-1 overflow-y-auto px-3.5 py-3 space-y-3 min-h-0">
            {!activeContact ? (
              <div className="text-xs text-muted-foreground text-center py-6">
                Carregando dados do contato...
              </div>
            ) : (
              <>
                {/* Hero Estilo WhatsApp Web: Avatar Acima do Nome + Zoom Lightbox */}
                <div className="flex flex-col items-center text-center pb-2.5 border-b border-border/60">
                  <FichaAvatarHero
                    entityKey={activeContact.id}
                    workspaceId={activeWorkspace.id}
                    name={activeContact.name}
                    seed={
                      activeContact.phone ||
                      activeContact.wa_identity ||
                      activeContact.id
                    }
                    avatarTarget={
                      activeContact.phone || activeContact.wa_identity
                    }
                    subtitle={activeContact.phone || activeContact.wa_identity}
                    zoomLabel={`Ampliar foto de perfil de ${activeContact.name}`}
                    staticLabel={`Avatar de ${activeContact.name}`}
                    zoomTitle="Clique para ampliar a foto do perfil"
                    emptyTitle="Contato sem foto de perfil disponível"
                  />

                  <h3 className="mt-2 inline-flex items-center justify-center gap-1.5 text-sm sm:text-base font-bold text-foreground leading-tight break-words max-w-full">
                    <span>{activeContact.name}</span>
                    <ContactPersonLinkIcon
                      size={15}
                      personId={linkedPersonId}
                      personName={linkedPersonName}
                      organizationPersonId={linkedOrgId}
                      organizationPersonName={linkedOrgName}
                    />
                  </h3>
                  {linkedPersonName ? (
                    linkedPersonId ? (
                      <button
                        type="button"
                        onClick={() => setEditingLinkedPersonId(linkedPersonId)}
                        data-testid="inbox-ficha-person-name"
                        title="Editar Pessoa vinculada"
                        className="group mt-0.5 inline-flex items-center justify-center gap-1 text-xs text-muted-foreground hover:text-primary hover:underline transition-colors max-w-full cursor-pointer"
                      >
                        <span className="break-words">{linkedPersonName}</span>
                        <IconExternalLink
                          size={12}
                          className="shrink-0 opacity-75 group-hover:opacity-100 transition-opacity"
                        />
                      </button>
                    ) : (
                      <p
                        className="mt-0.5 text-xs text-muted-foreground break-words max-w-full"
                        data-testid="inbox-ficha-person-name"
                      >
                        {linkedPersonName}
                      </p>
                    )
                  ) : null}
                  {linkedOrgName ? (
                    <p
                      className="mt-0.5 text-xs text-muted-foreground break-words max-w-full"
                      data-testid="inbox-ficha-org-name"
                    >
                      Org: {linkedOrgName}
                    </p>
                  ) : null}
                  <p className="mt-0.5 text-xs font-mono text-muted-foreground break-all">
                    {activeContact.phone || activeContact.wa_identity}
                  </p>
                  {activeContact.phone &&
                    activeContact.wa_identity &&
                    activeContact.wa_identity !== activeContact.phone && (
                      <p className="mt-0.5 text-[11px] font-mono text-muted-foreground/80 truncate max-w-full">
                        {activeContact.wa_identity}
                      </p>
                    )}
                  <div className="mt-1 flex items-center justify-center gap-1.5 text-[11px] text-muted-foreground">
                    {renderChannelIcon(activeContact.channel || activeThread.channel, "h-3.5 w-3.5")}
                    <span>{formatChannelLabel(activeContact.channel || activeThread.channel)}</span>
                    <span>·</span>
                    <span className="font-mono" title="Origem do nome">
                      {activeContact.name_source}
                    </span>
                  </div>

                  <div
                    role="toolbar"
                    aria-label="Ações rápidas do contato"
                    data-testid="inbox-ficha-toolbar"
                    className="mt-2 inline-flex items-center gap-0.5 rounded-lg border border-border bg-card p-0.5 shadow-2xs"
                  >
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      data-testid="inbox-ficha-edit-contact-btn"
                      onClick={() => setIsEditContactOpen(true)}
                      title="Editar Contato / Vincular Pessoa"
                      aria-label="Editar Contato / Vincular Pessoa"
                      className="h-7 w-7 p-0 text-muted-foreground hover:text-primary"
                    >
                      <IconUsers size={15} />
                    </Button>

                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      data-testid="inbox-ficha-auto-cadastro-btn"
                      onClick={() => setIsAutoCadastroOpen(true)}
                      title="Link de Auto-Cadastro"
                      aria-label="Link de Auto-Cadastro"
                      className="h-7 w-7 p-0 text-muted-foreground hover:text-primary"
                    >
                      <IconLink size={15} />
                    </Button>

                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      data-testid="inbox-ficha-history-btn"
                      onClick={() =>
                        navigate(
                          `/crm/contatos/${encodeURIComponent(
                            activeContact?.slug ||
                              activeThread.contact_slug ||
                              activeThread.contact_id
                          )}/historico`
                        )
                      }
                      title="Histórico de Conversas do Contato"
                      aria-label="Histórico de Conversas do Contato"
                      className="h-7 w-7 p-0 text-muted-foreground hover:text-primary"
                    >
                      <IconHistory size={15} />
                    </Button>

                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      data-testid="inbox-ficha-gallery-btn"
                      onClick={() => setIsGalleryOpen(true)}
                      title={
                        gallery.totalCount > 0
                          ? `Galeria desta conversa (${gallery.totalCount})`
                          : "Galeria desta conversa"
                      }
                      aria-label="Abrir galeria pela Ficha"
                      className="h-7 w-7 p-0 text-muted-foreground hover:text-primary"
                    >
                      <IconPhoto size={15} />
                    </Button>

                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      data-testid="inbox-ficha-financial-btn"
                      onClick={() => setIsFinancialModalOpen(true)}
                      title={
                        financialOverdueCount > 0
                          ? `Dados Financeiros — ${financialOverdueCount} título(s) vencido(s)`
                          : "Dados Financeiros do Contato/Pessoa"
                      }
                      aria-label="Dados Financeiros do Contato/Pessoa"
                      className={cn(
                        "relative h-7 w-7 p-0",
                        financialOverdueCount > 0
                          ? "text-destructive hover:text-destructive"
                          : "text-muted-foreground hover:text-primary"
                      )}
                    >
                      <IconCurrencyDollar size={15} />
                      {financialOverdueCount > 0 && (
                        <span
                          data-testid="inbox-ficha-financial-overdue-dot"
                          className="absolute top-1 right-1 h-1.5 w-1.5 rounded-full bg-destructive"
                          aria-hidden="true"
                        />
                      )}
                    </Button>
                  </div>
                </div>

                {/* Bloco de Referência & Página Isolada da Conversa (Acompanhamento / Auditoria) */}
                {activeThread.has_thread !== false && (
                  <div className="rounded-xl border border-border bg-card p-3 space-y-2.5 text-xs shadow-2xs">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                        Conversa Atual
                      </span>
                      <div className="flex items-center gap-1.5">
                        <span
                          className="font-mono font-bold text-foreground"
                          data-testid="inbox-ficha-thread-code"
                        >
                          {formatThreadCodeLabel(activeThread)}
                        </span>
                        <button
                          type="button"
                          onClick={() =>
                            copyThreadRef(formatThreadCodeLabel(activeThread), "code")
                          }
                          title="Copiar ID da conversa"
                          aria-label="Copiar ID da conversa"
                          className="p-1 rounded border border-border bg-muted/40 text-muted-foreground hover:text-foreground transition-colors"
                        >
                          {copiedRefType === "code" ? (
                            <IconCheck size={12} className="text-emerald-600" />
                          ) : (
                            <IconCopy size={12} />
                          )}
                        </button>
                      </div>
                    </div>

                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() =>
                          setFullscreenAuditThreadRef(formatThreadCodeLabel(activeThread))
                        }
                        data-testid="inbox-ficha-fullscreen-btn"
                        className="flex-1 inline-flex items-center justify-center gap-1.5 h-8 px-2.5 rounded-md border border-primary/30 bg-primary/10 text-primary hover:bg-primary/15 font-medium text-xs transition-colors cursor-pointer"
                        title="Abrir auditoria completa desta conversa em Tela Cheia"
                      >
                        <IconArrowsMaximize size={14} />
                        <span>Abrir em Tela Cheia</span>
                      </button>

                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => {
                          const origin =
                            typeof window !== "undefined" ? window.location.origin : "";
                          copyThreadRef(
                            `${origin}/crm/conversas/${formatThreadCodeLabel(activeThread)}`,
                            "link"
                          );
                        }}
                        title="Copiar link direto da conversa"
                        aria-label="Copiar link da conversa"
                        className="h-8 w-8 p-0 shrink-0"
                      >
                        {copiedRefType === "link" ? (
                          <IconCheck size={14} className="text-emerald-600" />
                        ) : (
                          <IconLink size={14} />
                        )}
                      </Button>
                    </div>
                  </div>
                )}

                <div
                  data-testid="contact-ficha-favorite-section"
                  className="pt-2.5 border-t border-border/60 space-y-1.5 text-xs"
                >
                  <div className="font-semibold text-foreground">
                    Pasta de Favoritos
                  </div>
                  <SearchableSelect
                    options={contactFavoriteOptions}
                    value={
                      activeContact.favorite_folder_id ||
                      activeThread.contact_favorite_folder_id ||
                      "__none__"
                    }
                    onChange={(val) =>
                      void handleChangeContactFavoriteFolder(activeContact, val)
                    }
                    clearable={false}
                    disabled={!canEditFavorites || savingFavoriteFolder}
                    placeholder="Nenhum"
                  />
                  {favoriteFolderError && (
                    <p role="alert" className="text-[11px] text-destructive">
                      {favoriteFolderError}
                    </p>
                  )}
                </div>

                {/* Campos Qualificados (Cidade sempre visível e editável inline) */}
                {(() => {
                  const otherFichaEntries = Object.entries(activeContact.ficha || {}).filter(
                    ([k]) => k.toLowerCase() !== "cidade"
                  );
                  const totalFichaCount =
                    otherFichaEntries.length +
                    (String(activeContact.ficha?.cidade || "").trim() ? 1 : 0);
                  return (
                    <div className="space-y-2" data-testid="contact-ficha-qualified-section">
                      <div className="text-xs font-semibold text-foreground flex items-center justify-between">
                        <span>Campos Qualificados</span>
                        {totalFichaCount > 0 && (
                          <span className="font-mono text-[11px] text-muted-foreground">
                            ({totalFichaCount})
                          </span>
                        )}
                      </div>
                      <div className="divide-y divide-border/60 rounded-lg border border-border/60 bg-card">
                        <ContactQualifiedCityField
                          workspaceId={activeWorkspace.id}
                          contactId={activeContact.id}
                          ficha={activeContact.ficha}
                          phone={activeContact.phone || activeContact.wa_identity}
                          canEdit={canEditFavorites}
                          onSaved={(updated) => {
                            setActiveContact(updated);
                            upsertSavedContact(updated);
                            setThreads((prev) =>
                              prev.map((t) =>
                                t.contact_id === updated.id
                                  ? {
                                      ...t,
                                      contact_name: updated.name,
                                      contact_phone: updated.phone ?? t.contact_phone,
                                      contact_person_id: updated.person_id ?? null,
                                      contact_person_name: updated.person_name ?? null,
                                      contact_organization_person_id:
                                        updated.organization_person_id ?? null,
                                      contact_organization_person_name:
                                        updated.organization_person_name ?? null,
                                    }
                                  : t
                              )
                            );
                          }}
                        />
                        {otherFichaEntries.map(([k, v]) => (
                          <div
                            key={k}
                            className="flex items-center justify-between px-3 py-2 text-xs gap-2"
                          >
                            <div className="min-w-0">
                              <span className="font-semibold text-foreground">{k}:</span>{" "}
                              <span className="text-muted-foreground break-words">
                                {String(v)}
                              </span>
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  );
                })()}
              </>
            )}
          </div>
        </aside>
      )}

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
          if (selectedThreadId) void fetchThreadMessages(selectedThreadId, { force: true });
        }}
        onDeleted={() => {
          setStudioOpen(false);
          setStudioFile(null);
          if (selectedThreadId) void fetchThreadMessages(selectedThreadId, { force: true });
        }}
      />

      <ConversaContactEditModal
        open={isEditContactOpen}
        workspaceId={activeWorkspace.id}
        contact={activeContact}
        onClose={() => setIsEditContactOpen(false)}
        onSendToChat={async (messageText) => {
          const targetThreadId = await ensureActiveOpenThreadId();
          if (!targetThreadId) return;
          await AXIOS_INSTANCE.post(
            `/api/v1/workspaces/${activeWorkspace.id}/conversa/threads/${targetThreadId}/messages`,
            {
              body: messageText,
              message_type: "text",
            }
          );
          await fetchThreadMessages(targetThreadId, { silent: true, force: true });
          await fetchThreads({ silent: true, force: true });
        }}
        onSaved={async (updated) => {
          setActiveContact(updated);
          upsertSavedContact(updated);
          setThreads((prev) =>
            prev.map((t) =>
              t.contact_id === updated.id
                ? {
                    ...t,
                    contact_name: updated.name,
                    contact_phone: updated.phone ?? t.contact_phone,
                    contact_person_id: updated.person_id ?? null,
                    contact_person_name: updated.person_name ?? null,
                    contact_organization_person_id: updated.organization_person_id ?? null,
                    contact_organization_person_name:
                      updated.organization_person_name ?? null,
                  }
                : t
            )
          );
          setIsEditContactOpen(false);
          await fetchThreads({ silent: true, force: true });
        }}
      />

      <AutoCadastroInviteModal
        open={isAutoCadastroOpen}
        workspaceId={activeWorkspace.id}
        presetRoles={["contact", "customer"]}
        conversaContact={activeContact}
        onClose={() => setIsAutoCadastroOpen(false)}
        onSendToChat={async (messageText) => {
          const targetThreadId = await ensureActiveOpenThreadId();
          if (!targetThreadId) return;
          await AXIOS_INSTANCE.post(
            `/api/v1/workspaces/${activeWorkspace.id}/conversa/threads/${targetThreadId}/messages`,
            {
              body: messageText,
              message_type: "text",
            }
          );
          await fetchThreadMessages(targetThreadId, { silent: true, force: true });
          await fetchThreads({ silent: true, force: true });
        }}
      />

      {activeThread && (
        <ContactFinancialModal
          open={isFinancialModalOpen}
          workspaceId={activeWorkspace.id}
          contactName={activeContact?.name || activeThread.contact_name}
          personId={linkedPersonId}
          personName={linkedPersonName}
          canEdit={activeWorkspace.role !== "viewer"}
          onClose={() => setIsFinancialModalOpen(false)}
          onRequestLinkPerson={() => {
            setIsFinancialModalOpen(false);
            setIsEditContactOpen(true);
          }}
          onInsertIntoChat={(snippet) => {
            composerRef.current?.insertText(snippet);
            setIsFinancialModalOpen(false);
          }}
          onNavigateToFinancas={(path) => {
            setIsFinancialModalOpen(false);
            navigate(path);
          }}
          onFinancialChanged={() => setFinancialSummaryVersion((v) => v + 1)}
        />
      )}

      <ConversaThreadAuditModal
        open={Boolean(fullscreenAuditThreadRef)}
        threadRef={fullscreenAuditThreadRef}
        sourceContext="inbox"
        onClose={() => setFullscreenAuditThreadRef(null)}
      />

      <PersonFormModal
        open={Boolean(editingLinkedPersonId)}
        workspaceId={activeWorkspace.id}
        currentUserRole={activeWorkspace.role}
        personId={editingLinkedPersonId}
        onClose={() => setEditingLinkedPersonId(null)}
        onSaved={async (savedPerson) => {
          setEditingLinkedPersonId(null);
          const targetContactId = activeThread?.contact_id;
          if (targetContactId) {
            try {
              const res = await AXIOS_INSTANCE.get<ConversaContactItem>(
                `/api/v1/workspaces/${activeWorkspace.id}/conversa/contacts/${targetContactId}`
              );
              const updated = res.data;
              setActiveContact(updated);
              upsertSavedContact(updated);
              setThreads((prev) =>
                prev.map((t) =>
                  t.contact_id === updated.id
                    ? {
                        ...t,
                        contact_name: updated.name,
                        contact_phone: updated.phone ?? t.contact_phone,
                        contact_person_id: updated.person_id ?? null,
                        contact_person_name: updated.person_name ?? null,
                      }
                    : t
                )
              );
            } catch {
              const fallbackContactName = (
                savedPerson.profile_name ||
                savedPerson.name ||
                ""
              ).trim();
              setActiveContact((curr) =>
                curr && curr.id === targetContactId
                  ? {
                      ...curr,
                      name:
                        savedPerson.is_contact && fallbackContactName
                          ? fallbackContactName
                          : curr.name,
                      person_id: savedPerson.is_contact ? savedPerson.id : null,
                      person_name: savedPerson.is_contact ? savedPerson.name : null,
                    }
                  : curr
              );
              setThreads((prev) =>
                prev.map((t) =>
                  t.contact_id === targetContactId
                    ? {
                        ...t,
                        contact_name:
                          savedPerson.is_contact && fallbackContactName
                            ? fallbackContactName
                            : t.contact_name,
                        contact_person_id: savedPerson.is_contact ? savedPerson.id : null,
                        contact_person_name: savedPerson.is_contact ? savedPerson.name : null,
                      }
                    : t
                )
              );
            }
          }
          void refreshDirectory();
          await fetchThreads({ silent: true, force: true });
        }}
      />

      <ChatInsertContactModal
        open={Boolean(insertContactDraft)}
        workspaceId={activeWorkspace.id}
        defaultChannel={activeThread?.channel || "whatsapp"}
        draft={insertContactDraft}
        existingPersons={contactDirectory.persons}
        onClose={() => setInsertContactDraft(null)}
        onSaved={async (saved) => {
          upsertSavedContact(saved);
          setInsertContactDraft(null);
          void refreshDirectory();
          await fetchThreads({ silent: true, force: true });
        }}
      />

      <ForwardMessageModal
        open={Boolean(forwardPayload)}
        workspaceId={activeWorkspace.id}
        payload={forwardPayload}
        onClose={() => setForwardPayload(null)}
        onForwarded={() => {
          void handleAfterThreadMessageSent();
        }}
      />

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
                        contactName: activeThread?.contact_name,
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
        mode="direct"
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
      />

      <SliceSettingsDrawer
        open={isSliceDrawerOpen}
        onClose={() => setIsSliceDrawerOpen(false)}
        sliceId="conversa_inbox"
        sliceLabel="Caixa de Entrada"
        sliceSlug="crm/inbox"
      />

      {isFavoriteMode && (
        <Modal
          open={isAddToFolderOpen}
          onClose={() => {
            if (assigningPickerContactIds.length === 0) setIsAddToFolderOpen(false);
          }}
          title="Adicionar Contato à Pasta"
          subtitle={
            favoriteFolder
              ? `Vincular contatos em ${favoriteFolder.name}.`
              : undefined
          }
          size="md"
          subHeader={
            <ClearableInput
              placeholder="Buscar contato por nome, telefone ou Pessoa..."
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
                data-testid="favorite-picker-added-contacts-count"
              >
                {addedPickerContactIds.length > 0
                  ? addedPickerContactIds.length === 1
                    ? "1 contato adicionado"
                    : `${addedPickerContactIds.length} contatos adicionados`
                  : ""}
              </span>
              <Button
                type="button"
                variant={addedPickerContactIds.length > 0 ? "default" : "outline"}
                size="sm"
                onClick={() => setIsAddToFolderOpen(false)}
                disabled={assigningPickerContactIds.length > 0}
              >
                {addedPickerContactIds.length > 0 ? "Concluir" : "Fechar"}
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
            {loadingPickerContacts ? (
              <div className="py-8 text-center text-xs text-muted-foreground">
                Carregando contatos do workspace...
              </div>
            ) : filteredPickerContacts.length === 0 ? (
              <div className="py-8 text-center text-xs text-muted-foreground">
                {pickerSearch.trim()
                  ? "Nenhum contato encontrado."
                  : "Todos os contatos disponíveis já estão nesta pasta."}
              </div>
            ) : (
              <div className="divide-y divide-border/60 rounded-lg border border-border/60">
                {filteredPickerContacts.map((c) => {
                  const isAssigning = assigningPickerContactIds.includes(c.id);
                  return (
                    <div
                      key={c.id}
                      className="flex items-center justify-between gap-3 px-3 py-2.5"
                    >
                      <div className="min-w-0">
                        <div className="flex items-center gap-1 min-w-0">
                          <span className="text-xs font-semibold text-foreground truncate">
                            {c.name}
                          </span>
                          <ContactPersonLinkIcon
                            size={13}
                            personId={c.person_id}
                            personName={c.person_name}
                            organizationPersonId={c.organization_person_id}
                            organizationPersonName={c.organization_person_name}
                          />
                        </div>
                        <div className="text-[11px] text-muted-foreground truncate">
                          <span className="font-mono">
                            {c.phone || c.wa_identity}
                          </span>{" "}
                          · {formatChannelLabel(c.channel)}
                          {c.favorite_folder_name
                            ? ` · Em: ${c.favorite_folder_name}`
                            : ""}
                        </div>
                      </div>
                      <Button
                        type="button"
                        size="sm"
                        variant="default"
                        disabled={isAssigning}
                        data-testid={`favorite-picker-add-contact-${c.id}`}
                        onClick={() => void handleAssignPickerContact(c.id)}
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
export default ConversaInboxView;
