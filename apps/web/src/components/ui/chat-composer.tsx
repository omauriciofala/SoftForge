import React, {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { IconPlayerStop, IconSend } from "@tabler/icons-react";
import { cn } from "@/lib/utils";
import { Button } from "./button";

/**
 * Calcula a altura ideal de uma `<textarea>` auto-expansível sem barra/setinhas de rolagem,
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

const composerDraftsMap = new Map<string, string>();

export function clearChatComposerDrafts(): void {
  composerDraftsMap.clear();
}

export interface ChatComposerHandle {
  focus: () => void;
  insertText: (snippet: string) => void;
  setValue: (val: string) => void;
}

export interface ChatComposerProps {
  entityKey: string;
  value?: string;
  onChange?: (val: string) => void;
  onSend: (text: string) => void | Promise<void | boolean>;
  isSending?: boolean;
  disabled?: boolean;
  placeholder?: string;
  label?: string;
  inputId?: string;
  ariaLabel?: string;
  sendLabel?: string;
  stopLabel?: string;
  onStop?: () => void;
  stopTestId?: string;
  leftSlot?: React.ReactNode;
  hintText?: string;
  className?: string;
}

/**
 * Composer docked canônico de chat:
 * - `<textarea>` auto-expansível sem scrollbar desnecessária.
 * - Preserva rascunhos por `entityKey` ao alternar entre conversas.
 * - `Enter` (e `Ctrl/Cmd+Enter`) envia; `Shift+Enter` quebra linha.
 */
export const ChatComposer = forwardRef<ChatComposerHandle, ChatComposerProps>(
  (
    {
      entityKey,
      value,
      onChange,
      onSend,
      isSending = false,
      disabled = false,
      placeholder = "Digite sua mensagem... (Enter para enviar, Shift+Enter para nova linha)",
      label,
      inputId,
      ariaLabel,
      sendLabel = "Enviar",
      stopLabel = "Parar",
      onStop,
      stopTestId = "chat-composer-stop-btn",
      leftSlot,
      hintText,
      className,
    },
    ref
  ) => {
    const isControlled = value !== undefined;
    const [internalValue, setInternalValue] = useState<string>(
      () => composerDraftsMap.get(entityKey) || ""
    );
    const currentText = isControlled ? value : internalValue;
    const textareaRef = useRef<HTMLTextAreaElement | null>(null);
    const prevKeyRef = useRef<string>(entityKey);
    const latestTextRef = useRef<string>(currentText);
    latestTextRef.current = currentText;

    const persistDraft = (key: string, nextVal: string) => {
      if (!key) return;
      if (nextVal) {
        composerDraftsMap.set(key, nextVal);
      } else {
        composerDraftsMap.delete(key);
      }
    };

    const applyNextValue = useCallback(
      (nextVal: string) => {
        persistDraft(entityKey, nextVal);
        if (!isControlled) {
          setInternalValue(nextVal);
        }
        onChange?.(nextVal);
      },
      [entityKey, isControlled, onChange]
    );

    useEffect(() => {
      if (isControlled) {
        persistDraft(entityKey, value);
      }
    }, [isControlled, entityKey, value]);

    useEffect(() => {
      if (prevKeyRef.current === entityKey) return;
      const oldKey = prevKeyRef.current;
      persistDraft(oldKey, latestTextRef.current);
      prevKeyRef.current = entityKey;

      const restored = composerDraftsMap.get(entityKey) || "";
      if (!isControlled) {
        setInternalValue(restored);
      } else if (restored !== value) {
        onChange?.(restored);
      }
    }, [entityKey, isControlled, value, onChange]);

    useLayoutEffect(() => {
      applySeamlessAutoGrow(textareaRef.current);
    }, [currentText]);

    useEffect(() => {
      const onResize = () => applySeamlessAutoGrow(textareaRef.current);
      window.addEventListener("resize", onResize);
      return () => window.removeEventListener("resize", onResize);
    }, []);

    useImperativeHandle(
      ref,
      () => ({
        focus: () => textareaRef.current?.focus(),
        setValue: (nextVal: string) => {
          applyNextValue(nextVal);
        },
        insertText: (snippet: string) => {
          const base = latestTextRef.current;
          const next = base.trim() ? `${base.trimEnd()}\n\n${snippet}` : snippet;
          applyNextValue(next);
          window.setTimeout(() => textareaRef.current?.focus(), 20);
        },
      }),
      [applyNextValue]
    );

    const triggerSend = async () => {
      if (disabled || isSending) return;
      const trimmed = latestTextRef.current.trim();
      if (!trimmed) return;
      composerDraftsMap.delete(entityKey);
      if (!isControlled) {
        setInternalValue("");
      }
      await onSend(trimmed);
    };

    return (
      <div
        className={cn(
          "border-t border-border bg-card px-3 md:px-4 py-2.5 md:py-3 pb-safe shrink-0",
          className
        )}
      >
        <div className="rounded-xl border border-border bg-background px-3 py-2.5 space-y-2 shadow-2xs focus-within:ring-1 focus-within:ring-primary">
          {label && inputId && (
            <label htmlFor={inputId} className="sr-only">
              {label}
            </label>
          )}
          <textarea
            id={inputId}
            ref={textareaRef}
            rows={1}
            value={currentText}
            aria-label={!inputId ? ariaLabel || label || placeholder : undefined}
            onChange={(e) => applyNextValue(e.target.value)}
            onKeyDown={(e) => {
              if (e.nativeEvent.isComposing) return;
              if (e.key === "Enter" && (!e.shiftKey || e.ctrlKey || e.metaKey)) {
                e.preventDefault();
                void triggerSend();
              }
            }}
            placeholder={placeholder}
            disabled={disabled || isSending}
            className="w-full resize-none bg-transparent text-base md:text-sm leading-relaxed text-foreground placeholder:text-muted-foreground focus:outline-none overflow-hidden"
          />

          <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-border/60">
            <div className="flex flex-wrap items-center gap-3 min-w-0">
              {leftSlot}
              {hintText && (
                <span className="font-mono text-[11px] text-muted-foreground">{hintText}</span>
              )}
            </div>

            <div className="flex items-center gap-2 shrink-0">
              {isSending && onStop ? (
                <Button
                  type="button"
                  variant="destructive"
                  size="sm"
                  data-testid={stopTestId}
                  onClick={onStop}
                  className="h-9 md:h-7 px-3.5 md:px-3 text-xs gap-1.5"
                >
                  <IconPlayerStop size={14} />
                  <span>{stopLabel}</span>
                </Button>
              ) : (
                <Button
                  type="button"
                  size="sm"
                  disabled={disabled || isSending || !currentText.trim()}
                  onClick={() => void triggerSend()}
                  className="h-9 md:h-7 px-3.5 md:px-3 text-xs gap-1.5"
                >
                  <IconSend size={14} stroke={1.9} />
                  <span>{sendLabel}</span>
                </Button>
              )}
            </div>
          </div>
        </div>
      </div>
    );
  }
);
ChatComposer.displayName = "ChatComposer";
