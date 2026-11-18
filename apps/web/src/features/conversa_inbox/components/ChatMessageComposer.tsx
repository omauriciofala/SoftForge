import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  IconFolders,
  IconMicrophone,
  IconPaperclip,
  IconSend,
  IconX,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";

export interface ChatMessageComposerProps {
  /** Identificador da conversa/grupo ativo para preservar rascunho ao alternar chats */
  entityKey: string;
  sending: boolean;
  hasPendingAttachment?: boolean;
  placeholder: string;
  onSend: (text: string) => Promise<boolean>;
  onOpenLocalFilePicker: () => void;
  onOpenStoragePicker: () => void;
  onStartVoiceRecording?: () => void;
  /** Colar imagem/arquivo da área de transferência (Ctrl+V / PrintScreen) estilo WhatsApp Web */
  onPasteFiles?: (files: File[], currentDraft: string) => void;
  /** Campo opcional de Autor (usado em /crm/grupos) */
  senderName?: string;
  onSenderNameChange?: (name: string) => void;
  /** Controles extras opcionais antes do botão Enviar (ex: Switch Equipe em /crm/grupos) */
  extraControls?: React.ReactNode;
}

/**
 * Store em memória por sessão para preservar rascunhos mesmo se o composer
 * desmontar temporariamente (ex.: palco de anexo, gravação PTT ou retorno à lista no mobile).
 */
const sessionDraftsMap = new Map<string, string>();

/** Consome e limpa o rascunho salvo de uma conversa (usado ao migrar texto para legenda de anexo). */
export function consumeComposerDraft(entityKey: string): string {
  const val = sessionDraftsMap.get(entityKey) || "";
  sessionDraftsMap.delete(entityKey);
  return val;
}

/** Restaura o rascunho de uma conversa caso a pré-visualização de anexo seja cancelada ou rejeitada. */
export function restoreComposerDraft(entityKey: string, draft: string): void {
  if (!entityKey || !draft.trim()) return;
  if (!sessionDraftsMap.get(entityKey)) {
    sessionDraftsMap.set(entityKey, draft);
  }
}

/**
 * Calcula a altura ideal de uma <textarea> auto-expansível sem barra/setinhas de rolagem,
 * crescendo livremente até ~42% da janela para nunca ocultar o botão Enviar.
 */
export function applySeamlessAutoGrow(el: HTMLTextAreaElement | null): void {
  if (!el) return;
  el.style.height = "auto";
  const maxPx =
    typeof window !== "undefined" && window.innerHeight > 0
      ? Math.max(180, Math.round(window.innerHeight * 0.42))
      : 280;
  const rawScroll = el.scrollHeight;
  const nextHeight = Math.min(Math.max(rawScroll, 36), maxPx);
  el.style.height = `${nextHeight}px`;
  el.style.overflowY = rawScroll > maxPx ? "auto" : "hidden";
}

/**
 * Composer isolado para /crm/inbox e /crm/grupos:
 * - Mantém o texto digitado em estado local + Map por conversa (zero re-render na sub-sidebar e na timeline!)
 * - <textarea> auto-expansível estilo WhatsApp Web SEM barra/setinhas de scroll: Enter envia, Shift+Enter quebra linha
 * - Suporta Ctrl+V de imagens/arquivos da área de transferência
 */
