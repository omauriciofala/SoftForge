import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  IconAlertTriangle,
  IconBrandFacebook,
  IconBrandInstagram,
  IconBrandWhatsapp,
  IconCheck,
  IconChevronLeft,
  IconChevronUp,
  IconClock,
  IconCopy,
  IconDownload,
  IconEdit,
  IconExternalLink,
  IconFileCode,
  IconFileDescription,
  IconFileSpreadsheet,
  IconFileText,
  IconFileTypePdf,
  IconFileZip,
  IconFilter,
  IconFolders,
  IconHistory,
  IconInbox,
  IconLayoutSidebarRightCollapse,
  IconLayoutSidebarRightExpand,
  IconLink,
  IconMessagePlus,
  IconPhoto,
  IconPlayerStopFilled,
  IconPlugConnected,
  IconRefresh,
  IconRobot,
  IconSearch,
  IconSend,
  IconSettings,
  IconTemplate,
  IconTrash,
  IconUser,
  IconX,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { FichaAvatarHero } from "@/components/ui/avatar-lightbox-modal";
import { Button } from "@/components/ui/button";
import {
  buildConversationGallery,
  ChatGalleryModal,
  ChatMediaLightbox,
  type GalleryMediaItem,
} from "@/components/ui/chat-gallery-modal";
import { ClearableInput } from "@/components/ui/clearable-input";
import { ContactAvatar } from "@/components/ui/contact-avatar";
import { EmptyState } from "@/components/ui/data-table-card";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { SliceSettingsDrawer } from "@/components/ui/slice-settings-drawer";
import { Switch } from "@/components/ui/switch";
import { useRouter } from "@/core/router";
import {
  ChatAttachmentPreviewStage,
  type QueuedChatAttachment,
  readFilesToAttachments,
  storedFileToAttachment,
} from "@/features/conversa_inbox/components/ChatAttachmentPreviewStage";
import {
  ChatDateDivider,
  getMessageLocalDayKey,
} from "@/features/conversa_inbox/components/ChatDateDivider";
import {
  ChatMessageComposer,
  consumeComposerDraft,
  restoreComposerDraft,
} from "@/features/conversa_inbox/components/ChatMessageComposer";
import {
  ConversaContactEditModal,
  type ConversaContactItem,
} from "@/features/conversa_contacts/components/ConversaContactEditModal";
import { AttachmentModal } from "@/features/storage/AttachmentModal";
import { StorageFilePickerModal } from "@/features/storage/StorageFilePickerModal";
import { type StoredFileItem, withAuthMediaUrl } from "@/features/storage/types";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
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
  contact_wa_identity: string;
  contact_phone?: string | null;
  contact_person_id?: string | null;
  contact_person_name?: string | null;
  channel: string;
  status: string;
  unread_count: number;
  is_test: boolean;
  ai_paused: boolean;
  window_open: boolean;
  last_inbound_at?: string | null;
  last_message_at?: string | null;
  last_message_preview?: string | null;
  started_at?: string | null;
  closed_at?: string | null;
  messages_count?: number;
}

interface ConversaThreadMessageItem {
  id: string;
  thread_id: string;
  direction: "inbound" | "outbound";
  sender_type: string;
  sender_name?: string | null;
  message_type: string;
  body: string;
  media_url?: string | null;
  media_mime_type?: string | null;
  stored_file_id?: string | null;
  stored_file_code?: string | null;
  media_deleted?: boolean;
  external_id?: string | null;
  metadata_json?: Record<string, unknown> | null;
  template_name?: string | null;
  status: string;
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

function extractFilenameFromUrl(mediaUrl?: string | null): string | null {
  if (!mediaUrl) return null;
  const raw = mediaUrl.split("?")[0].replace(/\/+$/, "").split("/").pop();
  if (!raw || raw.toLowerCase() === "download") return null;
  try {
    return decodeURIComponent(raw).trim() || null;
  } catch {
    return raw.trim() || null;
  }
}

function resolveDocumentMeta(body: string, mediaUrl?: string | null, mimeType?: string | null) {
  const urlName = extractFilenameFromUrl(mediaUrl);
  const cleanBody = (body || "").trim();
  const isPlaceholder = !cleanBody || cleanBody === "[document]";
  const fileName = !isPlaceholder ? cleanBody : urlName || "Documento anexo";
  const displayTitle =
    urlName && cleanBody !== urlName && !isPlaceholder && !cleanBody.includes(".")
      ? urlName
      : fileName;
  const caption = !isPlaceholder && displayTitle !== cleanBody ? cleanBody : null;

  const dotIdx = displayTitle.lastIndexOf(".");
  const ext =
    dotIdx > 0 && dotIdx < displayTitle.length - 1
      ? displayTitle.slice(dotIdx + 1).toUpperCase().slice(0, 8)
      : mimeType?.split("/").pop()?.toUpperCase().slice(0, 8) || "DOC";

  return { displayTitle, caption, ext };
}

function renderDocumentIcon(ext: string, isOutbound: boolean) {
  const upper = ext.toUpperCase();
  const iconClass = cn(
    "h-5 w-5 shrink-0",
    isOutbound ? "text-primary-foreground" : "text-primary"
  );
  if (upper === "PDF") return <IconFileTypePdf className={iconClass} />;
  if (["XLS", "XLSX", "CSV", "ODS"].includes(upper)) {
    return <IconFileSpreadsheet className={iconClass} />;
  }
  if (["XML", "JSON", "KML", "KMZ", "HTML"].includes(upper)) {
    return <IconFileCode className={iconClass} />;
  }
  if (["ZIP", "RAR", "7Z", "TAR", "GZ"].includes(upper)) {
    return <IconFileZip className={iconClass} />;
  }
  if (["DOC", "DOCX", "TXT", "RTF", "ODT"].includes(upper)) {
    return <IconFileText className={iconClass} />;
  }
  return <IconFileDescription className={iconClass} />;
}

function buildThreadsSignature(items: ConversaThreadItem[]): string {
  if (items.length === 0) return "0";
  return items
    .map(
      (t) =>
        `${t.id}:${t.unread_count}:${t.last_message_at || ""}:${t.last_message_preview || ""}:${t.contact_name}:${t.contact_person_name || ""}:${t.ai_paused ? 1 : 0}:${t.window_open ? 1 : 0}:${t.status}`
    )
    .join("|");
}

function buildMessagesSignature(items: ConversaThreadMessageItem[]): string {
  if (items.length === 0) return "0";
  const first = items[0];
  const last = items[items.length - 1];
  const tail = items
    .slice(-20)
    .map(
      (m) =>
        `${m.id}:${m.status}:${m.media_deleted ? 1 : 0}:${m.stored_file_code || ""}:${m.media_url || ""}:${m.body.slice(0, 64)}:${Object.keys(m.metadata_json || {}).length}`
    )
    .join(",");
  return `${items.length}|${first.id}|${last.id}|${tail}`;
}

interface InboxThreadListItemsProps {
  workspaceId: string;
  loadingThreads: boolean;
  threads: ConversaThreadItem[];
  selectedThreadId: string | null;
  onSelectThread: (threadId: string) => void;
}

const InboxThreadListItems: React.FC<InboxThreadListItemsProps> = React.memo(
  ({ workspaceId, loadingThreads, threads, selectedThreadId, onSelectThread }) => {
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
          <EmptyState
            icon={<IconInbox className="h-5 w-5" />}
            title="Nenhuma conversa encontrada"
            description="Ajuste o filtro acima ou sincronize sua instância de WhatsApp."
          />
        </div>
      );
    }

