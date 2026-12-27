import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import {
  IconAlertOctagon,
  IconArchive,
  IconArrowBackUp,
  IconArrowForwardUp,
  IconCheck,
  IconChevronDown,
  IconChevronLeft,
  IconChevronRight,
  IconChevronUp,
  IconDownload,
  IconFolderPlus,
  IconHistory,
  IconLayoutSidebarLeftCollapse,
  IconLayoutSidebarLeftExpand,
  IconLoader2,
  IconMail,
  IconMailOpened,
  IconMessages,
  IconPaperclip,
  IconShieldCheck,
  IconStar,
  IconStarFilled,
  IconTrash,
  IconUserCheck,
  IconUserPlus,
} from "@tabler/icons-react";
import {
  ActionMenuContext,
  ActionMenuItem,
  useActionMenuPortal,
} from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { cleanTopicSubject } from "../utils/emailForumParser";
import type {
  EmailAddressEntry,
  WebmailAccountSummary,
  WebmailActionType,
  WebmailAttachmentItem,
  WebmailMessageDetail,
  WebmailPersonalSmtpSummary,
  WebmailSaveAttachmentResult,
  WebmailSendRequest,
  WebmailThreadDetailResponse,
  WebmailUploadedBlob,
} from "../webmailApi";
import type { ComposerDraftState } from "./WebmailComposerDock";
import { WebmailTopicTimeline } from "./WebmailTopicTimeline";

export type ComposeIntentMode = "reply" | "reply_all" | "forward";
export type WebmailViewMode = "forum" | "classic";

export const STORAGE_WEBMAIL_VIEW_MODE_KEY = "softforge_webmail_view_mode";

export interface WebmailReadingPaneProps {
  thread: WebmailThreadDetailResponse | null;
  loading: boolean;
  workspaceId?: string;
  contextScope?: "personal" | "shared";
  personalSmtp?: WebmailPersonalSmtpSummary | null;
  accounts?: WebmailAccountSummary[];
  sharedAccounts?: WebmailAccountSummary[];
  currentUserEmail?: string | null;
  isListCollapsed?: boolean;
  isSpamFolder?: boolean;
  canGoPrevThread?: boolean;
  canGoNextThread?: boolean;
  loadingNextThread?: boolean;
  entryMessage?: "latest" | "oldest";
  keyboardNavigationDisabled?: boolean;
  onGoPrevThread?: () => void;
  onGoNextThread?: () => void;
  onToggleListCollapsed?: () => void;
  onReplyAction: (mode: ComposeIntentMode, message: WebmailMessageDetail) => void;
  onMessageAction: (
    action: WebmailActionType,
    emailIds: string[],
    senderEmails?: string[]
  ) => void;
  onDownloadAttachment: (messageId: string, att: WebmailAttachmentItem) => void;
  onSaveAttachmentToStorage: (
    message: WebmailMessageDetail,
    att: WebmailAttachmentItem
  ) => Promise<WebmailSaveAttachmentResult | null>;
  onOpenPersonModal: (opts: {
    personId?: string | null;
    email: string;
    name: string;
  }) => void;
  onNavigate?: (href: string) => void;
  onInlineSendReply?: (payload: WebmailSendRequest) => Promise<void>;
  onUploadAttachment?: (accountId: string, file: File) => Promise<WebmailUploadedBlob>;
  onAttachFromStorage?: (accountId: string, fileId: string) => Promise<WebmailUploadedBlob>;
  onExpandDraftToComposer?: (draft: ComposerDraftState) => void;
  onOpenSmtpConfig?: () => void;
  onNotify?: (feedback: { type: "success" | "error"; text: string }) => void;
}

function isEditableEventTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName)) return true;
  if (target.isContentEditable) return true;
  return Boolean(
    target.closest(
      '[contenteditable="true"], [role="textbox"], [role="combobox"], [role="menu"]'
    )
  );
}

