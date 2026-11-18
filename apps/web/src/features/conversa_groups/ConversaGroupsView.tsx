import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  IconAlertTriangle,
  IconBrandWhatsapp,
  IconCheck,
  IconChevronLeft,
  IconChevronUp,
  IconDownload,
  IconExternalLink,
  IconFileCode,
  IconFileDescription,
  IconFileSpreadsheet,
  IconFileText,
  IconFileTypePdf,
  IconFileZip,
  IconFilter,
  IconFolders,
  IconLayoutSidebarRightCollapse,
  IconLayoutSidebarRightExpand,
  IconPhoto,
  IconPlus,
  IconRefresh,
  IconSearch,
  IconSettings,
  IconUsersGroup,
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
import { SearchableSelect } from "@/components/ui/searchable-select";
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
import { AttachmentModal } from "@/features/storage/AttachmentModal";
import { StorageFilePickerModal } from "@/features/storage/StorageFilePickerModal";
import { type StoredFileItem, withAuthMediaUrl } from "@/features/storage/types";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { cn } from "@/lib/utils";

// customShellLayout: true (definido em ./meta.ts)
export { FEATURE_META } from "./meta";

const MESSAGE_WINDOW_STEP = 80;

interface ConversaGroupItem {
  id: string;
  workspace_id: string;
  group_jid: string;
  instance_name: string;
  subject: string;
  description?: string | null;
  participant_count: number;
  is_monitored: boolean;
  unread_count: number;
  last_message_at?: string | null;
  last_message_preview?: string | null;
}

interface ConversaGroupMessageItem {
  id: string;
  group_id: string;
  sender_jid: string;
  sender_name: string;
  sender_phone?: string | null;
  direction: "inbound" | "outbound";
  message_type: string;
  body: string;
  media_url?: string | null;
  stored_file_id?: string | null;
  stored_file_code?: string | null;
  media_deleted?: boolean;
  external_id?: string | null;
  metadata_json?: Record<string, unknown> | null;
  created_at: string;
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

function resolveDocumentMeta(body: string, mediaUrl?: string | null) {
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
      : "DOC";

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
        `${g.id}:${g.unread_count}:${g.last_message_at || ""}:${g.last_message_preview || ""}:${g.subject}:${g.participant_count}:${g.is_monitored ? 1 : 0}`
    )
    .join("|");
}

function buildGroupMessagesSignature(items: ConversaGroupMessageItem[]): string {
  if (items.length === 0) return "0";
  const first = items[0];
  const last = items[items.length - 1];
  const tail = items
    .slice(-20)
    .map(
      (m) =>
        `${m.id}:${m.media_deleted ? 1 : 0}:${m.stored_file_code || ""}:${m.media_url || ""}:${m.body.slice(0, 64)}:${Object.keys(m.metadata_json || {}).length}`
    )
    .join(",");
  return `${items.length}|${first.id}|${last.id}|${tail}`;
}

interface GroupListItemsProps {
  workspaceId: string;
  loadingGroups: boolean;
  groups: ConversaGroupItem[];
  selectedGroupId: string | null;
  onSelectGroup: (groupId: string) => void;
}

const GroupListItems: React.FC<GroupListItemsProps> = React.memo(
  ({ workspaceId, loadingGroups, groups, selectedGroupId, onSelectGroup }) => {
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
          <EmptyState
            icon={<IconUsersGroup className="h-5 w-5" />}
            title="Nenhum grupo encontrado"
            description="Ajuste o filtro acima ou sincronize sua instância de WhatsApp."
          />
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
                    "text-xs truncate mt-0.5",
                    g.unread_count > 0
                      ? "text-foreground font-medium"
                      : "text-muted-foreground"
                  )}
                >
                  {g.last_message_preview || g.group_jid}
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
  visibleMessages: ConversaGroupMessageItem[];
  highlightedMsgId: string | null;
  mediaIndexByMessageId: Map<string, number>;
  onLoadOlderMessages: () => void;
  onOpenLightbox: (index: number) => void;
  onOpenStoredFileStudio: (fileCodeOrId: string) => void;
}

