import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconArrowsMaximize,
  IconClock,
  IconFolders,
  IconHistory,
  IconMessageCircle,
  IconPhoto,
  IconRefresh,
  IconSearch,
  IconTemplate,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { ChatDocumentCard, isPdfDocument } from "@/components/ui/chat-document-card";
import { resolveAggregateAlbumStatus } from "@/components/ui/chat-message-status-ticks";
import {
  buildConversationGallery,
  ChatGalleryModal,
  ChatMediaLightbox,
  resolveChatDocumentMeta,
  type GalleryDocItem,
} from "@/components/ui/chat-gallery-modal";
import { ChatPdfViewerModal } from "@/components/ui/chat-pdf-viewer-modal";
import {
  ChatImageMosaic,
  groupTimelineMessages,
  resolveChatMediaCaption,
} from "@/components/ui/chat-media-mosaic";
import { Card, CardContent } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { ContactAvatar } from "@/components/ui/contact-avatar";
import { EmptyState } from "@/components/ui/data-table-card";
import { PageHeader } from "@/components/ui/page-header";
import { useRouter } from "@/core/router";
import { useBreadcrumbTrail } from "@/core/router/breadcrumb";
import {
  ChatBubbleTimestamp,
  ChatDateDivider,
  getMessageLocalDayKey,
} from "@/features/conversa_inbox/components/ChatDateDivider";
import { ChatAudioPlayer } from "@/features/conversa_inbox/components/ChatAudioPlayer";
import {
  buildFriendlyMediaFilename,
  ChatLastMessagePreview,
  downloadChatMediaFile,
  matchesLastMessageSearch,
} from "@/features/conversa_inbox/components/chatMediaPresentation";
import {
  ChatBubbleHoverMenu,
  formatMessageCode,
  resolveCopyableMessageText,
  useChatBubbleCopyFeedback,
} from "@/features/conversa_inbox/components/chatReplyAndMentionUtils";
import { ChatFormattedBody } from "@/features/conversa_inbox/components/ChatFormattedBody";
import { useExclusiveMediaPlayback } from "@/features/conversa_inbox/components/exclusiveMediaPlayback";
import {
  getChatBubbleSurfaceClass,
  getChatStorageChipClass,
} from "@/features/conversa_inbox/components/chatBubbleStyles";
import { AttachmentModal } from "@/features/storage/AttachmentModal";
import { ConversaThreadAuditModal } from "@/features/conversa_conversas/ConversaThreadAuditModal";
import { type StoredFileItem, withAuthMediaUrl } from "@/features/storage/types";
import { cn } from "@/lib/utils";

interface ContactDetailItem {
  id: string;
  workspace_id: string;
  name: string;
  slug?: string;
  name_source: string;
  phone?: string | null;
  wa_identity: string;
  channel: string;
  source: string;
  ficha: Record<string, string>;
  notes?: string | null;
  avatar_url?: string | null;
  created_at: string;
}

interface ContactThreadSessionItem {
  id: string;
  code?: string;
  workspace_id: string;
  contact_id: string;
  contact_name: string;
  contact_wa_identity: string;
  contact_phone?: string | null;
  channel: string;
  status: string;
  unread_count: number;
  started_at: string;
  closed_at?: string | null;
  messages_count: number;
  last_message_at?: string | null;
  last_message_preview?: string | null;
}

