import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  IconCheck,
  IconCopy,
  IconExternalLink,
  IconFileText,
  IconFolders,
  IconLock,
  IconPhoto,
  IconRefresh,
  IconUpload,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { useRouter } from "@/core/router";
import {
  formatFileSize,
  type StorageShareLinkItem,
  type StoredFileItem,
} from "@/features/storage/types";
import { useOptionalWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { AXIOS_INSTANCE } from "@/lib/api-client";

export interface StorageQuickSharePayload {
  file: StoredFileItem;
  share: StorageShareLinkItem;
  folder_id: string;
  folder_name: string;
}

export interface QuickShareModalProps {
  open: boolean;
  onClose: () => void;
}

type QuickShareTab = "file" | "text";

const EXPIRATION_OPTIONS: SearchableOption[] = [
  { value: "", label: "Sem expiração" },
  { value: "24", label: "Expira em 24 horas" },
  { value: "168", label: "Expira em 7 dias" },
  { value: "720", label: "Expira em 30 dias" },
];

const TEXT_FORMAT_OPTIONS: SearchableOption[] = [
  { value: "md", label: "Markdown (.md)" },
  { value: "txt", label: "Texto puro (.txt)" },
];

export const QuickShareModal: React.FC<QuickShareModalProps> = ({ open, onClose }) => {
  const wsCtx = useOptionalWorkspaces();
  const activeWorkspace = wsCtx?.activeWorkspace ?? null;
  const { navigate } = useRouter();

  const fileInputRef = useRef<HTMLInputElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const [activeTab, setActiveTab] = useState<QuickShareTab>("file");
  const [title, setTitle] = useState("");
  const [expiresInHours, setExpiresInHours] = useState("");
  const [password, setPassword] = useState("");

  // Text snippet state
  const [textContent, setTextContent] = useState("");
  const [textFormat, setTextFormat] = useState<"md" | "txt">("md");

  // Upload & feedback state
  const [isDragging, setIsDragging] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [result, setResult] = useState<StorageQuickSharePayload | null>(null);
  const [localImagePreview, setLocalImagePreview] = useState<string | null>(null);
  const [textPreviewSnippet, setTextPreviewSnippet] = useState<string | null>(null);
  const [copiedState, setCopiedState] = useState<"auto" | "manual" | null>(null);

  const revokeLocalPreview = useCallback((url: string | null) => {
    if (url && typeof URL !== "undefined" && typeof URL.revokeObjectURL === "function") {
      try {
        URL.revokeObjectURL(url);
      } catch {
        // ignore
      }
    }
  }, []);

  const resetForNewShare = useCallback(() => {
    setLocalImagePreview((prev) => {
      revokeLocalPreview(prev);
      return null;
    });
    setResult(null);
    setTextPreviewSnippet(null);
    setTextContent("");
    setTitle("");
    setPassword("");
    setErrorMsg(null);
    setCopiedState(null);
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  }, [revokeLocalPreview]);

  useEffect(() => {
    if (!open) {
      resetForNewShare();
      setActiveTab("file");
      setExpiresInHours("");
      setTextFormat("md");
      setIsDragging(false);
    }
  }, [open, resetForNewShare]);

  const tryCopyToClipboard = useCallback(async (url: string, mode: "auto" | "manual") => {
    if (typeof navigator === "undefined" || !navigator.clipboard?.writeText) {
      return false;
    }
    try {
      await navigator.clipboard.writeText(url);
      setCopiedState(mode);
      return true;
    } catch {
      return false;
    }
  }, []);

  const uploadQuickFile = useCallback(
    async (file: File) => {
      if (!activeWorkspace || submitting) return;
      setSubmitting(true);
      setErrorMsg(null);
      setCopiedState(null);

      let nextPreview: string | null = null;
      if (
        file.type.startsWith("image/") &&
        typeof URL !== "undefined" &&
        typeof URL.createObjectURL === "function"
      ) {
        try {
          nextPreview = URL.createObjectURL(file);
        } catch {
          nextPreview = null;
        }
      }

      try {
        const form = new FormData();
        form.append("file", file, file.name || "captura.png");
        if (title.trim()) form.append("title", title.trim());
        if (password.trim()) form.append("password", password.trim());
        if (expiresInHours.trim()) form.append("expires_in_hours", expiresInHours.trim());

        const res = await AXIOS_INSTANCE.post<StorageQuickSharePayload>(
          `/api/v1/workspaces/${activeWorkspace.id}/storage/quick-share/file`,
          form,
          { headers: { "Content-Type": "multipart/form-data" } }
        );

        setLocalImagePreview((prev) => {
          revokeLocalPreview(prev);
          return nextPreview;
        });
        setTextPreviewSnippet(null);
        setResult(res.data);

        if (typeof window !== "undefined") {
          window.dispatchEvent(
            new CustomEvent("softforge:quick-share-created", { detail: res.data })
          );
        }

        if (res.data?.share?.share_url) {
          await tryCopyToClipboard(res.data.share.share_url, "auto");
        }
      } catch (err: unknown) {
        revokeLocalPreview(nextPreview);
        const axiosErr = err as {
          response?: { data?: { message?: string; detail?: string } };
        };
        setErrorMsg(
          axiosErr?.response?.data?.message ||
            axiosErr?.response?.data?.detail ||
            "Não foi possível concluir o envio rápido."
        );
      } finally {
        setSubmitting(false);
      }
    },
    [
      activeWorkspace,
      expiresInHours,
      password,
      revokeLocalPreview,
      submitting,
      title,
      tryCopyToClipboard,
    ]
  );

  const handleSubmitText = useCallback(async () => {
    if (!activeWorkspace || submitting) return;
    if (!textContent.trim()) {
      setErrorMsg("Cole ou digite um texto para gerar o link.");
      return;
    }

    setSubmitting(true);
    setErrorMsg(null);
    setCopiedState(null);
    try {
      const parsedExp = expiresInHours.trim() ? Number(expiresInHours.trim()) : null;
      const res = await AXIOS_INSTANCE.post<StorageQuickSharePayload>(
        `/api/v1/workspaces/${activeWorkspace.id}/storage/quick-share/text`,
        {
          content: textContent,
          format: textFormat,
          title: title.trim() || null,
          password: password.trim() || null,
          expires_in_hours: parsedExp && Number.isFinite(parsedExp) ? parsedExp : null,
        }
      );

      setLocalImagePreview((prev) => {
        revokeLocalPreview(prev);
        return null;
      });
      setTextPreviewSnippet(textContent.slice(0, 280));
      setResult(res.data);

      if (typeof window !== "undefined") {
        window.dispatchEvent(
          new CustomEvent("softforge:quick-share-created", { detail: res.data })
        );
      }

      if (res.data?.share?.share_url) {
        await tryCopyToClipboard(res.data.share.share_url, "auto");
      }
    } catch (err: unknown) {
      const axiosErr = err as {
        response?: { data?: { message?: string; detail?: string } };
      };
      setErrorMsg(
        axiosErr?.response?.data?.message ||
          axiosErr?.response?.data?.detail ||
          "Erro ao gerar link de texto."
      );
    } finally {
      setSubmitting(false);
    }
  }, [
    activeWorkspace,
    expiresInHours,
    password,
    revokeLocalPreview,
    submitting,
    textContent,
    textFormat,
    title,
    tryCopyToClipboard,
  ]);

  // Captura global de Ctrl+V dentro do Modal Rápido:
  // - Imagem / arquivo -> alterna para aba Imagem/Arquivo e envia instantaneamente
  // - Texto (fora de inputs) -> alterna para aba Texto / Markdown e preenche o editor
  useEffect(() => {
    if (!open) return;

    const handlePaste = (e: ClipboardEvent) => {
      if (submitting) return;
      const clipboard = e.clipboardData;
      if (!clipboard) return;

      const files: File[] = [];
      if (clipboard.files && clipboard.files.length > 0) {
        files.push(clipboard.files[0]);
      } else if (clipboard.items && clipboard.items.length > 0) {
        for (let i = 0; i < clipboard.items.length; i += 1) {
          const item = clipboard.items[i];
          if (item.kind === "file") {
            const f = item.getAsFile();
            if (f) {
              files.push(f);
              break;
            }
          }
        }
      }

      if (files.length > 0) {
        e.preventDefault();
        setActiveTab("file");
        void uploadQuickFile(files[0]);
        return;
      }

      const target = e.target as HTMLElement | null;
      const isEditable = Boolean(
        target &&
          (target.tagName === "TEXTAREA" ||
            target.tagName === "INPUT" ||
            target.isContentEditable)
      );
      if (isEditable) return;

      const pastedText = clipboard.getData("text/plain");
      if (pastedText && pastedText.trim()) {
        e.preventDefault();
        setResult(null);
        setActiveTab("text");
        setTextContent(pastedText);
        if (typeof window !== "undefined") {
          window.requestAnimationFrame(() => textareaRef.current?.focus());
        }
      }
    };

    window.addEventListener("paste", handlePaste);
    return () => window.removeEventListener("paste", handlePaste);
  }, [open, submitting, uploadQuickFile]);

  const previewUrl = useMemo(() => {
    if (!result) return null;
    if (localImagePreview) return localImagePreview;
    if (result.file.content_type?.startsWith("image/")) {
      return result.share.share_url;
    }
    return null;
  }, [localImagePreview, result]);

  const handleOpenLinksPage = () => {
    onClose();
    navigate("/arq/links");
  };

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragging(false);
    if (submitting) return;
    const dropped = e.dataTransfer?.files?.[0];
    if (dropped) {
      void uploadQuickFile(dropped);
    }
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="md"
      closeOnBackdrop
      icon={<IconUpload size={18} stroke={2} />}
      title="Envio Rápido & Link Curto"
      subtitle="Salva automaticamente em Compartilhados › Envios Rápidos"
      subHeader={
        <div role="tablist" aria-label="Tipo de envio rápido" className="flex items-center gap-1.5">
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "file"}
            onClick={() => {
              setActiveTab("file");
              setErrorMsg(null);
            }}
            className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
              activeTab === "file"
                ? "bg-primary text-primary-foreground shadow-2xs"
                : "text-muted-foreground hover:bg-muted hover:text-foreground"
            }`}
          >
            <IconPhoto size={14} />
            <span>Imagem / Arquivo</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "text"}
            onClick={() => {
              setActiveTab("text");
              setErrorMsg(null);
              if (typeof window !== "undefined") {
                window.requestAnimationFrame(() => textareaRef.current?.focus());
              }
            }}
            className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
              activeTab === "text"
                ? "bg-primary text-primary-foreground shadow-2xs"
                : "text-muted-foreground hover:bg-muted hover:text-foreground"
            }`}
          >
            <IconFileText size={14} />
            <span>Texto / Markdown</span>
          </button>
        </div>
      }
      footer={
        <div className="flex flex-wrap items-center justify-between gap-2 w-full">
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={handleOpenLinksPage}
            className="h-8 text-xs gap-1.5 text-muted-foreground hover:text-foreground"
          >
            <IconFolders size={14} />
            <span>Ver em Links (/arq/links)</span>
          </Button>

          <div className="flex items-center gap-2">
            {result ? (
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={resetForNewShare}
                className="h-8 text-xs gap-1.5"
              >
                <IconRefresh size={14} />
                <span>Novo Envio</span>
              </Button>
            ) : activeTab === "text" ? (
              <Button
                type="button"
                size="sm"
                disabled={submitting || !textContent.trim() || !activeWorkspace}
                onClick={() => void handleSubmitText()}
                className="h-8 text-xs gap-1.5"
              >
                <IconCopy size={14} />
                <span>{submitting ? "Gerando..." : "Gerar e Copiar Link"}</span>
              </Button>
            ) : null}

            <Button type="button" variant="outline" size="sm" onClick={onClose} className="h-8 text-xs">
              Fechar
            </Button>
          </div>
        </div>
      }
    >
      <div className="space-y-4">
        {!activeWorkspace ? (
          <div className="rounded-lg border border-border bg-muted/40 p-4 text-xs text-muted-foreground text-center">
            Selecione um workspace para realizar envios rápidos.
          </div>
        ) : result ? (
          <div className="space-y-4" data-testid="quick-share-success">
            <div className="flex items-center justify-between gap-2 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-700 dark:text-emerald-300">
              <div className="flex items-center gap-2 font-medium">
                <IconCheck size={15} className="shrink-0" />
                <span>
                  {copiedState === "auto"
                    ? "Link curto gerado e copiado para a área de transferência!"
                    : copiedState === "manual"
                      ? "Link curto copiado para a área de transferência!"
                      : "Link curto gerado com sucesso!"}
                </span>
              </div>
              {result.file.code && (
                <span className="font-mono text-[11px] font-semibold shrink-0">
                  {result.file.code}
                </span>
              )}
            </div>

            {previewUrl ? (
              <div className="rounded-lg border border-border bg-muted/20 p-2 flex items-center justify-center max-h-56 overflow-hidden">
                <img
                  src={previewUrl}
                  alt={result.file.filename}
                  className="max-h-52 w-auto rounded object-contain"
                />
              </div>
            ) : textPreviewSnippet ? (
              <div className="rounded-lg border border-border bg-muted/30 p-3 text-xs font-mono text-foreground whitespace-pre-wrap break-words max-h-36 overflow-y-auto">
                {textPreviewSnippet}
                {textPreviewSnippet.length >= 280 ? "..." : ""}
              </div>
            ) : null}

            <div className="rounded-lg border border-border bg-card p-3 space-y-2">
              <div className="flex items-center justify-between gap-2 text-xs">
                <span className="font-semibold text-foreground truncate">{result.file.filename}</span>
                <span className="font-mono text-[11px] text-muted-foreground shrink-0">
                  {formatFileSize(result.file.file_size_bytes)} · {result.folder_name}
                </span>
              </div>

              <div className="flex items-center gap-2">
                <input
                  type="text"
                  readOnly
                  value={result.share.share_url}
                  aria-label="Link curto gerado"
                  onFocus={(e) => e.currentTarget.select()}
                  className="flex-1 min-w-0 h-8 rounded-md border border-border bg-muted/40 px-2.5 text-xs font-mono text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
                />
                <Button
                  type="button"
                  size="sm"
                  onClick={() => void tryCopyToClipboard(result.share.share_url, "manual")}
                  className="h-8 text-xs gap-1.5 shrink-0"
                >
                  {copiedState ? <IconCheck size={14} /> : <IconCopy size={14} />}
                  <span>{copiedState ? "Copiado" : "Copiar Link"}</span>
                </Button>
                <a
                  href={result.share.share_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  title="Abrir link público em nova aba"
                  aria-label="Abrir Link"
                  className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-border bg-background text-muted-foreground hover:text-primary hover:border-primary/40 transition-colors"
                >
                  <IconExternalLink size={15} />
                </a>
              </div>
            </div>
          </div>
        ) : (
          <>
            {activeTab === "file" ? (
              <div
                onDragOver={(e) => {
                  e.preventDefault();
                  setIsDragging(true);
                }}
                onDragLeave={() => setIsDragging(false)}
                onDrop={handleDrop}
                onClick={() => !submitting && fileInputRef.current?.click()}
                role="button"
                tabIndex={0}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    fileInputRef.current?.click();
                  }
                }}
                aria-label="Área para colar ou selecionar imagem ou arquivo"
                className={`rounded-xl border-2 border-dashed p-8 text-center transition-colors cursor-pointer select-none ${
                  isDragging
                    ? "border-primary bg-primary/10"
                    : "border-border bg-muted/20 hover:border-primary/50 hover:bg-muted/35"
                }`}
              >
                <input
                  ref={fileInputRef}
                  type="file"
                  aria-label="Selecionar arquivo"
                  className="hidden"
                  onChange={(e) => {
                    const picked = e.target.files?.[0];
                    if (picked) void uploadQuickFile(picked);
                  }}
                />
                <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-full bg-primary/10 text-primary border border-primary/20">
                  {submitting ? (
                    <IconRefresh size={22} className="animate-spin" />
                  ) : (
                    <IconPhoto size={22} />
                  )}
                </div>
                <p className="text-sm font-semibold text-foreground">
                  {submitting
                    ? "Enviando e gerando link curto..."
                    : "Pressione Ctrl+V para colar uma imagem ou clique/arraste um arquivo"}
                </p>
                <p className="mt-1 text-xs text-muted-foreground">
                  Ao colar ou selecionar, o upload inicia na hora e o link `/s/...` é copiado automaticamente.
                </p>
              </div>
            ) : (
              <div className="space-y-3">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs font-medium text-muted-foreground mb-1">
                      Formato
                    </label>
                    <SearchableSelect
                      options={TEXT_FORMAT_OPTIONS}
                      value={textFormat}
                      onChange={(val) => setTextFormat(val === "txt" ? "txt" : "md")}
                      placeholder="Formato do texto"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-muted-foreground mb-1">
                      Título ou nome (opcional)
                    </label>
                    <ClearableInput
                      value={title}
                      onChange={(e) => setTitle(e.target.value)}
                      onClear={() => setTitle("")}
                      placeholder="Ex.: Log de deploy ou anotação"
                    />
                  </div>
                </div>

                <div>
                  <label
                    htmlFor="quick-share-text-input"
                    className="block text-xs font-medium text-muted-foreground mb-1"
                  >
                    Conteúdo para compartilhar (Ctrl+Enter gera e copia o link)
                  </label>
                  <textarea
                    id="quick-share-text-input"
                    ref={textareaRef}
                    rows={7}
                    value={textContent}
                    onChange={(e) => setTextContent(e.target.value)}
                    onKeyDown={(e) => {
                      if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
                        e.preventDefault();
                        void handleSubmitText();
                      }
                    }}
                    placeholder="Cole ou digite aqui um trecho, log, JSON ou Markdown..."
                    className="w-full rounded-lg border border-border bg-background p-3 text-xs font-mono text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
                  />
                </div>
              </div>
            )}

            {/* Opções compactas opcionais (validade, senha e título para arquivo) */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1 border-t border-border/60">
              <div>
                <label className="block text-xs font-medium text-muted-foreground mb-1">
                  Validade do link
                </label>
                <SearchableSelect
                  options={EXPIRATION_OPTIONS}
                  value={expiresInHours}
                  onChange={setExpiresInHours}
                  placeholder="Validade"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-muted-foreground mb-1">
                  Senha opcional
                </label>
                <ClearableInput
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  onClear={() => setPassword("")}
                  leftIcon={<IconLock size={14} />}
                  placeholder="Deixar em branco para link aberto"
                />
              </div>
            </div>
          </>
        )}

        {errorMsg && (
          <div className="rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs font-medium text-destructive">
            {errorMsg}
          </div>
        )}
      </div>
    </Modal>
  );
};

export default QuickShareModal;
