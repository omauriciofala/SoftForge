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
  type WebmailRecipientSuggestion,
  type WebmailUploadedBlob,
  webmailApi,
} from "../webmailApi";
import { WebmailRichTextEditor } from "./WebmailRichTextEditor";

export interface ComposerDraftState {
  accountId: string;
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
  initialDraft: ComposerDraftState | null;
  onClose: () => void;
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
          className="flex-1 min-w-[140px] bg-transparent py-0.5 text-xs text-foreground outline-none placeholder:text-muted-foreground"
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
  initialDraft,
  onClose,
  onSent,
  onDraftSaved,
  onNotify,
}) => {
  const sendableAccounts = accounts.filter((a) => a.is_active && a.can_send);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [minimized, setMinimized] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [showCcBcc, setShowCcBcc] = useState(false);
  const [storagePickerOpen, setStoragePickerOpen] = useState(false);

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
  const [appendSignature, setAppendSignature] = useState(true);

  const [uploading, setUploading] = useState(false);
  const [savingDraft, setSavingDraft] = useState(false);
  const [sending, setSending] = useState(false);

  useEffect(() => {
    if (!open || !initialDraft) return;
    setMinimized(false);
    setAccountId(
      initialDraft.accountId || sendableAccounts[0]?.id || accounts[0]?.id || ""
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
    setAppendSignature(true);
  }, [open, initialDraft]);

  if (!open) return null;

  const activeAccount =
    sendableAccounts.find((a) => a.id === accountId) || sendableAccounts[0] || accounts[0];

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
    if (!activeAccount) return;
    setStoragePickerOpen(false);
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
    if (!activeAccount) {
      onNotify({ type: "error", text: "Nenhuma conta habilitada para envio." });
      return;
    }
    if (to.length === 0) {
      onNotify({ type: "error", text: "Informe ao menos um destinatário em Para." });
      return;
    }
    setSending(true);
    try {
      await webmailApi.sendEmail(workspaceId, {
        account_id: activeAccount.id,
        from_email: activeAccount.email_address,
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
        append_signature: appendSignature,
      });
      onNotify({
        type: "success",
        text: `E-mail enviado via ${activeAccount.email_address}.`,
      });
      onSent();
      onClose();
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Erro ao enviar mensagem via Stalwart JMAP.";
      onNotify({ type: "error", text: msg });
    } finally {
      setSending(false);
    }
  };

  return (
    <>
      <div
        onKeyDown={(e) => {
          if ((e.ctrlKey || e.metaKey) && e.key === "Enter" && !minimized) {
            e.preventDefault();
            void handleSend();
          }
        }}
        className={cn(
          "fixed bottom-0 right-4 z-40 flex flex-col rounded-t-xl border border-border bg-card shadow-2xl transition-all",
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
          className="shrink-0 flex items-center justify-between gap-2 rounded-t-xl bg-foreground text-background px-3.5 py-2.5 cursor-pointer"
        >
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
              className="h-6 w-6 inline-flex items-center justify-center rounded hover:bg-background/15"
            >
              <IconMinus size={14} />
            </button>
            {!minimized && (
              <button
                type="button"
                onClick={() => setExpanded((v) => !v)}
                title={expanded ? "Tamanho padrão" : "Expandir"}
                className="h-6 w-6 inline-flex items-center justify-center rounded hover:bg-background/15"
              >
                {expanded ? <IconMinimize size={14} /> : <IconMaximize size={14} />}
              </button>
            )}
            <button
              type="button"
              onClick={onClose}
              title="Fechar compositor"
              className="h-6 w-6 inline-flex items-center justify-center rounded hover:bg-background/15"
            >
              <IconX size={14} />
            </button>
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
                    <SearchableSelect
                      value={activeAccount?.id || ""}
                      onChange={(val) => setAccountId(val)}
                      options={sendableAccounts.map((a) => ({
                        value: a.id,
                        label: `${a.display_name} <${a.email_address}>`,
                      }))}
                      placeholder="Selecione a conta remetente"
                      className="h-7 text-xs border-0 shadow-none"
                    />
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
                  className="h-7 border-0 shadow-none px-1 text-xs"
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

              {attachments.length > 0 && (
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
            <div className="shrink-0 flex flex-wrap items-center justify-between gap-2 border-t border-border bg-muted/20 px-3 py-2">
              <div className="flex items-center gap-1.5">
                <Button
                  size="sm"
                  disabled={sending || uploading}
                  onClick={() => void handleSend()}
                  className="h-8 gap-1.5 text-xs"
                >
                  <IconSend size={14} />
                  <span>{sending ? "Enviando..." : "Enviar"}</span>
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={savingDraft || sending}
                  onClick={() => void handleSaveDraft()}
                  className="h-8 gap-1 text-xs"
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
                  disabled={uploading || !activeAccount}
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