export const ChatMessageComposer: React.FC<ChatMessageComposerProps> = React.memo(
  ({
    entityKey,
    sending,
    hasPendingAttachment = false,
    placeholder,
    onSend,
    onOpenLocalFilePicker,
    onOpenStoragePicker,
    onStartVoiceRecording,
    onPasteFiles,
    senderName,
    onSenderNameChange,
    extraControls,
  }) => {
    const prevKeyRef = useRef<string>(entityKey);
    const textareaRef = useRef<HTMLTextAreaElement | null>(null);

    const [text, setText] = useState<string>(
      () => sessionDraftsMap.get(entityKey) || ""
    );

    // Restaura rascunho ao alternar entre conversas A <-> B ou ao fechar palco de anexo
    useEffect(() => {
      prevKeyRef.current = entityKey;
      const saved = sessionDraftsMap.get(entityKey) || "";
      setText(saved);
    }, [entityKey]);

    useLayoutEffect(() => {
      applySeamlessAutoGrow(textareaRef.current);
    }, [text, entityKey]);

    useEffect(() => {
      const onResize = () => applySeamlessAutoGrow(textareaRef.current);
      window.addEventListener("resize", onResize);
      return () => window.removeEventListener("resize", onResize);
    }, []);

    const updateText = useCallback(
      (val: string) => {
        setText(val);
        if (val) {
          sessionDraftsMap.set(entityKey, val);
        } else {
          sessionDraftsMap.delete(entityKey);
        }
      },
      [entityKey]
    );

    const submitCurrentDraft = async () => {
      const trimmed = text.trim();
      if ((!trimmed && !hasPendingAttachment) || sending) return;
      const targetKey = entityKey;
      const ok = await onSend(trimmed);
      if (ok) {
        sessionDraftsMap.delete(targetKey);
        if (prevKeyRef.current === targetKey) {
          setText("");
        }
      }
    };

    const handleFormSubmit = (e: React.FormEvent) => {
      e.preventDefault();
      void submitCurrentDraft();
    };

    const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
      if (
        e.key === "Enter" &&
        !e.shiftKey &&
        !e.nativeEvent.isComposing
      ) {
        e.preventDefault();
        void submitCurrentDraft();
      }
    };

    const handlePaste = (e: React.ClipboardEvent<HTMLTextAreaElement>) => {
      if (!onPasteFiles) return;
      const clipItems = Array.from(e.clipboardData?.items || []);
      const pastedFiles: File[] = [];
      for (const item of clipItems) {
        if (item.kind === "file") {
          const f = item.getAsFile();
          if (f) pastedFiles.push(f);
        }
      }
      if (pastedFiles.length === 0 && e.clipboardData?.files?.length) {
        pastedFiles.push(...Array.from(e.clipboardData.files));
      }
      if (pastedFiles.length > 0) {
        e.preventDefault();
        const hasValidSize = pastedFiles.some((f) => f.size <= 25 * 1024 * 1024);
        const currentDraft = hasValidSize ? text : "";
        if (hasValidSize) {
          updateText("");
        }
        onPasteFiles(pastedFiles, currentDraft);
      }
    };

    const canSend = (Boolean(text.trim()) || hasPendingAttachment) && !sending;

    return (
      <form
        onSubmit={handleFormSubmit}
        className="flex flex-wrap md:flex-nowrap items-end gap-1.5"
      >
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={onOpenLocalFilePicker}
          disabled={sending}
          title="Anexar foto, vídeo, áudio ou documento do computador"
          aria-label="Anexar arquivo"
          className="h-9 w-9 p-0 shrink-0"
        >
          <IconPaperclip size={16} />
        </Button>

        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={onOpenStoragePicker}
          disabled={sending}
          title="Escolher arquivo já existente no App Arquivos (ARQ-XXXX)"
          aria-label="Escolher de Arquivos"
          className="h-9 w-9 p-0 shrink-0"
        >
          <IconFolders size={16} />
        </Button>

        {onStartVoiceRecording ? (
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={onStartVoiceRecording}
            disabled={sending}
            title="Gravar nota de voz (PTT)"
            aria-label="Gravar nota de voz"
            className="h-9 w-9 p-0 shrink-0"
          >
            <IconMicrophone size={16} />
          </Button>
        ) : null}

        {onSenderNameChange !== undefined ? (
          <div className="w-36 shrink-0">
            <ClearableInput
              aria-label="Autor da mensagem"
              placeholder="Autor"
              value={senderName || ""}
              onChange={(e) => onSenderNameChange(e.target.value)}
              onClear={() => onSenderNameChange("")}
            />
          </div>
        ) : null}

        <div className="relative flex-1 min-w-0 flex items-center">
          <textarea
            ref={textareaRef}
            rows={1}
            value={text}
            onChange={(e) => updateText(e.target.value)}
            onKeyDown={handleKeyDown}
            onPaste={handlePaste}
            disabled={sending}
            placeholder={placeholder}
            aria-label="Mensagem"
            className="flex min-h-[36px] w-full resize-none overflow-hidden [scrollbar-width:none] [-ms-overflow-style:none] [&::-webkit-scrollbar]:hidden rounded-md border border-input bg-background px-3 py-2 pr-8 text-xs leading-5 shadow-2xs transition-colors placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring disabled:cursor-not-allowed disabled:opacity-50"
          />
          {text.length > 0 && !sending ? (
            <button
              type="button"
              onClick={() => {
                updateText("");
                textareaRef.current?.focus();
              }}
              title="Limpar campo"
              aria-label="Limpar campo"
              className="absolute right-2 bottom-2 flex h-5 w-5 items-center justify-center rounded-sm text-muted-foreground hover:bg-muted hover:text-foreground transition-colors"
            >
              <IconX size={13} stroke={2} />
            </button>
          ) : null}
        </div>

        {extraControls}

        <Button
          type="submit"
          size="sm"
          disabled={!canSend}
          className="h-9 px-4 shrink-0"
        >
          <IconSend className="mr-1.5 h-4 w-4" />
          Enviar
        </Button>
      </form>
    );
  }
);
ChatMessageComposer.displayName = "ChatMessageComposer";
