import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  IconBrandFacebook,
  IconBrandInstagram,
  IconBrandWhatsapp,
  IconCheck,
  IconCopy,
  IconExternalLink,
  IconFolders,
  IconHistory,
  IconInbox,
  IconLink,
  IconMessageSearch,
  IconPhoto,
  IconRefresh,
  IconSearch,
  IconTemplate,
  IconUser,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { ChatDocumentCard, isPdfDocument } from "@/components/ui/chat-document-card";
import { resolveAggregateAlbumStatus } from "@/components/ui/chat-message-status-ticks";
import {
  buildConversationGallery,
  ChatGalleryModal,
  ChatMediaLightbox,
  extractFilenameFromMediaUrl,
  renderChatDocumentIcon,
  resolveChatDocumentMeta,
  type GalleryDocItem,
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
import { useRouter } from "@/core/router";
import {
  ChatBubbleTimestamp,
  ChatDateDivider,
  formatChatBubbleTimestamp,
  getMessageLocalDayKey,
} from "@/features/conversa_inbox/components/ChatDateDivider";
import { ChatAudioPlayer } from "@/features/conversa_inbox/components/ChatAudioPlayer";
import { ChatFormattedBody } from "@/features/conversa_inbox/components/ChatFormattedBody";
import {
  buildFriendlyMediaFilename,
  downloadChatMediaFile,
} from "@/features/conversa_inbox/components/chatMediaPresentation";
import {
  ChatBubbleHoverMenu,
  formatMessageCode,
  resolveCopyableMessageText,
  useChatBubbleCopyFeedback,
} from "@/features/conversa_inbox/components/chatReplyAndMentionUtils";
import { useExclusiveMediaPlayback } from "@/features/conversa_inbox/components/exclusiveMediaPlayback";
import {
  getChatBubbleSurfaceClass,
  getChatStorageChipClass,
} from "@/features/conversa_inbox/components/chatBubbleStyles";
import { AttachmentModal } from "@/features/storage/AttachmentModal";
import { PersonFormModal } from "@/features/pessoas_todas/components/PersonFormModal";
import { type StoredFileItem, withAuthMediaUrl } from "@/features/storage/types";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { cn } from "@/lib/utils";

export interface AuditThreadDetail {
  id: string;
  code: string;
  workspace_id: string;
  contact_id: string;
  contact_name: string;
  contact_slug?: string;
  contact_person_id?: string | null;
  contact_person_name?: string | null;
  contact_person_code?: number | null;
  contact_organization_person_id?: string | null;
  contact_organization_person_name?: string | null;
  contact_wa_identity: string;
  contact_phone?: string | null;
  contact_ficha?: Record<string, string>;
  contact_notes?: string | null;
  channel: string;
  status: string;
  ai_paused: boolean;
  unread_count: number;
  window_open: boolean;
  is_test: boolean;
  last_inbound_at?: string | null;
  last_message_at?: string | null;
  last_message_preview?: string | null;
  started_at: string;
  closed_at?: string | null;
  messages_count: number;
}

interface AuditMessageItem {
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
  template_name?: string | null;
  status: string;
  delivered_at?: string | null;
  read_at?: string | null;
  played_at?: string | null;
  transcription_text?: string | null;
  transcription_status?: string | null;
  created_at: string;
}

type AuditTabId = "timeline" | "media";
type DirectionFilter = "all" | "inbound" | "outbound";

export type AuditModalSourceContext = "standalone" | "inbox" | "contact_history";

export interface ConversaThreadAuditModalProps {
  open: boolean;
  threadRef: string | null;
  onClose: () => void;
  sourceContext?: AuditModalSourceContext;
  onThreadLoaded?: (thread: AuditThreadDetail | null) => void;
}

function formatFullTimestamp(iso?: string | null): string {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString("pt-BR", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
  } catch {
    return "—";
  }
}

function formatDuration(startedAt?: string | null, closedAt?: string | null): string {
  if (!startedAt) return "—";
  try {
    const endMs = closedAt ? new Date(closedAt).getTime() : Date.now();
    const diffMs = endMs - new Date(startedAt).getTime();
    if (!Number.isFinite(diffMs) || diffMs <= 0) return "< 1 min";
    const totalMins = Math.floor(diffMs / 60000);
    if (totalMins < 1) return "< 1 min";
    if (totalMins < 60) return `${totalMins} min`;
    const hours = Math.floor(totalMins / 60);
    const mins = totalMins % 60;
    if (hours < 24) return mins > 0 ? `${hours}h ${mins}min` : `${hours}h`;
    const days = Math.floor(hours / 24);
    const remHours = hours % 24;
    return remHours > 0 ? `${days}d ${remHours}h` : `${days}d`;
  } catch {
    return "—";
  }
}

function renderChannelIcon(channel: string, className = "h-4 w-4") {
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
      return "WhatsApp Cloud API";
    case "instagram":
      return "Instagram Direct";
    case "messenger":
      return "Facebook Messenger";
    default:
      return channel;
  }
}

