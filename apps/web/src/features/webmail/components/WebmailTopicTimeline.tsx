import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  IconArrowBackUp,
  IconArrowForwardUp,
  IconCheck,
  IconChevronDown,
  IconChevronUp,
  IconDownload,
  IconFolderPlus,
  IconFolders,
  IconHistory,
  IconMaximize,
  IconPaperclip,
  IconQuote,
  IconSend,
  IconStar,
  IconStarFilled,
  IconTrash,
  IconUpload,
  IconUserCheck,
  IconUserPlus,
  IconUsers,
  IconX,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { StorageFilePickerModal } from "@/features/storage/StorageFilePickerModal";
import { getFileCode, type StoredFileItem } from "@/features/storage/types";
import { cn } from "@/lib/utils";
import {
  computeDefaultTopicReplyTargets,
  extractPlainSnippetForQuote,
  extractTopicParticipants,
  plainReplyToHtml,
  splitEmailFreshAndQuoted,
} from "../utils/emailForumParser";
import {
  type EmailAddressEntry,
  type WebmailAccountSummary,
  type WebmailActionType,
  type WebmailAttachmentItem,
  type WebmailMessageDetail,
  type WebmailPersonalSmtpSummary,
  type WebmailRecipientSuggestion,
  type WebmailSaveAttachmentResult,
  type WebmailSendMode,
  type WebmailSendRequest,
  type WebmailThreadDetailResponse,
  type WebmailUploadedBlob,
  webmailApi,
} from "../webmailApi";
import type { ComposerDraftState } from "./WebmailComposerDock";
import type { ComposeIntentMode } from "./WebmailReadingPane";

