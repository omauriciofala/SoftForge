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
  IconSearch,
  IconSend,
  IconTemplate,
  IconX,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { useIsMobile } from "@/core/mobile/useIsMobile";
import { cn } from "@/lib/utils";
import {
  type ConversaMessageTemplate,
  extractCleanContactNames,
  renderMessageTemplate,
  useConversaMessageTemplates,
} from "@/features/conversa_inbox/conversaMessageTemplatesApi";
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

export interface ChatComposerTemplateContext {
  contactName?: string | null;
  workspaceName?: string | null;
  agentName?: string | null;
}

export interface ChatMessageComposerProps {
  workspaceId?: string;
  /** Identificador da conversa/grupo ativo para preservar rascunho ao alternar chats */
  entityKey: string;
  sending: boolean;
  hasPendingAttachment?: boolean;
  placeholder: string;
  mentionParticipants?: GroupMentionParticipant[];
  templateContext?: ChatComposerTemplateContext;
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
 * Calcula a altura ideal de uma <textarea> auto-expansível sem barra/setinhas de rolagem.
 * No mobile (< 768px), limita a ~5 linhas (120px) para preservar visibilidade acima do teclado virtual.
 */
export function applySeamlessAutoGrow(
  el: HTMLTextAreaElement | null,
  isMobile = false
): void {
  if (!el) return;
  el.style.height = "auto";
  const minPx = isMobile ? 24 : 36;
  const maxPx = isMobile
    ? 120
    : typeof window !== "undefined" && window.innerHeight > 0
      ? Math.max(180, Math.round(window.innerHeight * 0.42))
      : 280;
  const rawScroll = el.scrollHeight;
  const nextHeight = Math.min(Math.max(rawScroll, minPx), maxPx);
  el.style.height = `${nextHeight}px`;
  el.style.overflowY = rawScroll > maxPx ? "auto" : "hidden";
}

export interface ActiveSlashTemplateQuery {
  start: number;
  end: number;
  query: string;
}

/**
 * Detecta se o cursor está digitando um atalho `/consulta` de template de mensagem.
 * Só ativa quando `/` está no início do texto ou precedido por espaço/quebra de linha.
 */
export function detectActiveSlashTemplateQuery(
  text: string,
  caretIndex: number
): ActiveSlashTemplateQuery | null {
  if (!text || caretIndex <= 0) return null;
  const clampedCaret = Math.min(caretIndex, text.length);
  const beforeCaret = text.slice(0, clampedCaret);
  const slashIdx = beforeCaret.lastIndexOf("/");
  if (slashIdx < 0) return null;
  if (slashIdx > 0 && !/\s/.test(beforeCaret[slashIdx - 1])) {
    return null;
  }
  const query = beforeCaret.slice(slashIdx + 1);
  if (/[\s\r\n]/.test(query) || query.length > 40) {
    return null;
  }
  return {
    start: slashIdx,
    end: clampedCaret,
    query,
  };
}

function filterComposerTemplates(
  templates: ConversaMessageTemplate[],
  query: string
): ConversaMessageTemplate[] {
  const clean = query.trim().toLowerCase();
  if (!clean) return templates;
  return templates.filter(
    (t) =>
      (t.shortcut || "").toLowerCase().includes(clean) ||
      t.title.toLowerCase().includes(clean) ||
      t.body.toLowerCase().includes(clean)
  );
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
        templateContext,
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
      const isMobile = useIsMobile();
      const isMobileRef = useRef<boolean>(isMobile);
      isMobileRef.current = isMobile;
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
      const [templatesPopoverOpen, setTemplatesPopoverOpen] = useState<boolean>(false);
      const [templateSearch, setTemplateSearch] = useState<string>("");
      const [slashIdx, setSlashIdx] = useState<number>(0);
      const [dismissedSlashStart, setDismissedSlashStart] = useState<number | null>(null);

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
        setTemplatesPopoverOpen(false);
        setTemplateSearch("");
        setSlashIdx(0);
        setDismissedSlashStart(null);
      }, [entityKey]);

      useEffect(() => {
        if (!moreMenuOpen && !templatesPopoverOpen) return;
        const handleOutsideMouseDown = (ev: MouseEvent) => {
          if (
            moreMenuContainerRef.current &&
            !moreMenuContainerRef.current.contains(ev.target as Node)
          ) {
            setMoreMenuOpen(false);
            setTemplatesPopoverOpen(false);
          }
        };
        const handleWindowKeyDown = (ev: KeyboardEvent) => {
          if (ev.key === "Escape") {
            ev.preventDefault();
            setMoreMenuOpen(false);
            setTemplatesPopoverOpen(false);
          }
        };
        document.addEventListener("mousedown", handleOutsideMouseDown);
        window.addEventListener("keydown", handleWindowKeyDown);
        return () => {
          document.removeEventListener("mousedown", handleOutsideMouseDown);
          window.removeEventListener("keydown", handleWindowKeyDown);
        };
      }, [moreMenuOpen, templatesPopoverOpen]);

      useLayoutEffect(() => {
        applySeamlessAutoGrow(textareaRef.current, isMobile);
      }, [text, entityKey, isMobile]);

      useEffect(() => {
        const onResize = () => applySeamlessAutoGrow(textareaRef.current, isMobileRef.current);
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

      const activeSlash = useMemo(() => {
        if (!workspaceId) return null;
        return detectActiveSlashTemplateQuery(text, caretPos);
      }, [workspaceId, text, caretPos]);

      const shouldLoadTemplates = Boolean(workspaceId) && (templatesPopoverOpen || activeSlash !== null);
      const { data: loadedTemplates = [], isLoading: loadingTemplates } =
        useConversaMessageTemplates(workspaceId, shouldLoadTemplates);

      const composerTemplates = useMemo(
        () => loadedTemplates.filter((t) => !t.is_system && t.is_active),
        [loadedTemplates]
      );

      const filteredSlashTemplates = useMemo(() => {
        if (!activeSlash) return [];
        if (dismissedSlashStart === activeSlash.start) return [];
        return filterComposerTemplates(composerTemplates, activeSlash.query);
      }, [activeSlash, dismissedSlashStart, composerTemplates]);

      const filteredPopoverTemplates = useMemo(
        () => filterComposerTemplates(composerTemplates, templateSearch),
        [composerTemplates, templateSearch]
      );

      const showSlashTemplatePopover =
        !showMentionPopover &&
        activeSlash !== null &&
        dismissedSlashStart !== activeSlash.start &&
        (loadingTemplates || filteredSlashTemplates.length > 0);

      useEffect(() => {
        setMentionIdx(0);
      }, [activeMention?.start, activeMention?.query, filteredMentions.length]);

      useEffect(() => {
        setSlashIdx(0);
      }, [activeSlash?.start, activeSlash?.query, filteredSlashTemplates.length]);

      const renderTemplateForComposer = useCallback(
        (tpl: ConversaMessageTemplate): string => {
          const { fullName, firstName } = extractCleanContactNames(
            templateContext?.contactName
          );
          return renderMessageTemplate(tpl.body, {
            nome_contato: fullName,
            primeiro_nome: firstName,
            empresa: templateContext?.workspaceName || "",
            atendente: templateContext?.agentName || "",
          });
        },
        [templateContext?.contactName, templateContext?.workspaceName, templateContext?.agentName]
      );

      const handleSelectSlashTemplate = useCallback(
        (tpl: ConversaMessageTemplate) => {
          if (!activeSlash) return;
          const rendered = renderTemplateForComposer(tpl);
          const before = text.slice(0, activeSlash.start);
          const after = text.slice(activeSlash.end);
          const nextText = `${before}${rendered}${after}`;
          const nextCaret = before.length + rendered.length;
          updateText(nextText);
          setCaretPos(nextCaret);
          setSlashIdx(0);
          setDismissedSlashStart(null);
          requestAnimationFrame(() => {
            const el = textareaRef.current;
            if (el) {
              el.focus();
              el.setSelectionRange(nextCaret, nextCaret);
            }
          });
        },
        [activeSlash, renderTemplateForComposer, text, updateText]
      );

      const handleSelectPopoverTemplate = useCallback(
        (tpl: ConversaMessageTemplate) => {
          const rendered = renderTemplateForComposer(tpl);
          const curr = textRef.current;
          const pos = Math.max(0, Math.min(caretPosRef.current, curr.length));
          const before = curr.slice(0, pos);
          const after = curr.slice(pos);
          const sep = before.length > 0 && !/\s$/.test(before) ? " " : "";
          const nextText = `${before}${sep}${rendered}${after}`;
          const nextCaret = before.length + sep.length + rendered.length;
          updateText(nextText);
          caretPosRef.current = nextCaret;
          setCaretPos(nextCaret);
          setTemplatesPopoverOpen(false);
          setTemplateSearch("");
          requestAnimationFrame(() => {
            const el = textareaRef.current;
            if (el) {
              el.focus();
              el.setSelectionRange(nextCaret, nextCaret);
            }
          });
        },
        [renderTemplateForComposer, updateText]
      );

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
        } else if (showSlashTemplatePopover && filteredSlashTemplates.length > 0) {
          if (e.key === "ArrowDown") {
            e.preventDefault();
            setSlashIdx((prev) => (prev + 1) % filteredSlashTemplates.length);
            return;
          }
          if (e.key === "ArrowUp") {
            e.preventDefault();
            setSlashIdx(
              (prev) =>
                (prev - 1 + filteredSlashTemplates.length) % filteredSlashTemplates.length
            );
            return;
          }
          if (
            (e.key === "Enter" || e.key === "Tab") &&
            !e.shiftKey &&
            !e.nativeEvent.isComposing
          ) {
            e.preventDefault();
            const chosen =
              filteredSlashTemplates[Math.min(slashIdx, filteredSlashTemplates.length - 1)];
            if (chosen) handleSelectSlashTemplate(chosen);
            return;
          }
          if (e.key === "Escape" && activeSlash) {
            e.preventDefault();
            setDismissedSlashStart(activeSlash.start);
            return;
          }
        } else if (e.key === "Escape" && (moreMenuOpen || templatesPopoverOpen)) {
          e.preventDefault();
          e.stopPropagation();
          setMoreMenuOpen(false);
          setTemplatesPopoverOpen(false);
          return;
        } else if (e.key === "Escape" && hasActiveReply && onCancelReply) {
          e.preventDefault();
          onCancelReply();
          return;
        }

        if (
          !isMobile &&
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

    const hasDraftOrAttachment = Boolean(text.trim()) || hasPendingAttachment;
    const canSend = hasDraftOrAttachment && !sending;
    const showMobileSendAction = hasDraftOrAttachment || !onStartVoiceRecording;

    const handleInsertEmoji = (emoji: string) => {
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
    };

    const handleTextareaChange = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
      const nextVal = e.target.value;
      const nextCaret = e.target.selectionStart ?? nextVal.length;
      setDismissedMentionStart(null);
      setDismissedSlashStart(null);
      setCaretPos(nextCaret);
      updateText(nextVal);
    };

    const handleTextareaClick = (e: React.MouseEvent<HTMLTextAreaElement>) => {
      const el = e.currentTarget;
      setCaretPos(el.selectionStart ?? el.value.length);
    };

    const handleTextareaKeyUp = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
      if (
        e.key === "ArrowUp" ||
        e.key === "ArrowDown" ||
        e.key === "Enter" ||
        e.key === "Tab" ||
        e.key === "Escape"
      ) {
        return;
      }
      const el = e.currentTarget;
      setCaretPos(el.selectionStart ?? el.value.length);
    };

    const moreOptionsToolbar = moreMenuOpen ? (
      <div
        role="toolbar"
        aria-label="Opções de anexo e compartilhamento"
        data-testid="composer-more-options-bar"
        className={cn(
          "absolute bottom-full mb-2 z-30 flex items-center gap-1.5 border border-border bg-card shadow-lg animate-in fade-in zoom-in-95 duration-150",
          isMobile
            ? "inset-x-0 w-full flex-wrap justify-around rounded-2xl p-2"
            : "left-0 flex-wrap sm:flex-nowrap rounded-xl p-1.5"
        )}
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

        {workspaceId ? (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => {
              setMoreMenuOpen(false);
              setEmojiPopoverOpen(false);
              setTemplatesPopoverOpen(true);
            }}
            disabled={sending}
            title="Inserir template de mensagem (/)"
            aria-label="Templates de Mensagens"
            data-testid="composer-templates-btn"
            className="h-8 px-2.5 text-xs gap-1.5 whitespace-nowrap"
          >
            <IconTemplate size={15} className="text-primary shrink-0" />
            <span>Templates</span>
          </Button>
        ) : null}
      </div>
    ) : null;

    const templatesPopover = templatesPopoverOpen ? (
      <div
        role="dialog"
        aria-label="Inserir template de mensagem"
        data-testid="composer-templates-popover"
        className={cn(
          "absolute bottom-full mb-2 z-30 border border-border bg-card shadow-xl rounded-xl p-2.5 space-y-2 animate-in fade-in zoom-in-95 duration-150",
          isMobile ? "inset-x-0 w-full" : "left-0 w-80"
        )}
      >
        <div className="flex items-center justify-between gap-2">
          <div className="text-[11px] font-semibold text-foreground flex items-center gap-1.5">
            <IconTemplate size={14} className="text-primary" />
            <span>Templates de Mensagens</span>
          </div>
          <button
            type="button"
            onClick={() => setTemplatesPopoverOpen(false)}
            aria-label="Fechar templates"
            className="text-muted-foreground hover:text-foreground p-0.5"
          >
            <IconX size={13} />
          </button>
        </div>

        <ClearableInput
          placeholder="Buscar template ou /atalho..."
          leftIcon={<IconSearch size={13} />}
          value={templateSearch}
          onChange={(e) => setTemplateSearch(e.target.value)}
          onClear={() => setTemplateSearch("")}
          className="h-7 text-xs"
        />

        <div className="max-h-52 overflow-y-auto divide-y divide-border/50 rounded-md border border-border/70 bg-background">
          {loadingTemplates ? (
            <div className="p-3 text-center text-xs text-muted-foreground">
              Carregando templates...
            </div>
          ) : filteredPopoverTemplates.length === 0 ? (
            <div className="p-3 text-center text-xs text-muted-foreground">
              Nenhum template encontrado.
            </div>
          ) : (
            filteredPopoverTemplates.map((tpl) => (
              <button
                key={tpl.id}
                type="button"
                onClick={() => handleSelectPopoverTemplate(tpl)}
                data-testid={`composer-template-option-${tpl.key}`}
                className="w-full text-left px-2.5 py-2 hover:bg-muted/60 transition-colors space-y-0.5"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-xs text-foreground truncate">
                    {tpl.title}
                  </span>
                  {tpl.shortcut ? (
                    <span className="font-mono text-[10px] text-primary shrink-0">
                      /{tpl.shortcut}
                    </span>
                  ) : null}
                </div>
                <p className="text-[11px] text-muted-foreground truncate">{tpl.body}</p>
              </button>
            ))
          )}
        </div>
      </div>
    ) : null;

    const slashTemplatePopover = showSlashTemplatePopover ? (
      <div
        role="listbox"
        aria-label="Sugestões de templates"
        data-testid="composer-slash-template-popover"
        className="absolute bottom-full left-0 right-0 mb-1.5 z-30 rounded-xl border border-border bg-card shadow-xl overflow-hidden animate-in fade-in zoom-in-95 duration-150"
      >
        <div className="px-2.5 py-1.5 border-b border-border bg-muted/30 text-[10px] font-mono uppercase tracking-wider text-muted-foreground flex items-center justify-between">
          <span>Templates de Mensagens</span>
          <span>↑↓ navegar · Enter inserir · Esc fechar</span>
        </div>
        <div className="max-h-48 overflow-y-auto divide-y divide-border/50">
          {loadingTemplates && filteredSlashTemplates.length === 0 ? (
            <div className="px-3 py-2 text-xs text-muted-foreground">
              Carregando templates...
            </div>
          ) : (
            filteredSlashTemplates.map((tpl, idx) => {
              const active = idx === Math.min(slashIdx, filteredSlashTemplates.length - 1);
              return (
                <button
                  key={tpl.id}
                  type="button"
                  role="option"
                  aria-selected={active}
                  onMouseEnter={() => setSlashIdx(idx)}
                  onMouseDown={(ev) => {
                    ev.preventDefault();
                    handleSelectSlashTemplate(tpl);
                  }}
                  data-testid={`composer-slash-option-${tpl.key}`}
                  className={cn(
                    "w-full text-left px-3 py-2 transition-colors flex items-start justify-between gap-3",
                    active ? "bg-primary/10 text-foreground" : "hover:bg-muted/50"
                  )}
                >
                  <div className="min-w-0 space-y-0.5">
                    <div className="font-semibold text-xs text-foreground truncate">
                      {tpl.title}
                    </div>
                    <p className="text-[11px] text-muted-foreground truncate">{tpl.body}</p>
                  </div>
                  {tpl.shortcut ? (
                    <span className="font-mono text-[11px] text-primary shrink-0">
                      /{tpl.shortcut}
                    </span>
                  ) : null}
                </button>
              );
            })
          )}
        </div>
      </div>
    ) : null;

    const emojiStickerPopover = (
      <ChatEmojiStickerPopover
        open={emojiPopoverOpen}
        onClose={() => setEmojiPopoverOpen(false)}
        workspaceId={workspaceId || ""}
        mode={onSelectSticker ? "both" : "emoji-only"}
        recentScopeKey={workspaceId || "global"}
        ignoreOutsideRef={emojiButtonRef}
        fullWidthMobile={isMobile}
        canManagePacks={canManageStickers}
        onSelectEmoji={handleInsertEmoji}
        onSelectSticker={onSelectSticker}
        onOpenPackManager={onOpenStickerPackManager}
        onSaveReceivedSticker={onSaveReceivedSticker}
      />
    );

    const mentionPopover = showMentionPopover ? (
      <ChatMentionAutocompletePopover
        workspaceId={workspaceId}
        participants={filteredMentions}
        activeIndex={Math.min(mentionIdx, filteredMentions.length - 1)}
        onSelect={handleSelectMention}
        onHoverIndex={setMentionIdx}
      />
    ) : null;

    if (isMobile) {
      return (
        <div ref={moreMenuContainerRef} className="relative">
          {mentionPopover}
          {slashTemplatePopover}
          {moreOptionsToolbar}
          {templatesPopover}
          {emojiStickerPopover}
          <form
            onSubmit={handleFormSubmit}
            data-testid="mobile-chat-composer-form"
            className="flex flex-nowrap items-end gap-2"
          >
            <div
              data-testid="mobile-chat-composer-pill"
              className="flex flex-1 min-w-0 items-end gap-1 rounded-[24px] border border-input bg-background px-1.5 py-1 shadow-2xs transition-colors focus-within:ring-1 focus-within:ring-ring"
            >
              <button
                ref={emojiButtonRef}
                type="button"
                onClick={() => {
                  setMoreMenuOpen(false);
                  setEmojiPopoverOpen((prev) => !prev);
                }}
                disabled={sending}
                title="Emojis e figurinhas"
                aria-label="Emojis e figurinhas"
                aria-expanded={emojiPopoverOpen}
                data-testid="composer-emoji-sticker-btn"
                className={cn(
                  "flex h-9 w-9 shrink-0 items-center justify-center rounded-full transition-colors",
                  emojiPopoverOpen
                    ? "bg-primary text-primary-foreground"
                    : "text-muted-foreground hover:bg-muted hover:text-foreground"
                )}
              >
                <IconMoodSmile size={20} stroke={1.75} />
              </button>

              <textarea
                ref={textareaRef}
                rows={1}
                value={text}
                onChange={handleTextareaChange}
                onClick={handleTextareaClick}
                onKeyUp={handleTextareaKeyUp}
                onKeyDown={handleKeyDown}
                onPaste={handlePaste}
                disabled={sending}
                placeholder="Mensagem"
                aria-label="Mensagem"
                className="flex min-h-[24px] max-h-[120px] w-full flex-1 resize-none overflow-hidden [scrollbar-width:none] [-ms-overflow-style:none] [&::-webkit-scrollbar]:hidden border-0 bg-transparent px-1 py-1.5 text-base leading-6 placeholder:text-muted-foreground focus:outline-none disabled:cursor-not-allowed disabled:opacity-50"
              />

              <button
                type="button"
                onClick={() => {
                  setEmojiPopoverOpen(false);
                  setMoreMenuOpen((prev) => !prev);
                }}
                disabled={sending}
                title={
                  moreMenuOpen
                    ? "Fechar opções"
                    : "Mais opções (Anexar, Arquivos, Contato)"
                }
                aria-label="Mais opções"
                aria-expanded={moreMenuOpen}
                data-testid="composer-more-options-btn"
                className={cn(
                  "flex h-9 w-9 shrink-0 items-center justify-center rounded-full transition-colors",
                  moreMenuOpen
                    ? "bg-primary text-primary-foreground"
                    : "text-muted-foreground hover:bg-muted hover:text-foreground"
                )}
              >
                <IconPlus
                  size={20}
                  stroke={1.75}
                  className={cn(
                    "transition-transform duration-150",
                    moreMenuOpen && "rotate-45"
                  )}
                />
              </button>
            </div>

            {showMobileSendAction ? (
              <Button
                type="submit"
                size="sm"
                disabled={!canSend}
                aria-label="Enviar mensagem"
                title="Enviar mensagem"
                data-testid="mobile-chat-composer-action-btn"
                className="h-11 w-11 rounded-full p-0 shrink-0 shadow-sm"
              >
                <IconSend size={20} stroke={1.75} />
              </Button>
            ) : (
              <Button
                type="button"
                size="sm"
                disabled={sending}
                onClick={() => {
                  setMoreMenuOpen(false);
                  setEmojiPopoverOpen(false);
                  onStartVoiceRecording?.();
                }}
                aria-label="Gravar nota de voz"
                title="Gravar nota de voz (PTT)"
                data-testid="mobile-chat-composer-action-btn"
                className="h-11 w-11 rounded-full p-0 shrink-0 shadow-sm"
              >
                <IconMicrophone size={20} stroke={1.75} />
              </Button>
            )}
          </form>
        </div>
      );
    }

    return (
      <form
        onSubmit={handleFormSubmit}
        className="flex flex-wrap md:flex-nowrap items-end gap-1.5"
      >
        <div ref={moreMenuContainerRef} className="relative shrink-0">
          {moreOptionsToolbar}
          {templatesPopover}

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
          {emojiStickerPopover}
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
          {mentionPopover}
          {slashTemplatePopover}
          <textarea
            ref={textareaRef}
            rows={1}
            value={text}
            onChange={handleTextareaChange}
            onClick={handleTextareaClick}
            onKeyUp={handleTextareaKeyUp}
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