export const ConversaThreadAuditModal: React.FC<ConversaThreadAuditModalProps> = ({
  open,
  threadRef,
  onClose,
  sourceContext = "standalone",
  onThreadLoaded,
}) => {
  const { activeWorkspace } = useWorkspaces();
  const { navigate } = useRouter();
  useExclusiveMediaPlayback();

  const [thread, setThread] = useState<AuditThreadDetail | null>(null);
  const [messages, setMessages] = useState<AuditMessageItem[]>([]);
  const [globalAiEnabled, setGlobalAiEnabled] = useState(true);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [activeTab, setActiveTab] = useState<AuditTabId>("timeline");
  const [searchQuery, setSearchQuery] = useState("");
  const [directionFilter, setDirectionFilter] = useState<DirectionFilter>("all");
  const [copiedField, setCopiedField] = useState<"code" | "link" | "uuid" | null>(null);
  const { copyMessageText, copyMessageId, getFeedbackLabel } = useChatBubbleCopyFeedback();

  const [isGalleryOpen, setIsGalleryOpen] = useState(false);
  const [lightboxIndex, setLightboxIndex] = useState<number | null>(null);
  const [highlightedMsgId, setHighlightedMsgId] = useState<string | null>(null);
  const highlightTimerRef = useRef<number | null>(null);

  const [studioFile, setStudioFile] = useState<StoredFileItem | null>(null);
  const [studioOpen, setStudioOpen] = useState(false);
  const [editingPersonId, setEditingPersonId] = useState<string | null>(null);
  const [pdfViewerTarget, setPdfViewerTarget] = useState<AuditMessageItem | null>(null);

  const onThreadLoadedRef = useRef(onThreadLoaded);
  onThreadLoadedRef.current = onThreadLoaded;

  const copyToClipboard = useCallback((value: string, field: "code" | "link" | "uuid") => {
    if (typeof navigator !== "undefined" && navigator.clipboard) {
      void navigator.clipboard.writeText(value);
    }
    setCopiedField(field);
    window.setTimeout(() => {
      setCopiedField((curr) => (curr === field ? null : curr));
    }, 2000);
  }, []);

  const workspaceId = activeWorkspace?.id || null;
  const fetchReqSeqRef = useRef<number>(0);

  const resetLocalState = useCallback(() => {
    setThread(null);
    setMessages([]);
    setErrorMsg(null);
    setActiveTab("timeline");
    setSearchQuery("");
    setDirectionFilter("all");
    setIsGalleryOpen(false);
    setLightboxIndex(null);
    setHighlightedMsgId(null);
    setStudioFile(null);
    setStudioOpen(false);
    setEditingPersonId(null);
    setPdfViewerTarget(null);
  }, []);

  const fetchAuditData = useCallback(async () => {
    if (!open || !workspaceId || !threadRef) return;
    const reqSeq = ++fetchReqSeqRef.current;
    setLoading(true);
    setErrorMsg(null);
    try {
      const threadRes = await AXIOS_INSTANCE.get<AuditThreadDetail>(
        `/api/v1/workspaces/${workspaceId}/conversa/threads/by-ref/${encodeURIComponent(threadRef)}`
      );
      if (fetchReqSeqRef.current !== reqSeq) return;
      const loadedThread = threadRes.data;
      setThread(loadedThread);
      onThreadLoadedRef.current?.(loadedThread);

      const [msgsRes, agentCfgRes] = await Promise.all([
        AXIOS_INSTANCE.get<AuditMessageItem[]>(
          `/api/v1/workspaces/${workspaceId}/conversa/threads/${loadedThread.id}/messages`
        ),
        AXIOS_INSTANCE.get<{ is_enabled?: boolean }>(
          `/api/v1/workspaces/${workspaceId}/conversa/agent/config`
        ).catch(() => ({ data: { is_enabled: true } })),
      ]);
      if (fetchReqSeqRef.current !== reqSeq) return;
      setMessages(msgsRes.data);
      setGlobalAiEnabled(
        typeof agentCfgRes?.data?.is_enabled === "boolean"
          ? agentCfgRes.data.is_enabled
          : true
      );
    } catch (err: unknown) {
      if (fetchReqSeqRef.current !== reqSeq) return;
      onThreadLoadedRef.current?.(null);
      const respErr = err as {
        response?: { data?: { message?: string; error?: { message?: string } } };
      };
      setErrorMsg(
        respErr?.response?.data?.message ||
          respErr?.response?.data?.error?.message ||
          `Não foi possível localizar a conversa '${threadRef}'.`
      );
    } finally {
      if (fetchReqSeqRef.current === reqSeq) {
        setLoading(false);
      }
    }
  }, [open, workspaceId, threadRef]);

  useEffect(() => {
    if (!open || !threadRef) {
      resetLocalState();
      onThreadLoadedRef.current?.(null);
      return;
    }
    resetLocalState();
    void fetchAuditData();
  }, [open, threadRef, resetLocalState, fetchAuditData]);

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

  const gallery = useMemo(
    () => buildConversationGallery(messages, thread?.contact_name || "Contato"),
    [messages, thread?.contact_name]
  );

  const mediaIndexByMessageId = useMemo(() => {
    const map = new Map<string, number>();
    gallery.mediaItems.forEach((item, idx) => {
      map.set(item.messageId, idx);
    });
    return map;
  }, [gallery.mediaItems]);

  const directionStats = useMemo(() => {
    let inbound = 0;
    let outbound = 0;
    for (const m of messages) {
      if (m.direction === "outbound") outbound += 1;
      else inbound += 1;
    }
    return { inbound, outbound };
  }, [messages]);

  const filteredMessages = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return messages.filter((m) => {
      if (directionFilter !== "all" && m.direction !== directionFilter) return false;
      if (!q) return true;
      return (
        (m.body || "").toLowerCase().includes(q) ||
        (m.code || "").toLowerCase().includes(q) ||
        formatMessageCode(m).toLowerCase().includes(q) ||
        (m.sender_name || "").toLowerCase().includes(q) ||
        (m.stored_file_code || "").toLowerCase().includes(q) ||
        formatFullTimestamp(m.created_at).toLowerCase().includes(q)
      );
    });
  }, [messages, directionFilter, searchQuery]);

  const storedFilesInThread = useMemo(() => {
    const seen = new Set<string>();
    const list: AuditMessageItem[] = [];
    for (const m of messages) {
      if (!m.media_url && !m.stored_file_id) continue;
      const key = m.stored_file_id || m.media_url || m.id;
      if (seen.has(key)) continue;
      seen.add(key);
      list.push(m);
    }
    return list;
  }, [messages]);

  const handleJumpToMessage = useCallback((messageId: string) => {
    if (!messageId) return;
    setActiveTab("timeline");
    setSearchQuery("");
    setDirectionFilter("all");
    setHighlightedMsgId(messageId);
    if (highlightTimerRef.current) {
      window.clearTimeout(highlightTimerRef.current);
    }
    window.setTimeout(() => {
      const el = document.getElementById(`audit-msg-${messageId}`);
      if (el) {
        el.scrollIntoView({ behavior: "smooth", block: "center" });
      }
    }, 80);
    highlightTimerRef.current = window.setTimeout(() => {
      setHighlightedMsgId((curr) => (curr === messageId ? null : curr));
    }, 3200);
  }, []);

  if (!open) {
    return null;
  }

  const canonicalUrl =
    typeof window !== "undefined" && thread
      ? `${window.location.origin}/crm/conversas/${thread.code}`
      : `/crm/conversas/${thread?.code || threadRef || ""}`;

  const isClosed = Boolean(thread?.closed_at) || thread?.status !== "open";
  const hasActiveSubModal =
    isGalleryOpen ||
    lightboxIndex !== null ||
    Boolean(pdfViewerTarget) ||
    studioOpen ||
    Boolean(editingPersonId);

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="full"
      allowFullscreenToggle={false}
      closeOnEsc={!hasActiveSubModal}
      icon={<IconMessageSearch size={18} />}
      title={
        thread
          ? `Conversa ${thread.code} — ${thread.contact_name}`
          : `Conversa ${threadRef || ""}`
      }
      subtitle="Auditoria completa, linha do tempo e mídias desta conversa."
      bodyClassName="p-4 sm:p-5 flex flex-col gap-4 overflow-hidden"
      headerActions={
        <div className="flex flex-wrap items-center gap-1.5">
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => copyToClipboard(canonicalUrl, "link")}
            disabled={!thread}
          >
            {copiedField === "link" ? (
              <IconCheck size={15} className="mr-1.5 text-emerald-600" />
            ) : (
              <IconLink size={15} className="mr-1.5" />
            )}
            <span>{copiedField === "link" ? "Link Copiado" : "Copiar Link"}</span>
          </Button>

          {thread && sourceContext !== "contact_history" && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => {
                if (sourceContext !== "standalone") {
                  onClose();
                }
                navigate(
                  `/crm/contatos/${encodeURIComponent(thread.contact_slug || thread.contact_id)}/historico`
                );
              }}
            >
              <IconHistory size={15} className="mr-1.5" />
              <span>Histórico do Contato</span>
            </Button>
          )}

          {thread && !isClosed && sourceContext !== "inbox" && (
            <Button
              type="button"
              size="sm"
              onClick={() => {
                if (sourceContext !== "standalone") {
                  onClose();
                }
                navigate(`/crm/inbox?thread=${encodeURIComponent(thread.code || thread.id)}`);
              }}
            >
              <IconInbox size={15} className="mr-1.5" />
              <span>Abrir na Caixa de Entrada</span>
            </Button>
          )}

          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => void fetchAuditData()}
            disabled={loading}
            aria-label="Atualizar dados da conversa"
          >
            <span className={cn("inline-flex", loading && "animate-spin")}>
              <IconRefresh size={15} />
            </span>
          </Button>
        </div>
      }
    >
      {!activeWorkspace ? (
        <div className="p-8 text-center text-sm text-muted-foreground">
          Selecione um workspace para visualizar a conversa.
        </div>
      ) : loading && !thread ? (
        <div className="rounded-xl border border-border bg-card p-10 text-center text-xs text-muted-foreground">
          Carregando registro auditável da conversa...
        </div>
      ) : errorMsg || !thread ? (
        <div className="rounded-xl border border-border bg-card p-8">
          <EmptyState
            icon={<IconMessageSearch className="h-5 w-5" />}
            title="Conversa não localizada"
            description={errorMsg || "Verifique se o código CNV-XXXX pertence a este Workspace."}
          />
          <div className="mt-4 flex justify-center">
            <Button type="button" variant="outline" size="sm" onClick={onClose}>
              Fechar
            </Button>
          </div>
        </div>
      ) : (
        <div
          data-testid="conversa-thread-audit-modal-content"
          className="flex flex-col gap-4 flex-1 min-h-0"
        >
          {/* Faixa de Metadados de Acompanhamento & Auditoria */}
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3 shrink-0">
            <div className="rounded-xl border border-border bg-card p-4 shadow-2xs space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                  Referência &amp; Status
                </span>
                <span
                  className={cn(
                    "inline-flex items-center gap-1.5 text-[11px] font-semibold",
                    isClosed
                      ? "text-muted-foreground"
                      : "text-emerald-600 dark:text-emerald-400"
                  )}
                >
                  <span
                    className={cn(
                      "h-2 w-2 rounded-full",
                      isClosed ? "bg-muted-foreground/60" : "bg-emerald-500"
                    )}
                  />
                  {isClosed ? "Encerrada" : "Em andamento"}
                </span>
              </div>

              <div className="flex items-center gap-2">
                <span
                  className="text-lg font-bold font-mono text-foreground"
                  data-testid="audit-thread-code"
                >
                  {thread.code}
                </span>
                <button
                  type="button"
                  onClick={() => copyToClipboard(thread.code, "code")}
                  title="Copiar ID da conversa"
                  aria-label="Copiar ID da conversa"
                  className="p-1 rounded-md border border-border bg-muted/40 text-muted-foreground hover:text-foreground transition-colors"
                >
                  {copiedField === "code" ? (
                    <IconCheck size={13} className="text-emerald-600" />
                  ) : (
                    <IconCopy size={13} />
                  )}
                </button>
              </div>

              <div className="flex items-center justify-between gap-1 text-[10px] font-mono text-muted-foreground pt-1 border-t border-border/60">
                <span className="truncate" title={thread.id}>
                  UUID: {thread.id}
                </span>
                <button
                  type="button"
                  onClick={() => copyToClipboard(thread.id, "uuid")}
                  title="Copiar UUID técnico"
                  aria-label="Copiar UUID técnico"
                  className="hover:text-foreground shrink-0"
                >
                  {copiedField === "uuid" ? "Copiado" : "Copiar"}
                </button>
              </div>
            </div>

            <div className="rounded-xl border border-border bg-card p-4 shadow-2xs space-y-2">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                Contato &amp; Pessoa
              </div>
              <div className="flex items-center gap-2.5 min-w-0">
                <ContactAvatar
                  workspaceId={activeWorkspace.id}
                  name={thread.contact_name}
                  seed={thread.contact_phone || thread.contact_wa_identity || thread.contact_id}
                  avatarTarget={thread.contact_phone || thread.contact_wa_identity}
                  size="md"
                  shape="rounded"
                  className={getContactPersonAvatarRingClass({
                    personId: thread.contact_person_id,
                    personName: thread.contact_person_name,
                    organizationPersonId: thread.contact_organization_person_id,
                    organizationPersonName: thread.contact_organization_person_name,
                  })}
                />
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-1.5 min-w-0">
                    <span className="text-sm font-semibold text-foreground truncate">
                      {thread.contact_name}
                    </span>
                    <ContactPersonLinkIcon
                      size={14}
                      personId={thread.contact_person_id}
                      personName={thread.contact_person_name}
                      organizationPersonId={thread.contact_organization_person_id}
                      organizationPersonName={thread.contact_organization_person_name}
                    />
                  </div>
                  {thread.contact_person_name ? (
                    thread.contact_person_id ? (
                      <button
                        type="button"
                        onClick={() => setEditingPersonId(thread.contact_person_id!)}
                        className="group text-xs text-muted-foreground hover:text-primary hover:underline truncate flex items-center gap-1 max-w-full cursor-pointer"
                        title="Editar Pessoa vinculada"
                      >
                        <IconUser size={12} className="shrink-0" />
                        <span className="truncate">
                          {thread.contact_person_code ? `#${thread.contact_person_code} · ` : ""}
                          {thread.contact_person_name}
                        </span>
                        <IconExternalLink
                          size={12}
                          className="shrink-0 opacity-75 group-hover:opacity-100 transition-opacity"
                        />
                      </button>
                    ) : (
                      <button
                        type="button"
                        onClick={() => {
                          onClose();
                          navigate("/pes/contatos");
                        }}
                        className="text-xs text-muted-foreground hover:text-primary truncate flex items-center gap-1 max-w-full"
                        title="Ver Pessoa vinculada em /pes/contatos"
                      >
                        <IconUser size={12} className="shrink-0" />
                        <span className="truncate">
                          {thread.contact_person_code ? `#${thread.contact_person_code} · ` : ""}
                          {thread.contact_person_name}
                        </span>
                      </button>
                    )
                  ) : (
                    <div className="text-[11px] text-muted-foreground truncate">
                      Sem vínculo com Pessoa
                    </div>
                  )}
                </div>
              </div>
              <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground pt-1 border-t border-border/60 truncate">
                {renderChannelIcon(thread.channel, "h-3.5 w-3.5")}
                <span>{formatChannelLabel(thread.channel)}</span>
                <span>·</span>
                <span className="font-mono truncate">
                  {thread.contact_phone || thread.contact_wa_identity}
                </span>
              </div>
            </div>

            <div className="rounded-xl border border-border bg-card p-4 shadow-2xs space-y-1.5 text-xs">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground mb-1">
                Cronologia &amp; Duração
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="text-muted-foreground">Início:</span>
                <span className="font-mono text-foreground">
                  {formatFullTimestamp(thread.started_at)}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="text-muted-foreground">Encerramento:</span>
                <span className="font-mono text-foreground">
                  {thread.closed_at ? formatFullTimestamp(thread.closed_at) : "Sessão ativa"}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2 pt-1 border-t border-border/60">
                <span className="text-muted-foreground">Duração:</span>
                <span className="font-semibold text-foreground">
                  {formatDuration(thread.started_at, thread.closed_at)}
                </span>
              </div>
            </div>

            <div className="rounded-xl border border-border bg-card p-4 shadow-2xs space-y-1.5 text-xs">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground mb-1">
                Volume &amp; Acervo
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="text-muted-foreground">Mensagens:</span>
                <span className="font-mono font-semibold text-foreground">
                  {messages.length} ({directionStats.inbound} E · {directionStats.outbound} S)
                </span>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="text-muted-foreground">Arquivos / Mídias:</span>
                <button
                  type="button"
                  onClick={() => setIsGalleryOpen(true)}
                  className="font-mono font-semibold text-primary hover:underline cursor-pointer"
                >
                  {storedFilesInThread.length} item(ns)
                </button>
              </div>
              <div className="flex items-center justify-between gap-2 pt-1 border-t border-border/60">
                <span className="text-muted-foreground">Automação IA:</span>
                <span className="font-medium text-foreground">
                  {!globalAiEnabled
                    ? "IA desligada (IA Geral)"
                    : thread.ai_paused
                      ? "IA desligada nesta conversa"
                      : "IA ativa"}
                </span>
              </div>
            </div>
          </div>

          {/* Abas: Linha do Tempo Auditável vs Mídias & Arquivos */}
          <div className="rounded-xl border border-border bg-card shadow-2xs overflow-hidden flex-1 min-h-0 flex flex-col">
            <div className="px-4 py-2.5 border-b border-border bg-muted/20 flex flex-wrap items-center justify-between gap-3 shrink-0">
              <div
                role="tablist"
                aria-label="Visões de auditoria da conversa"
                onKeyDown={(e) => {
                  if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
                    e.preventDefault();
                    setActiveTab((prev) => (prev === "timeline" ? "media" : "timeline"));
                  }
                }}
                className="inline-flex items-center gap-1 rounded-lg bg-muted/70 p-0.5 text-xs"
              >
                <button
                  id="audit-tab-timeline"
                  type="button"
                  role="tab"
                  aria-selected={activeTab === "timeline"}
                  aria-controls="audit-tabpanel-timeline"
                  tabIndex={activeTab === "timeline" ? 0 : -1}
                  onClick={() => setActiveTab("timeline")}
                  className={cn(
                    "rounded-md px-3 py-1.5 font-medium transition-colors",
                    activeTab === "timeline"
                      ? "bg-background text-foreground shadow-2xs font-semibold"
                      : "text-muted-foreground hover:text-foreground"
                  )}
                >
                  Linha do Tempo ({messages.length})
                </button>
                <button
                  id="audit-tab-media"
                  type="button"
                  role="tab"
                  aria-selected={activeTab === "media"}
                  aria-controls="audit-tabpanel-media"
                  tabIndex={activeTab === "media" ? 0 : -1}
                  onClick={() => setActiveTab("media")}
                  className={cn(
                    "rounded-md px-3 py-1.5 font-medium transition-colors",
                    activeTab === "media"
                      ? "bg-background text-foreground shadow-2xs font-semibold"
                      : "text-muted-foreground hover:text-foreground"
                  )}
                >
                  Mídias &amp; Arquivos ({storedFilesInThread.length})
                </button>
              </div>

              {activeTab === "timeline" ? (
                <div className="flex flex-wrap items-center gap-2 flex-1 justify-end min-w-[240px]">
                  <div className="inline-flex items-center gap-0.5 rounded-md border border-border bg-background p-0.5 text-[11px]">
                    {(
                      [
                        { id: "all", label: "Todas" },
                        { id: "inbound", label: "Entrada" },
                        { id: "outbound", label: "Saída" },
                      ] as Array<{ id: DirectionFilter; label: string }>
                    ).map((opt) => (
                      <button
                        key={opt.id}
                        type="button"
                        onClick={() => setDirectionFilter(opt.id)}
                        className={cn(
                          "rounded px-2 py-1 font-medium transition-colors",
                          directionFilter === opt.id
                            ? "bg-primary/10 text-primary font-semibold"
                            : "text-muted-foreground hover:text-foreground"
                        )}
                      >
                        {opt.label}
                      </button>
                    ))}
                  </div>

                  <div className="w-full sm:w-72">
                    <ClearableInput
                      placeholder="Buscar mensagem, MSG-XXXXXX, autor, ARQ-XXXX ou data..."
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                      onClear={() => setSearchQuery("")}
                      leftIcon={<IconSearch size={14} />}
                      className="h-8 text-xs"
                    />
                  </div>
                </div>
              ) : (
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setIsGalleryOpen(true)}
                  disabled={gallery.totalCount === 0}
                  className="h-8 text-xs gap-1.5"
                >
                  <IconPhoto size={14} className="text-primary" />
                  <span>Abrir Galeria Completa</span>
                </Button>
              )}
            </div>

            {activeTab === "timeline" ? (
              <div
                id="audit-tabpanel-timeline"
                role="tabpanel"
                aria-labelledby="audit-tab-timeline"
                className="p-4 md:p-6 space-y-3 bg-muted/10 flex-1 min-h-0 overflow-y-auto"
              >
                {filteredMessages.length === 0 ? (
                  <div className="py-10">
                    <EmptyState
                      icon={<IconMessageSearch className="h-5 w-5" />}
                      title="Nenhuma mensagem encontrada"
                      description="Ajuste os filtros de busca ou direção acima."
                    />
                  </div>
                ) : (
                  groupTimelineMessages(filteredMessages, getMessageLocalDayKey).map((entry) => {
                    if (entry.kind === "image_album") {
                      const primary = entry.primaryMessage;
                      const isOutbound = primary.direction === "outbound";
                      const isAlbumHighlighted = entry.messages.some(
                        (child) => child.id === highlightedMsgId
                      );
                      const studioChildren = entry.messages.filter(
                        (child) => child.stored_file_id && !child.media_deleted
                      );
                      const albumCode = formatMessageCode(primary);
                      const albumCodesList = entry.messages
                        .map(formatMessageCode)
                        .filter(Boolean);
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
                            id={`audit-msg-${primary.id}`}
                            className={cn(
                              "flex rounded-2xl transition-all duration-300",
                              isOutbound ? "justify-end" : "justify-start",
                              isAlbumHighlighted && "ring-2 ring-primary bg-primary/10 p-1.5 -m-1.5"
                            )}
                          >
                            {entry.messages.slice(1).map((child) => (
                              <span
                                key={child.id}
                                id={`audit-msg-${child.id}`}
                                className="sr-only"
                                aria-hidden="true"
                              />
                            ))}
                            <div
                              className={cn(
                                "group/bubble relative max-w-[85%] lg:max-w-[70%] rounded-2xl px-4 py-2.5 text-xs space-y-1.5 shadow-2xs",
                                getChatBubbleSurfaceClass(isOutbound)
                              )}
                            >
                              <ChatBubbleHoverMenu
                                onCopyMessage={
                                  albumCopyText
                                    ? () => copyMessageText(primary.id, albumCopyText)
                                    : undefined
                                }
                                onCopyMessageId={
                                  albumCode ? () => copyMessageId(primary.id, albumCode) : undefined
                                }
                                onOpenStorageStudio={
                                  studioChildren.length > 0
                                    ? () =>
                                        void handleOpenStoredFileStudio(
                                          studioChildren[0].stored_file_code ||
                                            studioChildren[0].stored_file_id!
                                        )
                                    : undefined
                                }
                                isOutbound={isOutbound}
                              />
                              <div className="flex items-center justify-between gap-3 text-[10px] opacity-85 font-mono pr-6">
                                <span>
                                  {isOutbound
                                    ? `Saída · ${primary.sender_name || "Operador"}`
                                    : `Entrada · ${primary.sender_name || thread.contact_name}`}
                                </span>
                                <span title={formatFullTimestamp(entry.lastMessage.created_at)}>
                                  {formatChatBubbleTimestamp(entry.lastMessage.created_at)}
                                </span>
                              </div>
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
                                  const targetMsg = entry.messages.find(
                                    (x) => x.id === clickedMsgId
                                  );
                                  const lbIdx = mediaIndexByMessageId.get(clickedMsgId);
                                  if (typeof lbIdx === "number") {
                                    setLightboxIndex(lbIdx);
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
                                        void handleOpenStoredFileStudio(
                                          child.stored_file_code || child.stored_file_id!
                                        )
                                      }
                                      className={cn(
                                        "inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-mono transition-colors",
                                        getChatStorageChipClass(isOutbound)
                                      )}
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
                                />
                              )}
                              <ChatBubbleTimestamp
                                isoDate={entry.lastMessage.created_at}
                                direction={primary.direction}
                                status={
                                  isOutbound
                                    ? resolveAggregateAlbumStatus(
                                        entry.messages.map((c) => c.status)
                                      )
                                    : entry.lastMessage.status
                                }
                                deliveredAt={entry.lastMessage.delivered_at}
                                readAt={entry.lastMessage.read_at}
                                playedAt={entry.lastMessage.played_at}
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
                    const shouldRenderBody = isDoc
                      ? Boolean(docMeta?.caption)
                      : Boolean(singleMediaCaption);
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
                          id={`audit-msg-${m.id}`}
                          className={cn(
                            "flex rounded-2xl transition-all duration-300",
                            isOutbound ? "justify-end" : "justify-start",
                            highlightedMsgId === m.id &&
                              "ring-2 ring-primary bg-primary/10 p-1.5 -m-1.5"
                          )}
                        >
                          <div
                            className={cn(
                              "group/bubble relative max-w-[85%] lg:max-w-[70%] rounded-2xl px-4 py-2.5 text-xs space-y-1.5 shadow-2xs",
                              getChatBubbleSurfaceClass(isOutbound)
                            )}
                          >
                            <ChatBubbleHoverMenu
                              onCopyMessage={
                                msgCopyText ? () => copyMessageText(m.id, msgCopyText) : undefined
                              }
                              onCopyMessageId={
                                msgCode ? () => copyMessageId(m.id, msgCode) : undefined
                              }
                              onDownload={
                                m.media_url &&
                                !m.media_deleted &&
                                ["audio", "image", "video", "document"].includes(m.message_type)
                                  ? () => {
                                      void downloadChatMediaFile(
                                        m.media_url!,
                                        buildFriendlyMediaFilename({
                                          mediaType: m.message_type,
                                          contactName: thread.contact_name,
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
                                      void handleOpenStoredFileStudio(
                                        m.stored_file_code || m.stored_file_id!
                                      )
                                  : undefined
                              }
                              isOutbound={isOutbound}
                            />
                            <div className="flex items-center justify-between gap-3 text-[10px] opacity-85 font-mono pr-6">
                              <span>
                                {isOutbound
                                  ? `Saída · ${m.sender_name || "Operador"}`
                                  : `Entrada · ${m.sender_name || thread.contact_name}`}
                              </span>
                              <span title={formatFullTimestamp(m.created_at)}>
                                {formatChatBubbleTimestamp(m.created_at)}
                              </span>
                            </div>

                            {m.message_type === "template" && (
                              <div className="flex items-center gap-1 text-[10px] opacity-90 font-semibold">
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
                                  />
                                )}
                                {m.media_url && m.message_type === "image" && (
                                  <button
                                    type="button"
                                    onClick={() => {
                                      const idx = mediaIndexByMessageId.get(m.id);
                                      if (typeof idx === "number") {
                                        setLightboxIndex(idx);
                                      } else {
                                        window.open(
                                          withAuthMediaUrl(m.media_url),
                                          "_blank",
                                          "noopener,noreferrer"
                                        );
                                      }
                                    }}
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
                                    setPdfViewerTarget(m);
                                    return;
                                  }
                                  if (m.stored_file_id) {
                                    void handleOpenStoredFileStudio(
                                      m.stored_file_code || m.stored_file_id
                                    );
                                    return;
                                  }
                                  if (m.media_url) {
                                    void downloadChatMediaFile(
                                      m.media_url,
                                      buildFriendlyMediaFilename({
                                        mediaType: m.message_type,
                                        contactName: thread.contact_name,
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
                                    void handleOpenStoredFileStudio(
                                      m.stored_file_code || m.stored_file_id!
                                    )
                                  }
                                  className={cn(
                                    "inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-mono transition-colors",
                                    getChatStorageChipClass(isOutbound)
                                  )}
                                >
                                  <IconFolders size={11} />
                                  <span>{m.stored_file_code || "Arquivos"}</span>
                                </button>
                              </div>
                            )}

                            {shouldRenderBody && (
                              <ChatFormattedBody
                                text={(isDoc ? docMeta?.caption : singleMediaCaption) || ""}
                                isOutbound={isOutbound}
                              />
                            )}

                            <ChatBubbleTimestamp
                              isoDate={m.created_at}
                              direction={m.direction}
                              status={m.status}
                              deliveredAt={m.delivered_at}
                              readAt={m.read_at}
                              playedAt={m.played_at}
                              isAudio={m.message_type === "audio"}
                              messageCode={msgCode || null}
                              onCopyMessageCode={
                                msgCode ? () => copyMessageId(m.id, msgCode) : undefined
                              }
                              copiedFeedbackLabel={getFeedbackLabel(m.id)}
                            />
                          </div>
                        </div>
                      </React.Fragment>
                    );
                  })
                )}
              </div>
            ) : storedFilesInThread.length === 0 ? (
              <div
                id="audit-tabpanel-media"
                role="tabpanel"
                aria-labelledby="audit-tab-media"
                className="p-8 flex-1 min-h-0 overflow-y-auto"
              >
                <EmptyState
                  icon={<IconFolders className="h-5 w-5" />}
                  title="Nenhum arquivo ou mídia nesta conversa"
                  description="Fotos, vídeos, áudios e documentos trocados aparecerão catalogados aqui."
                />
              </div>
            ) : (
              <div
                id="audit-tabpanel-media"
                role="tabpanel"
                aria-labelledby="audit-tab-media"
                className="divide-y divide-border flex-1 min-h-0 overflow-y-auto"
              >
                {storedFilesInThread.map((m) => {
                  const fileMeta = resolveChatDocumentMeta(
                    m.body,
                    m.media_url,
                    m.media_mime_type,
                    m.media_filename,
                    m.caption
                  );
                  const ext =
                    (
                      (m.media_filename || "").split(".").pop() ||
                      extractFilenameFromMediaUrl(m.media_url)?.split(".").pop()
                    )?.toUpperCase() ||
                    (m.message_type === "document" ? fileMeta.ext : m.message_type.toUpperCase());
                  const mediaSubtitle =
                    m.message_type === "document" ? fileMeta.caption : resolveChatMediaCaption(m);
                  const isAuditPdf =
                    m.message_type === "document" &&
                    isPdfDocument(ext, m.media_mime_type) &&
                    Boolean(m.media_url) &&
                    !m.media_deleted;
                  return (
                    <div
                      key={m.id}
                      className="px-4 py-3 flex flex-wrap items-center justify-between gap-3 hover:bg-muted/30 transition-colors"
                    >
                      <div className="flex items-center gap-3 min-w-0">
                        {m.media_url && m.message_type === "image" && !m.media_deleted ? (
                          <img
                            src={withAuthMediaUrl(m.media_url)}
                            alt={mediaSubtitle || m.media_filename || "Imagem"}
                            className="h-11 w-11 rounded-lg object-cover border border-border shrink-0"
                          />
                        ) : isAuditPdf && m.media_thumbnail_url ? (
                          <img
                            src={withAuthMediaUrl(m.media_thumbnail_url)}
                            alt={fileMeta.displayTitle}
                            className="h-11 w-11 rounded-lg object-cover object-top bg-white border border-border shrink-0"
                          />
                        ) : (
                          <div className="h-11 w-11 rounded-lg border border-border bg-muted/40 flex items-center justify-center shrink-0">
                            {renderChatDocumentIcon(ext, false)}
                          </div>
                        )}

                        <div className="min-w-0">
                          <div className="flex items-center gap-2">
                            {isAuditPdf ? (
                              <button
                                type="button"
                                onClick={() => setPdfViewerTarget(m)}
                                className="text-xs font-semibold text-foreground hover:underline truncate text-left cursor-pointer"
                              >
                                {fileMeta.displayTitle}
                              </button>
                            ) : (
                              <span className="text-xs font-semibold text-foreground truncate">
                                {m.message_type === "document"
                                  ? fileMeta.displayTitle
                                  : m.media_filename ||
                                    m.stored_file_code ||
                                    m.message_type.toUpperCase()}
                              </span>
                            )}
                            {m.stored_file_code && (
                              <span className="text-[10px] font-mono text-muted-foreground">
                                {m.stored_file_code}
                              </span>
                            )}
                            <span className="text-[10px] font-mono text-muted-foreground">
                              {formatFullTimestamp(m.created_at)}
                            </span>
                          </div>
                          <div className="text-xs text-muted-foreground truncate max-w-md">
                            {m.media_deleted
                              ? "Arquivo removido da biblioteca de Arquivos"
                              : mediaSubtitle
                                ? mediaSubtitle
                                : `Enviado por ${
                                    m.direction === "outbound"
                                      ? m.sender_name || "Operador"
                                      : m.sender_name || thread.contact_name
                                  }`}
                          </div>
                        </div>
                      </div>

                      <div className="flex items-center gap-2 shrink-0">
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() => handleJumpToMessage(m.id)}
                          className="h-7 text-xs"
                        >
                          Ver na Linha do Tempo
                        </Button>
                        {m.stored_file_id && !m.media_deleted && (
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            onClick={() =>
                              void handleOpenStoredFileStudio(
                                m.stored_file_code || m.stored_file_id!
                              )
                            }
                            className="h-7 text-xs gap-1"
                          >
                            <IconFolders size={13} />
                            <span>Abrir em Arquivos</span>
                          </Button>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          <ChatGalleryModal
            open={isGalleryOpen}
            onClose={() => setIsGalleryOpen(false)}
            title={`${thread.code} — ${thread.contact_name}`}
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
                            contactName: thread.contact_name,
                            createdAt: pdfViewerTarget.created_at,
                            mediaFilename: pdfViewerTarget.media_filename,
                            mediaMimeType: pdfViewerTarget.media_mime_type,
                            mediaUrl: pdfViewerTarget.media_url,
                          })
                        );
                      }
                    : undefined
                }
              />
            );
          })()}

          {lightboxIndex !== null && gallery.mediaItems.length > 0 && (
            <ChatMediaLightbox
              items={gallery.mediaItems}
              activeIndex={lightboxIndex}
              onClose={() => setLightboxIndex(null)}
              onChangeIndex={setLightboxIndex}
              onJumpToMessage={handleJumpToMessage}
              onOpenGalleryGrid={() => {
                setLightboxIndex(null);
                setIsGalleryOpen(true);
              }}
            />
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
              void fetchAuditData();
            }}
            onDeleted={() => {
              setStudioOpen(false);
              setStudioFile(null);
              void fetchAuditData();
            }}
          />

          <PersonFormModal
            open={Boolean(editingPersonId)}
            workspaceId={activeWorkspace.id}
            currentUserRole={activeWorkspace.role}
            personId={editingPersonId}
            onClose={() => setEditingPersonId(null)}
            onSaved={async () => {
              setEditingPersonId(null);
              await fetchAuditData();
            }}
          />
        </div>
      )}
    </Modal>
  );
};
