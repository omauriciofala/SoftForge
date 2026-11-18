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
  hasPendingAttachment: boolean;
  placeholder: string;
  onSend: (text: string) => Promise<boolean>;
  onOpenLocalFilePicker: () => void;
  onOpenStoragePicker: () => void;
  onStartVoiceRecording?: () => void;
  /** Campo opcional de Autor (usado em /crm/grupos) */
  senderName?: string;
  onSenderNameChange?: (name: string) => void;
  /** Controles extras opcionais antes do botão Enviar (ex: Switch Equipe em /crm/grupos) */
  extraControls?: React.ReactNode;
}

/**
 * Store em memória por sessão para preservar rascunhos mesmo se o composer
 * desmontar temporariamente (ex.: gravação PTT ou retorno à lista no mobile).
 */
const sessionDraftsMap = new Map<string, string>();

/**
 * Composer isolado para /crm/inbox e /crm/grupos:
 * - Mantém o texto digitado em estado local + Map por conversa (zero re-render na sub-sidebar e na timeline!)
 * - <textarea> auto-expansível estilo WhatsApp Web (1 a 5 linhas): Enter envia, Shift+Enter quebra linha
 */
export const ChatMessageComposer: React.FC<ChatMessageComposerProps> = React.memo(
  ({
    entityKey,
    sending,
    hasPendingAttachment,
    placeholder,
    onSend,
    onOpenLocalFilePicker,
    onOpenStoragePicker,
    onStartVoiceRecording,
    senderName,
    onSenderNameChange,
    extraControls,
  }) => {
    const prevKeyRef = useRef<string>(entityKey);
    const textareaRef = useRef<HTMLTextAreaElement | null>(null);

    const [text, setText] = useState<string>(
      () => sessionDraftsMap.get(entityKey) || ""
    );

    // Restaura rascunho ao alternar entre conversas A <-> B
    useEffect(() => {
      if (prevKeyRef.current !== entityKey) {
        prevKeyRef.current = entityKey;
        const saved = sessionDraftsMap.get(entityKey) || "";
        setText(saved);
      }
    }, [entityKey]);

    const adjustTextareaHeight = useCallback(() => {
      const el = textareaRef.current;
      if (!el) return;
      el.style.height = "auto";
      const nextHeight = Math.min(Math.max(el.scrollHeight, 36), 120);
      el.style.height = `${nextHeight}px`;
    }, []);

    useLayoutEffect(() => {
      adjustTextareaHeight();
    }, [text, entityKey, adjustTextareaHeight]);

    const updateText = (val: string) => {
      setText(val);
      if (val) {
        sessionDraftsMap.set(entityKey, val);
      } else {
        sessionDraftsMap.delete(entityKey);
      }
    };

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
          title="Anexar documento, PDF, planilha, imagem ou vídeo do computador"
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
            disabled={sending}
            placeholder={placeholder}
            aria-label="Mensagem"
            className="flex min-h-[36px] max-h-[120px] w-full resize-none overflow-y-auto rounded-md border border-input bg-background px-3 py-2 pr-8 text-xs leading-5 shadow-2xs transition-colors placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring disabled:cursor-not-allowed disabled:opacity-50"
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