const GroupMessageTimeline: React.FC<GroupMessageTimelineProps> = React.memo(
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

        {visibleMessages.map((m, msgIdx) => {
          const isOutbound = m.direction === "outbound";
          const isDoc = m.message_type === "document";
          const docMeta = isDoc ? resolveDocumentMeta(m.body, m.media_url) : null;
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
          const prevDayKey =
            msgIdx > 0 ? getMessageLocalDayKey(visibleMessages[msgIdx - 1].created_at) : "";
          const showDateDivider = Boolean(dayKey) && (msgIdx === 0 || dayKey !== prevDayKey);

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
                <div className="font-semibold text-[11px] opacity-85">
                  {m.sender_name}
                </div>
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
GroupMessageTimeline.displayName = "GroupMessageTimeline";

export const ConversaGroupsView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const { search } = useRouter();

  const [groups, setGroups] = useState<ConversaGroupItem[]>([]);
  const [selectedGroupId, setSelectedGroupId] = useState<string | null>(() => {
    if (typeof window === "undefined") return null;
    const rawParam = new URLSearchParams(search || "").get("group") || "";
    return /^[0-9a-f]{8}-[0-9a-f]{4}-/i.test(rawParam) ? rawParam : null;
  });
  const [pickerOpen, setPickerOpen] = useState(false);
  const [studioFile, setStudioFile] = useState<StoredFileItem | null>(null);
  const [studioOpen, setStudioOpen] = useState(false);

  const groupsSigRef = useRef<string>("");
  const messagesSigRef = useRef<string>("");
  const groupsRef = useRef<ConversaGroupItem[]>([]);
  groupsRef.current = groups;
  const selectedGroupIdRef = useRef<string | null>(selectedGroupId);
  selectedGroupIdRef.current = selectedGroupId;
  const pendingQueryGroupRef = useRef<string | null>(
    new URLSearchParams(search || "").get("group") || null
  );

  useEffect(() => {
    const gParam = new URLSearchParams(search || "").get("group");
    if (!gParam) {
      pendingQueryGroupRef.current = null;
      return;
    }
    setStatusFilter("open");
    const matched = groupsRef.current.find(
      (g) => g.id === gParam || g.group_jid === gParam
    );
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
  const [isSliceDrawerOpen, setIsSliceDrawerOpen] = useState(false);

  // Right Ficha do Grupo Panel (Retrátil — inicia fechado como no WhatsApp Web)
  const [isFichaOpen, setIsFichaOpen] = useState<boolean>(false);

  const toggleFichaPanel = useCallback(() => {
    setIsFichaOpen((prev) => !prev);
  }, []);

  // Create group form
  const [showCreateGroup, setShowCreateGroup] = useState(false);
  const [newGroupJid, setNewGroupJid] = useState("");
  const [newInstanceName, setNewInstanceName] = useState("principal");
  const [newSubject, setNewSubject] = useState("");
  const [newParticipantsCount, setNewParticipantsCount] = useState("12");

  // Send message form + Attachment Preview Stage
  const [senderName, setSenderName] = useState("Operador");
  const [isFromMe, setIsFromMe] = useState(true);
  const [sending, setSending] = useState(false);
  const [composerError, setComposerError] = useState<string | null>(null);
  const [queuedAttachments, setQueuedAttachments] = useState<QueuedChatAttachment[]>([]);
  const queuedAttachmentsRef = useRef<QueuedChatAttachment[]>([]);
  queuedAttachmentsRef.current = queuedAttachments;
  const [activeAttachmentIdx, setActiveAttachmentIdx] = useState<number>(0);
  const [isDraggingOverChat, setIsDraggingOverChat] = useState<boolean>(false);

  // Group Gallery Modal + Media Lightbox + Jump-to-Message highlight
  const [isGalleryOpen, setIsGalleryOpen] = useState(false);
  const [lightboxIndex, setLightboxIndex] = useState<number | null>(null);
  const [highlightedMsgId, setHighlightedMsgId] = useState<string | null>(null);
  const highlightTimeoutRef = useRef<number | null>(null);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const messagesContainerRef = useRef<HTMLDivElement>(null);
  const isPrependingHistoryRef = useRef<boolean>(false);
  const prevScrollHeightRef = useRef<number>(0);
  const prevScrollTopRef = useRef<number>(0);
  const skipNextAutoScrollBottomRef = useRef<boolean>(false);
  const lastRenderedGroupIdRef = useRef<string | null>(null);
  const lastTailMessageIdRef = useRef<string | null>(null);

  const fetchGroups = useCallback(
    async (opts?: { silent?: boolean; force?: boolean }) => {
      if (!activeWorkspace) return;
      if (!opts?.silent) setLoadingGroups(true);
      try {
        const res = await AXIOS_INSTANCE.get<ConversaGroupItem[]>(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/groups`
        );
        const nextSig = buildGroupsSignature(res.data);
        if (opts?.force || nextSig !== groupsSigRef.current) {
          groupsSigRef.current = nextSig;
          setGroups(res.data);
        }
        const pendingParam = pendingQueryGroupRef.current;
        if (pendingParam) {
          pendingQueryGroupRef.current = null;
          const matchedFromQuery = res.data.find(
            (g) => g.id === pendingParam || g.group_jid === pendingParam
          );
          if (matchedFromQuery) {
            if (!matchedFromQuery.is_monitored) {
              setIncludeArchived(true);
            }
            setStatusFilter("open");
            setSelectedGroupId(matchedFromQuery.id);
            return;
          }
        }
        setSelectedGroupId((curr) => {
          const allowArchived = includeArchivedRef.current;
          if (
            curr &&
            res.data.some((g) => g.id === curr && (allowArchived || g.is_monitored))
          ) {
            return curr;
          }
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
    [activeWorkspace]
  );

  useEffect(() => {
    groupsSigRef.current = "";
    void fetchGroups({ force: true });
  }, [fetchGroups]);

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
    if (!includeArchived && selectedGroupId) {
      const current = groupsRef.current.find((g) => g.id === selectedGroupId);
      if (current && !current.is_monitored) {
        const firstOpen = groupsRef.current.find((g) => g.is_monitored);
        setSelectedGroupId(firstOpen ? firstOpen.id : null);
      }
    }
  }, [includeArchived, selectedGroupId]);

  const fetchGroupMessages = useCallback(
    async (groupId: string, opts?: { silent?: boolean; force?: boolean }) => {
      if (!activeWorkspace) return;
      if (!opts?.silent) setLoadingMessages(true);
      try {
        const res = await AXIOS_INSTANCE.get<ConversaGroupMessageItem[]>(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/groups/${groupId}/messages`
        );
        if (selectedGroupIdRef.current !== groupId) return;
        const nextSig = buildGroupMessagesSignature(res.data);
        if (opts?.force || nextSig !== messagesSigRef.current) {
          messagesSigRef.current = nextSig;
          setMessages(res.data);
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

  // Reseta a timeline APENAS quando selectedGroupId muda (nunca em polling de groups!)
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
    if (selectedGroupId) {
      void fetchGroupMessages(selectedGroupId, { force: true });
    }
  }, [selectedGroupId, fetchGroupMessages]);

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
    const activeBase = includeArchived
      ? byInstance
      : byInstance.filter((g) => g.is_monitored);
    return {
      open: activeBase.length,
      unread: activeBase.filter((g) => g.unread_count > 0).length,
      archived: byInstance.filter((g) => !g.is_monitored).length,
    };
  }, [groups, includeArchived, instanceFilter]);

  const filteredGroups = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return groups.filter((g) => {
      if (!includeArchived && !g.is_monitored) return false;
      if (statusFilter === "unread" && g.unread_count <= 0) return false;
      if (instanceFilter !== "all" && g.instance_name !== instanceFilter) {
        return false;
      }
      if (!q) return true;
      return (
        g.subject.toLowerCase().includes(q) ||
        g.group_jid.toLowerCase().includes(q) ||
        g.instance_name.toLowerCase().includes(q) ||
        (g.last_message_preview || "").toLowerCase().includes(q)
      );
    });
  }, [groups, searchQuery, statusFilter, includeArchived, instanceFilter]);

  const activeGroup = useMemo(
    () => groups.find((g) => g.id === selectedGroupId) || null,
    [groups, selectedGroupId]
  );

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

  const handleCreateGroup = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !newGroupJid.trim() || !newSubject.trim()) return;
    setSending(true);
    try {
      const jid = newGroupJid.includes("@g.us")
        ? newGroupJid.trim()
        : `${newGroupJid.trim()}@g.us`;
      const res = await AXIOS_INSTANCE.post<ConversaGroupItem>(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/groups`,
        {
          group_jid: jid,
          instance_name: newInstanceName.trim() || "principal",
          subject: newSubject.trim(),
          participant_count: Number(newParticipantsCount) || 1,
          is_monitored: true,
        }
      );
      setShowCreateGroup(false);
      setNewGroupJid("");
      setNewSubject("");
      await fetchGroups({ force: true });
      setSelectedGroupId(res.data.id);
    } catch (err) {
      console.error("Erro ao cadastrar grupo:", err);
    } finally {
      setSending(false);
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
      await fetchGroups({ silent: true, force: true });
    } catch (err) {
      console.error("Erro ao reabrir grupo:", err);
    }
  };

  const handleOpenLocalFilePicker = useCallback(() => {
    fileInputRef.current?.click();
  }, []);

  const handleOpenStoragePicker = useCallback(() => {
    setPickerOpen(true);
  }, []);

  const enqueueLocalGroupFiles = useCallback(
    async (files: File[], explicitInitialCaption?: string) => {
      if (!files.length) return;
      const targetGroupId = selectedGroupIdRef.current;
      const currentQueueLen = queuedAttachmentsRef.current.length;
      const migratedDraft =
        explicitInitialCaption !== undefined
          ? explicitInitialCaption
          : currentQueueLen === 0 && targetGroupId
            ? consumeComposerDraft(targetGroupId)
            : "";

      const { items, rejected } = await readFilesToAttachments(files, migratedDraft);
      if (selectedGroupIdRef.current !== targetGroupId) {
        if (migratedDraft && targetGroupId) {
          restoreComposerDraft(targetGroupId, migratedDraft);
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
        if (migratedDraft && targetGroupId) {
          restoreComposerDraft(targetGroupId, migratedDraft);
        }
        return;
      }

      const startIdx = queuedAttachmentsRef.current.length;
      setQueuedAttachments((prev) => [...prev, ...items]);
      setActiveAttachmentIdx(startIdx);
    },
    []
  );

  const handleGroupFileSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    const selected = Array.from(e.target.files || []);
    e.target.value = "";
    if (!selected.length) return;
    void enqueueLocalGroupFiles(selected);
  };

  const handlePasteComposerFiles = useCallback(
    (files: File[], currentDraft: string) => {
      void enqueueLocalGroupFiles(files, currentDraft);
    },
    [enqueueLocalGroupFiles]
  );

  const handlePasteStageFiles = useCallback(
    (files: File[]) => {
      void enqueueLocalGroupFiles(files, "");
    },
    [enqueueLocalGroupFiles]
  );

  const handleUpdateAttachmentCaption = useCallback((id: string, caption: string) => {
    setQueuedAttachments((prev) =>
      prev.map((item) => (item.id === id ? { ...item, caption } : item))
    );
  }, []);

  const handleRemoveQueuedAttachment = useCallback(
    (id: string) => {
      const current = queuedAttachmentsRef.current;
      const removed = current.find((item) => item.id === id);
      const next = current.filter((item) => item.id !== id);
      if (next.length === 0 && removed?.caption.trim() && selectedGroupId) {
        restoreComposerDraft(selectedGroupId, removed.caption);
      }
      setQueuedAttachments(next);
      setActiveAttachmentIdx((currIdx) =>
        Math.min(currIdx, Math.max(next.length - 1, 0))
      );
    },
    [selectedGroupId]
  );

  const handleCancelAllAttachments = useCallback(() => {
    const firstCaption = queuedAttachmentsRef.current[0]?.caption || "";
    if (firstCaption.trim() && selectedGroupId) {
      restoreComposerDraft(selectedGroupId, firstCaption);
    }
    setQueuedAttachments([]);
    setActiveAttachmentIdx(0);
  }, [selectedGroupId]);

  const handleSendGroupMessage = useCallback(
    async (text: string): Promise<boolean> => {
      if (!activeWorkspace || !activeGroup || !text.trim()) return false;
      setSending(true);
      setComposerError(null);
      try {
        await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/groups/${activeGroup.id}/messages`,
          {
            sender_name: senderName.trim() || "Operador",
            body: text.trim(),
            direction: isFromMe ? "outbound" : "inbound",
            message_type: "text",
          }
        );
        await fetchGroupMessages(activeGroup.id, { silent: true, force: true });
        await fetchGroups({ silent: true, force: true });
        return true;
      } catch (err: any) {
        setComposerError(
          err?.response?.data?.message ||
            err?.response?.data?.error?.message ||
            "Não foi possível enviar a mensagem no grupo."
        );
        return false;
      } finally {
        setSending(false);
      }
    },
    [activeWorkspace, activeGroup, senderName, isFromMe, fetchGroupMessages, fetchGroups]
  );

  const handleSendQueuedGroupAttachments = useCallback(async () => {
    if (!activeWorkspace || !activeGroup || queuedAttachments.length === 0) return;
    const originGroupId = activeGroup.id;
    setSending(true);
    setComposerError(null);
    const totalInitial = queuedAttachments.length;
    const remaining = [...queuedAttachments];
    try {
      while (remaining.length > 0) {
        const att = remaining[0];
        await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/groups/${originGroupId}/messages`,
          {
            sender_name: senderName.trim() || "Operador",
            body: att.caption.trim(),
            direction: isFromMe ? "outbound" : "inbound",
            message_type: att.mediaType,
            media_data: att.base64,
            stored_file_id: att.storedFileId,
            media_filename: att.name,
          }
        );
        remaining.shift();
      }
      await fetchGroupMessages(originGroupId, { silent: true, force: true });
      await fetchGroups({ silent: true, force: true });
      if (selectedGroupIdRef.current === originGroupId) {
        setQueuedAttachments([]);
        setActiveAttachmentIdx(0);
      }
    } catch (err: any) {
      if (remaining.length < totalInitial) {
        void fetchGroupMessages(originGroupId, { silent: true, force: true });
        void fetchGroups({ silent: true, force: true });
      }
      if (selectedGroupIdRef.current === originGroupId) {
        setQueuedAttachments(remaining);
        setActiveAttachmentIdx(0);
        setComposerError(
          err?.response?.data?.message ||
            err?.response?.data?.error?.message ||
            "Não foi possível enviar o(s) anexo(s) no grupo."
        );
      }
    } finally {
      setSending(false);
    }
  }, [
    activeWorkspace,
    activeGroup,
    queuedAttachments,
    senderName,
    isFromMe,
    fetchGroupMessages,
    fetchGroups,
  ]);

  const groupTeamSwitch = useMemo(
    () => (
      <div className="flex items-center gap-1.5 text-xs text-muted-foreground shrink-0 px-1 h-9">
        <Switch
          checked={isFromMe}
          onCheckedChange={setIsFromMe}
          aria-label="Enviado pela equipe"
        />
        <span>Equipe</span>
      </div>
    ),
    [isFromMe]
  );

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
    <div className="flex-1 flex h-full min-h-0 w-full min-w-0 overflow-hidden bg-background">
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
                Grupos de WhatsApp
              </span>
              <span className="text-[11px] font-mono text-muted-foreground">
                ({filteredGroups.length})
              </span>
            </div>

            <div className="flex items-center gap-1 shrink-0">
              <Button
                type="button"
                variant={showCreateGroup ? "default" : "outline"}
                size="sm"
                onClick={() => setShowCreateGroup((prev) => !prev)}
                title="Vincular novo grupo (@g.us)"
                className="h-7 px-2 text-[11px] gap-1"
              >
                <IconPlus size={13} />
                <span>Novo</span>
              </Button>
              <Button
                type="button"
                variant={showAdvancedFilters ? "default" : "outline"}
                size="sm"
                onClick={() => setShowAdvancedFilters((prev) => !prev)}
                title="Filtrar por instância ou grupos arquivados"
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
                { id: "open", label: `Ativos (${counts.open})` },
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
              <div className="flex items-center justify-between text-xs text-muted-foreground px-0.5">
                <span>Incluir grupos arquivados ({counts.archived})</span>
                <Switch
                  checked={includeArchived}
                  onCheckedChange={setIncludeArchived}
                  aria-label="Incluir grupos arquivados"
                />
              </div>
            </div>
          )}

          {showCreateGroup && (
            <form
              onSubmit={handleCreateGroup}
              className="pt-2 border-t border-primary/30 space-y-2 bg-primary/5 -mx-2.5 px-2.5 pb-2"
            >
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-semibold text-foreground">
                  Vincular Grupo (@g.us)
                </span>
                <button
                  type="button"
                  onClick={() => setShowCreateGroup(false)}
                  aria-label="Fechar formulário de grupo"
                  className="text-muted-foreground hover:text-foreground p-0.5"
                >
                  <IconX size={13} />
                </button>
              </div>
              <ClearableInput
                placeholder="Assunto do grupo (ex: VIP Clientes)"
                value={newSubject}
                onChange={(e) => setNewSubject(e.target.value)}
                onClear={() => setNewSubject("")}
                className="h-7 text-xs"
              />
              <ClearableInput
                placeholder="JID (ex: 12036304958@g.us)"
                value={newGroupJid}
                onChange={(e) => setNewGroupJid(e.target.value)}
                onClear={() => setNewGroupJid("")}
                className="h-7 text-xs"
              />
              <div className="grid grid-cols-2 gap-1.5">
                <ClearableInput
                  placeholder="Instância"
                  value={newInstanceName}
                  onChange={(e) => setNewInstanceName(e.target.value)}
                  onClear={() => setNewInstanceName("")}
                  className="h-7 text-xs"
                />
                <ClearableInput
                  placeholder="Membros"
                  value={newParticipantsCount}
                  onChange={(e) => setNewParticipantsCount(e.target.value)}
                  onClear={() => setNewParticipantsCount("")}
                  className="h-7 text-xs"
                />
              </div>
              <Button type="submit" size="sm" className="w-full h-7 text-xs" disabled={sending}>
                <IconPlus className="mr-1.5 h-3.5 w-3.5" />
                Salvar
              </Button>
            </form>
          )}
        </div>

        {/* Lista Rolável 100% Altura de Grupos (Memoizada) */}
        <div className="flex-1 overflow-y-auto divide-y divide-border/50 min-h-0">
          <GroupListItems
            workspaceId={activeWorkspace.id}
            loadingGroups={loadingGroups}
            groups={filteredGroups}
            selectedGroupId={selectedGroupId}
            onSelectGroup={setSelectedGroupId}
          />
        </div>
      </aside>

      {/* =====================================================================
          COLUNA 2 (CANVAS CENTRAL 100% ALTURA): TIMELINE DO GRUPO + COMPOSER ISOLADO
         ===================================================================== */}
      <section
        onDragOver={(e) => {
          if (!activeGroup) return;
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
          if (!activeGroup) return;
          if (e.dataTransfer?.files?.length) {
            e.preventDefault();
            setIsDraggingOverChat(false);
            void enqueueLocalGroupFiles(Array.from(e.dataTransfer.files));
          } else {
            setIsDraggingOverChat(false);
          }
        }}
        className={cn(
          "relative flex-1 flex flex-col h-full min-w-0 bg-background overflow-hidden",
          !activeGroup && "max-md:hidden"
        )}
      >
        {!activeGroup ? (
          <div className="relative flex-1 flex flex-col items-center justify-center p-8 text-center">
            {activeWorkspace.role === "owner" && (
              <div className="absolute top-4 right-6 z-10 flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setIsSliceDrawerOpen(true)}
                  title="Painel de Operações: Grupos (Exclusivo Owner)"
                  aria-label="Painel de Operações de Grupos"
                  className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-border bg-card text-muted-foreground hover:text-primary hover:border-primary/40 transition-colors shadow-2xs"
                >
                  <IconSettings size={16} stroke={1.8} />
                </button>
              </div>
            )}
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
            <header className="h-14 border-b border-border bg-card/60 px-4 flex items-center justify-between gap-3 shrink-0">
              <div className="flex items-center gap-2.5 min-w-0">
                <button
                  type="button"
                  onClick={() => setSelectedGroupId(null)}
                  className="md:hidden p-1.5 rounded-md text-muted-foreground hover:bg-muted hover:text-foreground"
                  aria-label="Voltar para a lista de grupos"
                >
                  <IconChevronLeft size={18} />
                </button>

                <button
                  type="button"
                  onClick={() => setIsFichaOpen(true)}
                  title="Clique para abrir a Ficha do Grupo"
                  aria-label={`Abrir Ficha do grupo ${activeGroup.subject}`}
                  className="flex items-center gap-2.5 min-w-0 text-left rounded-md py-1 pr-2 -ml-1 pl-1 hover:bg-muted/60 transition-colors cursor-pointer"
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

              <div className="flex items-center gap-2 shrink-0">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setIsGalleryOpen(true)}
                  title="Galeria de fotos, vídeos, áudios, documentos e links deste grupo"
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

                {activeWorkspace.role === "owner" && (
                  <button
                    type="button"
                    onClick={() => setIsSliceDrawerOpen(true)}
                    title="Painel de Operações: Grupos (Exclusivo Owner)"
                    aria-label="Painel de Operações de Grupos"
                    className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-border bg-card text-muted-foreground hover:text-primary hover:border-primary/40 transition-colors shadow-2xs"
                  >
                    <IconSettings size={16} stroke={1.8} />
                  </button>
                )}
              </div>
            </header>

            <input
              ref={fileInputRef}
              type="file"
              multiple
              onChange={handleGroupFileSelect}
              className="hidden"
              aria-label="Selecionar arquivo para envio no grupo"
            />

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
                className="flex-1 overflow-y-auto p-4 md:p-6 space-y-3 bg-muted/10 min-h-0"
              >
                <GroupMessageTimeline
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
                <div className="p-3 border-t border-border bg-card/60 space-y-2 shrink-0">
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

                  <ChatMessageComposer
                    entityKey={activeGroup.id}
                    sending={sending}
                    placeholder="Digite uma mensagem no grupo (Enter envia · Shift+Enter quebra linha)..."
                    onSend={handleSendGroupMessage}
                    onOpenLocalFilePicker={handleOpenLocalFilePicker}
                    onOpenStoragePicker={handleOpenStoragePicker}
                    onPasteFiles={handlePasteComposerFiles}
                    senderName={senderName}
                    onSenderNameChange={setSenderName}
                    extraControls={groupTeamSwitch}
                  />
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
                    sending={sending}
                    onSelectIndex={setActiveAttachmentIdx}
                    onUpdateCaption={handleUpdateAttachmentCaption}
                    onRemoveItem={handleRemoveQueuedAttachment}
                    onCancelAll={handleCancelAllAttachments}
                    onAddLocalFiles={handleOpenLocalFilePicker}
                    onAddStorageFile={handleOpenStoragePicker}
                    onPasteMoreFiles={handlePasteStageFiles}
                    onSendAll={handleSendQueuedGroupAttachments}
                    senderName={senderName}
                    onSenderNameChange={setSenderName}
                    extraControls={groupTeamSwitch}
                  />
                </div>
              )}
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
              onJumpToMessage={handleJumpToMessage}
            />

            {lightboxIndex !== null && gallery.mediaItems.length > 0 && (
              <ChatMediaLightbox
                items={gallery.mediaItems}
                activeIndex={lightboxIndex}
                onClose={() => setLightboxIndex(null)}
                onChangeIndex={setLightboxIndex}
                onJumpToMessage={handleJumpToMessage}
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
          className="w-80 h-full border-l border-border bg-card/40 flex flex-col shrink-0 overflow-hidden max-xl:fixed max-xl:right-0 max-xl:top-[var(--sf-shell-top-offset,56px)] max-xl:bottom-0 max-xl:z-30 max-xl:bg-card max-xl:shadow-xl"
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
              className="p-1 rounded-md text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              <IconX size={15} />
            </button>
          </div>

          <div className="flex-1 overflow-y-auto p-4 space-y-4 min-h-0">
            {/* Hero Estilo WhatsApp Web: Avatar Grande Acima do Nome + Zoom Lightbox */}
            <div className="flex flex-col items-center text-center pt-2 pb-4 border-b border-border/60">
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

              <h3 className="mt-3 text-base font-bold text-foreground leading-tight break-words max-w-full">
                {activeGroup.subject}
              </h3>
              <p className="mt-1 text-xs text-muted-foreground">
                Grupo · {activeGroup.participant_count} participantes
              </p>
              <p className="mt-0.5 text-[11px] font-mono text-muted-foreground/80 break-all">
                {activeGroup.group_jid}
              </p>
            </div>

            {activeGroup.description && activeGroup.description.trim() && (
              <div className="space-y-1.5 border-b border-border/60 pb-4">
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
            </div>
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
            currentLen === 0 && selectedGroupId
              ? consumeComposerDraft(selectedGroupId)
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
          if (selectedGroupId) void fetchGroupMessages(selectedGroupId, { force: true });
        }}
        onDeleted={() => {
          setStudioOpen(false);
          setStudioFile(null);
          if (selectedGroupId) void fetchGroupMessages(selectedGroupId, { force: true });
        }}
      />

      {activeWorkspace.role === "owner" && (
        <SliceSettingsDrawer
          open={isSliceDrawerOpen}
          onClose={() => setIsSliceDrawerOpen(false)}
          sliceId="conversa_groups"
          sliceLabel="Grupos de WhatsApp"
          sliceSlug="app/conversa/grupos"
        />
      )}
    </div>
  );
};
export default ConversaGroupsView;
