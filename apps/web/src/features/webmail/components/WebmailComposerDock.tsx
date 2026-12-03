import React, { useEffect, useRef, useState } from "react";
import {
  IconCheck,
  IconFilePencil,
  IconFolders,
  IconMaximize,
  IconMinimize,
  IconMinus,
  IconPaperclip,
  IconSend,
  IconTrash,
  IconUpload,
  IconX,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import { StorageFilePickerModal } from "@/features/storage/StorageFilePickerModal";
import { getFileCode, type StoredFileItem } from "@/features/storage/types";
import { cn } from "@/lib/utils";
import {
  type EmailAddressEntry,
  type WebmailAccountSummary,
  type WebmailPersonalSmtpSummary,
  type WebmailRecipientSuggestion,
  type WebmailSendMode,
  type WebmailUploadedBlob,
  webmailApi,
} from "../webmailApi";
import { useAuth } from "@/features/auth/AuthContext";
import { WebmailRichTextEditor } from "./WebmailRichTextEditor";

export interface ComposerDraftState {
  accountId: string;
  sendMode?: WebmailSendMode;
  draftEmailId?: string | null;
  to: EmailAddressEntry[];
  cc: EmailAddressEntry[];
  bcc: EmailAddressEntry[];
  subject: string;
  htmlBody: string;
  textBody: string;
  inReplyTo: string[];
  references: string[];
  attachments: WebmailUploadedBlob[];
}

export interface WebmailComposerDockProps {
  open: boolean;
  workspaceId: string;
  accounts: WebmailAccountSummary[];
  sharedAccounts?: WebmailAccountSummary[];
  contextScope?: "personal" | "shared";
  personalSmtp?: WebmailPersonalSmtpSummary | null;
  initialDraft: ComposerDraftState | null;
  onClose: () => void;
  onOpenSmtpConfig?: () => void;
  onSent: () => void;
  onDraftSaved: () => void;
  onNotify: (feedback: { type: "success" | "error"; text: string }) => void;
}

interface RecipientFieldProps {
  label: string;
  workspaceId: string;
  values: EmailAddressEntry[];
  onChange: (next: EmailAddressEntry[]) => void;
  placeholder: string;
}

const RecipientChipField: React.FC<RecipientFieldProps> = ({
  label,
  workspaceId,
  values,
  onChange,
  placeholder,
}) => {
  const [inputValue, setInputValue] = useState("");
  const [suggestions, setSuggestions] = useState<WebmailRecipientSuggestion[]>([]);
  const [focused, setFocused] = useState(false);

  useEffect(() => {
    const q = inputValue.trim();
    if (!focused || q.length < 1) {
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
  }, [workspaceId, inputValue, focused]);

  const addEntry = (entry: EmailAddressEntry) => {
    const cleanEmail = entry.email.trim().toLowerCase();
    if (!cleanEmail || !cleanEmail.includes("@")) return;
    if (values.some((v) => v.email.toLowerCase() === cleanEmail)) {
      setInputValue("");
      setSuggestions([]);
      return;
    }
    onChange([...values, { email: cleanEmail, name: entry.name || null }]);
    setInputValue("");
    setSuggestions([]);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if ((e.key === "Enter" || e.key === "," || e.key === ";") && inputValue.trim()) {
      e.preventDefault();
      addEntry({ email: inputValue.replace(/[,;]/g, "").trim() });
    } else if (e.key === "Backspace" && !inputValue && values.length > 0) {
      onChange(values.slice(0, -1));
    }
  };

  return (
    <div className="relative flex items-start gap-2 border-b border-border/70 px-3 py-1.5 text-xs">
      <span className="mt-1 w-9 shrink-0 font-semibold text-muted-foreground">{label}</span>
      <div className="flex flex-1 flex-wrap items-center gap-1 min-w-0">
        {values.map((entry) => (
          <span
            key={entry.email}
            className="inline-flex items-center gap-1 rounded bg-muted px-2 py-0.5 text-[11px] font-medium text-foreground"
          >
            <span className="truncate max-w-[200px]">
              {entry.name ? `${entry.name} <${entry.email}>` : entry.email}
            </span>
            <button
              type="button"
              onClick={() => onChange(values.filter((v) => v.email !== entry.email))}
              className="text-muted-foreground hover:text-destructive"
              aria-label={`Remover ${entry.email}`}
            >
              <IconX size={12} />
            </button>
          </span>
        ))}
        <input
          type="text"
          value={inputValue}
          placeholder={values.length === 0 ? placeholder : ""}
          onFocus={() => setFocused(true)}
          onBlur={() => {
            window.setTimeout(() => {
              setFocused(false);
              if (inputValue.trim().includes("@")) {
                addEntry({ email: inputValue.trim() });
              }
            }, 150);
          }}
          onChange={(e) => setInputValue(e.target.value)}
          onKeyDown={handleKeyDown}
          className="flex-1 min-w-[140px] bg-transparent py-0.5 text-xs max-md:text-base text-foreground outline-none placeholder:text-muted-foreground"
        />
      </div>

      {focused && suggestions.length > 0 && (
        <div className="absolute left-12 right-3 top-full z-50 mt-0.5 max-h-48 overflow-y-auto rounded-md border border-border bg-card shadow-lg py-1">
          {suggestions.map((sug) => (
            <button
              key={`${sug.source}:${sug.email}`}
              type="button"
              onMouseDown={(e) => {
                e.preventDefault();
                addEntry({ email: sug.email, name: sug.name });
              }}
              className="flex w-full items-center justify-between gap-2 px-3 py-1.5 text-left text-xs hover:bg-muted"
            >
              <div className="min-w-0">
                <div className="font-medium text-foreground truncate">{sug.name}</div>
                <div className="text-[11px] text-muted-foreground truncate">{sug.email}</div>
              </div>
              <span className="shrink-0 rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
                {sug.source === "pessoas" ? "Pessoa" : "Equipe"}
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
};

export const WebmailComposerDock: React.FC<WebmailComposerDockProps> = ({
  open,
  workspaceId,
  accounts,
  sharedAccounts = [],
  contextScope = "personal",
  personalSmtp,
  initialDraft,
  onClose,
  onOpenSmtpConfig,
  onSent,
  onDraftSaved,
  onNotify,
}) => {
  const { user } = useAuth();
  const effectiveSharedAccounts = (
    sharedAccounts.length > 0
      ? sharedAccounts
      : accounts.filter((a) => a.account_type === "shared")
  ).filter((a) => a.is_active && a.can_send);
  const sendableAccounts = accounts.filter((a) => a.is_active && a.can_send);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [minimized, setMinimized] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [showCcBcc, setShowCcBcc] = useState(false);
  const [storagePickerOpen, setStoragePickerOpen] = useState(false);

  const [sendMode, setSendMode] = useState<WebmailSendMode>("personal_smtp");
  const [accountId, setAccountId] = useState("");
  const [draftEmailId, setDraftEmailId] = useState<string | null>(null);
  const [to, setTo] = useState<EmailAddressEntry[]>([]);
  const [cc, setCc] = useState<EmailAddressEntry[]>([]);
  const [bcc, setBcc] = useState<EmailAddressEntry[]>([]);
  const [subject, setSubject] = useState("");
  const [htmlBody, setHtmlBody] = useState("");
  const [textBody, setTextBody] = useState("");
  const [inReplyTo, setInReplyTo] = useState<string[]>([]);
  const [references, setReferences] = useState<string[]>([]);
  const [attachments, setAttachments] = useState<WebmailUploadedBlob[]>([]);
  const [storageAttachments, setStorageAttachments] = useState<
    { file_id: string; name: string; code?: string | null }[]
  >([]);
  const [appendSignature, setAppendSignature] = useState(true);

  const [uploading, setUploading] = useState(false);
  const [savingDraft, setSavingDraft] = useState(false);
  const [sending, setSending] = useState(false);

  useEffect(() => {
    if (!open || !initialDraft) return;
    setMinimized(false);
    const initialIsShared =
      initialDraft.sendMode === "shared_account" ||
      (contextScope === "shared" &&
        effectiveSharedAccounts.some((a) => a.id === initialDraft.accountId));
    setSendMode(initialIsShared ? "shared_account" : "personal_smtp");
    setAccountId(
      initialDraft.accountId ||
        (initialIsShared
          ? effectiveSharedAccounts[0]?.id
          : sendableAccounts[0]?.id || accounts[0]?.id) ||
        ""
    );
    setDraftEmailId(initialDraft.draftEmailId || null);
    setTo(initialDraft.to || []);
    setCc(initialDraft.cc || []);
    setBcc(initialDraft.bcc || []);
    setShowCcBcc((initialDraft.cc?.length || 0) > 0 || (initialDraft.bcc?.length || 0) > 0);
    setSubject(initialDraft.subject || "");
    setHtmlBody(initialDraft.htmlBody || "");
    setTextBody(initialDraft.textBody || "");
    setInReplyTo(initialDraft.inReplyTo || []);
    setReferences(initialDraft.references || []);
    setAttachments(initialDraft.attachments || []);
    setStorageAttachments([]);
    setAppendSignature(true);
  }, [open, initialDraft]);

  if (!open) return null;

  const activeAccount =
    sendMode === "shared_account"
      ? effectiveSharedAccounts.find((a) => a.id === accountId) || effectiveSharedAccounts[0]
      : sendableAccounts.find((a) => a.id === accountId) || sendableAccounts[0] || accounts[0];

  const isPersonalSmtpReady = Boolean(
    personalSmtp?.is_configured && personalSmtp?.is_enabled
  );
  const isPersonalBlocked = sendMode === "personal_smtp" && !isPersonalSmtpReady;
  const personalSenderEmail = (personalSmtp?.from_email || user?.email || "").trim();
  const personalSenderName = personalSmtp?.from_name || user?.full_name || personalSenderEmail;

  const handleLocalUpload = async (files: FileList | null) => {
    if (!files || files.length === 0 || !activeAccount) return;
    setUploading(true);
    try {
      const uploaded: WebmailUploadedBlob[] = [];
      for (const file of Array.from(files)) {
        const item = await webmailApi.uploadAttachment(workspaceId, activeAccount.id, file);
        uploaded.push(item);
      }
      setAttachments((prev) => [...prev, ...uploaded]);
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Não foi possível anexar o arquivo selecionado.";
      onNotify({ type: "error", text: msg });
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const handleSelectStorageFile = async (file: StoredFileItem) => {
    setStoragePickerOpen(false);
    if (!activeAccount) {
      setStorageAttachments((prev) => [
        ...prev,
        { file_id: file.id, name: file.filename, code: getFileCode(file) },
      ]);
      onNotify({
        type: "success",
        text: `Anexo vinculado de Arquivos (${getFileCode(file)}).`,
      });
      return;
    }
    setUploading(true);
    try {
      const item = await webmailApi.attachFromStorage(
        workspaceId,
        activeAccount.id,
        file.id
      );
      setAttachments((prev) => [...prev, item]);
      onNotify({
        type: "success",
        text: `Anexo vinculado de Arquivos (${getFileCode(file)}).`,
      });
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { message?: string; detail?: string } } })?.response?.data
          ?.message ||
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Não foi possível importar o anexo do módulo Arquivos.";
      onNotify({ type: "error", text: msg });
    } finally {
      setUploading(false);
    }
  };

  const handleSaveDraft = async () => {
    if (!activeAccount) return;
    setSavingDraft(true);
    try {
      const res = await webmailApi.saveDraft(workspaceId, {
        account_id: activeAccount.id,
        draft_email_id: draftEmailId,
        to,
        cc,
        bcc,
        subject,
        html_body: htmlBody,
        text_body: textBody,
        in_reply_to: inReplyTo,
        references,
        attachments,
      });
      setDraftEmailId(res.email_id);
      onDraftSaved();
      onNotify({ type: "success", text: "Rascunho guardado na caixa Stalwart." });
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Falha ao gravar rascunho.";
      onNotify({ type: "error", text: msg });
    } finally {
      setSavingDraft(false);
    }
  };

  const handleSend = async () => {
    if (isPersonalBlocked) {
      onNotify({
        type: "error",
        text: "Configure e ative seu SMTP Pessoal em /mail/config/smtp antes de enviar.",
      });
      return;
    }
    if (sendMode === "shared_account" && !activeAccount) {
      onNotify({ type: "error", text: "Selecione uma caixa compartilhada para enviar." });
      return;
    }
    if (to.length === 0) {
      onNotify({ type: "error", text: "Informe ao menos um destinatário em Para." });
      return;
    }
    setSending(true);
    try {
      const resolvedFrom =
        sendMode === "personal_smtp"
          ? personalSenderEmail
          : activeAccount?.email_address;
      await webmailApi.sendEmail(workspaceId, {
        send_mode: sendMode,
        account_id: activeAccount?.id || null,
        from_email: resolvedFrom || undefined,
        draft_email_id: draftEmailId,
        to,
        cc,
        bcc,
        subject: subject.trim() || "(Sem assunto)",
        html_body: htmlBody,
        text_body: textBody,
        in_reply_to: inReplyTo,
        references,
        attachments,
        storage_file_ids: storageAttachments.map((s) => s.file_id),
        append_signature: appendSignature,
      });
      onNotify({
        type: "success",
        text: `E-mail enviado via ${resolvedFrom || "SMTP Pessoal"}.`,
      });
      onSent();
      onClose();
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { message?: string; detail?: string } } })?.response?.data
          ?.message ||
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Erro ao enviar mensagem.";
      onNotify({ type: "error", text: msg });
    } finally {
      setSending(false);
    }
  };

  return (
    <>
      <div
        data-testid="webmail-composer-dock"
        onKeyDown={(e) => {
          if ((e.ctrlKey || e.metaKey) && e.key === "Enter" && !minimized) {
            e.preventDefault();
            void handleSend();
          }
        }}
        className={cn(
          "fixed bottom-0 right-4 z-40 flex flex-col rounded-t-xl border border-border bg-card shadow-2xl transition-all",
          "max-md:inset-0 max-md:right-0 max-md:bottom-0 max-md:w-full max-md:max-w-none max-md:h-dvh max-md:rounded-none max-md:border-0 max-md:z-50",
          minimized
            ? "w-80 h-11"
            : expanded
            ? "w-[calc(100vw-2rem)] max-w-4xl h-[82vh] bottom-4 rounded-xl"
            : "w-[calc(100vw-2rem)] sm:w-[600px] h-[560px]"
        )}
      >
        {/* Cabeçalho da barra de composição */}
        <div
          onClick={() => {
            if (minimized) setMinimized(false);
          }}
          className="shrink-0 max-md:pt-safe rounded-t-xl max-md:rounded-none bg-foreground text-background cursor-pointer"
        >
          <div className="flex items-center justify-between gap-2 px-3.5 py-2.5 max-md:min-h-14">
          <div className="min-w-0 flex items-center gap-2">
            <IconFilePencil size={15} />
            <span className="text-xs font-semibold truncate">
              {subject.trim() ? subject : "Nova mensagem"}
            </span>
          </div>
          <div
            className="flex items-center gap-1 shrink-0"
            onClick={(e) => e.stopPropagation()}
          >
            <button
              type="button"
              onClick={() => setMinimized((v) => !v)}
              title={minimized ? "Restaurar" : "Minimizar"}
              className="hidden md:inline-flex h-6 w-6 items-center justify-center rounded hover:bg-background/15"
            >
              <IconMinus size={14} />
            </button>
            {!minimized && (
              <button
                type="button"
                onClick={() => setExpanded((v) => !v)}
                title={expanded ? "Tamanho padrão" : "Expandir"}
                className="hidden md:inline-flex h-6 w-6 items-center justify-center rounded hover:bg-background/15"
              >
                {expanded ? <IconMinimize size={14} /> : <IconMaximize size={14} />}
              </button>
            )}
            <button
              type="button"
              onClick={onClose}
              title="Fechar compositor"
              aria-label="Fechar compositor"
              className="h-6 w-6 max-md:h-10 max-md:w-10 inline-flex items-center justify-center rounded hover:bg-background/15"
            >
              <IconX size={14} />
            </button>
          </div>
          </div>
        </div>

        {!minimized && (
          <>
            {/* Campos De / Para / Cc / Cco / Assunto */}
            <div className="shrink-0">
              <div className="flex items-center justify-between gap-2 border-b border-border/70 px-3 py-1.5 text-xs">
                <div className="flex items-center gap-2 flex-1 min-w-0">
                  <span className="w-9 shrink-0 font-semibold text-muted-foreground">De</span>
                  <div className="flex-1 min-w-0">
                    {contextScope === "shared" && effectiveSharedAccounts.length > 0 ? (
                      <div className="flex flex-wrap items-center gap-2">
                        <div className="inline-flex rounded-md border border-border bg-muted/40 p-0.5 text-[11px]">
                          <button
                            type="button"
                            onClick={() => {
                              setSendMode("shared_account");
                              if (!effectiveSharedAccounts.some((a) => a.id === accountId)) {
                                setAccountId(effectiveSharedAccounts[0]?.id || "");
                              }
                            }}
                            className={cn(
                              "rounded px-2 py-0.5 font-medium transition-colors",
                              sendMode === "shared_account"
                                ? "bg-background text-foreground shadow-2xs"
                                : "text-muted-foreground hover:text-foreground"
                            )}
                          >
                            Caixa Compartilhada
                          </button>
                          <button
                            type="button"
                            onClick={() => setSendMode("personal_smtp")}
                            className={cn(
                              "rounded px-2 py-0.5 font-medium transition-colors",
                              sendMode === "personal_smtp"
                                ? "bg-background text-foreground shadow-2xs"
                                : "text-muted-foreground hover:text-foreground"
                            )}
                          >
                            Meu Usuário
                          </button>
                        </div>

                        {sendMode === "shared_account" ? (
                          effectiveSharedAccounts.length > 1 ? (
                            <SearchableSelect
                              value={activeAccount?.id || ""}
                              onChange={(val) => setAccountId(val)}
                              options={effectiveSharedAccounts.map((a) => ({
                                value: a.id,
                                label: `${a.display_name} <${a.email_address}>`,
                              }))}
                              placeholder="Selecione a caixa compartilhada"
                              className="h-7 text-xs border-0 shadow-none min-w-[200px]"
                            />
                          ) : (
                            <span className="truncate text-xs text-foreground">
                              {activeAccount?.display_name}{" "}
                              <span className="text-muted-foreground font-mono">
                                &lt;{activeAccount?.email_address}&gt;
                              </span>
                            </span>
                          )
                        ) : (
                          <span className="truncate text-xs text-foreground">
                            {personalSenderName}{" "}
                            <span className="text-muted-foreground font-mono">
                              &lt;{personalSenderEmail}&gt;
                            </span>{" "}
                            <span className="text-[10px] text-primary">(SMTP Pessoal)</span>
                          </span>
                        )}
                      </div>
                    ) : (
                      <div className="truncate text-xs text-foreground">
                        {personalSenderName}{" "}
                        <span className="text-muted-foreground font-mono">
                          &lt;{personalSenderEmail}&gt;
                        </span>{" "}
                        <span className="text-[10px] text-muted-foreground">(SMTP Pessoal)</span>
                      </div>
                    )}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => setShowCcBcc((v) => !v)}
                  className="text-[11px] font-medium text-primary hover:underline shrink-0"
                >
                  {showCcBcc ? "Ocultar Cc/Cco" : "Cc / Cco"}
                </button>
              </div>

              {isPersonalBlocked && (
                <div
                  role="alert"
                  className="flex items-center justify-between gap-2 border-b border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-900 dark:text-amber-200"
                >
                  <span>
                    Configure e ative seu SMTP Pessoal para enviar como{" "}
                    <strong className="font-mono">{personalSenderEmail}</strong>.
                  </span>
                  {onOpenSmtpConfig && (
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      onClick={() => {
                        onOpenSmtpConfig();
                        setMinimized(true);
                      }}
                      className="h-7 px-2.5 text-[11px] shrink-0"
                    >
                      Configurar SMTP
                    </Button>
                  )}
                </div>
              )}

              <RecipientChipField
                label="Para"
                workspaceId={workspaceId}
                values={to}
                onChange={setTo}
                placeholder="Digite e-mail ou nome em Pessoas..."
              />

              {showCcBcc && (
                <>
                  <RecipientChipField
                    label="Cc"
                    workspaceId={workspaceId}
                    values={cc}
                    onChange={setCc}
                    placeholder="Cópia..."
                  />
                  <RecipientChipField
                    label="Cco"
                    workspaceId={workspaceId}
                    values={bcc}
                    onChange={setBcc}
                    placeholder="Cópia oculta..."
                  />
                </>
              )}

              <div className="flex items-center gap-2 border-b border-border/70 px-3 py-1.5">
                <span className="w-9 shrink-0 text-xs font-semibold text-muted-foreground">
                  Assunto
                </span>
                <ClearableInput
                  value={subject}
                  onChange={(e) => setSubject(e.target.value)}
                  onClear={() => setSubject("")}
                  placeholder="Assunto do e-mail"
                  className="h-7 max-md:h-9 border-0 shadow-none px-1 text-xs max-md:text-base"
                />
              </div>
            </div>

            {/* Editor Rich-Text + Anexos */}
            <div className="flex-1 overflow-y-auto p-3 space-y-2.5 flex flex-col">
              <WebmailRichTextEditor
                value={htmlBody}
                onChange={(html, text) => {
                  setHtmlBody(html);
                  setTextBody(text);
                }}
                minHeightClass={expanded ? "min-h-[280px] flex-1" : "min-h-[190px] flex-1"}
              />

              {(attachments.length > 0 || storageAttachments.length > 0) && (
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {attachments.map((att, idx) => (
                    <span
                      key={`${att.blob_id}-${idx}`}
                      className="inline-flex items-center gap-1.5 rounded border border-border bg-muted/50 px-2 py-1 text-[11px] text-foreground"
                    >
                      <IconPaperclip size={12} className="text-muted-foreground" />
                      <span className="max-w-[180px] truncate font-medium">{att.name}</span>
                      <button
                        type="button"
                        onClick={() =>
                          setAttachments((prev) => prev.filter((_, i) => i !== idx))
                        }
                        className="text-muted-foreground hover:text-destructive"
                        title="Remover anexo"
                      >
                        <IconTrash size={12} />
                      </button>
                    </span>
                  ))}
                  {storageAttachments.map((sAtt, idx) => (
                    <span
                      key={`${sAtt.file_id}-${idx}`}
                      className="inline-flex items-center gap-1.5 rounded border border-border bg-muted/50 px-2 py-1 text-[11px] text-foreground"
                    >
                      <IconPaperclip size={12} className="text-muted-foreground" />
                      <span className="max-w-[180px] truncate font-medium">
                        {sAtt.code ? `${sAtt.code} — ${sAtt.name}` : sAtt.name}
                      </span>
                      <button
                        type="button"
                        onClick={() =>
                          setStorageAttachments((prev) => prev.filter((_, i) => i !== idx))
                        }
                        className="text-muted-foreground hover:text-destructive"
                        title="Remover anexo"
                      >
                        <IconTrash size={12} />
                      </button>
                    </span>
                  ))}
                </div>
              )}

              {activeAccount?.effective_signature && (
                <div className="flex items-center justify-between gap-2 rounded border border-border/60 bg-muted/20 px-2.5 py-1.5 text-[11px]">
                  <span className="text-muted-foreground truncate">
                    Assinatura ativa: <strong>{activeAccount.effective_signature.name}</strong>
                  </span>
                  <div className="flex items-center gap-2 shrink-0">
                    <span className="text-muted-foreground">Incluir</span>
                    <Switch
                      checked={appendSignature}
                      onCheckedChange={setAppendSignature}
                      aria-label="Incluir assinatura"
                    />
                  </div>
                </div>
              )}
            </div>

            {/* Rodapé de envio */}
            <div className="shrink-0 flex flex-wrap items-center justify-between gap-2 border-t border-border bg-muted/20 px-3 py-2 max-md:pb-safe">
              <div className="flex items-center gap-1.5">
                <Button
                  size="sm"
                  disabled={sending || uploading || isPersonalBlocked}
                  onClick={() => void handleSend()}
                  className="h-8 max-md:h-10 gap-1.5 text-xs"
                >
                  <IconSend size={14} />
                  <span>{sending ? "Enviando..." : "Enviar"}</span>
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={savingDraft || sending || !activeAccount}
                  onClick={() => void handleSaveDraft()}
                  className="h-8 max-md:h-10 gap-1 text-xs"
                >
                  <IconCheck size={14} />
                  <span>{savingDraft ? "Gravando..." : "Rascunho"}</span>
                </Button>
              </div>

              <div className="flex items-center gap-1">
                <input
                  ref={fileInputRef}
                  type="file"
                  multiple
                  className="hidden"
                  onChange={(e) => void handleLocalUpload(e.target.files)}
                />
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={uploading || !activeAccount}
                  onClick={() => fileInputRef.current?.click()}
                  className="h-8 gap-1 text-xs"
                  title="Anexar arquivo do computador"
                >
                  <IconUpload size={14} />
                  <span>{uploading ? "Enviando..." : "Anexar"}</span>
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={uploading}
                  onClick={() => setStoragePickerOpen(true)}
                  className="h-8 gap-1 text-xs"
                  title="Anexar documento existente do módulo Arquivos"
                >
                  <IconFolders size={14} />
                  <span>Arquivos</span>
                </Button>
              </div>
            </div>
          </>
        )}
      </div>

      <StorageFilePickerModal
        open={storagePickerOpen}
        workspaceId={workspaceId}
        onClose={() => setStoragePickerOpen(false)}
        onSelectFile={(file) => void handleSelectStorageFile(file)}
      />
    </>
  );
};