function escapeHtml(raw: string): string {
  return raw
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function buildEmailSrcDoc(htmlBody: string, textBody: string): string {
  const inner = htmlBody?.trim()
    ? htmlBody
    : `<pre style="white-space:pre-wrap;font-family:inherit;margin:0">${escapeHtml(
        textBody || "(Mensagem sem conteúdo)"
      )}</pre>`;
  return `<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<base target="_blank" />
<style>
  body {
    margin: 0;
    padding: 16px;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    font-size: 13.5px;
    line-height: 1.55;
    color: #182433;
    background: #ffffff;
    word-break: break-word;
  }
  img { max-width: 100%; height: auto; }
  blockquote { border-left: 3px solid #cbd5e1; margin: 12px 0; padding-left: 12px; color: #475569; }
  pre, code { white-space: pre-wrap; max-width: 100%; overflow-x: auto; }
  table { max-width: 100%; border-collapse: collapse; }
</style>
</head>
<body>${inner}</body>
</html>`;
}

function formatDateTime(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("pt-BR", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatBytes(bytes: number): string {
  if (!bytes || bytes <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  let idx = 0;
  let val = bytes;
  while (val >= 1024 && idx < units.length - 1) {
    val /= 1024;
    idx += 1;
  }
  return `${val >= 10 || idx === 0 ? val.toFixed(0) : val.toFixed(1)} ${units[idx]}`;
}

function formatAddressList(items: EmailAddressEntry[]): string {
  if (!items.length) return "—";
  return items
    .map((entry) => (entry.name ? `${entry.name} <${entry.email}>` : entry.email))
    .join(", ");
}

export const WebmailReadingPane: React.FC<WebmailReadingPaneProps> = ({
  thread,
  loading,
  workspaceId,
  contextScope = "personal",
  personalSmtp,
  accounts,
  sharedAccounts,
  currentUserEmail,
  isListCollapsed = false,
  isSpamFolder = false,
  canGoPrevThread = false,
  canGoNextThread = false,
  loadingNextThread = false,
  entryMessage = "latest",
  keyboardNavigationDisabled = false,
  onGoPrevThread,
  onGoNextThread,
  onToggleListCollapsed,
  onReplyAction,
  onMessageAction,
  onDownloadAttachment,
  onSaveAttachmentToStorage,
  onOpenPersonModal,
  onNavigate,
  onInlineSendReply,
  onUploadAttachment,
  onAttachFromStorage,
  onExpandDraftToComposer,
  onOpenSmtpConfig,
  onNotify,
}) => {
  const [viewMode, setViewMode] = useState<WebmailViewMode>(() => {
    if (typeof window !== "undefined") {
      try {
        return window.localStorage.getItem(STORAGE_WEBMAIL_VIEW_MODE_KEY) === "classic"
          ? "classic"
          : "forum";
      } catch {
        return "forum";
      }
    }
    return "forum";
  });

  const handleChangeViewMode = useCallback((next: WebmailViewMode) => {
    setViewMode(next);
    if (typeof window !== "undefined") {
      try {
        window.localStorage.setItem(STORAGE_WEBMAIL_VIEW_MODE_KEY, next);
      } catch {
        // Fallback silencioso caso localStorage esteja bloqueado
      }
    }
  }, []);

  const [activeMessageId, setActiveMessageId] = useState<string | null>(null);
  const [addressesExpanded, setAddressesExpanded] = useState(false);
  const [attachmentsExpanded, setAttachmentsExpanded] = useState(false);
  const [savingAttKey, setSavingAttKey] = useState<string | null>(null);
  const [savedStorageMap, setSavedStorageMap] = useState<
    Record<string, WebmailSaveAttachmentResult>
  >({});
  const lastThreadKeyRef = useRef<string | null>(null);

  const {
    open: replyMenuOpen,
    updateOpen: updateReplyMenuOpen,
    coords: replyMenuCoords,
    triggerRef: replyTriggerRef,
    menuRef: replyMenuRef,
  } = useActionMenuPortal({
    align: "left",
    side: "bottom",
  });

  const messages = useMemo(() => thread?.messages || [], [thread?.messages]);
  const threadKey =
    messages.length > 0 && thread ? `${thread.account_id}:${thread.thread_id}` : null;

  useEffect(() => {
    if (!messages.length || !threadKey) {
      lastThreadKeyRef.current = null;
      setAddressesExpanded(false);
      setAttachmentsExpanded(false);
      updateReplyMenuOpen(false);
      setActiveMessageId(null);
      return;
    }
    if (lastThreadKeyRef.current !== threadKey) {
      lastThreadKeyRef.current = threadKey;
      setAddressesExpanded(false);
      setAttachmentsExpanded(false);
      updateReplyMenuOpen(false);
      const initialMsg =
        entryMessage === "oldest" ? messages[0] : messages[messages.length - 1];
      setActiveMessageId(initialMsg.id);
      return;
    }
    setActiveMessageId((curr) => {
      if (curr && messages.some((m) => m.id === curr)) return curr;
      return messages[messages.length - 1].id;
    });
  }, [entryMessage, messages, threadKey, updateReplyMenuOpen]);

  const latestMessage = messages.length > 0 ? messages[messages.length - 1] : null;
  const activeMessage =
    messages.find((m) => m.id === activeMessageId) || latestMessage;
  const activeMessageIndex = activeMessage
    ? messages.findIndex((m) => m.id === activeMessage.id)
    : -1;

  const canGoNext = Boolean(
    thread &&
      messages.length > 0 &&
      (viewMode === "forum"
        ? canGoNextThread
        : activeMessageIndex > 0 || canGoNextThread)
  );
  const canGoPrev = Boolean(
    thread &&
      messages.length > 0 &&
      (viewMode === "forum"
        ? canGoPrevThread
        : activeMessageIndex < messages.length - 1 || canGoPrevThread)
  );

  const selectActiveMessage = useCallback(
    (id: string) => {
      setActiveMessageId(id);
      setAddressesExpanded(false);
      setAttachmentsExpanded(false);
      updateReplyMenuOpen(false);
    },
    [updateReplyMenuOpen]
  );

  const handleStepNext = useCallback(() => {
    if (loading || loadingNextThread || messages.length === 0) return;
    if (viewMode === "classic" && activeMessageIndex > 0) {
      selectActiveMessage(messages[activeMessageIndex - 1].id);
      return;
    }
    onGoNextThread?.();
  }, [
    activeMessageIndex,
    loading,
    loadingNextThread,
    messages,
    onGoNextThread,
    selectActiveMessage,
    viewMode,
  ]);

  const handleStepPrev = useCallback(() => {
    if (loading || loadingNextThread || messages.length === 0) return;
    if (
      viewMode === "classic" &&
      activeMessageIndex >= 0 &&
      activeMessageIndex < messages.length - 1
    ) {
      selectActiveMessage(messages[activeMessageIndex + 1].id);
      return;
    }
    onGoPrevThread?.();
  }, [
    activeMessageIndex,
    loading,
    loadingNextThread,
    messages,
    onGoPrevThread,
    selectActiveMessage,
    viewMode,
  ]);

  useEffect(() => {
    if (!thread || messages.length === 0 || loading || keyboardNavigationDisabled) {
      return;
    }
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) {
        return;
      }
      if (isEditableEventTarget(e.target)) return;
      if (typeof document !== "undefined" && document.querySelector('[role="dialog"]')) {
        return;
      }
      if (e.key === "ArrowRight") {
        if (canGoNext && !loadingNextThread) {
          e.preventDefault();
          handleStepNext();
        }
        return;
      }
      if (e.key === "ArrowLeft") {
        if (canGoPrev && !loadingNextThread) {
          e.preventDefault();
          handleStepPrev();
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [
    canGoNext,
    canGoPrev,
    handleStepNext,
    handleStepPrev,
    keyboardNavigationDisabled,
    loading,
    loadingNextThread,
    messages.length,
    thread,
  ]);

  if (loading) {
    return (
      <div className="flex-1 flex flex-col items-center justify-center p-8 text-xs text-muted-foreground">
        Carregando mensagens da conversa...
      </div>
    );
  }

  if (!thread || !activeMessage || messages.length === 0) {
    return (
      <div className="flex-1 flex flex-col items-center justify-center p-8 text-center">
        <div className="h-12 w-12 rounded-full bg-muted/60 flex items-center justify-center text-muted-foreground mb-3">
          <IconMail size={24} stroke={1.5} />
        </div>
        <h3 className="text-sm font-semibold text-foreground">
          Selecione uma conversa de e-mail
        </h3>
        <p className="mt-1 max-w-sm text-xs text-muted-foreground">
          Clique em uma thread na lista à esquerda para ler o histórico completo, baixar
          anexos ou vinculá-los em Pessoas e Arquivos.
        </p>
      </div>
    );
  }

  const allEmailIds = thread.messages.map((m) => m.id);
  const canReplyAll =
    activeMessage.cc_addresses.length > 0 || activeMessage.to_addresses.length > 1;
  const anyUnread = thread.messages.some((m) => m.is_unread);
  const anyStarred = thread.messages.some((m) => m.is_starred);
  const spamSenderEmails = isSpamFolder
    ? Array.from(
        new Set(
          thread.messages.flatMap((m) =>
            m.from_addresses.map((addr) => addr.email.toLowerCase())
          )
        )
      )
    : [];

  const handleSaveStorage = async (
    msg: WebmailMessageDetail,
    att: WebmailAttachmentItem
  ) => {
    const key = `${msg.id}:${att.blob_id}`;
    setSavingAttKey(key);
    try {
      const saved = await onSaveAttachmentToStorage(msg, att);
      if (saved) {
        setSavedStorageMap((prev) => ({ ...prev, [key]: saved }));
      }
    } finally {
      setSavingAttKey(null);
    }
  };

  return (
    <div className="flex-1 min-w-0 flex flex-col h-full bg-background overflow-hidden">
      {/* Cabeçalho da conversa */}
      <div className="shrink-0 border-b border-border bg-card px-3 md:px-5 py-2.5 md:py-3 flex flex-wrap items-center justify-between gap-2.5 md:gap-3">
        <div className="flex items-center gap-2 min-w-0 flex-1">
          {onToggleListCollapsed && (
            <button
              type="button"
              data-testid="webmail-toggle-list-btn"
              onClick={onToggleListCollapsed}
              title={
                isListCollapsed
                  ? "Mostrar lista de conversas"
                  : "Ocultar lista de conversas"
              }
              aria-label={
                isListCollapsed
                  ? "Mostrar lista de conversas"
                  : "Ocultar lista de conversas"
              }
              className="hidden md:inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-border hover:bg-muted text-muted-foreground hover:text-foreground transition-colors"
            >
              {isListCollapsed ? (
                <IconLayoutSidebarLeftExpand size={16} stroke={1.75} />
              ) : (
                <IconLayoutSidebarLeftCollapse size={16} stroke={1.75} />
              )}
            </button>
          )}
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2 flex-wrap">
              <h2 className="text-base font-bold text-foreground truncate">
                {viewMode === "forum"
                  ? cleanTopicSubject(thread.subject)
                  : thread.subject || "(Sem assunto)"}
              </h2>
              <span className="inline-flex items-center rounded bg-muted px-2 py-0.5 text-[11px] font-medium text-muted-foreground">
                {thread.account_email}
              </span>
            </div>
          </div>
        </div>

        <div className="flex items-center gap-1 flex-wrap shrink-0 max-md:w-full">
          {/* Alternador discreto Modo Tópico | Visão Clássica */}
          <div
            data-testid="webmail-view-mode-toggle"
            role="group"
            aria-label="Modo de visualização da conversa"
            className="inline-flex items-center rounded-md border border-border bg-muted/40 p-0.5 mr-1 shrink-0"
          >
            <Button
              type="button"
              size="sm"
              variant="ghost"
              data-testid="webmail-view-mode-forum"
              aria-pressed={viewMode === "forum"}
              onClick={() => handleChangeViewMode("forum")}
              title="Visualização em estilo Fórum / Tópico"
              className={cn(
                "h-auto gap-1 rounded px-2 py-1 text-[11px] font-medium transition-colors",
                viewMode === "forum"
                  ? "bg-background text-foreground shadow-2xs hover:bg-background"
                  : "text-muted-foreground hover:text-foreground hover:bg-transparent"
              )}
            >
              <IconMessages size={13} stroke={1.75} />
              <span>Modo Tópico</span>
            </Button>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              data-testid="webmail-view-mode-classic"
              aria-pressed={viewMode === "classic"}
              onClick={() => handleChangeViewMode("classic")}
              title="Visualização tradicional de e-mail"
              className={cn(
                "h-auto gap-1 rounded px-2 py-1 text-[11px] font-medium transition-colors",
                viewMode === "classic"
                  ? "bg-background text-foreground shadow-2xs hover:bg-background"
                  : "text-muted-foreground hover:text-foreground hover:bg-transparent"
              )}
            >
              <IconMail size={13} stroke={1.75} />
              <span>Visão Clássica</span>
            </Button>
          </div>

          {viewMode === "classic" && (
            <>
              <ActionMenuContext.Provider
                value={{ closeMenu: () => updateReplyMenuOpen(false) }}
              >
                <div className="relative inline-flex shrink-0">
                  <Button
                    ref={replyTriggerRef}
                    size="sm"
                    variant="outline"
                    data-testid="webmail-reply-dropdown-trigger"
                    aria-haspopup="menu"
                    aria-expanded={replyMenuOpen}
                    className="h-8 max-md:h-10 gap-1.5 text-xs"
                    onClick={(e) => {
                      e.stopPropagation();
                      updateReplyMenuOpen(!replyMenuOpen);
                    }}
                  >
                    <IconArrowBackUp size={14} />
                    <span>Responder</span>
                    <IconChevronDown size={13} className="opacity-70" />
                  </Button>

                  {replyMenuOpen &&
                    typeof document !== "undefined" &&
                    createPortal(
                      <div
                        ref={replyMenuRef}
                        role="menu"
                        data-testid="webmail-reply-dropdown-menu"
                        style={replyMenuCoords}
                        onClick={(e) => e.stopPropagation()}
                        className="fixed z-[100] w-max min-w-44 max-w-[calc(100vw-16px)] rounded-md border border-border bg-card p-1 text-card-foreground shadow-xl animate-in fade-in-0 zoom-in-95 duration-100"
                      >
                        <ActionMenuItem
                          role="menuitem"
                          icon={<IconArrowBackUp size={14} />}
                          label="Responder"
                          onClick={() => onReplyAction("reply", activeMessage)}
                        />
                        <ActionMenuItem
                          role="menuitem"
                          icon={<IconArrowBackUp size={14} />}
                          label="Responder a todos"
                          disabled={!canReplyAll}
                          title={
                            canReplyAll
                              ? "Responder a todos os destinatários e em cópia (Cc)"
                              : "Disponível apenas quando há múltiplos destinatários ou cópia (Cc)"
                          }
                          className={
                            !canReplyAll ? "opacity-50 cursor-not-allowed" : undefined
                          }
                          onClick={() => {
                            if (canReplyAll) {
                              onReplyAction("reply_all", activeMessage);
                            }
                          }}
                        />
                      </div>,
                      document.body
                    )}
                </div>
              </ActionMenuContext.Provider>
              <Button
                size="sm"
                variant="outline"
                className="h-8 max-md:h-10 gap-1 text-xs"
                onClick={() => onReplyAction("forward", activeMessage)}
              >
                <IconArrowForwardUp size={14} />
                <span>Encaminhar</span>
              </Button>
            </>
          )}
          <button
            type="button"
            onClick={() => onMessageAction(anyStarred ? "unstar" : "star", allEmailIds)}
            title={anyStarred ? "Remover estrela" : "Marcar com estrela"}
            className="h-8 w-8 max-md:h-10 max-md:w-10 inline-flex items-center justify-center rounded-md border border-border hover:bg-muted text-muted-foreground"
          >
            {anyStarred ? (
              <IconStarFilled size={15} className="text-amber-500" />
            ) : (
              <IconStar size={15} />
            )}
          </button>
          <button
            type="button"
            onClick={() =>
              onMessageAction(anyUnread ? "mark_read" : "mark_unread", allEmailIds)
            }
            title={anyUnread ? "Marcar como lido" : "Marcar como não lido"}
            className="h-8 w-8 max-md:h-10 max-md:w-10 inline-flex items-center justify-center rounded-md border border-border hover:bg-muted text-muted-foreground"
          >
            {anyUnread ? <IconMailOpened size={15} /> : <IconMail size={15} />}
          </button>
          <button
            type="button"
            onClick={() => onMessageAction("archive", allEmailIds)}
            title="Arquivar conversa"
            className="h-8 w-8 max-md:h-10 max-md:w-10 inline-flex items-center justify-center rounded-md border border-border hover:bg-muted text-muted-foreground"
          >
            <IconArchive size={15} />
          </button>
          <button
            type="button"
            onClick={() => onMessageAction("spam", allEmailIds)}
            title="Mover para Spam"
            className="h-8 w-8 max-md:h-10 max-md:w-10 inline-flex items-center justify-center rounded-md border border-border hover:bg-muted text-muted-foreground"
          >
            <IconAlertOctagon size={15} />
          </button>
          <button
            type="button"
            onClick={() => onMessageAction("trash", allEmailIds)}
            title="Mover para Lixeira"
            className="h-8 w-8 max-md:h-10 max-md:w-10 inline-flex items-center justify-center rounded-md border border-border hover:bg-destructive/10 text-muted-foreground hover:text-destructive"
          >
            <IconTrash size={15} />
          </button>
        </div>
      </div>

      {isSpamFolder && (
        <div
          data-testid="webmail-not-spam-bar"
          className="shrink-0 flex flex-wrap items-center justify-between gap-2 border-b border-border bg-muted/60 px-5 py-2"
        >
          <span className="text-xs text-muted-foreground">
            Esta mensagem está na pasta Spam. Se ela não é spam, mova para a Caixa de
            Entrada.
          </span>
          <Button
            size="sm"
            variant="outline"
            className="h-7 gap-1.5 text-xs"
            data-testid="webmail-not-spam-btn"
            onClick={() => onMessageAction("not_spam", allEmailIds, spamSenderEmails)}
          >
            <IconShieldCheck size={14} />
            <span>Não é spam</span>
          </Button>
        </div>
      )}

      {/* Área de leitura com setas flutuantes laterais centralizadas verticalmente */}
      <div className="relative flex-1 min-h-0 flex flex-col overflow-hidden">
        {canGoPrev && (
          <button
            type="button"
            data-testid="webmail-nav-prev-btn"
            aria-label="Mensagem anterior (←)"
            title="Mensagem anterior (←)"
            disabled={loadingNextThread}
            onClick={handleStepPrev}
            className="absolute left-1.5 md:left-2.5 top-1/2 -translate-y-1/2 z-20 h-9 w-9 md:h-10 md:w-10 inline-flex items-center justify-center rounded-full border border-border bg-card/85 text-muted-foreground shadow-md backdrop-blur-xs opacity-60 hover:opacity-100 hover:bg-card hover:text-foreground focus-visible:opacity-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring transition-all disabled:opacity-40 disabled:cursor-wait"
          >
            <IconChevronLeft size={18} stroke={1.75} />
          </button>
        )}
        {canGoNext && (
          <button
            type="button"
            data-testid="webmail-nav-next-btn"
            aria-label="Próxima mensagem (→)"
            title="Próxima mensagem (→)"
            disabled={loadingNextThread}
            onClick={handleStepNext}
            className="absolute right-1.5 md:right-2.5 top-1/2 -translate-y-1/2 z-20 h-9 w-9 md:h-10 md:w-10 inline-flex items-center justify-center rounded-full border border-border bg-card/85 text-muted-foreground shadow-md backdrop-blur-xs opacity-60 hover:opacity-100 hover:bg-card hover:text-foreground focus-visible:opacity-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring transition-all disabled:opacity-40 disabled:cursor-wait"
          >
            {loadingNextThread ? (
              <IconLoader2 size={18} stroke={1.75} className="animate-spin" />
            ) : (
              <IconChevronRight size={18} stroke={1.75} />
            )}
          </button>
        )}

        {/* Modo Fórum / Tópico (padrão) vs Visão Clássica */}
        {viewMode === "forum" ? (
          <WebmailTopicTimeline
            thread={thread}
            workspaceId={workspaceId}
            contextScope={contextScope}
            personalSmtp={personalSmtp}
            accounts={accounts}
            sharedAccounts={sharedAccounts}
            currentUserEmail={currentUserEmail}
            onReplyAction={onReplyAction}
            onMessageAction={onMessageAction}
            onDownloadAttachment={onDownloadAttachment}
            onSaveAttachmentToStorage={onSaveAttachmentToStorage}
            onOpenPersonModal={onOpenPersonModal}
            onNavigate={onNavigate}
            onInlineSendReply={onInlineSendReply}
            onUploadAttachment={onUploadAttachment}
            onAttachFromStorage={onAttachFromStorage}
            onExpandDraftToComposer={onExpandDraftToComposer}
            onOpenSmtpConfig={onOpenSmtpConfig}
            onNotify={onNotify}
          />
        ) : (
        <div className="flex-1 min-h-0 overflow-y-auto px-3 md:px-5 py-3 md:py-4 flex flex-col gap-3">
        {thread.messages.map((msg) => {
          const isOpen = activeMessage.id === msg.id;
          const visibleAttachments = msg.attachments.filter((att) => !att.is_inline);
          const primaryFrom = msg.from_addresses[0] || {
            name: msg.account_email,
            email: msg.account_email,
          };
          const senderDisplay = primaryFrom.name || primaryFrom.email;

          if (!isOpen) {
            return (
              <div
                key={msg.id}
                data-testid={`webmail-message-card-${msg.id}`}
                role="button"
                tabIndex={0}
                onClick={() => selectActiveMessage(msg.id)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    selectActiveMessage(msg.id);
                  }
                }}
                className="shrink-0 rounded-lg border border-border bg-card px-4 py-2.5 shadow-2xs flex items-center justify-between gap-2 cursor-pointer hover:bg-muted/30 transition-colors"
              >
                <div className="flex items-center gap-2.5 min-w-0">
                  <span className="text-muted-foreground shrink-0">
                    <IconChevronRight size={15} />
                  </span>
                  <span className="text-sm font-semibold text-foreground truncate">
                    {senderDisplay}
                  </span>
                  <span className="text-xs text-muted-foreground truncate">
                    &lt;{primaryFrom.email}&gt;
                  </span>
                </div>
                <div className="flex items-center gap-2 text-xs text-muted-foreground shrink-0">
                  {visibleAttachments.length > 0 && (
                    <span className="inline-flex items-center gap-1">
                      <IconPaperclip size={13} />
                      <span>{visibleAttachments.length}</span>
                    </span>
                  )}
                  <span>{formatDateTime(msg.received_at || msg.sent_at)}</span>
                </div>
              </div>
            );
          }

          return (
            <div
              key={msg.id}
              data-testid={`webmail-message-card-${msg.id}`}
              className="flex-1 min-h-[420px] flex flex-col gap-3"
            >
              {/* Seção 1: Endereços (colapsável de forma independente do corpo) */}
              <div
                data-testid="webmail-addresses-section"
                className="shrink-0 rounded-lg border border-border bg-card px-4 py-2.5 shadow-2xs space-y-1.5"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 min-w-0 flex-wrap">
                    <span className="text-xs font-medium text-muted-foreground">De:</span>
                    <span className="text-sm font-semibold text-foreground truncate">
                      {senderDisplay}
                    </span>
                    <span className="text-xs text-muted-foreground truncate">
                      &lt;{primaryFrom.email}&gt;
                    </span>
                    <button
                      type="button"
                      onClick={() =>
                        onOpenPersonModal({
                          personId: msg.sender_person_id,
                          email: primaryFrom.email,
                          name: primaryFrom.name || "",
                        })
                      }
                      className={cn(
                        "inline-flex items-center gap-1 rounded px-2 py-0.5 text-[11px] font-medium border transition-colors",
                        msg.sender_person_id
                          ? "border-primary/30 bg-primary/10 text-primary hover:bg-primary/20"
                          : "border-border bg-muted/50 text-muted-foreground hover:text-foreground"
                      )}
                    >
                      {msg.sender_person_id ? (
                        <>
                          <IconUserCheck size={12} />
                          <span>{msg.sender_person_name || "Pessoa vinculada"}</span>
                        </>
                      ) : (
                        <>
                          <IconUserPlus size={12} />
                          <span>+ Pessoa</span>
                        </>
                      )}
                    </button>
                    {msg.sender_person_id && onNavigate && (
                      <button
                        type="button"
                        data-testid="webmail-contact-history-btn"
                        title="Ver e-mails do contato"
                        aria-label="Ver e-mails do contato"
                        onClick={() =>
                          onNavigate(
                            `/mail/contatos/${encodeURIComponent(
                              msg.sender_person_slug || msg.sender_person_id || ""
                            )}`
                          )
                        }
                        className="inline-flex h-6 w-6 items-center justify-center rounded border border-border/70 hover:bg-muted text-muted-foreground hover:text-primary transition-colors"
                      >
                        <IconHistory size={13} />
                      </button>
                    )}
                  </div>

                  <div className="flex items-center gap-2 text-xs text-muted-foreground shrink-0">
                    {visibleAttachments.length > 0 && (
                      <span className="inline-flex items-center gap-1">
                        <IconPaperclip size={13} />
                        <span>{visibleAttachments.length}</span>
                      </span>
                    )}
                    <span>{formatDateTime(msg.received_at || msg.sent_at)}</span>
                    <button
                      type="button"
                      data-testid="webmail-toggle-addresses-btn"
                      aria-expanded={addressesExpanded}
                      aria-label={
                        addressesExpanded
                          ? "Recolher detalhes dos endereços"
                          : "Expandir detalhes dos endereços"
                      }
                      title={
                        addressesExpanded ? "Recolher endereços" : "Expandir endereços"
                      }
                      onClick={() => setAddressesExpanded((prev) => !prev)}
                      className="inline-flex h-6 w-6 items-center justify-center rounded border border-border/70 hover:bg-muted text-muted-foreground hover:text-foreground transition-colors"
                    >
                      {addressesExpanded ? (
                        <IconChevronUp size={14} />
                      ) : (
                        <IconChevronDown size={14} />
                      )}
                    </button>
                  </div>
                </div>

                {!addressesExpanded ? (
                  <div
                    data-testid="webmail-addresses-summary"
                    className="text-[11px] text-muted-foreground truncate"
                  >
                    <span className="font-medium text-foreground/80">Para:</span>{" "}
                    {formatAddressList(msg.to_addresses)}
                  </div>
                ) : (
                  <div
                    data-testid="webmail-addresses-details"
                    className="pt-1.5 border-t border-border/60 text-[11px] text-muted-foreground space-y-1"
                  >
                    <div>
                      <span className="font-medium text-foreground/80">De:</span>{" "}
                      {formatAddressList(msg.from_addresses)}
                    </div>
                    <div>
                      <span className="font-medium text-foreground/80">Para:</span>{" "}
                      {formatAddressList(msg.to_addresses)}
                    </div>
                    {msg.cc_addresses.length > 0 && (
                      <div>
                        <span className="font-medium text-foreground/80">Cc:</span>{" "}
                        {formatAddressList(msg.cc_addresses)}
                      </div>
                    )}
                    {msg.bcc_addresses.length > 0 && (
                      <div>
                        <span className="font-medium text-foreground/80">Cco:</span>{" "}
                        {formatAddressList(msg.bcc_addresses)}
                      </div>
                    )}
                  </div>
                )}
              </div>

              {/* Seção 2: Corpo do e-mail (sempre visível e independente dos endereços) */}
              <div
                data-testid="webmail-body-section"
                className="flex-1 min-h-[320px] flex flex-col rounded-lg border border-border bg-card overflow-hidden shadow-2xs"
              >
                <iframe
                  title={`Conteúdo do e-mail ${msg.subject || msg.id}`}
                  sandbox="allow-popups allow-popups-to-escape-sandbox"
                  srcDoc={buildEmailSrcDoc(msg.html_body, msg.text_body)}
                  className="w-full flex-1 min-h-[320px] border-0 bg-white"
                />
              </div>

              {/* Seção 3: Anexos (independente abaixo do corpo, colapsada por padrão) */}
              {visibleAttachments.length > 0 && (
                <div
                  data-testid="webmail-attachments-section"
                  className="shrink-0 rounded-lg border border-border bg-card px-4 py-2.5 shadow-2xs"
                >
                  <button
                    type="button"
                    data-testid="webmail-toggle-attachments-btn"
                    aria-expanded={attachmentsExpanded}
                    onClick={() => setAttachmentsExpanded((prev) => !prev)}
                    className="w-full flex items-center justify-between gap-2 text-left text-[11px] font-semibold uppercase tracking-wider text-muted-foreground hover:text-foreground transition-colors"
                  >
                    <span className="inline-flex items-center gap-1.5">
                      <IconPaperclip size={13} />
                      <span>Anexos ({visibleAttachments.length})</span>
                    </span>
                    <span className="inline-flex items-center gap-1 text-[11px] font-medium normal-case">
                      <span>{attachmentsExpanded ? "Recolher" : "Expandir"}</span>
                      {attachmentsExpanded ? (
                        <IconChevronUp size={14} />
                      ) : (
                        <IconChevronDown size={14} />
                      )}
                    </span>
                  </button>
                  {attachmentsExpanded && (
                    <div
                      data-testid="webmail-attachments-list"
                      className="grid grid-cols-1 md:grid-cols-2 gap-2 pt-2.5"
                    >
                      {visibleAttachments.map((att) => {
                        const key = `${msg.id}:${att.blob_id}`;
                        const saved = savedStorageMap[key];
                        const isSaving = savingAttKey === key;

                        return (
                          <div
                            key={key}
                            className="flex items-center justify-between gap-2 rounded-md border border-border bg-background px-3 py-2 text-xs"
                          >
                            <div className="min-w-0">
                              <div className="font-medium text-foreground truncate">
                                {att.name}
                              </div>
                              <div className="text-[11px] text-muted-foreground">
                                {formatBytes(att.size)} • {att.content_type}
                              </div>
                            </div>

                            <div className="flex items-center gap-1 shrink-0">
                              <Button
                                size="sm"
                                variant="outline"
                                className="h-7 px-2 text-[11px] gap-1"
                                onClick={() => onDownloadAttachment(msg.id, att)}
                              >
                                <IconDownload size={13} />
                                <span>Baixar</span>
                              </Button>
                              {saved ? (
                                <button
                                  type="button"
                                  onClick={() => onNavigate?.("/arq/modulos?module=email")}
                                  className="inline-flex items-center gap-1 rounded border border-emerald-500/30 bg-emerald-500/10 px-2 py-1 text-[11px] font-medium text-emerald-700 hover:bg-emerald-500/20"
                                  title="Abrir no Hub Arquivos"
                                >
                                  <IconCheck size={12} />
                                  <span>{saved.code || "Arquivos"}</span>
                                </button>
                              ) : (
                                <Button
                                  size="sm"
                                  variant="secondary"
                                  disabled={isSaving}
                                  className="h-7 px-2 text-[11px] gap-1"
                                  onClick={() => void handleSaveStorage(msg, att)}
                                >
                                  <IconFolderPlus size={13} />
                                  <span>
                                    {isSaving ? "Guardando..." : "Guardar em Arquivos"}
                                  </span>
                                </Button>
                              )}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              )}
            </div>
          );
        })}
        </div>
        )}
      </div>
    </div>
  );
};