export interface WebmailTopicTimelineProps {
  thread: WebmailThreadDetailResponse;
  workspaceId?: string;
  contextScope?: "personal" | "shared";
  personalSmtp?: WebmailPersonalSmtpSummary | null;
  accounts?: WebmailAccountSummary[];
  sharedAccounts?: WebmailAccountSummary[];
  currentUserEmail?: string | null;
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

const BOTTOM_REPLY_KEY = "__bottom__";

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

function getInitials(label: string): string {
  const clean = label.replace(/<.*>/g, "").trim();
  if (!clean) return "?";
  const parts = clean.split(/[\s@._-]+/).filter(Boolean);
  if (parts.length >= 2) {
    return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  }
  return clean.slice(0, 2).toUpperCase();
}

export const WebmailTopicTimeline: React.FC<WebmailTopicTimelineProps> = ({
  thread,
  workspaceId,
  contextScope = "personal",
  personalSmtp,
  accounts = [],
  sharedAccounts = [],
  currentUserEmail,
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
  const messages = thread.messages;
  const latestMessage = messages[messages.length - 1];
  const rootAuthorEmail = (messages[0]?.from_addresses[0]?.email || "").toLowerCase();
  const threadKey = `${thread.account_id}:${thread.thread_id}`;

  const [expandedQuotes, setExpandedQuotes] = useState<Record<string, boolean>>({});
  const [expandedHeaders, setExpandedHeaders] = useState<Record<string, boolean>>({});
  const [savingAttKey, setSavingAttKey] = useState<string | null>(null);
  const [savedStorageMap, setSavedStorageMap] = useState<
    Record<string, WebmailSaveAttachmentResult>
  >({});

  // Compositor inline ancorado ao rodapé de uma mensagem específica ou ao final da stream
  const [activeReplyTarget, setActiveReplyTarget] = useState<string | null>(null);
  const [recipients, setRecipients] = useState<EmailAddressEntry[]>([]);
  const [recipientInput, setRecipientInput] = useState("");
  const [recipientFocused, setRecipientFocused] = useState(false);
  const [suggestions, setSuggestions] = useState<WebmailRecipientSuggestion[]>([]);
  const [replyText, setReplyText] = useState("");
  const [attachments, setAttachments] = useState<WebmailUploadedBlob[]>([]);
  const [storageAttachments, setStorageAttachments] = useState<
    { file_id: string; name: string; code?: string | null }[]
  >([]);
  const [storagePickerOpen, setStoragePickerOpen] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [sending, setSending] = useState(false);

  const replyTextareaRef = useRef<HTMLTextAreaElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const selfEmails = useMemo(
    () =>
      [thread.account_email, personalSmtp?.from_email || "", currentUserEmail || ""].filter(
        Boolean
      ),
    [currentUserEmail, personalSmtp?.from_email, thread.account_email]
  );

  const selfSet = useMemo(
    () => new Set(selfEmails.map((e) => e.trim().toLowerCase())),
    [selfEmails]
  );

  const participants = useMemo(() => extractTopicParticipants(messages), [messages]);

  const parsedByMessageId = useMemo(() => {
    const map: Record<string, ReturnType<typeof splitEmailFreshAndQuoted>> = {};
    for (const msg of messages) {
      map[msg.id] = splitEmailFreshAndQuoted(msg.html_body, msg.text_body);
    }
    return map;
  }, [messages]);

  const replyAnchorMsg = useMemo(() => {
    if (!activeReplyTarget || activeReplyTarget === BOTTOM_REPLY_KEY) {
      return latestMessage;
    }
    return messages.find((m) => m.id === activeReplyTarget) || latestMessage;
  }, [activeReplyTarget, latestMessage, messages]);

  const defaultReplyTargets = useMemo(() => {
    if (!replyAnchorMsg) return null;
    return computeDefaultTopicReplyTargets(replyAnchorMsg, selfEmails);
  }, [replyAnchorMsg, selfEmails]);

  // Reseta estado inline ao trocar de tópico
  useEffect(() => {
    setExpandedQuotes({});
    setExpandedHeaders({});
    setActiveReplyTarget(null);
    setRecipients([]);
    setReplyText("");
    setRecipientInput("");
    setAttachments([]);
    setStorageAttachments([]);
  }, [threadKey]);

  // Autocomplete de destinatários ao digitar no chip input
  useEffect(() => {
    const q = recipientInput.trim();
    if (!workspaceId || !recipientFocused || q.length < 1) {
      setSuggestions([]);
      return;
    }
    let cancelled = false;
    const timer = window.setTimeout(() => {
      webmailApi
        .autocompleteRecipients(workspaceId, q)
        .then((items) => {
          if (!cancelled) setSuggestions(items);
        })
        .catch(() => {
          if (!cancelled) setSuggestions([]);
        });
    }, 180);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [workspaceId, recipientInput, recipientFocused]);

  const isSharedThread = useMemo(() => {
    if (contextScope === "shared") return true;
    return sharedAccounts.some((acc) => acc.id === thread.account_id);
  }, [contextScope, sharedAccounts, thread.account_id]);

  const sendMode: WebmailSendMode = isSharedThread ? "shared_account" : "personal_smtp";

  const isPersonalSmtpReady = Boolean(
    personalSmtp?.is_configured && personalSmtp?.is_enabled
  );
  const isPersonalBlocked =
    sendMode === "personal_smtp" && Boolean(personalSmtp) && !isPersonalSmtpReady;

  const personalSenderEmail = (
    personalSmtp?.from_email ||
    currentUserEmail ||
    thread.account_email
  ).trim();

  const effectiveAccount = useMemo(() => {
    const pool = isSharedThread ? sharedAccounts : accounts;
    return (
      pool.find((a) => a.id === thread.account_id) ||
      accounts.find((a) => a.id === thread.account_id) ||
      null
    );
  }, [accounts, isSharedThread, sharedAccounts, thread.account_id]);

  const addRecipientEntry = (entry: EmailAddressEntry) => {
    const cleanEmail = entry.email.trim().toLowerCase();
    if (!cleanEmail || !cleanEmail.includes("@")) return;
    if (recipients.some((r) => r.email.toLowerCase() === cleanEmail)) {
      setRecipientInput("");
      setSuggestions([]);
      return;
    }
    setRecipients((prev) => [...prev, { email: cleanEmail, name: entry.name || null }]);
    setRecipientInput("");
    setSuggestions([]);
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

  const handleOpenInlineReply = (
    targetKey: string,
    anchorMsg: WebmailMessageDetail,
    includeQuote: boolean
  ) => {
    setActiveReplyTarget(targetKey);
    const computed = computeDefaultTopicReplyTargets(anchorMsg, selfEmails);
    setRecipients(computed.recipients);
    if (includeQuote) {
      const snippet = extractPlainSnippetForQuote(anchorMsg);
      setReplyText((prev) => (prev.trim() ? `${prev.trimEnd()}\n\n${snippet}` : snippet));
    }
    window.setTimeout(() => {
      replyTextareaRef.current?.focus();
    }, 0);
  };

  const handleCancelInlineReply = () => {
    setActiveReplyTarget(null);
    setRecipientInput("");
    setSuggestions([]);
  };

  const handleLocalUpload = async (files: FileList | null) => {
    if (!files || files.length === 0 || !onUploadAttachment) return;
    setUploading(true);
    try {
      const uploaded: WebmailUploadedBlob[] = [];
      for (const file of Array.from(files)) {
        const item = await onUploadAttachment(thread.account_id, file);
        uploaded.push(item);
      }
      setAttachments((prev) => [...prev, ...uploaded]);
    } catch {
      onNotify?.({
        type: "error",
        text: "Não foi possível anexar o arquivo selecionado.",
      });
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const handleSelectStorageFile = async (file: StoredFileItem) => {
    setStoragePickerOpen(false);
    if (!onAttachFromStorage) {
      setStorageAttachments((prev) => [
        ...prev,
        { file_id: file.id, name: file.filename, code: getFileCode(file) },
      ]);
      return;
    }
    setUploading(true);
    try {
      const item = await onAttachFromStorage(thread.account_id, file.id);
      setAttachments((prev) => [...prev, item]);
      onNotify?.({
        type: "success",
        text: `Anexo vinculado de Arquivos (${getFileCode(file)}).`,
      });
    } catch {
      onNotify?.({
        type: "error",
        text: "Não foi possível importar o anexo do módulo Arquivos.",
      });
    } finally {
      setUploading(false);
    }
  };

  const handleExpandToComposer = () => {
    if (!replyAnchorMsg || !defaultReplyTargets) return;
    if (!onExpandDraftToComposer) {
      onReplyAction("reply_all", replyAnchorMsg);
      return;
    }
    const [primary, ...rest] = recipients;
    const fromFirst = replyAnchorMsg.from_addresses[0];
    const typedHtml = plainReplyToHtml(replyText);
    const quotedHtml = `<blockquote><strong>Em ${
      replyAnchorMsg.received_at || replyAnchorMsg.sent_at || ""
    }, ${fromFirst?.name || fromFirst?.email || ""} escreveu:</strong><br/>${
      replyAnchorMsg.html_body || replyAnchorMsg.text_body || ""
    }</blockquote>`;

    onExpandDraftToComposer({
      accountId: thread.account_id,
      sendMode,
      to: primary ? [primary] : [],
      cc: rest,
      bcc: [],
      subject: defaultReplyTargets.replySubject,
      htmlBody: typedHtml ? `${typedHtml}<br/><br/>${quotedHtml}` : `<br/><br/>${quotedHtml}`,
      textBody: replyText,
      inReplyTo: defaultReplyTargets.inReplyTo,
      references: defaultReplyTargets.references,
      attachments,
    });
    setActiveReplyTarget(null);
  };

  const handleInlineSend = async () => {
    if (!replyAnchorMsg || !defaultReplyTargets) return;
    if (!onInlineSendReply) {
      handleExpandToComposer();
      return;
    }
    if (isPersonalBlocked) {
      onNotify?.({
        type: "error",
        text: "Configure e ative seu SMTP Pessoal em /mail/config/smtp antes de enviar.",
      });
      return;
    }
    const finalRecipients =
      recipientInput.trim().includes("@") &&
      !recipients.some((r) => r.email.toLowerCase() === recipientInput.trim().toLowerCase())
        ? [...recipients, { email: recipientInput.trim().toLowerCase(), name: null }]
        : recipients;

    if (finalRecipients.length === 0) {
      onNotify?.({
        type: "error",
        text: "Informe ao menos um destinatário para responder no tópico.",
      });
      return;
    }
    if (!replyText.trim() && attachments.length === 0 && storageAttachments.length === 0) {
      onNotify?.({
        type: "error",
        text: "Escreva uma resposta ou anexe um arquivo antes de enviar.",
      });
      return;
    }

    const [primary, ...rest] = finalRecipients;
    const resolvedFrom =
      sendMode === "personal_smtp"
        ? personalSenderEmail
        : effectiveAccount?.email_address || thread.account_email;

    setSending(true);
    try {
      await onInlineSendReply({
        send_mode: sendMode,
        account_id: thread.account_id,
        from_email: resolvedFrom || undefined,
        to: [primary],
        cc: rest,
        bcc: [],
        subject: defaultReplyTargets.replySubject,
        html_body: plainReplyToHtml(replyText),
        text_body: replyText.trim(),
        in_reply_to: defaultReplyTargets.inReplyTo,
        references: defaultReplyTargets.references,
        attachments,
        storage_file_ids: storageAttachments.map((s) => s.file_id),
        append_signature: true,
      });
      setReplyText("");
      setRecipientInput("");
      setAttachments([]);
      setStorageAttachments([]);
      setActiveReplyTarget(null);
    } catch {
      onNotify?.({
        type: "error",
        text: "Não foi possível enviar a resposta no tópico.",
      });
    } finally {
      setSending(false);
    }
  };

  const hasMultipleDefaultTargets = (defaultReplyTargets?.recipients.length || 0) > 1;
  const isSingleOnlyMode =
    hasMultipleDefaultTargets &&
    recipients.length === 1 &&
    defaultReplyTargets?.primaryRecipient &&
    recipients[0].email.toLowerCase() ===
      defaultReplyTargets.primaryRecipient.email.toLowerCase();

  const renderInlineReplyComposer = (anchorMsg: WebmailMessageDetail, anchorIndex: number) => {
    const anchorFrom = anchorMsg.from_addresses[0];
    const anchorAuthor = anchorFrom?.name || anchorFrom?.email || anchorMsg.account_email;

    return (
      <div
        data-testid="webmail-inline-reply-box"
        data-reply-anchor-id={anchorMsg.id}
        className="mt-3 w-full max-w-none rounded-lg border border-primary/30 bg-card p-3.5 shadow-xs space-y-2.5"
      >
        {/* Linha de destinatários editáveis + alternador Todos/Remetente + Expandir + Cancelar */}
        <div className="relative flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-1 flex-wrap items-center gap-1 min-w-0 text-xs">
            <span className="text-[11px] font-semibold text-muted-foreground shrink-0">
              Respondendo a #{anchorIndex + 1} ({anchorAuthor}):
            </span>
            {recipients.map((entry) => (
              <span
                key={entry.email}
                data-testid={`webmail-inline-recipient-chip-${entry.email}`}
                className="inline-flex items-center gap-1 rounded bg-muted px-2 py-0.5 text-[11px] font-medium text-foreground"
              >
                <span className="truncate max-w-[200px]">
                  {entry.name ? `${entry.name} <${entry.email}>` : entry.email}
                </span>
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  onClick={() =>
                    setRecipients((prev) =>
                      prev.filter((r) => r.email !== entry.email)
                    )
                  }
                  className="h-4 w-4 p-0 text-muted-foreground hover:text-destructive hover:bg-transparent"
                  aria-label={`Remover ${entry.email}`}
                >
                  <IconX size={11} />
                </Button>
              </span>
            ))}
            <input
              type="text"
              data-testid="webmail-inline-recipient-input"
              value={recipientInput}
              onFocus={() => setRecipientFocused(true)}
              onBlur={() => {
                window.setTimeout(() => {
                  setRecipientFocused(false);
                  if (recipientInput.trim().includes("@")) {
                    addRecipientEntry({ email: recipientInput.trim() });
                  }
                }, 150);
              }}
              onChange={(e) => setRecipientInput(e.target.value)}
              onKeyDown={(e) => {
                if (
                  (e.key === "Enter" || e.key === "," || e.key === ";") &&
                  recipientInput.trim()
                ) {
                  e.preventDefault();
                  addRecipientEntry({
                    email: recipientInput.replace(/[,;]/g, "").trim(),
                  });
                } else if (
                  e.key === "Backspace" &&
                  !recipientInput &&
                  recipients.length > 0
                ) {
                  setRecipients((prev) => prev.slice(0, -1));
                }
              }}
              placeholder={
                recipients.length === 0 ? "Digite um e-mail..." : "+ destinatário"
              }
              className="flex-1 min-w-[120px] bg-transparent py-0.5 text-xs text-foreground outline-none placeholder:text-muted-foreground"
            />

            {hasMultipleDefaultTargets && defaultReplyTargets?.primaryRecipient && (
              <Button
                type="button"
                size="sm"
                variant="outline"
                data-testid="webmail-inline-reply-scope-btn"
                onClick={() => {
                  if (isSingleOnlyMode) {
                    setRecipients(defaultReplyTargets.recipients);
                  } else if (defaultReplyTargets.primaryRecipient) {
                    setRecipients([defaultReplyTargets.primaryRecipient]);
                  }
                }}
                className="h-6 px-1.5 py-0 text-[10px] font-medium text-muted-foreground hover:text-foreground shrink-0"
              >
                {isSingleOnlyMode
                  ? `Todos (${defaultReplyTargets.recipients.length})`
                  : "Só remetente"}
              </Button>
            )}
          </div>

          <div className="flex items-center gap-1 shrink-0">
            <Button
              type="button"
              size="sm"
              variant="outline"
              data-testid="webmail-inline-expand-btn"
              onClick={handleExpandToComposer}
              className="h-7 gap-1 px-2 text-[11px] font-medium text-muted-foreground hover:text-foreground"
              title="Abrir rascunho no editor completo"
            >
              <IconMaximize size={12} />
              <span>Expandir editor</span>
            </Button>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              data-testid="webmail-inline-cancel-btn"
              onClick={handleCancelInlineReply}
              className="h-7 w-7 p-0 text-muted-foreground hover:text-foreground"
              title="Fechar resposta"
              aria-label="Fechar resposta"
            >
              <IconX size={14} />
            </Button>
          </div>

          {recipientFocused && suggestions.length > 0 && (
            <div className="absolute left-0 right-0 top-full z-40 mt-1 max-h-44 overflow-y-auto rounded-md border border-border bg-card shadow-lg py-1">
              {suggestions.map((sug) => (
                <Button
                  key={`${sug.source}:${sug.email}`}
                  type="button"
                  size="sm"
                  variant="ghost"
                  onMouseDown={(e) => {
                    e.preventDefault();
                    addRecipientEntry({ email: sug.email, name: sug.name });
                  }}
                  className="h-auto w-full justify-between gap-2 rounded-none px-3 py-1.5 text-left text-xs font-normal"
                >
                  <div className="min-w-0">
                    <div className="font-medium text-foreground truncate">{sug.name}</div>
                    <div className="text-[11px] text-muted-foreground truncate">
                      {sug.email}
                    </div>
                  </div>
                  <span className="shrink-0 rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
                    {sug.source === "pessoas" ? "Pessoa" : "Equipe"}
                  </span>
                </Button>
              ))}
            </div>
          )}
        </div>

        {/* Alerta ADR-0013 quando SMTP Pessoal não está ativo */}
        {isPersonalBlocked && (
          <div
            role="alert"
            data-testid="webmail-inline-smtp-alert"
            className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-amber-500/30 bg-amber-500/10 px-3 py-1.5 text-xs text-amber-900 dark:text-amber-200"
          >
            <span>
              Configure e ative seu SMTP Pessoal para enviar respostas como{" "}
              <strong className="font-mono">{personalSenderEmail}</strong>.
            </span>
            {onOpenSmtpConfig && (
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={onOpenSmtpConfig}
                className="h-7 px-2.5 text-[11px] shrink-0"
              >
                Configurar SMTP
              </Button>
            )}
          </div>
        )}

        {/* Campo de texto da resposta (100% horizontal) */}
        <textarea
          ref={replyTextareaRef}
          data-testid="webmail-inline-reply-input"
          rows={3}
          value={replyText}
          onChange={(e) => setReplyText(e.target.value)}
          onKeyDown={(e) => {
            if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
              e.preventDefault();
              void handleInlineSend();
            } else if (e.key === "Escape") {
              e.preventDefault();
              handleCancelInlineReply();
            }
          }}
          placeholder="Escreva sua resposta... (Ctrl+Enter para enviar)"
          className="w-full resize-y min-h-[78px] max-h-56 rounded-lg border border-input bg-background px-3 py-2 text-sm text-foreground placeholder:text-muted-foreground focus:outline-none focus:border-primary"
        />

        {/* Chips de anexos prontos na resposta */}
        {(attachments.length > 0 || storageAttachments.length > 0) && (
          <div className="flex flex-wrap gap-1.5">
            {attachments.map((att, idx) => (
              <span
                key={`${att.blob_id}-${idx}`}
                className="inline-flex items-center gap-1.5 rounded border border-border bg-muted/50 px-2 py-0.5 text-[11px] text-foreground"
              >
                <IconPaperclip size={12} className="text-muted-foreground" />
                <span className="max-w-[180px] truncate font-medium">{att.name}</span>
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  onClick={() =>
                    setAttachments((prev) => prev.filter((_, i) => i !== idx))
                  }
                  className="h-4 w-4 p-0 text-muted-foreground hover:text-destructive hover:bg-transparent"
                  title="Remover anexo"
                >
                  <IconTrash size={12} />
                </Button>
              </span>
            ))}
            {storageAttachments.map((sAtt, idx) => (
              <span
                key={`${sAtt.file_id}-${idx}`}
                className="inline-flex items-center gap-1.5 rounded border border-border bg-muted/50 px-2 py-0.5 text-[11px] text-foreground"
              >
                <IconPaperclip size={12} className="text-muted-foreground" />
                <span className="max-w-[180px] truncate font-medium">
                  {sAtt.code ? `${sAtt.code} — ${sAtt.name}` : sAtt.name}
                </span>
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  onClick={() =>
                    setStorageAttachments((prev) => prev.filter((_, i) => i !== idx))
                  }
                  className="h-4 w-4 p-0 text-muted-foreground hover:text-destructive hover:bg-transparent"
                  title="Remover anexo"
                >
                  <IconTrash size={12} />
                </Button>
              </span>
            ))}
          </div>
        )}

        {/* Rodapé de ações do compositor inline */}
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1">
            {onUploadAttachment && (
              <Button
                type="button"
                size="sm"
                variant="ghost"
                disabled={uploading || sending}
                onClick={() => fileInputRef.current?.click()}
                className="h-8 gap-1 text-xs"
                title="Anexar arquivo do computador"
              >
                <IconUpload size={14} />
                <span>{uploading ? "Enviando..." : "Anexar"}</span>
              </Button>
            )}
            {workspaceId && onAttachFromStorage && (
              <Button
                type="button"
                size="sm"
                variant="ghost"
                disabled={uploading || sending}
                onClick={() => setStoragePickerOpen(true)}
                className="h-8 gap-1 text-xs"
                title="Anexar documento existente do módulo Arquivos"
              >
                <IconFolders size={14} />
                <span>Arquivos</span>
              </Button>
            )}
            <span className="hidden sm:inline text-[11px] text-muted-foreground ml-1">
              {sendMode === "shared_account"
                ? `Via ${effectiveAccount?.email_address || thread.account_email}`
                : `Via ${personalSenderEmail}`}
            </span>
          </div>

          <div className="flex items-center gap-1.5">
            <Button
              type="button"
              size="sm"
              variant="ghost"
              disabled={sending}
              onClick={handleCancelInlineReply}
              className="h-8 text-xs text-muted-foreground"
            >
              Cancelar
            </Button>
            <Button
              type="button"
              size="sm"
              data-testid="webmail-inline-send-btn"
              disabled={
                sending ||
                uploading ||
                isPersonalBlocked ||
                recipients.length === 0 ||
                (!replyText.trim() &&
                  attachments.length === 0 &&
                  storageAttachments.length === 0)
              }
              onClick={() => void handleInlineSend()}
              className="h-8 gap-1.5 text-xs"
            >
              <IconSend size={14} />
              <span>{sending ? "Enviando..." : "Enviar resposta"}</span>
            </Button>
          </div>
        </div>
      </div>
    );
  };

  return (
    <div className="flex-1 min-h-0 flex flex-col overflow-hidden w-full max-w-none bg-background">
      <input
        ref={fileInputRef}
        type="file"
        multiple
        className="hidden"
        onChange={(e) => void handleLocalUpload(e.target.files)}
      />

      {/* Stream contínua estilo Flarum ocupando 100% na horizontal */}
      <div
        data-testid="webmail-topic-timeline"
        className="flex-1 min-h-0 overflow-y-auto w-full max-w-none"
      >
        {/* Faixa resumo de participantes do tópico (100% horizontal) */}
        <div
          data-testid="webmail-topic-participants"
          className="w-full max-w-none border-b border-border bg-muted/20 px-4 md:px-6 py-2 flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground"
        >
          <div className="flex items-center gap-2 flex-wrap min-w-0">
            <span className="inline-flex items-center gap-1.5 font-medium text-foreground">
              <IconUsers size={14} stroke={1.75} className="text-primary" />
              <span>
                {participants.length}{" "}
                {participants.length === 1 ? "participante" : "participantes"}
              </span>
            </span>
            <span className="text-border">•</span>
            <div className="flex items-center gap-1.5 flex-wrap">
              {participants.slice(0, 8).map((p) => (
                <span
                  key={p.email.toLowerCase()}
                  title={p.name ? `${p.name} <${p.email}>` : p.email}
                  className="inline-flex items-center rounded bg-background border border-border/70 px-1.5 py-0.5 text-[11px] text-foreground/90"
                >
                  <span className="truncate max-w-[160px]">{p.name || p.email}</span>
                </span>
              ))}
              {participants.length > 8 && (
                <span className="text-[11px] text-muted-foreground">
                  +{participants.length - 8}
                </span>
              )}
            </div>
          </div>
          <span className="text-[11px] shrink-0">
            {messages.length} {messages.length === 1 ? "post" : "posts"}
          </span>
        </div>

        {/* Stream flat de posts (divide-y divide-border, 100% horizontal) */}
        <div className="w-full max-w-none divide-y divide-border">
          {messages.map((msg, index) => {
            const isRootPost = index === 0;
            const visibleAttachments = msg.attachments.filter((att) => !att.is_inline);
            const primaryFrom = msg.from_addresses[0] || {
              name: msg.account_email,
              email: msg.account_email,
            };
            const senderDisplay = primaryFrom.name || primaryFrom.email;
            const senderEmailLower = (primaryFrom.email || "").toLowerCase();
            const isTopicStarter =
              isRootPost || (Boolean(rootAuthorEmail) && senderEmailLower === rootAuthorEmail);
            const isSelfSender = selfSet.has(senderEmailLower);
            const parsed = parsedByMessageId[msg.id] || {
              freshHtml: "",
              quotedHtml: "",
              hasQuoted: false,
            };
            const isQuoteOpen = Boolean(expandedQuotes[msg.id]);
            const isHeaderOpen = Boolean(expandedHeaders[msg.id]);
            const isReplyingHere = activeReplyTarget === msg.id;

            return (
              <article
                key={msg.id}
                data-testid={`webmail-message-card-${msg.id}`}
                data-forum-role={isRootPost ? "root-post" : "reply-post"}
                className={cn(
                  "w-full max-w-none px-4 md:px-6 py-5 transition-colors",
                  isRootPost && "bg-primary/[0.02]"
                )}
              >
                <div className="flex items-start gap-3.5 md:gap-4 w-full">
                  {/* Coluna esquerda: Avatar circular estilo Flarum */}
                  <div
                    aria-hidden="true"
                    className={cn(
                      "h-10 w-10 max-md:h-8 max-md:w-8 shrink-0 rounded-full flex items-center justify-center text-xs font-bold select-none mt-0.5",
                      isTopicStarter
                        ? "bg-primary text-primary-foreground ring-2 ring-primary/20"
                        : "bg-muted text-foreground border border-border"
                    )}
                  >
                    {getInitials(senderDisplay)}
                  </div>

                  {/* Coluna direita: 100% horizontal (.Post-header / .Post-body / .Post-footer) */}
                  <div className="flex-1 min-w-0 w-full">
                    {/* .Post-header */}
                    <header className="flex flex-wrap items-center justify-between gap-2 w-full">
                      <div className="flex items-center gap-2 flex-wrap min-w-0">
                        <span className="text-sm font-semibold text-foreground truncate">
                          {senderDisplay}
                        </span>
                        <span className="text-xs text-muted-foreground truncate">
                          &lt;{primaryFrom.email}&gt;
                        </span>
                        {isRootPost && (
                          <span className="rounded bg-primary/10 px-1.5 py-0.5 text-[10px] font-semibold text-primary">
                            Autor do tópico
                          </span>
                        )}
                        {!isRootPost && isSelfSender && (
                          <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] font-medium text-muted-foreground">
                            Você
                          </span>
                        )}

                        <Button
                          type="button"
                          size="sm"
                          variant="ghost"
                          onClick={() =>
                            onOpenPersonModal({
                              personId: msg.sender_person_id,
                              email: primaryFrom.email,
                              name: primaryFrom.name || "",
                            })
                          }
                          className={cn(
                            "h-auto inline-flex items-center gap-1 rounded px-2 py-0.5 text-[11px] font-medium border transition-colors",
                            msg.sender_person_id
                              ? "border-primary/30 bg-primary/10 text-primary hover:bg-primary/20"
                              : "border-border bg-background text-muted-foreground hover:text-foreground"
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
                        </Button>

                        {msg.sender_person_id && onNavigate && (
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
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
                            className="h-6 w-6 p-0 border-border/70 text-muted-foreground hover:text-primary"
                          >
                            <IconHistory size={13} />
                          </Button>
                        )}
                      </div>

                      <div className="flex items-center gap-1.5 text-xs text-muted-foreground shrink-0">
                        <time className="text-[11px]">
                          {formatDateTime(msg.received_at || msg.sent_at)}
                        </time>
                        <span className="text-[11px] font-mono text-muted-foreground/75">
                          #{index + 1}
                        </span>
                        <Button
                          type="button"
                          size="sm"
                          variant="ghost"
                          aria-expanded={isHeaderOpen}
                          title={isHeaderOpen ? "Ocultar destinatários" : "Ver destinatários"}
                          aria-label={
                            isHeaderOpen ? "Ocultar destinatários" : "Ver destinatários"
                          }
                          onClick={() =>
                            setExpandedHeaders((prev) => ({
                              ...prev,
                              [msg.id]: !prev[msg.id],
                            }))
                          }
                          className="h-6 w-6 p-0 text-muted-foreground hover:text-foreground"
                        >
                          {isHeaderOpen ? (
                            <IconChevronUp size={13} />
                          ) : (
                            <IconChevronDown size={13} />
                          )}
                        </Button>
                      </div>
                    </header>

                    {/* Detalhes expansíveis de Para / Cc */}
                    {isHeaderOpen && (
                      <div className="mt-2 rounded-md border border-border/60 bg-muted/20 px-3 py-1.5 text-[11px] text-muted-foreground space-y-0.5 w-full">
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
                      </div>
                    )}

                    {/* .Post-body (100% horizontal, altura fluida) */}
                    <div className="mt-2.5 w-full max-w-none space-y-2.5">
                      <div
                        data-testid={`webmail-post-body-${msg.id}`}
                        className="w-full max-w-none text-sm leading-relaxed text-foreground break-words [&_a]:text-primary [&_a]:underline [&_blockquote]:border-l-2 [&_blockquote]:border-border [&_blockquote]:my-2 [&_blockquote]:pl-3 [&_blockquote]:text-muted-foreground [&_img]:max-w-full [&_img]:h-auto [&_ol]:list-decimal [&_ol]:pl-5 [&_p]:my-1.5 [&_pre]:overflow-x-auto [&_pre]:whitespace-pre-wrap [&_table]:max-w-full [&_ul]:list-disc [&_ul]:pl-5"
                        dangerouslySetInnerHTML={{ __html: parsed.freshHtml }}
                      />

                      {parsed.hasQuoted && (
                        <div className="pt-0.5">
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            data-testid={`webmail-quote-toggle-${msg.id}`}
                            aria-expanded={isQuoteOpen}
                            onClick={() =>
                              setExpandedQuotes((prev) => ({
                                ...prev,
                                [msg.id]: !prev[msg.id],
                              }))
                            }
                            className="h-auto gap-1.5 bg-muted/40 px-2.5 py-1 text-[11px] font-medium text-muted-foreground hover:bg-muted hover:text-foreground"
                          >
                            <span aria-hidden="true" className="font-bold tracking-widest">
                              ···
                            </span>
                            <span>
                              {isQuoteOpen ? "Ocultar trecho citado" : "Mostrar trecho citado"}
                            </span>
                          </Button>

                          {isQuoteOpen && (
                            <div
                              data-testid={`webmail-quoted-block-${msg.id}`}
                              className="mt-2 w-full rounded-md border border-border/70 bg-muted/25 px-3 py-2.5 text-xs leading-relaxed text-muted-foreground break-words [&_a]:text-primary [&_a]:underline [&_blockquote]:border-l-2 [&_blockquote]:border-border [&_blockquote]:pl-3 [&_img]:max-w-full [&_img]:h-auto"
                              dangerouslySetInnerHTML={{ __html: parsed.quotedHtml }}
                            />
                          )}
                        </div>
                      )}
                    </div>

                    {/* Anexos não-inline diretamente visíveis */}
                    {visibleAttachments.length > 0 && (
                      <div
                        data-testid={`webmail-post-attachments-${msg.id}`}
                        className="mt-3 flex flex-wrap gap-2 w-full"
                      >
                        {visibleAttachments.map((att) => {
                          const key = `${msg.id}:${att.blob_id}`;
                          const saved = savedStorageMap[key];
                          const isSaving = savingAttKey === key;

                          return (
                            <div
                              key={key}
                              className="flex flex-wrap items-center justify-between gap-2.5 rounded-md border border-border bg-card px-3 py-2 text-xs max-w-full"
                            >
                              <div className="flex items-center gap-2 min-w-0">
                                <IconPaperclip
                                  size={14}
                                  className="shrink-0 text-muted-foreground"
                                />
                                <div className="min-w-0">
                                  <div className="font-medium text-foreground truncate max-w-[240px]">
                                    {att.name}
                                  </div>
                                  <div className="text-[11px] text-muted-foreground">
                                    {formatBytes(att.size)}
                                  </div>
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
                                  <Button
                                    type="button"
                                    size="sm"
                                    variant="ghost"
                                    onClick={() => onNavigate?.("/arq/modulos?module=email")}
                                    className="h-7 gap-1 border border-emerald-500/30 bg-emerald-500/10 px-2 text-[11px] font-medium text-emerald-700 hover:bg-emerald-500/20"
                                    title="Abrir no Hub Arquivos"
                                  >
                                    <IconCheck size={12} />
                                    <span>{saved.code || "Arquivos"}</span>
                                  </Button>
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

                    {/* .Post-footer (Rodapé de cada mensagem — ações estilo Flarum) */}
                    <footer
                      data-testid={`webmail-post-footer-${msg.id}`}
                      className="mt-3 pt-1 flex flex-wrap items-center justify-end gap-1 w-full"
                    >
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        onClick={() =>
                          onMessageAction(msg.is_starred ? "unstar" : "star", [msg.id])
                        }
                        title={msg.is_starred ? "Remover estrela" : "Marcar com estrela"}
                        aria-label={msg.is_starred ? "Remover estrela" : "Marcar com estrela"}
                        className="h-7 px-2 gap-1 text-xs text-muted-foreground hover:text-foreground"
                      >
                        {msg.is_starred ? (
                          <IconStarFilled size={14} className="text-amber-500" />
                        ) : (
                          <IconStar size={14} />
                        )}
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        onClick={() => onReplyAction("forward", msg)}
                        title="Encaminhar esta mensagem"
                        aria-label="Encaminhar esta mensagem"
                        className="h-7 px-2 gap-1 text-xs font-medium text-muted-foreground hover:text-foreground"
                      >
                        <IconArrowForwardUp size={14} />
                        <span>Encaminhar</span>
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        data-testid={`webmail-post-quote-${msg.id}`}
                        onClick={() => handleOpenInlineReply(msg.id, msg, true)}
                        title="Citar esta mensagem na resposta"
                        aria-label="Citar esta mensagem na resposta"
                        className="h-7 px-2 gap-1 text-xs font-medium text-muted-foreground hover:text-foreground"
                      >
                        <IconQuote size={14} />
                        <span>Citar</span>
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        data-testid={`webmail-post-reply-${msg.id}`}
                        onClick={() => handleOpenInlineReply(msg.id, msg, false)}
                        title="Responder a esta mensagem"
                        aria-label="Responder a esta mensagem"
                        className={cn(
                          "h-7 px-2.5 gap-1 text-xs font-medium",
                          isReplyingHere
                            ? "bg-primary/10 text-primary hover:bg-primary/15"
                            : "text-muted-foreground hover:text-primary"
                        )}
                      >
                        <IconArrowBackUp size={14} />
                        <span>Responder</span>
                      </Button>
                    </footer>

                    {/* Compositor inline aberto no rodapé desta própria mensagem */}
                    {isReplyingHere && renderInlineReplyComposer(msg, index)}
                  </div>
                </div>
              </article>
            );
          })}

          {/* Placeholder estilo Flarum ao final da stream ("Escreva uma resposta...") */}
          {latestMessage && (
            <div
              data-testid="webmail-reply-placeholder"
              className="w-full max-w-none px-4 md:px-6 py-4 max-md:pb-safe"
            >
              <div className="flex items-start gap-3.5 md:gap-4 w-full">
                <div
                  aria-hidden="true"
                  className="h-10 w-10 max-md:h-8 max-md:w-8 shrink-0 rounded-full bg-muted border border-border text-muted-foreground flex items-center justify-center text-xs font-bold select-none mt-0.5"
                >
                  {getInitials(personalSenderEmail)}
                </div>
                <div className="flex-1 min-w-0 w-full">
                  {activeReplyTarget === BOTTOM_REPLY_KEY ? (
                    renderInlineReplyComposer(latestMessage, messages.length - 1)
                  ) : (
                    <Button
                      type="button"
                      variant="outline"
                      data-testid="webmail-reply-placeholder-btn"
                      onClick={() =>
                        handleOpenInlineReply(BOTTOM_REPLY_KEY, latestMessage, false)
                      }
                      className="w-full justify-start h-10 px-3.5 text-sm font-normal text-muted-foreground hover:text-foreground hover:border-primary/40 bg-card/60"
                    >
                      Escreva uma resposta...
                    </Button>
                  )}
                </div>
              </div>
            </div>
          )}
        </div>
      </div>

      {workspaceId && (
        <StorageFilePickerModal
          open={storagePickerOpen}
          workspaceId={workspaceId}
          onClose={() => setStoragePickerOpen(false)}
          onSelectFile={(file) => void handleSelectStorageFile(file)}
        />
      )}
    </div>
  );
};
