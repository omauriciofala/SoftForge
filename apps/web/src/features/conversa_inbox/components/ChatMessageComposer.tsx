import React, {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  IconAddressBook,
  IconFolders,
  IconMicrophone,
  IconMoodSmile,
  IconPaperclip,
  IconPlus,
  IconSend,
  IconX,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import type { ConversaStickerStandaloneItem } from "@/features/conversa_inbox/conversaStickersApi";
import { ChatEmojiStickerPopover } from "@/features/conversa_inbox/components/ChatEmojiStickerPopover";
import {
  ChatMentionAutocompletePopover,
  detectActiveMentionQuery,
  filterMentionParticipants,
  type GroupMentionParticipant,
  pruneSelectedGroupMentions,
  type SelectedGroupMention,
} from "@/features/conversa_inbox/components/chatReplyAndMentionUtils";

export interface ChatMessageComposerHandle {
  focus: () => void;
  insertText: (snippet: string) => void;
  insertInlineText: (snippet: string) => void;
}

export interface ChatMessageComposerProps {
  workspaceId?: string;
  /** Identificador da conversa/grupo ativo para preservar rascunho ao alternar chats */
  entityKey: string;
  sending: boolean;
  hasPendingAttachment?: boolean;
  placeholder: string;
  mentionParticipants?: GroupMentionParticipant[];
  hasActiveReply?: boolean;
  onCancelReply?: () => void;
  onSend: (text: string, selectedMentions?: SelectedGroupMention[]) => Promise<boolean>;
  onOpenLocalFilePicker: () => void;
  onOpenStoragePicker: () => void;
  onOpenContactStampPicker?: () => void;
  onStartVoiceRecording?: () => void;
  onSelectSticker?: (sticker: { storedFileId: string; mediaUrl: string }) => void;
  onOpenStickerPackManager?: () => void;
  onSaveReceivedSticker?: (item: ConversaStickerStandaloneItem) => void;
  canManageStickers?: boolean;
  /** Colar imagem/arquivo da área de transferência (Ctrl+V / PrintScreen) estilo WhatsApp Web */
  onPasteFiles?: (files: File[], currentDraft: string) => void;
}

/**
 * Store em memória por sessão para preservar rascunhos mesmo se o composer
 * desmontar temporariamente (ex.: palco de anexo, gravação PTT ou retorno à lista no mobile).
 */
const sessionDraftsMap = new Map<string, string>();
const sessionSelectedMentionsMap = new Map<string, SelectedGroupMention[]>();

/** Consome e limpa o rascunho salvo de uma conversa (usado ao migrar texto para legenda de anexo). */
export function consumeComposerDraft(entityKey: string): string {
  const val = sessionDraftsMap.get(entityKey) || "";
  sessionDraftsMap.delete(entityKey);
  return val;
}

/** Consome e limpa as menções selecionadas salvas no rascunho da conversa. */
export function consumeComposerSelectedMentions(entityKey: string): SelectedGroupMention[] {
  const val = sessionSelectedMentionsMap.get(entityKey) || [];
  sessionSelectedMentionsMap.delete(entityKey);
  return val;
}

/** Restaura o rascunho de uma conversa caso a pré-visualização de anexo seja cancelada ou rejeitada. */
export function restoreComposerDraft(
  entityKey: string,
  draft: string,
  mentions?: SelectedGroupMention[]
): void {
  if (!entityKey || !draft.trim()) return;
  if (!sessionDraftsMap.get(entityKey)) {
    sessionDraftsMap.set(entityKey, draft);
    if (mentions && mentions.length > 0) {
      const pruned = pruneSelectedGroupMentions(draft, mentions);
      if (pruned.length > 0) {
        sessionSelectedMentionsMap.set(entityKey, pruned);
      }
    }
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
export const ChatMessageComposer = React.memo(
  forwardRef<ChatMessageComposerHandle, ChatMessageComposerProps>(
    (
      {
        workspaceId,
        entityKey,
        sending,
        hasPendingAttachment = false,
        placeholder,
        mentionParticipants,
        hasActiveReply = false,
        onCancelReply,
        onSend,
        onOpenLocalFilePicker,
        onOpenStoragePicker,
        onOpenContactStampPicker,
        onStartVoiceRecording,
        onSelectSticker,
        onOpenStickerPackManager,
        onSaveReceivedSticker,
        canManageStickers = true,
        onPasteFiles,
      },
      ref
    ) => {
      const prevKeyRef = useRef<string>(entityKey);
      const textareaRef = useRef<HTMLTextAreaElement | null>(null);
      const moreMenuContainerRef = useRef<HTMLDivElement | null>(null);
      const emojiButtonRef = useRef<HTMLButtonElement | null>(null);

      const [text, setText] = useState<string>(
        () => sessionDraftsMap.get(entityKey) || ""
      );
      const [caretPos, setCaretPos] = useState<number>(0);
      const [mentionIdx, setMentionIdx] = useState<number>(0);
      const [dismissedMentionStart, setDismissedMentionStart] = useState<number | null>(null);
      const [moreMenuOpen, setMoreMenuOpen] = useState<boolean>(false);
      const [emojiPopoverOpen, setEmojiPopoverOpen] = useState<boolean>(false);

      const textRef = useRef<string>(text);
      textRef.current = text;
      const caretPosRef = useRef<number>(caretPos);
      caretPosRef.current = caretPos;
      const selectedMentionsRef = useRef<SelectedGroupMention[]>(
        sessionSelectedMentionsMap.get(entityKey) || []
      );

      // Restaura rascunho ao alternar entre conversas A <-> B ou ao fechar palco de anexo
      useEffect(() => {
        prevKeyRef.current = entityKey;
        const saved = sessionDraftsMap.get(entityKey) || "";
        const savedMentions = pruneSelectedGroupMentions(
          saved,
          sessionSelectedMentionsMap.get(entityKey) || []
        );
        selectedMentionsRef.current = savedMentions;
        if (savedMentions.length > 0) {
          sessionSelectedMentionsMap.set(entityKey, savedMentions);
        } else {
          sessionSelectedMentionsMap.delete(entityKey);
        }
        setText(saved);
        textRef.current = saved;
        setCaretPos(saved.length);
        caretPosRef.current = saved.length;
        setMentionIdx(0);
        setDismissedMentionStart(null);
        setMoreMenuOpen(false);
        setEmojiPopoverOpen(false);
      }, [entityKey]);

      useEffect(() => {
        if (!moreMenuOpen) return;
        const handleOutsideMouseDown = (ev: MouseEvent) => {
          if (
            moreMenuContainerRef.current &&
            !moreMenuContainerRef.current.contains(ev.target as Node)
          ) {
            setMoreMenuOpen(false);
          }
        };
        const handleWindowKeyDown = (ev: KeyboardEvent) => {
          if (ev.key === "Escape") {
            ev.preventDefault();
            setMoreMenuOpen(false);
          }
        };
        document.addEventListener("mousedown", handleOutsideMouseDown);
        window.addEventListener("keydown", handleWindowKeyDown);
        return () => {
          document.removeEventListener("mousedown", handleOutsideMouseDown);
          window.removeEventListener("keydown", handleWindowKeyDown);
        };
      }, [moreMenuOpen]);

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
          textRef.current = val;
          setText(val);
          const nextMentions = pruneSelectedGroupMentions(val, selectedMentionsRef.current);
          selectedMentionsRef.current = nextMentions;
          if (val) {
            sessionDraftsMap.set(entityKey, val);
            if (nextMentions.length > 0) {
              sessionSelectedMentionsMap.set(entityKey, nextMentions);
            } else {
              sessionSelectedMentionsMap.delete(entityKey);
            }
          } else {
            sessionDraftsMap.delete(entityKey);
            sessionSelectedMentionsMap.delete(entityKey);
          }
        },
        [entityKey]
      );

      useImperativeHandle(
        ref,
        () => ({
          focus: () => {
            textareaRef.current?.focus();
          },
          insertText: (snippet: string) => {
            const cleanSnippet = snippet.trim();
            if (!cleanSnippet) return;
            const curr = textRef.current;
            let nextText: string;
            let nextCaret: number;
            if (!curr.trim()) {
              nextText = cleanSnippet;
              nextCaret = cleanSnippet.length;
            } else {
              const pos = Math.max(0, Math.min(caretPosRef.current, curr.length));
              const before = curr.slice(0, pos);
              const after = curr.slice(pos);
              const prefixSep =
                before.length === 0
                  ? ""
                  : before.endsWith("\n\n")
                    ? ""
                    : before.endsWith("\n")
                      ? "\n"
                      : "\n\n";
              const suffixSep = after.length === 0 ? "" : after.startsWith("\n") ? "" : "\n";
              nextText = `${before}${prefixSep}${cleanSnippet}${suffixSep}${after}`;
              nextCaret = before.length + prefixSep.length + cleanSnippet.length;
            }
            updateText(nextText);
            caretPosRef.current = nextCaret;
            setCaretPos(nextCaret);
            setDismissedMentionStart(null);
            requestAnimationFrame(() => {
              const el = textareaRef.current;
              if (el) {
                el.focus();
                el.setSelectionRange(nextCaret, nextCaret);
              }
            });
          },
          insertInlineText: (snippet: string) => {
            if (!snippet) return;
            const curr = textRef.current;
            const pos = Math.max(0, Math.min(caretPosRef.current, curr.length));
            const nextText = `${curr.slice(0, pos)}${snippet}${curr.slice(pos)}`;
            const nextCaret = pos + snippet.length;
            updateText(nextText);
            caretPosRef.current = nextCaret;
            setCaretPos(nextCaret);
            setDismissedMentionStart(null);
            requestAnimationFrame(() => {
              const el = textareaRef.current;
              if (el) {
                el.focus();
                el.setSelectionRange(nextCaret, nextCaret);
              }
            });
          },
        }),
        [updateText]
      );

      const activeMention = useMemo(() => {
        if (!mentionParticipants?.length) return null;
        return detectActiveMentionQuery(text, caretPos);
      }, [mentionParticipants, text, caretPos]);

      const filteredMentions = useMemo(() => {
        if (!activeMention || !mentionParticipants?.length) return [];
        if (dismissedMentionStart === activeMention.start) return [];
        return filterMentionParticipants(mentionParticipants, activeMention.query);
      }, [activeMention, mentionParticipants, dismissedMentionStart]);

      const showMentionPopover = filteredMentions.length > 0;

      useEffect(() => {
        setMentionIdx(0);
      }, [activeMention?.start, activeMention?.query, filteredMentions.length]);

      const handleSelectMention = useCallback(
        (participant: GroupMentionParticipant) => {
          if (!activeMention) return;
          const label = (participant.display_name || "").trim();
          const inserted = `@${label} `;
          const nextText =
            text.slice(0, activeMention.start) + inserted + text.slice(activeMention.end);
          const nextCaret = activeMention.start + inserted.length;
          if (label && participant.mention_token?.trim()) {
            selectedMentionsRef.current = [
              ...selectedMentionsRef.current,
              {
                label,
                jid: (participant.jid || "").trim(),
                mention_token: participant.mention_token.trim(),
              },
            ];
          }
          updateText(nextText);
          setCaretPos(nextCaret);
          setMentionIdx(0);
          setDismissedMentionStart(null);
          requestAnimationFrame(() => {
            const el = textareaRef.current;
            if (el) {
              el.focus();
              el.setSelectionRange(nextCaret, nextCaret);
            }
          });
        },
        [activeMention, text, updateText]
      );

      const submitCurrentDraft = async () => {
        const trimmed = text.trim();
        if ((!trimmed && !hasPendingAttachment) || sending) return;
        setMoreMenuOpen(false);
        const targetKey = entityKey;
        const activeMentions = pruneSelectedGroupMentions(trimmed, selectedMentionsRef.current);
        const ok =
          activeMentions.length > 0
            ? await onSend(trimmed, activeMentions)
            : await onSend(trimmed);
        if (ok) {
          sessionDraftsMap.delete(targetKey);
          sessionSelectedMentionsMap.delete(targetKey);
          if (prevKeyRef.current === targetKey) {
            selectedMentionsRef.current = [];
            setText("");
            setCaretPos(0);
            setDismissedMentionStart(null);
          }
        }
      };

      const handleFormSubmit = (e: React.FormEvent) => {
        e.preventDefault();
        void submitCurrentDraft();
      };

      const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
        if (showMentionPopover) {
          if (e.key === "ArrowDown") {
            e.preventDefault();
            setMentionIdx((prev) => (prev + 1) % filteredMentions.length);
            return;
          }
          if (e.key === "ArrowUp") {
            e.preventDefault();
            setMentionIdx(
              (prev) => (prev - 1 + filteredMentions.length) % filteredMentions.length
            );
            return;
          }
          if (
            (e.key === "Enter" || e.key === "Tab") &&
            !e.shiftKey &&
            !e.nativeEvent.isComposing
          ) {
            e.preventDefault();
            const chosen = filteredMentions[Math.min(mentionIdx, filteredMentions.length - 1)];
            if (chosen) handleSelectMention(chosen);
            return;
          }
          if (e.key === "Escape" && activeMention) {
            e.preventDefault();
            setDismissedMentionStart(activeMention.start);
            return;
          }
        } else if (e.key === "Escape" && moreMenuOpen) {
          e.preventDefault();
          e.stopPropagation();
          setMoreMenuOpen(false);
          return;
        } else if (e.key === "Escape" && hasActiveReply && onCancelReply) {
          e.preventDefault();
          onCancelReply();
          return;
        }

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
        setMoreMenuOpen(false);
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
        <div ref={moreMenuContainerRef} className="relative shrink-0">
          {moreMenuOpen && (
            <div
              role="toolbar"
              aria-label="Opções de anexo e compartilhamento"
              data-testid="composer-more-options-bar"
              className="absolute bottom-full left-0 mb-2 z-30 flex flex-wrap sm:flex-nowrap items-center gap-1.5 rounded-xl border border-border bg-card p-1.5 shadow-lg animate-in fade-in zoom-in-95 duration-150"
            >
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => {
                  setMoreMenuOpen(false);
                  onOpenLocalFilePicker();
                }}
                disabled={sending}
                title="Anexar foto, vídeo, áudio ou documento do computador"
                aria-label="Anexar arquivo"
                className="h-8 px-2.5 text-xs gap-1.5 whitespace-nowrap"
              >
                <IconPaperclip size={15} className="text-primary shrink-0" />
                <span>Anexar</span>
              </Button>

              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => {
                  setMoreMenuOpen(false);
                  onOpenStoragePicker();
                }}
                disabled={sending}
                title="Escolher arquivo já existente no App Arquivos (ARQ-XXXX)"
                aria-label="Escolher de Arquivos"
                className="h-8 px-2.5 text-xs gap-1.5 whitespace-nowrap"
              >
                <IconFolders size={15} className="text-primary shrink-0" />
                <span>Arquivos</span>
              </Button>

              {onOpenContactStampPicker ? (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    setMoreMenuOpen(false);
                    onOpenContactStampPicker();
                  }}
                  disabled={sending}
                  title="Compartilhar contato (Carimbo)"
                  aria-label="Compartilhar contato"
                  data-testid="composer-share-contact-btn"
                  className="h-8 px-2.5 text-xs gap-1.5 whitespace-nowrap"
                >
                  <IconAddressBook size={15} className="text-primary shrink-0" />
                  <span>Contato</span>
                </Button>
              ) : null}
            </div>
          )}

          <Button
            type="button"
            variant={moreMenuOpen ? "default" : "outline"}
            size="sm"
            onClick={() => setMoreMenuOpen((prev) => !prev)}
            disabled={sending}
            title={
              moreMenuOpen
                ? "Fechar opções"
                : "Mais opções (Anexar, Arquivos, Contato)"
            }
            aria-label="Mais opções"
            aria-expanded={moreMenuOpen}
            data-testid="composer-more-options-btn"
            className="h-9 w-9 p-0 shrink-0"
          >
            <IconPlus
              size={16}
              className={cn(
                "transition-transform duration-150",
                moreMenuOpen && "rotate-45"
              )}
            />
          </Button>
        </div>

        <div className="relative shrink-0">
          <ChatEmojiStickerPopover
            open={emojiPopoverOpen}
            onClose={() => setEmojiPopoverOpen(false)}
            workspaceId={workspaceId || ""}
            mode={onSelectSticker ? "both" : "emoji-only"}
            recentScopeKey={workspaceId || "global"}
            ignoreOutsideRef={emojiButtonRef}
            canManagePacks={canManageStickers}
            onSelectEmoji={(emoji) => {
              const curr = textRef.current;
              const pos = Math.max(0, Math.min(caretPosRef.current, curr.length));
              const nextText = `${curr.slice(0, pos)}${emoji}${curr.slice(pos)}`;
              const nextCaret = pos + emoji.length;
              updateText(nextText);
              caretPosRef.current = nextCaret;
              setCaretPos(nextCaret);
              setDismissedMentionStart(null);
              requestAnimationFrame(() => {
                const el = textareaRef.current;
                if (el) {
                  el.focus();
                  el.setSelectionRange(nextCaret, nextCaret);
                }
              });
            }}
            onSelectSticker={onSelectSticker}
            onOpenPackManager={onOpenStickerPackManager}
            onSaveReceivedSticker={onSaveReceivedSticker}
          />
          <Button
            ref={emojiButtonRef}
            type="button"
            variant={emojiPopoverOpen ? "default" : "outline"}
            size="sm"
            onClick={() => {
              setMoreMenuOpen(false);
              setEmojiPopoverOpen((prev) => !prev);
            }}
            disabled={sending}
            title="Emojis e figurinhas"
            aria-label="Emojis e figurinhas"
            aria-expanded={emojiPopoverOpen}
            data-testid="composer-emoji-sticker-btn"
            className="h-9 w-9 p-0 shrink-0"
          >
            <IconMoodSmile size={16} />
          </Button>
        </div>

        {onStartVoiceRecording ? (
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => {
              setMoreMenuOpen(false);
              onStartVoiceRecording();
            }}
            disabled={sending}
            title="Gravar nota de voz (PTT)"
            aria-label="Gravar nota de voz"
            className="h-9 w-9 p-0 shrink-0"
          >
            <IconMicrophone size={16} />
          </Button>
        ) : null}

        <div className="relative flex-1 min-w-0 flex items-center">
          {showMentionPopover && (
            <ChatMentionAutocompletePopover
              workspaceId={workspaceId}
              participants={filteredMentions}
              activeIndex={Math.min(mentionIdx, filteredMentions.length - 1)}
              onSelect={handleSelectMention}
              onHoverIndex={setMentionIdx}
            />
          )}
          <textarea
            ref={textareaRef}
            rows={1}
            value={text}
            onChange={(e) => {
              const nextVal = e.target.value;
              const nextCaret = e.target.selectionStart ?? nextVal.length;
              setDismissedMentionStart(null);
              setCaretPos(nextCaret);
              updateText(nextVal);
            }}
            onClick={(e) => {
              const el = e.currentTarget;
              setCaretPos(el.selectionStart ?? el.value.length);
            }}
            onKeyUp={(e) => {
              if (e.key === "ArrowUp" || e.key === "ArrowDown" || e.key === "Enter" || e.key === "Tab" || e.key === "Escape") {
                return;
              }
              const el = e.currentTarget;
              setCaretPos(el.selectionStart ?? el.value.length);
            }}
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
                setCaretPos(0);
                setDismissedMentionStart(null);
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
  })
);
ChatMessageComposer.displayName = "ChatMessageComposer";
