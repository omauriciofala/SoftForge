import React, { useEffect, useState } from "react";
import {
  IconAlertOctagon,
  IconArchive,
  IconArrowBackUp,
  IconArrowForwardUp,
  IconCheck,
  IconChevronDown,
  IconChevronRight,
  IconDownload,
  IconFolderPlus,
  IconLayoutSidebarLeftCollapse,
  IconLayoutSidebarLeftExpand,
  IconMail,
  IconMailOpened,
  IconPaperclip,
  IconShieldCheck,
  IconStar,
  IconStarFilled,
  IconTrash,
  IconUserCheck,
  IconUserPlus,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import type {
  EmailAddressEntry,
  WebmailActionType,
  WebmailAttachmentItem,
  WebmailMessageDetail,
  WebmailSaveAttachmentResult,
  WebmailThreadDetailResponse,
} from "../webmailApi";

export type ComposeIntentMode = "reply" | "reply_all" | "forward";

export interface WebmailReadingPaneProps {
  thread: WebmailThreadDetailResponse | null;
  loading: boolean;
  isListCollapsed?: boolean;
  isSpamFolder?: boolean;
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
  isListCollapsed = false,
  isSpamFolder = false,
  onToggleListCollapsed,
  onReplyAction,
  onMessageAction,
  onDownloadAttachment,
  onSaveAttachmentToStorage,
  onOpenPersonModal,
  onNavigate,
}) => {
  const [expandedMessageId, setExpandedMessageId] = useState<string | null>(null);
  const [savingAttKey, setSavingAttKey] = useState<string | null>(null);
  const [savedStorageMap, setSavedStorageMap] = useState<
    Record<string, WebmailSaveAttachmentResult>
  >({});

  useEffect(() => {
    if (!thread?.messages?.length) {
      setExpandedMessageId(null);
      return;
    }
    const lastId = thread.messages[thread.messages.length - 1].id;
    setExpandedMessageId(lastId);
  }, [thread?.thread_id, thread?.account_id, thread?.messages]);

  if (loading) {
    return (
      <div className="flex-1 flex flex-col items-center justify-center p-8 text-xs text-muted-foreground">
        Carregando mensagens da conversa...
      </div>
    );
  }

  if (!thread || thread.messages.length === 0) {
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
  const latestMessage = thread.messages[thread.messages.length - 1];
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

  const toggleExpand = (id: string) => {
    setExpandedMessageId((prev) => (prev === id ? null : id));
  };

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
      <div className="shrink-0 border-b border-border bg-card px-5 py-3 flex flex-wrap items-center justify-between gap-3">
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
                {thread.subject || "(Sem assunto)"}
              </h2>
              <span className="inline-flex items-center rounded bg-muted px-2 py-0.5 text-[11px] font-medium text-muted-foreground">
                {thread.account_email}
              </span>
            </div>
          </div>
        </div>

        <div className="flex items-center gap-1 flex-wrap shrink-0">
          <Button
            size="sm"
            variant="outline"
            className="h-8 gap-1.5 text-xs"
            onClick={() => onReplyAction("reply", latestMessage)}
          >
            <IconArrowBackUp size={14} />
            <span>Responder</span>
          </Button>
          <Button
            size="sm"
            variant="outline"
            className="h-8 gap-1 text-xs"
            onClick={() => onReplyAction("forward", latestMessage)}
          >
            <IconArrowForwardUp size={14} />
            <span>Encaminhar</span>
          </Button>
          <button
            type="button"
            onClick={() => onMessageAction(anyStarred ? "unstar" : "star", allEmailIds)}
            title={anyStarred ? "Remover estrela" : "Marcar com estrela"}
            className="h-8 w-8 inline-flex items-center justify-center rounded-md border border-border hover:bg-muted text-muted-foreground"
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
            className="h-8 w-8 inline-flex items-center justify-center rounded-md border border-border hover:bg-muted text-muted-foreground"
          >
            {anyUnread ? <IconMailOpened size={15} /> : <IconMail size={15} />}
          </button>
          <button
            type="button"
            onClick={() => onMessageAction("archive", allEmailIds)}
            title="Arquivar conversa"
            className="h-8 w-8 inline-flex items-center justify-center rounded-md border border-border hover:bg-muted text-muted-foreground"
          >
            <IconArchive size={15} />
          </button>
          <button
            type="button"
            onClick={() => onMessageAction("spam", allEmailIds)}
            title="Mover para Spam"
            className="h-8 w-8 inline-flex items-center justify-center rounded-md border border-border hover:bg-muted text-muted-foreground"
          >
            <IconAlertOctagon size={15} />
          </button>
          <button
            type="button"
            onClick={() => onMessageAction("trash", allEmailIds)}
            title="Mover para Lixeira"
            className="h-8 w-8 inline-flex items-center justify-center rounded-md border border-border hover:bg-destructive/10 text-muted-foreground hover:text-destructive"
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

      {/* Lista de mensagens da thread */}
      <div className="flex-1 min-h-0 overflow-y-auto px-5 py-4 flex flex-col gap-3">
        {thread.messages.map((msg) => {
          const isOpen = expandedMessageId === msg.id;
          const visibleAttachments = msg.attachments.filter((att) => !att.is_inline);
          const primaryFrom = msg.from_addresses[0] || {
            name: msg.account_email,
            email: msg.account_email,
          };
          const senderDisplay = primaryFrom.name || primaryFrom.email;

          return (
            <div
              key={msg.id}
              data-testid={`webmail-message-card-${msg.id}`}
              className={cn(
                "rounded-lg border border-border bg-card overflow-hidden shadow-2xs",
                isOpen ? "flex-1 min-h-[420px] flex flex-col" : "shrink-0"
              )}
            >
              <div
                role="button"
                tabIndex={0}
                onClick={() => toggleExpand(msg.id)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    toggleExpand(msg.id);
                  }
                }}
                className="shrink-0 flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 cursor-pointer hover:bg-muted/30 transition-colors"
              >
                <div className="flex items-center gap-2.5 min-w-0">
                  <span className="text-muted-foreground">
                    {isOpen ? <IconChevronDown size={15} /> : <IconChevronRight size={15} />}
                  </span>
                  <div className="min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="text-sm font-semibold text-foreground truncate">
                        {senderDisplay}
                      </span>
                      <span className="text-xs text-muted-foreground truncate">
                        &lt;{primaryFrom.email}&gt;
                      </span>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onOpenPersonModal({
                            personId: msg.sender_person_id,
                            email: primaryFrom.email,
                            name: primaryFrom.name || "",
                          });
                        }}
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
                    </div>
                    {isOpen && (
                      <div className="mt-1 text-[11px] text-muted-foreground space-y-0.5">
                        <div>
                          <span className="font-medium">Para:</span>{" "}
                          {formatAddressList(msg.to_addresses)}
                        </div>
                        {msg.cc_addresses.length > 0 && (
                          <div>
                            <span className="font-medium">Cc:</span>{" "}
                            {formatAddressList(msg.cc_addresses)}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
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

              {isOpen && (
                <div className="flex-1 min-h-0 flex flex-col border-t border-border px-4 py-3 gap-3 bg-background">
                  <iframe
                    title={`Conteúdo do e-mail ${msg.subject || msg.id}`}
                    sandbox="allow-popups allow-popups-to-escape-sandbox"
                    srcDoc={buildEmailSrcDoc(msg.html_body, msg.text_body)}
                    className="w-full flex-1 min-h-[320px] rounded border border-border bg-white"
                  />

                  {visibleAttachments.length > 0 && (
                    <div className="shrink-0 space-y-1.5 pt-2 border-t border-border">
                      <div className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground flex items-center gap-1.5">
                        <IconPaperclip size={13} />
                        <span>Anexos ({visibleAttachments.length})</span>
                      </div>
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                        {visibleAttachments.map((att) => {
                          const key = `${msg.id}:${att.blob_id}`;
                          const saved = savedStorageMap[key];
                          const isSaving = savingAttKey === key;

                          return (
                            <div
                              key={key}
                              className="flex items-center justify-between gap-2 rounded-md border border-border bg-card px-3 py-2 text-xs"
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
                    </div>
                  )}

                  <div className="shrink-0 flex items-center gap-2 pt-1">
                    <Button
                      size="sm"
                      variant="ghost"
                      className="h-7 text-xs gap-1"
                      onClick={() => onReplyAction("reply", msg)}
                    >
                      <IconArrowBackUp size={13} />
                      <span>Responder</span>
                    </Button>
                    {msg.cc_addresses.length > 0 || msg.to_addresses.length > 1 ? (
                      <Button
                        size="sm"
                        variant="ghost"
                        className="h-7 text-xs gap-1"
                        onClick={() => onReplyAction("reply_all", msg)}
                      >
                        <IconArrowBackUp size={13} />
                        <span>Responder a todos</span>
                      </Button>
                    ) : null}
                    <Button
                      size="sm"
                      variant="ghost"
                      className="h-7 text-xs gap-1"
                      onClick={() => onReplyAction("forward", msg)}
                    >
                      <IconArrowForwardUp size={13} />
                      <span>Encaminhar</span>
                    </Button>
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
};