interface ThreadHistoryMessageItem {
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

function formatDateTimeStamp(iso?: string | null): string {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString("pt-BR", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return "—";
  }
}

function formatSessionDuration(startedAt?: string | null, closedAt?: string | null): string {
  if (!startedAt || !closedAt) return "Em aberto";
  try {
    const diffMs = new Date(closedAt).getTime() - new Date(startedAt).getTime();
    if (!Number.isFinite(diffMs) || diffMs <= 0) return "< 1 min";
    const totalMinutes = Math.floor(diffMs / 60000);
    if (totalMinutes < 1) return "< 1 min";
    if (totalMinutes < 60) return `${totalMinutes} min`;
    const hours = Math.floor(totalMinutes / 60);
    const mins = totalMinutes % 60;
    if (hours < 24) {
      return mins > 0 ? `${hours}h ${mins}min` : `${hours}h`;
    }
    const days = Math.floor(hours / 24);
    const remHours = hours % 24;
    return remHours > 0 ? `${days}d ${remHours}h` : `${days}d`;
  } catch {
    return "—";
  }
}

interface ContactHistoryPageProps {
  workspaceId: string;
  contactId: string;
  onBack?: () => void;
  onOpenActiveThread: (threadId: string) => void;
}

export const ContactHistoryPage: React.FC<ContactHistoryPageProps> = ({
  workspaceId,
  contactId,
  onOpenActiveThread,
}) => {
  const { navigate } = useRouter();
  useExclusiveMediaPlayback();
  const [contact, setContact] = useState<ContactDetailItem | null>(null);
  const [sessions, setSessions] = useState<ContactThreadSessionItem[]>([]);
  const [selectedSessionId, setSelectedSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ThreadHistoryMessageItem[]>([]);

  const [loadingHeader, setLoadingHeader] = useState(false);
  const [loadingMessages, setLoadingMessages] = useState(false);
  const [startingChat, setStartingChat] = useState(false);

  const [sessionFilter, setSessionFilter] = useState("");
  const [messageSearch, setMessageSearch] = useState("");
  const { copyMessageText, copyMessageId, getFeedbackLabel } = useChatBubbleCopyFeedback();

  const [isGalleryOpen, setIsGalleryOpen] = useState(false);
  const [lightboxIndex, setLightboxIndex] = useState<number | null>(null);
  const [studioFile, setStudioFile] = useState<StoredFileItem | null>(null);
  const [studioOpen, setStudioOpen] = useState(false);
  const [fullscreenAuditThreadRef, setFullscreenAuditThreadRef] = useState<string | null>(null);
  const [pdfViewerTarget, setPdfViewerTarget] = useState<ThreadHistoryMessageItem | null>(null);

  const fetchHistoryOverview = useCallback(async () => {
    setLoadingHeader(true);
    try {
      const [contactRes, threadsRes] = await Promise.all([
        AXIOS_INSTANCE.get<ContactDetailItem>(
          `/api/v1/workspaces/${workspaceId}/conversa/contacts/${contactId}`
        ),
        AXIOS_INSTANCE.get<ContactThreadSessionItem[]>(
          `/api/v1/workspaces/${workspaceId}/conversa/contacts/${contactId}/threads`
        ),
      ]);
      setContact(contactRes.data);
      setSessions(threadsRes.data);
      setSelectedSessionId((curr) => {
        if (curr && threadsRes.data.some((s) => s.id === curr)) {
          return curr;
        }
        return threadsRes.data[0]?.id || null;
      });
    } catch (err) {
      console.error("Erro ao carregar histórico do contato:", err);
    } finally {
      setLoadingHeader(false);
    }
  }, [workspaceId, contactId]);

  useEffect(() => {
    void fetchHistoryOverview();
  }, [fetchHistoryOverview]);

  useEffect(() => {
    if (!contact?.slug || !contactId) return;
    if (contactId === contact.slug) return;
    navigate(`/crm/contatos/${encodeURIComponent(contact.slug)}/historico`, {
      replace: true,
    });
  }, [contact?.slug, contactId, navigate]);

  useEffect(() => {
    let cancelled = false;
    setIsGalleryOpen(false);
    setLightboxIndex(null);
    setMessages([]);
    if (!selectedSessionId) {
      return () => {
        cancelled = true;
      };
    }
    setLoadingMessages(true);
    AXIOS_INSTANCE.get<ThreadHistoryMessageItem[]>(
      `/api/v1/workspaces/${workspaceId}/conversa/threads/${selectedSessionId}/messages`
    )
      .then((res) => {
        if (!cancelled) {
          setMessages(res.data);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          console.error("Erro ao carregar mensagens da sessão histórica:", err);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoadingMessages(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [selectedSessionId, workspaceId]);

  const handleOpenOrStartConversation = async () => {
    if (!contact) return;
    setStartingChat(true);
    try {
      const res = await AXIOS_INSTANCE.post<{ id: string; code?: string }>(
        `/api/v1/workspaces/${workspaceId}/conversa/threads`,
        {
          contact_id: contact.id,
          channel: contact.channel,
        }
      );
      onOpenActiveThread(res.data.code || res.data.id);
    } catch (err) {
      console.error("Erro ao iniciar/abrir conversa 1:1:", err);
    } finally {
      setStartingChat(false);
    }
  };

  const handleOpenStoredFileStudio = useCallback(
    async (fileCodeOrId: string) => {
      if (!fileCodeOrId) return;
      try {
        const res = await AXIOS_INSTANCE.get<StoredFileItem>(
          `/api/v1/workspaces/${workspaceId}/storage/by-code/${encodeURIComponent(fileCodeOrId)}`
        );
        setStudioFile(res.data);
        setStudioOpen(true);
      } catch {
        // ignore
      }
    },
    [workspaceId]
  );

  const filteredSessions = useMemo(() => {
    const q = sessionFilter.trim().toLowerCase();
    if (!q) return sessions;
    return sessions.filter((s) => {
      const stamp = `${formatDateTimeStamp(s.started_at)} ${formatDateTimeStamp(s.closed_at)}`.toLowerCase();
      return (
        stamp.includes(q) ||
        (s.code && s.code.toLowerCase().includes(q)) ||
        matchesLastMessageSearch(s.last_message_preview, q)
      );
    });
  }, [sessions, sessionFilter]);

  const activeSession = useMemo(
    () => sessions.find((s) => s.id === selectedSessionId) || null,
    [sessions, selectedSessionId]
  );

  const visibleMessages = useMemo(() => {
    const q = messageSearch.trim().toLowerCase();
    if (!q) return messages;
    return messages.filter(
      (m) =>
        (m.body || "").toLowerCase().includes(q) ||
        (m.code || "").toLowerCase().includes(q) ||
        formatMessageCode(m).toLowerCase().includes(q)
    );
  }, [messages, messageSearch]);

  const gallery = useMemo(
    () => buildConversationGallery(messages, contact?.name || "Contato"),
    [messages, contact?.name]
  );

  const mediaIndexByMessageId = useMemo(() => {
    const map = new Map<string, number>();
    gallery.mediaItems.forEach((item, idx) => {
      map.set(item.messageId, idx);
    });
    return map;
  }, [gallery.mediaItems]);

  const closedCount = useMemo(
    () => sessions.filter((s) => s.status !== "open" || Boolean(s.closed_at)).length,
    [sessions]
  );
  const sessionNumberMap = useMemo(() => {
    const map = new Map<string, number>();
    sessions.forEach((s, i) => {
      map.set(s.id, sessions.length - i);
    });
    return map;
  }, [sessions]);

  const openSession = useMemo(
    () => sessions.find((s) => s.status === "open" && !s.closed_at) || null,
    [sessions]
  );

  const historyTrail = useMemo(
    () => [{ label: contact?.name || "Contato" }, { label: "Histórico" }],
    [contact?.name]
  );
  useBreadcrumbTrail(historyTrail);

  return (
    <div className="space-y-5">
      <PageHeader
        title={`Histórico de Conversas — ${contact?.name || "Contato"}`}
        subtitle="Registro cronológico de sessões de atendimento com carimbos de início e fim."
        actions={
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => void fetchHistoryOverview()}
              disabled={loadingHeader}
            >
              <IconRefresh className={cn("mr-1.5 h-4 w-4", loadingHeader && "animate-spin")} />
              Atualizar
            </Button>
            <Button
              size="sm"
              onClick={() => void handleOpenOrStartConversation()}
              disabled={!contact || startingChat}
            >
              <IconMessageCircle className="mr-1.5 h-4 w-4" />
              {openSession ? "Ir para Conversa Ativa" : "Nova Conversa 1:1"}
            </Button>
          </div>
        }
      />

      {/* Cabeçalho resumo do Contato */}
      <Card>
        <CardContent className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="flex items-center gap-3 min-w-0">
            <ContactAvatar
              workspaceId={workspaceId}
              name={contact?.name || "Contato"}
              seed={contact?.phone || contact?.wa_identity || contactId}
              avatarTarget={contact?.phone || contact?.wa_identity}
              avatarUrl={contact?.avatar_url}
              size="lg"
              shape="circle"
            />
            <div className="min-w-0">
              <div className="flex items-center gap-2 flex-wrap">
                <h2 className="text-base font-bold text-foreground truncate">
                  {contact?.name || "Carregando contato..."}
                </h2>
                <span className="text-xs font-mono text-muted-foreground">
                  {contact?.phone || contact?.wa_identity || ""}
                </span>
              </div>
              <p className="text-xs text-muted-foreground mt-0.5">
                Histórico consolidado de atendimentos com carimbo de abertura e encerramento.
              </p>
            </div>
          </div>

          <div className="flex items-center gap-6 text-xs shrink-0 border-t sm:border-t-0 pt-3 sm:pt-0 border-border/60">
            <div>
              <div className="text-muted-foreground">Total de sessões</div>
              <div className="text-sm font-bold font-mono text-foreground">{sessions.length}</div>
            </div>
            <div>
              <div className="text-muted-foreground">Encerradas</div>
              <div className="text-sm font-bold font-mono text-foreground">{closedCount}</div>
            </div>
            <div>
              <div className="text-muted-foreground">Atendimento atual</div>
              <div
                className={cn(
                  "text-xs font-semibold",
                  openSession
                    ? "text-emerald-600 dark:text-emerald-400"
                    : "text-muted-foreground"
                )}
              >
                {openSession ? "Em andamento" : "Nenhum aberto"}
              </div>
            </div>
          </div>
        </CardContent>
      </Card>

      {!loadingHeader && sessions.length === 0 ? (
        <Card>
          <CardContent className="p-8">
            <EmptyState
              icon={<IconHistory className="h-5 w-5" />}
              title="Nenhuma conversa registrada para este contato"
              description="Assim que conversas forem iniciadas ou encerradas na Caixa de Entrada, cada sessão aparecerá aqui com data/hora de início e fim."
            />
          </CardContent>
        </Card>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
          {/* Coluna Esquerda: Sessões com Carimbo de Início e Fim */}
          <Card className="lg:col-span-4 overflow-hidden">
            <div className="p-3 border-b border-border bg-muted/20 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold text-foreground">
                  Sessões de Conversa ({filteredSessions.length})
                </span>
              </div>
              <ClearableInput
                placeholder="Filtrar por data ou trecho..."
                value={sessionFilter}
                onChange={(e) => setSessionFilter(e.target.value)}
                onClear={() => setSessionFilter("")}
                leftIcon={<IconSearch size={13} />}
                className="h-8 text-xs"
              />
            </div>

            <div className="max-h-[620px] overflow-y-auto divide-y divide-border/60">
              {filteredSessions.map((sess, idx) => {
                const isClosed = sess.status !== "open" || Boolean(sess.closed_at);
                const isSelected = sess.id === selectedSessionId;
                const sessionNumber = sessionNumberMap.get(sess.id) || 1;

                return (
                  <button
                    key={sess.id || idx}
                    type="button"
                    onClick={() => setSelectedSessionId(sess.id)}
                    className={cn(
                      "w-full text-left p-3.5 transition-colors space-y-2",
                      isSelected
                        ? "bg-primary/10 border-l-2 border-l-primary"
                        : "hover:bg-muted/40"
                    )}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5 min-w-0">
                        <span className="text-xs font-bold text-foreground">
                          Conversa #{sessionNumber}
                        </span>
                        {sess.code && (
                          <span className="text-[10px] font-mono text-muted-foreground">
                            · {sess.code}
                          </span>
                        )}
                      </div>
                      <span
                        className={cn(
                          "inline-flex items-center gap-1.5 text-[11px] font-medium",
                          isClosed
                            ? "text-muted-foreground"
                            : "text-emerald-600 dark:text-emerald-400"
                        )}
                      >
                        <span
                          className={cn(
                            "h-1.5 w-1.5 rounded-full",
                            isClosed ? "bg-muted-foreground/60" : "bg-emerald-500"
                          )}
                        />
                        {isClosed ? "Encerrada" : "Em andamento"}
                      </span>
                    </div>

                    <div className="rounded-lg border border-border/60 bg-background/70 px-2.5 py-2 space-y-1 text-[11px] font-mono">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-muted-foreground">Início:</span>
                        <span className="text-foreground font-medium">
                          {formatDateTimeStamp(sess.started_at)}
                        </span>
                      </div>
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-muted-foreground">Fim:</span>
                        <span className="text-foreground font-medium">
                          {isClosed
                            ? formatDateTimeStamp(sess.closed_at || sess.last_message_at)
                            : "Em aberto"}
                        </span>
                      </div>
                    </div>

                    {sess.last_message_preview && (
                      <p className="text-xs text-muted-foreground truncate">
                        <ChatLastMessagePreview preview={sess.last_message_preview} />
                      </p>
                    )}

                    <div className="flex items-center justify-between text-[11px] text-muted-foreground">
                      <span className="inline-flex items-center gap-1">
                        <IconClock size={12} />
                        {isClosed
                          ? formatSessionDuration(
                              sess.started_at,
                              sess.closed_at || sess.last_message_at
                            )
                          : "Sessão ativa"}
                      </span>
                      <span className="font-mono">
                        {sess.messages_count} mensagem(ns)
                      </span>
                    </div>
                  </button>
                );
              })}
            </div>
          </Card>

          {/* Coluna Direita: Transcrição Completa da Sessão Selecionada */}
          <Card className="lg:col-span-8 flex flex-col overflow-hidden min-h-[540px]">
            {!activeSession ? (
              <div className="flex-1 flex items-center justify-center p-8 text-xs text-muted-foreground">
                Selecione uma sessão à esquerda para ler o histórico completo.
              </div>
            ) : (
              <>
                <div className="p-3.5 border-b border-border bg-card/60 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div className="space-y-0.5">
                    <div className="flex items-center gap-2 text-xs font-bold text-foreground">
                      <IconHistory size={15} className="text-primary" />
                      <span>
                        Início: {formatDateTimeStamp(activeSession.started_at)}
                        {" · "}
                        Fim:{" "}
                        {activeSession.status !== "open" || activeSession.closed_at
                          ? formatDateTimeStamp(
                              activeSession.closed_at || activeSession.last_message_at
                            )
                          : "Em andamento"}
                      </span>
                    </div>
                    <p className="text-[11px] text-muted-foreground">
                      {activeSession.code ? `${activeSession.code} · ` : ""}Canal:{" "}
                      {activeSession.channel} · {messages.length} mensagem(ns) registradas nesta sessão
                    </p>
                  </div>

                  <div className="flex items-center gap-2 flex-wrap">
                    <div className="w-48">
                      <ClearableInput
                        placeholder="Buscar na conversa..."
                        value={messageSearch}
                        onChange={(e) => setMessageSearch(e.target.value)}
                        onClear={() => setMessageSearch("")}
                        leftIcon={<IconSearch size={13} />}
                        className="h-8 text-xs"
                      />
                    </div>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => setIsGalleryOpen(true)}
                      className="h-8 px-2.5 text-xs gap-1.5"
                    >
                      <IconPhoto size={14} className="text-primary" />
                      <span>Galeria ({gallery.totalCount})</span>
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      data-testid="contact-history-fullscreen-btn"
                      onClick={() =>
                        setFullscreenAuditThreadRef(activeSession.code || activeSession.id)
                      }
                      title="Abrir auditoria completa desta conversa em Tela Cheia"
                      className="h-8 px-2.5 text-xs gap-1.5"
                    >
                      <IconArrowsMaximize size={14} className="text-primary" />
                      <span>Tela Cheia</span>
                    </Button>
                  </div>
                </div>

                <div className="flex-1 max-h-[560px] overflow-y-auto p-4 space-y-3 bg-muted/10">
                  {loadingMessages ? (
                    <div className="py-12 text-center text-xs text-muted-foreground">
                      Carregando mensagens da sessão...
                    </div>
                  ) : visibleMessages.length === 0 ? (
                    <div className="py-12 text-center text-xs text-muted-foreground">
                      Nenhuma mensagem encontrada nesta sessão.
                    </div>
                  ) : (
                    groupTimelineMessages(visibleMessages, getMessageLocalDayKey).map((entry) => {
                      if (entry.kind === "image_album") {
                        const primary = entry.primaryMessage;
                        const isOutbound = primary.direction === "outbound";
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
                            {entry.showDateDivider && (
                              <ChatDateDivider isoDate={primary.created_at} />
                            )}
                            <div
                              className={cn(
                                "flex",
                                isOutbound ? "justify-end" : "justify-start"
                              )}
                            >
                              <div
                                className={cn(
                                  "group/bubble relative max-w-[84%] lg:max-w-[72%] rounded-2xl px-4 py-2.5 text-xs space-y-1.5 shadow-2xs",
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
                                  surface={!primary.media_deleted ? "media" : "default"}
                                />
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
                      const hasTopVisualMedia =
                        !m.media_deleted &&
                        ((m.message_type === "image" && Boolean(m.media_url)) ||
                          (isDoc &&
                            Boolean(docMeta) &&
                            isPdfDocument(docMeta?.ext, m.media_mime_type) &&
                            Boolean(m.media_thumbnail_url)));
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
                            className={cn(
                              "flex",
                              isOutbound ? "justify-end" : "justify-start"
                            )}
                          >
                          <div
                            className={cn(
                              "group/bubble relative max-w-[84%] lg:max-w-[72%] rounded-2xl px-4 py-2.5 text-xs space-y-1.5 shadow-2xs",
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
                                          contactName: contact?.name,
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
                              surface={hasTopVisualMedia ? "media" : "default"}
                            />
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
                                        contactName: contact?.name,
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
              </>
            )}
          </Card>
        </div>
      )}

      <ChatGalleryModal
        open={isGalleryOpen}
        onClose={() => setIsGalleryOpen(false)}
        title={contact?.name || "Contato"}
        mediaItems={gallery.mediaItems}
        audioItems={gallery.audioItems}
        docItems={gallery.docItems}
        linkItems={gallery.linkItems}
        onSelectMedia={(idx: number) => {
          setIsGalleryOpen(false);
          setLightboxIndex(idx);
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
        onJumpToMessage={() => setIsGalleryOpen(false)}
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
                        contactName: contact?.name,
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
          onChangeIndex={setLightboxIndex}
          onClose={() => setLightboxIndex(null)}
          onJumpToMessage={() => setLightboxIndex(null)}
          onOpenGalleryGrid={() => {
            setLightboxIndex(null);
            setIsGalleryOpen(true);
          }}
        />
      )}

      <AttachmentModal
        open={studioOpen}
        initialFile={studioFile}
        workspaceId={workspaceId}
        onClose={() => {
          setStudioOpen(false);
          setStudioFile(null);
        }}
      />

      <ConversaThreadAuditModal
        open={Boolean(fullscreenAuditThreadRef)}
        threadRef={fullscreenAuditThreadRef}
        sourceContext="contact_history"
        onClose={() => setFullscreenAuditThreadRef(null)}
      />
    </div>
  );
};