    return (
      <>
        {threads.map((t) => {
          const isSelected = t.id === selectedThreadId;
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
                />
                <div className="absolute -bottom-1 -right-1 h-4 w-4 rounded-md bg-card border border-border flex items-center justify-center shadow-2xs">
                  {renderChannelIcon(t.channel, "h-3 w-3")}
                </div>
              </div>

              {/* Corpo do Item na Sub-Sidebar (mantido enxuto sem 2ª linha de Pessoa) */}
              <div className="min-w-0 flex-1">
                <div className="flex items-center justify-between gap-1.5">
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
                  <span className="text-[10px] font-mono text-muted-foreground shrink-0">
                    {formatShortTime(t.last_message_at)}
                  </span>
                </div>

                <p
                  className={cn(
                    "text-xs truncate mt-0.5",
                    t.unread_count > 0
                      ? "text-foreground font-medium"
                      : "text-muted-foreground"
                  )}
                >
                  {t.last_message_preview || "Sem mensagens ainda"}
                </p>

                <div className="flex items-center justify-between gap-2 mt-1 text-[10px]">
                  <div className="flex items-center gap-1.5 text-muted-foreground truncate">
                    <span className="font-mono">{formatThreadCodeLabel(t)}</span>
                    <span>·</span>
                    <span>{formatChannelLabel(t.channel)}</span>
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
                    {t.ai_paused && (
                      <>
                        <span>·</span>
                        <span className="text-amber-600 dark:text-amber-400">
                          IA pausada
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
  visibleMessages: ConversaThreadMessageItem[];
  highlightedMsgId: string | null;
  mediaIndexByMessageId: Map<string, number>;
  onLoadOlderMessages: () => void;
  onOpenLightbox: (index: number) => void;
  onOpenStoredFileStudio: (fileCodeOrId: string) => void;
}

const InboxMessageTimeline: React.FC<InboxMessageTimelineProps> = React.memo(
  ({
    loadingMessages,
    totalCount,
    hiddenCount,
    visibleMessages,
    highlightedMsgId,
    mediaIndexByMessageId,
    onLoadOlderMessages,
    onOpenLightbox,
    onOpenStoredFileStudio,
  }) => {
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

        {visibleMessages.map((m, idx) => {
          const isOutbound = m.direction === "outbound";
          const isDoc = m.message_type === "document";
          const docMeta = isDoc
            ? resolveDocumentMeta(m.body, m.media_url, m.media_mime_type)
            : null;
          const cleanBody = (m.body || "").trim();
          const isGenericMediaPlaceholder = [
            "[document]",
            "[audio]",
            "[image]",
            "[video]",
          ].includes(cleanBody);
          const shouldRenderBodyText = isDoc
            ? Boolean(docMeta?.caption)
            : !isGenericMediaPlaceholder && Boolean(cleanBody);
          const dayKey = getMessageLocalDayKey(m.created_at);
          const prevDayKey = idx > 0 ? getMessageLocalDayKey(visibleMessages[idx - 1].created_at) : "";
          const showDateDivider = Boolean(dayKey) && (idx === 0 || dayKey !== prevDayKey);

          return (
            <React.Fragment key={m.id}>
              {showDateDivider && <ChatDateDivider isoDate={m.created_at} />}
              <div
                id={`chat-msg-${m.id}`}
                className={cn(
                  "flex rounded-2xl transition-all duration-300",
                  isOutbound ? "justify-end" : "justify-start",
                  highlightedMsgId === m.id &&
                    "ring-2 ring-primary bg-primary/10 p-1.5 -m-1.5"
                )}
              >
              <div
                className={cn(
                  "max-w-[82%] lg:max-w-[68%] rounded-2xl px-4 py-2.5 text-xs space-y-1.5 shadow-2xs",
                  isOutbound
                    ? "bg-primary text-primary-foreground rounded-tr-xs"
                    : "bg-card border border-border text-foreground rounded-tl-xs"
                )}
              >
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
                      <audio
                        controls
                        src={withAuthMediaUrl(m.media_url)}
                        className="max-w-full h-8 my-1"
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
                          alt={m.body}
                          loading="lazy"
                          className="max-h-64 rounded-lg object-cover my-1 border border-border/30 group-hover:opacity-95 transition-opacity"
                        />
                      </button>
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
                  <div
                    className={cn(
                      "flex items-center justify-between gap-3 rounded-xl p-2.5 my-1 border",
                      isOutbound
                        ? "bg-primary-foreground/15 border-primary-foreground/25 text-primary-foreground"
                        : "bg-muted/50 border-border text-foreground"
                    )}
                  >
                    <div className="flex items-center gap-2.5 min-w-0 flex-1">
                      <div
                        className={cn(
                          "h-9 w-9 rounded-lg flex items-center justify-center shrink-0 border",
                          isOutbound
                            ? "bg-primary-foreground/15 border-primary-foreground/25"
                            : "bg-background border-border"
                        )}
                      >
                        {renderDocumentIcon(docMeta.ext, isOutbound)}
                      </div>
                      <div className="min-w-0 flex-1">
                        <div
                          className="text-xs font-semibold truncate"
                          title={docMeta.displayTitle}
                        >
                          {docMeta.displayTitle}
                        </div>
                        <div className="text-[10px] opacity-80 font-mono uppercase">
                          Documento · {docMeta.ext}
                          {m.stored_file_code ? ` · ${m.stored_file_code}` : ""}
                        </div>
                      </div>
                    </div>

                    {m.media_url ? (
                      <div className="flex items-center gap-1.5 shrink-0">
                        <a
                          href={withAuthMediaUrl(m.media_url)}
                          target="_blank"
                          rel="noreferrer"
                          title="Visualizar documento em nova aba"
                          className={cn(
                            "inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium transition-colors border",
                            isOutbound
                              ? "bg-primary-foreground/15 border-primary-foreground/30 hover:bg-primary-foreground/25 text-primary-foreground"
                              : "bg-background border-border hover:bg-muted text-foreground"
                          )}
                        >
                          <IconExternalLink size={13} />
                          <span>Abrir</span>
                        </a>
                        <a
                          href={withAuthMediaUrl(m.media_url)}
                          download={docMeta.displayTitle}
                          title="Baixar arquivo"
                          className={cn(
                            "inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium transition-colors border",
                            isOutbound
                              ? "bg-primary-foreground text-primary border-primary-foreground hover:opacity-90"
                              : "bg-primary text-primary-foreground border-primary hover:opacity-90"
                          )}
                        >
                          <IconDownload size={13} />
                          <span>Baixar</span>
                        </a>
                      </div>
                    ) : (
                      <span className="text-[10px] opacity-70 italic shrink-0">
                        Sem arquivo
                      </span>
                    )}
                  </div>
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
                        isOutbound
                          ? "bg-primary-foreground/15 hover:bg-primary-foreground/25 text-primary-foreground"
                          : "bg-muted hover:bg-muted/80 text-muted-foreground hover:text-foreground"
                      )}
                      title="Abrir no Estúdio de Arquivos (ARQ-XXXX, Link Externo, Pastas, Pessoas)"
                    >
                      <IconFolders size={11} />
                      <span>{m.stored_file_code || "Arquivos"}</span>
                    </button>
                  </div>
                )}
                {shouldRenderBodyText && (
                  <p className="whitespace-pre-wrap leading-relaxed break-words text-[13px]">
                    {isDoc ? docMeta?.caption : m.body}
                  </p>
                )}
                <div className="text-[10px] opacity-75 text-right font-mono">
                  {new Date(m.created_at).toLocaleTimeString("pt-BR", {
                    hour: "2-digit",
                    minute: "2-digit",
                  })}
                </div>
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

export const ConversaInboxView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const { search, navigate } = useRouter();

  const [threads, setThreads] = useState<ConversaThreadItem[]>([]);
  const [activeContact, setActiveContact] = useState<ConversaContactItem | null>(null);
  const [templates, setTemplates] = useState<ConversaTemplateItem[]>([]);
  const [selectedThreadId, setSelectedThreadId] = useState<string | null>(() => {
    if (typeof window === "undefined") return null;
    return new URLSearchParams(search || "").get("thread") || null;
  });
  const [pickerOpen, setPickerOpen] = useState(false);
  const [studioFile, setStudioFile] = useState<StoredFileItem | null>(null);
  const [studioOpen, setStudioOpen] = useState(false);

  const threadsSigRef = useRef<string>("");
  const messagesSigRef = useRef<string>("");
  const selectedThreadIdRef = useRef<string | null>(selectedThreadId);
  selectedThreadIdRef.current = selectedThreadId;

  useEffect(() => {
    const tParam = new URLSearchParams(search || "").get("thread");
    if (tParam) {
      setSelectedThreadId(tParam);
      setStatusFilter("open");
    }
  }, [search]);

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

  // Right Ficha Panel (Retrátil — inicia fechado como no WhatsApp Web)
  const [isFichaOpen, setIsFichaOpen] = useState<boolean>(false);
  const [isEditContactOpen, setIsEditContactOpen] = useState<boolean>(false);

  // Message composer + Attachment Preview Stage + Voice Recorder (PTT)
  const [selectedTemplateId, setSelectedTemplateId] = useState("");
  const [sendingMsg, setSendingMsg] = useState(false);
  const [composerError, setComposerError] = useState<string | null>(null);
  const [queuedAttachments, setQueuedAttachments] = useState<QueuedChatAttachment[]>([]);
  const [activeAttachmentIdx, setActiveAttachmentIdx] = useState<number>(0);
  const [isDraggingOverChat, setIsDraggingOverChat] = useState<boolean>(false);
  const [isRecordingVoice, setIsRecordingVoice] = useState(false);
  const [recordingSeconds, setRecordingSeconds] = useState(0);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const recordedChunksRef = useRef<Blob[]>([]);
  const recordingTimerRef = useRef<number | null>(null);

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

  const fetchThreads = useCallback(
    async (opts?: { silent?: boolean; force?: boolean }) => {
      if (!activeWorkspace) return;
      if (!opts?.silent) setLoadingThreads(true);
      try {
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

        setSelectedThreadId((curr) => {
          if (curr && activeOnly.some((t) => t.id === curr)) {
            return curr;
          }
          return activeOnly[0]?.id || null;
        });
      } catch (err) {
        console.error("Erro ao carregar Caixa de Entrada:", err);
      } finally {
        if (!opts?.silent) setLoadingThreads(false);
      }
    },
    [activeWorkspace, channelFilter, includeTests]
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
      if (!activeWorkspace) return;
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
    setQueuedAttachments([]);
    setActiveAttachmentIdx(0);
    setIsDraggingOverChat(false);
    setComposerError(null);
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
  activeContactIdRef.current = activeThread?.contact_id ?? null;

  // Marca conversa como lida no Inbox (e limpa balão verde no celular) após o tempo configurado de visualização
  useEffect(() => {
    if (
      !activeWorkspace ||
      !activeThread ||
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
    inboxReadConfig.mode,
    inboxReadConfig.viewDelaySeconds,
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

  const filteredThreads = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return threads.filter((t) => {
      if (t.status !== "open" || Boolean(t.closed_at)) return false;
      if (statusFilter === "unread" && t.unread_count <= 0) return false;
      if (!q) return true;
      const codeLower = formatThreadCodeLabel(t).toLowerCase();
      return (
        codeLower.includes(q) ||
        t.contact_name.toLowerCase().includes(q) ||
        (t.contact_person_name && t.contact_person_name.toLowerCase().includes(q)) ||
        (t.contact_phone && t.contact_phone.toLowerCase().includes(q)) ||
        (t.last_message_preview && t.last_message_preview.toLowerCase().includes(q))
      );
    });
  }, [threads, searchQuery, statusFilter]);

  const counts = useMemo(() => {
    let open = 0;
    let unread = 0;
    for (const t of threads) {
      if (t.status !== "open" || Boolean(t.closed_at)) continue;
      open += 1;
      if (t.unread_count > 0) unread += 1;
    }
    return { open, unread };
  }, [threads]);

  const linkedPersonName =
    (activeContact && activeContact.id === activeThread?.contact_id
      ? activeContact.person_name
      : null) ||
    activeThread?.contact_person_name ||
    null;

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

  const templateOptions: SearchableOption[] = useMemo(
    () =>
      templates.map((tpl) => ({
        value: tpl.id,
        label: `${tpl.name} (${tpl.language})`,
      })),
    [templates]
  );

  const handleOpenLocalFilePicker = useCallback(() => {
    fileInputRef.current?.click();
  }, []);

  const handleOpenStoragePicker = useCallback(() => {
    setPickerOpen(true);
  }, []);

  const queuedAttachmentsRef = useRef<QueuedChatAttachment[]>([]);
  queuedAttachmentsRef.current = queuedAttachments;

  const enqueueLocalFiles = useCallback(
    async (files: File[], explicitInitialCaption?: string) => {
      if (!files.length) return;
      const targetThreadId = selectedThreadIdRef.current;
      const wasEmpty = queuedAttachmentsRef.current.length === 0;
      const migratedDraft =
        explicitInitialCaption !== undefined
          ? explicitInitialCaption
          : wasEmpty && targetThreadId
            ? consumeComposerDraft(targetThreadId)
            : "";

      const { items, rejected } = await readFilesToAttachments(files, migratedDraft);
      if (selectedThreadIdRef.current !== targetThreadId) {
        if (migratedDraft && targetThreadId) {
          restoreComposerDraft(targetThreadId, migratedDraft);
        }
        return;
      }

      if (rejected.length > 0) {
        setComposerError(
          `Arquivo(s) acima do limite de 25 MB ignorado(s): ${rejected.join(", ")}.`
        );
      } else {
        setComposerError(null);
      }

      if (items.length === 0) {
        if (migratedDraft && targetThreadId) {
          restoreComposerDraft(targetThreadId, migratedDraft);
        }
        return;
      }

      const startIdx = queuedAttachmentsRef.current.length;
      setQueuedAttachments((prev) => [...prev, ...items]);
      setActiveAttachmentIdx(startIdx);
    },
    []
  );

  const handleFileSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    const selected = Array.from(e.target.files || []);
    e.target.value = "";
    if (!selected.length) return;
    void enqueueLocalFiles(selected);
  };

  const handlePasteComposerFiles = useCallback(
    (files: File[], currentDraft: string) => {
      void enqueueLocalFiles(files, currentDraft);
    },
    [enqueueLocalFiles]
  );

  const handlePasteStageFiles = useCallback(
    (files: File[]) => {
      void enqueueLocalFiles(files, "");
    },
    [enqueueLocalFiles]
  );

  const handleUpdateAttachmentCaption = useCallback((id: string, caption: string) => {
    setQueuedAttachments((prev) =>
      prev.map((item) => (item.id === id ? { ...item, caption } : item))
    );
  }, []);

  const handleRemoveQueuedAttachment = useCallback((id: string) => {
    const current = queuedAttachmentsRef.current;
    const removed = current.find((item) => item.id === id);
    const next = current.filter((item) => item.id !== id);
    const tid = selectedThreadIdRef.current;
    if (next.length === 0 && removed?.caption.trim() && tid) {
      restoreComposerDraft(tid, removed.caption);
    }
    setQueuedAttachments(next);
    setActiveAttachmentIdx((currIdx) =>
      Math.min(currIdx, Math.max(next.length - 1, 0))
    );
  }, []);

  const handleCancelAllAttachments = useCallback(() => {
    const firstCaption = queuedAttachmentsRef.current[0]?.caption || "";
    const tid = selectedThreadIdRef.current;
    if (tid && firstCaption.trim()) {
      restoreComposerDraft(tid, firstCaption);
    }
    setQueuedAttachments([]);
    setActiveAttachmentIdx(0);
  }, []);

  const stopRecordingCleanup = () => {
    if (recordingTimerRef.current) {
      window.clearInterval(recordingTimerRef.current);
      recordingTimerRef.current = null;
    }
    if (mediaRecorderRef.current?.stream) {
      mediaRecorderRef.current.stream.getTracks().forEach((t) => t.stop());
    }
    mediaRecorderRef.current = null;
    setIsRecordingVoice(false);
    setRecordingSeconds(0);
  };

  const handleStartVoiceRecording = useCallback(async () => {
    setComposerError(null);
    if (!navigator.mediaDevices?.getUserMedia) {
      setComposerError("Gravação de áudio não suportada neste navegador.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream);
      recordedChunksRef.current = [];
      recorder.ondataavailable = (ev) => {
        if (ev.data && ev.data.size > 0) {
          recordedChunksRef.current.push(ev.data);
        }
      };
      recorder.start();
      mediaRecorderRef.current = recorder;
      setIsRecordingVoice(true);
      setRecordingSeconds(0);
      recordingTimerRef.current = window.setInterval(() => {
        setRecordingSeconds((prev) => prev + 1);
      }, 1000);
    } catch {
      setComposerError("Permissão de microfone negada ou dispositivo indisponível.");
    }
  }, []);

  const handleCancelVoiceRecording = () => {
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== "inactive") {
      mediaRecorderRef.current.onstop = null;
      mediaRecorderRef.current.stop();
    }
    recordedChunksRef.current = [];
    stopRecordingCleanup();
  };

  const handleFinishAndSendVoice = async () => {
    const recorder = mediaRecorderRef.current;
    if (!recorder || !activeWorkspace || !activeThread) {
      stopRecordingCleanup();
      return;
    }
    setSendingMsg(true);
    recorder.onstop = async () => {
      const blob = new Blob(recordedChunksRef.current, {
        type: recorder.mimeType || "audio/ogg; codecs=opus",
      });
      stopRecordingCleanup();
      const reader = new FileReader();
      reader.onloadend = async () => {
        const base64 = typeof reader.result === "string" ? reader.result : "";
        if (!base64) {
          setSendingMsg(false);
          return;
        }
        try {
          await AXIOS_INSTANCE.post(
            `/api/v1/workspaces/${activeWorkspace.id}/conversa/threads/${activeThread.id}/messages`,
            {
              body: "[audio]",
              message_type: "audio",
              media_data: base64,
              media_filename: `nota-de-voz-${Date.now()}.ogg`,
              media_mime_type: blob.type || "audio/ogg",
              is_voice_note: true,
            }
          );
          await fetchThreadMessages(activeThread.id, { silent: true, force: true });
          await fetchThreads({ silent: true, force: true });
        } catch (err: any) {
          setComposerError(
            err?.response?.data?.message ||
              err?.response?.data?.error?.message ||
              "Falha ao enviar nota de voz."
          );
        } finally {
          setSendingMsg(false);
        }
      };
      reader.readAsDataURL(blob);
    };
    if (recorder.state !== "inactive") {
      recorder.stop();
    }
  };

  const handleSendTextMessage = useCallback(
    async (text: string): Promise<boolean> => {
      if (!activeWorkspace || !activeThread || !text.trim()) return false;
      setSendingMsg(true);
      setComposerError(null);
      try {
        await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/threads/${activeThread.id}/messages`,
          {
            body: text.trim(),
            message_type: "text",
          }
        );
        await fetchThreadMessages(activeThread.id, { silent: true, force: true });
        await fetchThreads({ silent: true, force: true });
        return true;
      } catch (err: any) {
        const apiMsg =
          err?.response?.data?.message ||
          err?.response?.data?.error?.message ||
          "Não foi possível enviar a mensagem.";
        setComposerError(apiMsg);
        return false;
      } finally {
        setSendingMsg(false);
      }
    },
    [activeWorkspace, activeThread, fetchThreadMessages, fetchThreads]
  );

  const handleSendQueuedAttachments = useCallback(async () => {
    if (!activeWorkspace || !activeThread || queuedAttachments.length === 0) return;
    const originThreadId = activeThread.id;
    setSendingMsg(true);
    setComposerError(null);
    const totalInitial = queuedAttachments.length;
    const remaining = [...queuedAttachments];
    try {
      while (remaining.length > 0) {
        const att = remaining[0];
        await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/threads/${originThreadId}/messages`,
          {
            body: att.caption.trim(),
            message_type: att.mediaType,
            media_data: att.base64,
            stored_file_id: att.storedFileId,
            media_filename: att.name,
            media_mime_type: att.mimeType,
          }
        );
        remaining.shift();
      }
      await fetchThreadMessages(originThreadId, { silent: true, force: true });
      await fetchThreads({ silent: true, force: true });
      if (selectedThreadIdRef.current === originThreadId) {
        setQueuedAttachments([]);
        setActiveAttachmentIdx(0);
      }
    } catch (err: any) {
      if (remaining.length < totalInitial) {
        await fetchThreadMessages(originThreadId, { silent: true, force: true });
        await fetchThreads({ silent: true, force: true });
      }
      if (selectedThreadIdRef.current === originThreadId) {
        setQueuedAttachments(remaining);
        setActiveAttachmentIdx(0);
        const apiMsg =
          err?.response?.data?.message ||
          err?.response?.data?.error?.message ||
          "Não foi possível enviar o(s) anexo(s).";
        setComposerError(apiMsg);
      }
    } finally {
      setSendingMsg(false);
    }
  }, [activeWorkspace, activeThread, queuedAttachments, fetchThreadMessages, fetchThreads]);

  const handleSendTemplateMessage = async () => {
    if (!activeWorkspace || !activeThread || !selectedTemplateId) return;
    const tpl = templates.find((t) => t.id === selectedTemplateId);
    if (!tpl) return;
    setSendingMsg(true);
    setComposerError(null);
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/threads/${activeThread.id}/messages`,
        {
          body: tpl.body_text,
          message_type: "template",
          template_name: tpl.name,
        }
      );
      setSelectedTemplateId("");
      await fetchThreadMessages(activeThread.id, { silent: true, force: true });
      await fetchThreads({ silent: true, force: true });
    } catch (err: any) {
      setComposerError(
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

  const handleToggleAiPaused = async (checked: boolean) => {
    if (!activeWorkspace || !activeThread) return;
    try {
      await AXIOS_INSTANCE.patch(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/threads/${activeThread.id}`,
        { ai_paused: checked }
      );
      await fetchThreads({ silent: true, force: true });
    } catch (err) {
      console.error("Erro ao alternar pausa da IA:", err);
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
      await fetchThreads({ silent: true, force: true });
    } catch (err) {
      console.error("Erro ao encerrar conversa:", err);
    }
  };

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
    <div className="flex-1 flex h-full min-h-0 w-full min-w-0 overflow-hidden bg-background">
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
                Conversas
              </span>
              <span className="text-[11px] font-mono text-muted-foreground">
                ({filteredThreads.length})
              </span>
            </div>

            <div className="flex items-center gap-1 shrink-0">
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
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => navigate("/crm/wpp/whatsapp")}
                title="Gerenciar Canais & Conexões (/crm/wpp/whatsapp)"
                aria-label="Gerenciar Canais"
                className="h-7 w-7 p-0"
              >
                <IconPlugConnected size={13} />
              </Button>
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
                { id: "open", label: `Ativas (${counts.open})` },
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
          {showAdvancedFilters && (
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
          {isDevEnvironment && showInboundForm && (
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
            onSelectThread={setSelectedThreadId}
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
            void enqueueLocalFiles(Array.from(e.dataTransfer.files));
          } else {
            setIsDraggingOverChat(false);
          }
        }}
        className={cn(
          "relative flex-1 flex flex-col h-full min-w-0 bg-background overflow-hidden",
          !activeThread && "max-md:hidden"
        )}
      >
        {!activeThread ? (
          <div className="relative flex-1 flex flex-col items-center justify-center p-8 text-center">
            {activeWorkspace.role === "owner" && (
              <div className="absolute top-4 right-6 z-10 flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setIsSliceDrawerOpen(true)}
                  title="Painel de Operações: Caixa de Entrada (Exclusivo Owner)"
                  aria-label="Painel de Operações da Caixa de Entrada"
                  className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-border bg-card text-muted-foreground hover:text-primary hover:border-primary/40 transition-colors shadow-2xs"
                >
                  <IconSettings size={16} stroke={1.8} />
                </button>
              </div>
            )}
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
            <header className="min-h-14 py-1.5 border-b border-border bg-card/60 px-4 flex items-center justify-between gap-3 shrink-0">
              <div className="flex items-center gap-2.5 min-w-0">
                <button
                  type="button"
                  onClick={() => setSelectedThreadId(null)}
                  className="md:hidden p-1.5 rounded-md text-muted-foreground hover:bg-muted hover:text-foreground"
                  aria-label="Voltar para a lista de conversas"
                >
                  <IconChevronLeft size={18} />
                </button>

                <button
                  type="button"
                  onClick={() => setIsFichaOpen(true)}
                  title="Clique para abrir a Ficha do Contato"
                  aria-label={`Abrir Ficha de ${activeThread.contact_name}`}
                  className="flex items-center gap-2.5 min-w-0 text-left rounded-md py-1 pr-2 -ml-1 pl-1 hover:bg-muted/60 transition-colors cursor-pointer"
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
                  />

                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5">
                      {renderChannelIcon(activeThread.channel, "h-4 w-4")}
                      <h2 className="text-sm font-semibold text-foreground truncate">
                        {activeThread.contact_name}
                      </h2>
                    </div>
                    {linkedPersonName ? (
                      <p
                        className="text-[11px] text-muted-foreground/85 truncate leading-tight"
                        data-testid="inbox-header-person-name"
                      >
                        {linkedPersonName}
                      </p>
                    ) : null}
                    <p className="text-[11px] text-muted-foreground truncate">
                      <span
                        className="font-mono font-medium text-foreground/90"
                        data-testid="inbox-header-thread-code"
                      >
                        {formatThreadCodeLabel(activeThread)}
                      </span>
                      {" · "}
                      <span className="font-mono">
                        {activeThread.contact_phone || activeThread.contact_wa_identity}
                      </span>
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

              <div className="flex items-center gap-2.5 shrink-0">
                <div className="hidden sm:flex items-center gap-1.5 text-xs text-muted-foreground border border-border rounded-md px-2.5 py-1 bg-background">
                  <IconRobot className="h-3.5 w-3.5 text-primary" />
                  <span>Pausar IA</span>
                  <Switch
                    checked={activeThread.ai_paused}
                    onCheckedChange={handleToggleAiPaused}
                    aria-label="Pausar Agente IA nesta conversa"
                  />
                </div>

                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setIsGalleryOpen(true)}
                  title="Galeria de fotos, vídeos, áudios, documentos e links desta conversa"
                  className="h-8 px-2.5 text-xs gap-1.5"
                >
                  <IconPhoto size={15} className="text-primary" />
                  <span className="hidden md:inline">Galeria</span>
                  {gallery.totalCount > 0 && (
                    <span className="font-mono text-[10px] font-bold text-primary">
                      ({gallery.totalCount})
                    </span>
                  )}
                </Button>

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

                {activeWorkspace.role === "owner" && (
                  <button
                    type="button"
                    onClick={() => setIsSliceDrawerOpen(true)}
                    title="Painel de Operações: Caixa de Entrada (Exclusivo Owner)"
                    aria-label="Painel de Operações da Caixa de Entrada"
                    className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-border bg-card text-muted-foreground hover:text-primary hover:border-primary/40 transition-colors shadow-2xs"
                  >
                    <IconSettings size={16} stroke={1.8} />
                  </button>
                )}
              </div>
            </header>

            {/* Input oculto de arquivos (suporta múltiplos anexos estilo WhatsApp Web) */}
            <input
              ref={fileInputRef}
              type="file"
              multiple
              onChange={handleFileSelect}
              className="hidden"
              aria-label="Selecionar arquivo para envio"
            />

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

            {/* Área abaixo do Header: Timeline montada + Composer (desmonta no palco) + Palco absoluto */}
            <div className="relative flex-1 min-h-0 flex flex-col overflow-hidden">
              <div
                ref={messagesContainerRef}
                className="flex-1 overflow-y-auto p-4 md:p-6 space-y-3 bg-muted/10 min-h-0"
              >
                <InboxMessageTimeline
                  loadingMessages={loadingMessages}
                  totalCount={messages.length}
                  hiddenCount={hiddenMessagesCount}
                  visibleMessages={visibleMessages}
                  highlightedMsgId={highlightedMsgId}
                  mediaIndexByMessageId={mediaIndexByMessageId}
                  onLoadOlderMessages={handleLoadOlderMessages}
                  onOpenLightbox={setLightboxIndex}
                  onOpenStoredFileStudio={handleOpenStoredFileStudio}
                />
                <div ref={messagesEndRef} />
              </div>

              {queuedAttachments.length === 0 && (
                <div className="p-3 border-t border-border bg-card/60 space-y-2.5 shrink-0">
                  {composerError && (
                    <div
                      role="alert"
                      className="flex items-center justify-between gap-2 rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive"
                    >
                      <div className="flex items-center gap-2">
                        <IconAlertTriangle className="h-4 w-4 shrink-0" />
                        <span>{composerError}</span>
                      </div>
                      <button
                        type="button"
                        onClick={() => setComposerError(null)}
                        aria-label="Fechar alerta de erro"
                        className="text-destructive hover:opacity-80"
                      >
                        <IconX size={14} />
                      </button>
                    </div>
                  )}

                  {hasOfficial24hWindow(activeThread.channel) && !activeThread.window_open ? (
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
                  ) : (
                    <div className="space-y-2">
                      {isRecordingVoice ? (
                        <div className="flex items-center justify-between gap-2 rounded-lg border border-destructive/40 bg-destructive/5 px-3 py-2">
                          <div className="flex items-center gap-2 text-xs font-medium text-destructive">
                            <span className="h-2.5 w-2.5 rounded-full bg-destructive animate-pulse" />
                            <span>
                              Gravando nota de voz (PTT)...{" "}
                              <span className="font-mono">
                                {String(Math.floor(recordingSeconds / 60)).padStart(2, "0")}:
                                {String(recordingSeconds % 60).padStart(2, "0")}
                              </span>
                            </span>
                          </div>
                          <div className="flex items-center gap-1.5">
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              onClick={handleCancelVoiceRecording}
                              disabled={sendingMsg}
                              className="h-8 px-2.5 text-xs gap-1"
                            >
                              <IconTrash size={14} />
                              <span>Cancelar</span>
                            </Button>
                            <Button
                              type="button"
                              size="sm"
                              onClick={handleFinishAndSendVoice}
                              disabled={sendingMsg}
                              className="h-8 px-3 text-xs gap-1.5"
                            >
                              <IconPlayerStopFilled size={13} />
                              <span>Enviar Áudio</span>
                            </Button>
                          </div>
                        </div>
                      ) : (
                        <ChatMessageComposer
                          entityKey={activeThread.id}
                          sending={sendingMsg}
                          placeholder="Digite sua mensagem (Enter envia · Shift+Enter quebra linha)..."
                          onSend={handleSendTextMessage}
                          onOpenLocalFilePicker={handleOpenLocalFilePicker}
                          onOpenStoragePicker={handleOpenStoragePicker}
                          onStartVoiceRecording={handleStartVoiceRecording}
                          onPasteFiles={handlePasteComposerFiles}
                        />
                      )}
                    </div>
                  )}
                </div>
              )}

              {queuedAttachments.length > 0 && (
                <div className="absolute inset-0 z-20 flex flex-col bg-background">
                  {composerError && (
                    <div
                      role="alert"
                      className="mx-4 mt-2 flex items-center justify-between gap-2 rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive shrink-0"
                    >
                      <div className="flex items-center gap-2">
                        <IconAlertTriangle className="h-4 w-4 shrink-0" />
                        <span>{composerError}</span>
                      </div>
                      <button
                        type="button"
                        onClick={() => setComposerError(null)}
                        aria-label="Fechar alerta de erro"
                        className="text-destructive hover:opacity-80"
                      >
                        <IconX size={14} />
                      </button>
                    </div>
                  )}

                  <ChatAttachmentPreviewStage
                    items={queuedAttachments}
                    activeIndex={activeAttachmentIdx}
                    sending={sendingMsg}
                    onSelectIndex={setActiveAttachmentIdx}
                    onUpdateCaption={handleUpdateAttachmentCaption}
                    onRemoveItem={handleRemoveQueuedAttachment}
                    onCancelAll={handleCancelAllAttachments}
                    onAddLocalFiles={handleOpenLocalFilePicker}
                    onAddStorageFile={handleOpenStoragePicker}
                    onPasteMoreFiles={handlePasteStageFiles}
                    onSendAll={handleSendQueuedAttachments}
                  />
                </div>
              )}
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
              onJumpToMessage={handleJumpToMessage}
            />

            {lightboxIndex !== null && gallery.mediaItems.length > 0 && (
              <ChatMediaLightbox
                items={gallery.mediaItems}
                activeIndex={lightboxIndex}
                onClose={() => setLightboxIndex(null)}
                onChangeIndex={setLightboxIndex}
                onJumpToMessage={handleJumpToMessage}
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
          className="w-80 h-full border-l border-border bg-card/40 flex flex-col shrink-0 overflow-hidden max-xl:fixed max-xl:right-0 max-xl:top-[var(--sf-shell-top-offset,56px)] max-xl:bottom-0 max-xl:z-30 max-xl:bg-card max-xl:shadow-xl"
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
              className="p-1 rounded-md text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              <IconX size={15} />
            </button>
          </div>

          <div className="flex-1 overflow-y-auto p-4 space-y-4 min-h-0">
            {!activeContact ? (
              <div className="text-xs text-muted-foreground text-center py-6">
                Carregando dados do contato...
              </div>
            ) : (
              <>
                {/* Hero Estilo WhatsApp Web: Avatar Grande Acima do Nome + Zoom Lightbox */}
                <div className="flex flex-col items-center text-center pt-2 pb-4 border-b border-border/60">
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

                  <h3 className="mt-3 text-base font-bold text-foreground leading-tight break-words max-w-full">
                    {activeContact.name}
                  </h3>
                  {linkedPersonName ? (
                    <p
                      className="mt-0.5 text-xs text-muted-foreground break-words max-w-full"
                      data-testid="inbox-ficha-person-name"
                    >
                      {linkedPersonName}
                    </p>
                  ) : null}
                  <p className="mt-1 text-xs font-mono text-muted-foreground break-all">
                    {activeContact.phone || activeContact.wa_identity}
                  </p>
                  {activeContact.phone &&
                    activeContact.wa_identity &&
                    activeContact.wa_identity !== activeContact.phone && (
                      <p className="mt-0.5 text-[11px] font-mono text-muted-foreground/80 truncate max-w-full">
                        {activeContact.wa_identity}
                      </p>
                    )}
                  <div className="mt-1.5 flex items-center justify-center gap-1.5 text-[11px] text-muted-foreground">
                    {renderChannelIcon(activeContact.channel || activeThread.channel, "h-3.5 w-3.5")}
                    <span>{formatChannelLabel(activeContact.channel || activeThread.channel)}</span>
                    <span>·</span>
                    <span className="font-mono" title="Origem do nome">
                      {activeContact.name_source}
                    </span>
                  </div>

                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    data-testid="inbox-ficha-edit-contact-btn"
                    onClick={() => setIsEditContactOpen(true)}
                    className="mt-3 h-8 text-xs gap-1.5"
                  >
                    <IconEdit size={14} />
                    <span>Editar Contato / Vincular Pessoa</span>
                  </Button>
                </div>

                {/* Bloco de Referência & Página Isolada da Conversa (Acompanhamento / Auditoria) */}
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
                    <a
                      href={`/crm/conversas/${encodeURIComponent(formatThreadCodeLabel(activeThread))}`}
                      target="_blank"
                      rel="noopener noreferrer"
                      data-testid="inbox-ficha-isolated-link"
                      className="flex-1 inline-flex items-center justify-center gap-1.5 h-8 px-2.5 rounded-md border border-primary/30 bg-primary/10 text-primary hover:bg-primary/15 font-medium text-xs transition-colors"
                      title="Abrir esta conversa em página isolada para acompanhamento e auditoria"
                    >
                      <IconExternalLink size={14} />
                      <span>Abrir Página Isolada</span>
                    </a>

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

                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() =>
                      navigate(`/crm/contatos/${activeThread.contact_id}/historico`)
                    }
                    className="w-full h-8 text-xs gap-1.5"
                  >
                    <IconHistory size={14} />
                    <span>Histórico de Conversas do Contato</span>
                  </Button>
                </div>

                {/* Lista de Atributos Qualificados (Somente Leitura quando existentes) */}
                {Object.keys(activeContact.ficha || {}).length > 0 && (
                  <div className="space-y-2">
                    <div className="text-xs font-semibold text-foreground flex items-center justify-between">
                      <span>Campos Qualificados</span>
                      <span className="font-mono text-[11px] text-muted-foreground">
                        ({Object.keys(activeContact.ficha).length})
                      </span>
                    </div>
                    <div className="divide-y divide-border/60 rounded-lg border border-border/60 bg-card">
                      {Object.entries(activeContact.ficha).map(([k, v]) => (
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
                )}
              </>
            )}
          </div>
        </aside>
      )}

      <StorageFilePickerModal
        open={pickerOpen}
        workspaceId={activeWorkspace.id}
        onClose={() => setPickerOpen(false)}
        onSelectFile={(f) => {
          const currentLen = queuedAttachmentsRef.current.length;
          const initialCaption =
            currentLen === 0 && selectedThreadId
              ? consumeComposerDraft(selectedThreadId)
              : "";
          const att = storedFileToAttachment(f, initialCaption);
          setQueuedAttachments((prev) => [...prev, att]);
          setActiveAttachmentIdx(currentLen);
        }}
      />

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
        onSaved={async (updated) => {
          setActiveContact(updated);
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
          setIsEditContactOpen(false);
          await fetchThreads({ silent: true, force: true });
        }}
      />

      {activeWorkspace.role === "owner" && (
        <SliceSettingsDrawer
          open={isSliceDrawerOpen}
          onClose={() => setIsSliceDrawerOpen(false)}
          sliceId="conversa_inbox"
          sliceLabel="Caixa de Entrada"
          sliceSlug="app/conversa/caixa-de-entrada"
        />
      )}
    </div>
  );
};
export default ConversaInboxView;
