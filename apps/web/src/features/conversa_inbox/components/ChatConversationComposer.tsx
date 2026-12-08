import React, {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
} from "react";
import {
  IconAlertTriangle,
  IconPlayerStopFilled,
  IconSend,
  IconTrash,
  IconX,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { useIsMobile } from "@/core/mobile/useIsMobile";
import {
  ChatAttachmentPreviewStage,
  type QueuedChatAttachment,
  readFilesToAttachments,
  storedFileToAttachment,
} from "@/features/conversa_inbox/components/ChatAttachmentPreviewStage";
import {
  type ChatComposerTemplateContext,
  ChatMessageComposer,
  type ChatMessageComposerHandle,
  consumeComposerDraft,
  consumeComposerSelectedMentions,
  restoreComposerDraft,
} from "@/features/conversa_inbox/components/ChatMessageComposer";
import {
  ChatReplyComposerBanner,
  compileGroupMentionsForSend,
  type GroupMentionParticipant,
  type QuotedReplyDraft,
  type SelectedGroupMention,
} from "@/features/conversa_inbox/components/chatReplyAndMentionUtils";
import { ContactStampPickerModal } from "@/features/conversa_inbox/components/ContactStampPickerModal";
import {
  ChatStickerSaveToPackModal,
  type ChatStickerSaveToPackTarget,
} from "@/features/conversa_inbox/components/ChatStickerSaveToPackModal";
import { StickerPackManagerModal } from "@/features/conversa_inbox/components/StickerPackManagerModal";
import {
  conversaStickersKeys,
  type ConversaStickerStandaloneItem,
} from "@/features/conversa_inbox/conversaStickersApi";
import { useOptionalQueryClient } from "@/features/conversa_favorites/conversaFavoritesApi";
import { StorageFilePickerModal } from "@/features/storage/StorageFilePickerModal";

export interface ChatConversationComposerHandle {
  enqueueDroppedFiles: (files: File[]) => void;
  focusInput: () => void;
  insertText: (snippet: string) => void;
}

export interface ChatConversationComposerProps {
  workspaceId: string;
  /** ID da thread (/crm/inbox) ou do grupo (/crm/grupos) para isolar rascunho e fila */
  entityKey: string;
  /** Endpoint POST de destino (ex.: .../conversa/threads/{id}/messages ou .../conversa/groups/{id}/messages) */
  postMessagesUrl: string;
  /** Resolver opcional assíncrono para abrir/reabrir conversa antes do POST de envio */
  resolvePostMessagesUrl?: () => Promise<string | null>;
  /** Nome opcional do remetente autenticado (enviado quando preenchido, ex.: /crm/grupos) */
  senderName?: string;
  placeholder?: string;
  /** Participantes do grupo disponíveis para menção com `@` (/crm/grupos) */
  mentionParticipants?: GroupMentionParticipant[];
  /** Contexto opcional para interpolação automática de variáveis em Templates de Mensagens */
  templateContext?: ChatComposerTemplateContext;
  /** Mensagem sendo respondida/citada estilo WhatsApp Web */
  replyTarget?: QuotedReplyDraft | null;
  onCancelReply?: () => void;
  /** Slot opcional para substituir a caixa de digitação em estados bloqueados (ex.: janela 24h HSM no Inbox) */
  blockedSlot?: React.ReactNode;
  externalError?: string | null;
  onClearExternalError?: () => void;
  /** Callback executado antes/depois do POST para exibir estado otimista `pending` (relógio) */
  onOptimisticSendStart?: (draft: { tempId: string; body: string; createdAt: string }) => void;
  onOptimisticSendEnd?: (tempId: string) => void;
  /** Callback executado após envio bem-sucedido (ou envio parcial em lotes de anexos) */
  onMessageSent?: () => Promise<void> | void;
  /** Permite gerenciar pacotes de figurinhas (ocultado para VIEWER) */
  canManageStickers?: boolean;
}

function extractApiErrorMessage(err: unknown, fallback: string): string {
  if (typeof err === "object" && err !== null) {
    const resp = (
      err as {
        response?: {
          data?: {
            message?: unknown;
            error?: { message?: unknown };
          };
        };
      }
    ).response;
    const msg = resp?.data?.message ?? resp?.data?.error?.message;
    if (typeof msg === "string" && msg.trim()) {
      return msg.trim();
    }
  }
  return fallback;
}

/**
 * Componente único completo de composição e envio de mensagens para /crm/inbox e /crm/grupos:
 * - Digitação isolada 60fps com rascunhos por conversa/grupo (<ChatMessageComposer />)
 * - Gravação de nota de voz (PTT) via MediaRecorder
 * - Fila e palco de pré-visualização de múltiplos anexos (<ChatAttachmentPreviewStage />)
 * - Ctrl+V, Drag & Drop, seleção de arquivo local e seleção do App Arquivos
 */
export const ChatConversationComposer = forwardRef<
  ChatConversationComposerHandle,
  ChatConversationComposerProps
>(
  (
    {
      workspaceId,
      entityKey,
      postMessagesUrl,
      resolvePostMessagesUrl,
      senderName,
      placeholder = "Digite sua mensagem (Enter envia · Shift+Enter quebra linha)...",
      mentionParticipants,
      templateContext,
      replyTarget,
      onCancelReply,
      blockedSlot,
      externalError,
      onClearExternalError,
      onOptimisticSendStart,
      onOptimisticSendEnd,
      onMessageSent,
      canManageStickers = true,
    },
    ref
  ) => {
    const queryClient = useOptionalQueryClient();
    const isMobile = useIsMobile();
    const [sending, setSending] = useState(false);
    const [composerError, setComposerError] = useState<string | null>(null);
    const [queuedAttachments, setQueuedAttachments] = useState<QueuedChatAttachment[]>([]);
    const [activeAttachmentIdx, setActiveAttachmentIdx] = useState<number>(0);
    const [pickerOpen, setPickerOpen] = useState(false);
    const [contactStampOpen, setContactStampOpen] = useState(false);
    const [stickerManagerOpen, setStickerManagerOpen] = useState(false);
    const [saveStickerTarget, setSaveStickerTarget] = useState<ChatStickerSaveToPackTarget | null>(
      null
    );
    const [isRecordingVoice, setIsRecordingVoice] = useState(false);
    const [recordingSeconds, setRecordingSeconds] = useState(0);

    const fileInputRef = useRef<HTMLInputElement>(null);
    const messageComposerRef = useRef<ChatMessageComposerHandle>(null);
    const mediaRecorderRef = useRef<MediaRecorder | null>(null);
    const recordedChunksRef = useRef<Blob[]>([]);
    const recordingTimerRef = useRef<number | null>(null);

    const entityKeyRef = useRef<string>(entityKey);
    entityKeyRef.current = entityKey;
    const postMessagesUrlRef = useRef<string>(postMessagesUrl);
    postMessagesUrlRef.current = postMessagesUrl;
    const resolvePostMessagesUrlRef = useRef(resolvePostMessagesUrl);
    resolvePostMessagesUrlRef.current = resolvePostMessagesUrl;
    const senderNameRef = useRef<string | undefined>(senderName);
    senderNameRef.current = senderName;
    const mentionParticipantsRef = useRef<GroupMentionParticipant[] | undefined>(mentionParticipants);
    mentionParticipantsRef.current = mentionParticipants;
    const replyTargetRef = useRef<QuotedReplyDraft | null | undefined>(replyTarget);
    replyTargetRef.current = replyTarget;
    const onCancelReplyRef = useRef(onCancelReply);
    onCancelReplyRef.current = onCancelReply;
    const queuedAttachmentsRef = useRef<QueuedChatAttachment[]>([]);
    queuedAttachmentsRef.current = queuedAttachments;
    const onMessageSentRef = useRef(onMessageSent);
    onMessageSentRef.current = onMessageSent;

    const releaseVoiceHardware = useCallback(() => {
      if (recordingTimerRef.current) {
        window.clearInterval(recordingTimerRef.current);
        recordingTimerRef.current = null;
      }
      const rec = mediaRecorderRef.current;
      if (rec) {
        if (rec.state !== "inactive") {
          rec.onstop = null;
          rec.stop();
        }
        if (rec.stream) {
          rec.stream.getTracks().forEach((t) => t.stop());
        }
      }
      mediaRecorderRef.current = null;
      recordedChunksRef.current = [];
    }, []);

    const stopRecordingCleanup = useCallback(() => {
      releaseVoiceHardware();
      setIsRecordingVoice(false);
      setRecordingSeconds(0);
    }, [releaseVoiceHardware]);

    // Reseta anexos, erros, seletores e eventual gravação em curso ao trocar conversa/grupo
    useEffect(() => {
      stopRecordingCleanup();
      setQueuedAttachments([]);
      setActiveAttachmentIdx(0);
      setComposerError(null);
      setPickerOpen(false);
      setContactStampOpen(false);
      setStickerManagerOpen(false);
      setSaveStickerTarget(null);
    }, [entityKey, stopRecordingCleanup]);

    useEffect(() => {
      return () => {
        releaseVoiceHardware();
      };
    }, [releaseVoiceHardware]);

    const handleOpenLocalFilePicker = useCallback(() => {
      fileInputRef.current?.click();
    }, []);

    const handleOpenStoragePicker = useCallback(() => {
      setPickerOpen(true);
    }, []);

    const handleOpenContactStampPicker = useCallback(() => {
      setContactStampOpen(true);
    }, []);

    const enqueueLocalFiles = useCallback(
      async (files: File[], explicitInitialCaption?: string) => {
        if (!files.length) return;
        const targetKey = entityKeyRef.current;
        const wasEmpty = queuedAttachmentsRef.current.length === 0;
        if (explicitInitialCaption !== undefined && wasEmpty && targetKey) {
          consumeComposerDraft(targetKey);
        }
        const migratedDraft =
          explicitInitialCaption !== undefined
            ? explicitInitialCaption
            : wasEmpty && targetKey
              ? consumeComposerDraft(targetKey)
              : "";
        const migratedMentions =
          migratedDraft && wasEmpty && targetKey
            ? consumeComposerSelectedMentions(targetKey)
            : [];

        const { items, rejected } = await readFilesToAttachments(files, migratedDraft);
        if (items.length > 0 && migratedMentions.length > 0) {
          items[0] = { ...items[0], captionMentions: migratedMentions };
        }
        if (entityKeyRef.current !== targetKey) {
          if (migratedDraft && targetKey) {
            restoreComposerDraft(targetKey, migratedDraft, migratedMentions);
          }
          return;
        }

        if (rejected.length > 0) {
          setComposerError(
            `Arquivo(s) acima do limite de 25 MB ignorado(s): ${rejected.join(", ")}.`
          );
        } else {
          setComposerError(null);
        }

        if (items.length === 0) {
          if (migratedDraft && targetKey) {
            restoreComposerDraft(targetKey, migratedDraft, migratedMentions);
          }
          return;
        }

        const startIdx = queuedAttachmentsRef.current.length;
        setQueuedAttachments((prev) => [...prev, ...items]);
        setActiveAttachmentIdx(startIdx);
      },
      []
    );

    useImperativeHandle(
      ref,
      () => ({
        enqueueDroppedFiles: (files: File[]) => {
          void enqueueLocalFiles(files);
        },
        focusInput: () => {
          messageComposerRef.current?.focus();
        },
        insertText: (snippet: string) => {
          messageComposerRef.current?.insertText(snippet);
          messageComposerRef.current?.focus();
        },
      }),
      [enqueueLocalFiles]
    );

    const handleFileSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
      const selected = Array.from(e.target.files || []);
      e.target.value = "";
      if (!selected.length) return;
      void enqueueLocalFiles(selected);
    };

    const handlePasteComposerFiles = useCallback(
      (files: File[], currentDraft: string) => {
        void enqueueLocalFiles(files, currentDraft);
      },
      [enqueueLocalFiles]
    );

    const handlePasteStageFiles = useCallback(
      (files: File[]) => {
        void enqueueLocalFiles(files, "");
      },
      [enqueueLocalFiles]
    );

    const handleUpdateAttachmentCaption = useCallback(
      (id: string, caption: string, captionMentions?: SelectedGroupMention[]) => {
        setQueuedAttachments((prev) =>
          prev.map((item) =>
            item.id === id
              ? {
                  ...item,
                  caption,
                  captionMentions:
                    captionMentions !== undefined ? captionMentions : item.captionMentions,
                }
              : item
          )
        );
      },
      []
    );

    const handleRemoveQueuedAttachment = useCallback((id: string) => {
      const current = queuedAttachmentsRef.current;
      const removed = current.find((item) => item.id === id);
      const next = current.filter((item) => item.id !== id);
      const key = entityKeyRef.current;
      if (next.length === 0 && removed?.caption.trim() && key) {
        restoreComposerDraft(key, removed.caption, removed.captionMentions);
      }
      setQueuedAttachments(next);
      setActiveAttachmentIdx((currIdx) =>
        Math.min(currIdx, Math.max(next.length - 1, 0))
      );
    }, []);

    const handleCancelAllAttachments = useCallback(() => {
      const firstItem = queuedAttachmentsRef.current[0];
      const firstCaption = firstItem?.caption || "";
      const key = entityKeyRef.current;
      if (key && firstCaption.trim()) {
        restoreComposerDraft(key, firstCaption, firstItem?.captionMentions);
      }
      setQueuedAttachments([]);
      setActiveAttachmentIdx(0);
    }, []);

    const handleStartVoiceRecording = useCallback(async () => {
      setComposerError(null);
      if (!navigator.mediaDevices?.getUserMedia) {
        setComposerError("Gravação de áudio não suportada neste navegador.");
        return;
      }
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        const recorder = new MediaRecorder(stream);
        recordedChunksRef.current = [];
        recorder.ondataavailable = (ev) => {
          if (ev.data && ev.data.size > 0) {
            recordedChunksRef.current.push(ev.data);
          }
        };
        recorder.start();
        mediaRecorderRef.current = recorder;
        setIsRecordingVoice(true);
        setRecordingSeconds(0);
        recordingTimerRef.current = window.setInterval(() => {
          setRecordingSeconds((prev) => prev + 1);
        }, 1000);
      } catch {
        setComposerError("Permissão de microfone negada ou dispositivo indisponível.");
      }
    }, []);

    const handleCancelVoiceRecording = useCallback(() => {
      stopRecordingCleanup();
    }, [stopRecordingCleanup]);

    const enrichPayloadWithReplyAndMentions = useCallback(
      (
        payload: Record<string, unknown>,
        rawBody: string,
        attachReply: boolean,
        selectedMentions?: SelectedGroupMention[]
      ) => {
        const activeParticipants = mentionParticipantsRef.current;
        if ((activeParticipants?.length || selectedMentions?.length) && rawBody) {
          const compiled = compileGroupMentionsForSend(
            rawBody,
            activeParticipants || [],
            selectedMentions
          );
          payload.body = compiled.body;
          if (compiled.mentionedJids.length > 0) {
            payload.mentioned_jids = compiled.mentionedJids;
          }
        }
        const activeReply = attachReply ? replyTargetRef.current : null;
        if (activeReply) {
          payload.quoted_message_id = activeReply.externalId || activeReply.messageId;
          payload.quoted_sender_name = activeReply.senderName;
          payload.quoted_text = activeReply.previewText;
          if (activeReply.quotedParticipant) {
            payload.quoted_participant = activeReply.quotedParticipant;
          }
        }
      },
      []
    );

    const handleFinishAndSendVoice = useCallback(async () => {
      const recorder = mediaRecorderRef.current;
      const targetKey = entityKeyRef.current;
      const staticTargetUrl = postMessagesUrlRef.current;
      const activeResolver = resolvePostMessagesUrlRef.current;
      const activeSender = senderNameRef.current?.trim();
      if (!recorder || !targetKey || (!staticTargetUrl && !activeResolver)) {
        stopRecordingCleanup();
        return;
      }
      const chunksSnapshot = [...recordedChunksRef.current];
      const mime = recorder.mimeType || "audio/ogg; codecs=opus";
      setSending(true);
      recorder.onstop = async () => {
        const blob = new Blob(
          recordedChunksRef.current.length ? recordedChunksRef.current : chunksSnapshot,
          { type: mime }
        );
        stopRecordingCleanup();
        const reader = new FileReader();
        reader.onloadend = async () => {
          const base64 = typeof reader.result === "string" ? reader.result : "";
          if (!base64) {
            setSending(false);
            return;
          }
          try {
            const targetUrl = activeResolver
              ? await activeResolver()
              : staticTargetUrl;
            if (!targetUrl) {
              setComposerError("Não foi possível identificar a conversa de destino.");
              return;
            }
            const payload: Record<string, unknown> = {
              body: "[audio]",
              message_type: "audio",
              media_data: base64,
              media_filename: `nota-de-voz-${Date.now()}.ogg`,
              media_mime_type: blob.type || "audio/ogg",
              is_voice_note: true,
            };
            if (activeSender) {
              payload.sender_name = activeSender;
            }
            enrichPayloadWithReplyAndMentions(payload, "", true);
            await AXIOS_INSTANCE.post(targetUrl, payload);
            onCancelReplyRef.current?.();
            await onMessageSentRef.current?.();
          } catch (err: unknown) {
            setComposerError(extractApiErrorMessage(err, "Falha ao enviar nota de voz."));
          } finally {
            setSending(false);
          }
        };
        reader.readAsDataURL(blob);
      };
      if (recorder.state !== "inactive") {
        recorder.stop();
      }
    }, [stopRecordingCleanup, enrichPayloadWithReplyAndMentions]);

    const handleSendTextMessage = useCallback(
      async (
        text: string,
        selectedMentions?: SelectedGroupMention[]
      ): Promise<boolean> => {
        const staticTargetUrl = postMessagesUrlRef.current;
        const activeResolver = resolvePostMessagesUrlRef.current;
        const activeSender = senderNameRef.current?.trim();
        if ((!staticTargetUrl && !activeResolver) || !text.trim()) return false;
        const tempId = `optimistic-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
        onOptimisticSendStart?.({
          tempId,
          body: text.trim(),
          createdAt: new Date().toISOString(),
        });
        setSending(true);
        setComposerError(null);
        try {
          const targetUrl = activeResolver
            ? await activeResolver()
            : staticTargetUrl;
          if (!targetUrl) {
            setComposerError("Não foi possível iniciar ou localizar a conversa.");
            return false;
          }
          const payload: Record<string, unknown> = {
            body: text.trim(),
            message_type: "text",
          };
          if (activeSender) {
            payload.sender_name = activeSender;
          }
          enrichPayloadWithReplyAndMentions(
            payload,
            text.trim(),
            true,
            selectedMentions
          );
          await AXIOS_INSTANCE.post(targetUrl, payload);
          onCancelReplyRef.current?.();
          await onMessageSentRef.current?.();
          return true;
        } catch (err: unknown) {
          setComposerError(
            extractApiErrorMessage(err, "Não foi possível enviar a mensagem.")
          );
          return false;
        } finally {
          onOptimisticSendEnd?.(tempId);
          setSending(false);
        }
      },
      [enrichPayloadWithReplyAndMentions]
    );

    const handleSendSticker = useCallback(
      async (sticker: { storedFileId: string; mediaUrl: string }) => {
        const staticTargetUrl = postMessagesUrlRef.current;
        const activeResolver = resolvePostMessagesUrlRef.current;
        const activeSender = senderNameRef.current?.trim();
        if (!staticTargetUrl && !activeResolver) return;
        setSending(true);
        setComposerError(null);
        try {
          const targetUrl = activeResolver
            ? await activeResolver()
            : staticTargetUrl;
          if (!targetUrl) {
            setComposerError("Não foi possível iniciar ou localizar a conversa.");
            return;
          }
          const payload: Record<string, unknown> = {
            body: "",
            message_type: "sticker",
            stored_file_id: sticker.storedFileId,
          };
          if (activeSender) {
            payload.sender_name = activeSender;
          }
          enrichPayloadWithReplyAndMentions(payload, "", true);
          await AXIOS_INSTANCE.post(targetUrl, payload);
          onCancelReplyRef.current?.();
          await onMessageSentRef.current?.();
          if (queryClient && workspaceId) {
            void queryClient.invalidateQueries({
              queryKey: conversaStickersKeys.library(workspaceId),
            });
          }
        } catch (err: unknown) {
          setComposerError(
            extractApiErrorMessage(err, "Não foi possível enviar a figurinha.")
          );
        } finally {
          setSending(false);
        }
      },
      [enrichPayloadWithReplyAndMentions, queryClient, workspaceId]
    );

    const handleSendQueuedAttachments = useCallback(async () => {
      const targetKey = entityKeyRef.current;
      const staticTargetUrl = postMessagesUrlRef.current;
      const activeResolver = resolvePostMessagesUrlRef.current;
      const activeSender = senderNameRef.current?.trim();
      const queue = queuedAttachmentsRef.current;
      if (!targetKey || (!staticTargetUrl && !activeResolver) || queue.length === 0) return;

      setSending(true);
      setComposerError(null);
      const totalInitial = queue.length;
      const remaining = [...queue];
      try {
        const targetUrl = activeResolver
          ? await activeResolver()
          : staticTargetUrl;
        if (!targetUrl) {
          setComposerError("Não foi possível iniciar ou localizar a conversa.");
          return;
        }
        const imageQueue = remaining.filter((item) => item.mediaType === "image");
        let batchAlbumId: string | undefined;
        let sharedImageCaption = "";
        let sharedImageMentions: SelectedGroupMention[] | undefined;
        if (imageQueue.length >= 2) {
          batchAlbumId = `alb_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`;
          const nonEmptyCaptions = Array.from(
            new Set(imageQueue.map((item) => item.caption.trim()).filter(Boolean))
          );
          if (nonEmptyCaptions.length === 1) {
            sharedImageCaption = nonEmptyCaptions[0];
            sharedImageMentions = imageQueue.find(
              (item) => item.caption.trim() === sharedImageCaption && item.captionMentions?.length
            )?.captionMentions;
          }
        }

        let isFirstAttachment = true;
        while (remaining.length > 0) {
          const att = remaining[0];
          const isBatchImage = Boolean(batchAlbumId) && att.mediaType === "image";
          const effectiveBody =
            att.caption.trim() || (isBatchImage ? sharedImageCaption : "");
          const effectiveMentions = att.caption.trim()
            ? att.captionMentions
            : isBatchImage
              ? sharedImageMentions
              : undefined;
          const payload: Record<string, unknown> = {
            body: effectiveBody,
            message_type: att.mediaType,
            media_data: att.base64,
            stored_file_id: att.storedFileId,
            media_filename: att.name,
            media_mime_type: att.mimeType,
          };
          if (isBatchImage && batchAlbumId) {
            payload.album_id = batchAlbumId;
          }
          if (activeSender) {
            payload.sender_name = activeSender;
          }
          enrichPayloadWithReplyAndMentions(
            payload,
            effectiveBody,
            isFirstAttachment,
            effectiveMentions
          );
          await AXIOS_INSTANCE.post(targetUrl, payload);
          isFirstAttachment = false;
          remaining.shift();
        }
        onCancelReplyRef.current?.();
        await onMessageSentRef.current?.();
        if (entityKeyRef.current === targetKey) {
          setQueuedAttachments([]);
          setActiveAttachmentIdx(0);
        }
      } catch (err: unknown) {
        if (remaining.length < totalInitial) {
          await onMessageSentRef.current?.();
        }
        if (entityKeyRef.current === targetKey) {
          setQueuedAttachments(remaining);
          setActiveAttachmentIdx(0);
          setComposerError(
            extractApiErrorMessage(err, "Não foi possível enviar o(s) anexo(s).")
          );
        }
      } finally {
        setSending(false);
      }
    }, [enrichPayloadWithReplyAndMentions]);

    const activeError = composerError || externalError || null;
    const clearActiveError = () => {
      if (composerError) setComposerError(null);
      if (externalError) onClearExternalError?.();
    };

    const formattedRecordingTime = `${String(Math.floor(recordingSeconds / 60)).padStart(2, "0")}:${String(
      recordingSeconds % 60
    ).padStart(2, "0")}`;

    return (
      <>
        <input
          ref={fileInputRef}
          type="file"
          multiple
          onChange={handleFileSelect}
          className="hidden"
          aria-label="Selecionar arquivo para envio"
        />

        {queuedAttachments.length === 0 && (
          <div className="px-2 py-2 md:p-3 border-t border-border bg-card/60 space-y-2 md:space-y-2.5 shrink-0">
            {activeError && (
              <div
                role="alert"
                className="flex items-center justify-between gap-2 rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive"
              >
                <div className="flex items-center gap-2">
                  <IconAlertTriangle className="h-4 w-4 shrink-0" />
                  <span>{activeError}</span>
                </div>
                <button
                  type="button"
                  onClick={clearActiveError}
                  aria-label="Fechar alerta de erro"
                  className="text-destructive hover:opacity-80"
                >
                  <IconX size={14} />
                </button>
              </div>
            )}

            {blockedSlot ? (
              blockedSlot
            ) : isRecordingVoice ? (
              <>
                {replyTarget && onCancelReply ? (
                  <ChatReplyComposerBanner reply={replyTarget} onCancel={onCancelReply} />
                ) : null}
                {isMobile ? (
                  <div
                    data-testid="mobile-voice-recording-bar"
                    className="flex flex-nowrap items-center gap-2"
                  >
                    <div className="flex flex-1 min-w-0 items-center justify-between gap-2 rounded-[24px] border border-destructive/40 bg-destructive/5 px-2 py-1.5">
                      <button
                        type="button"
                        onClick={handleCancelVoiceRecording}
                        disabled={sending}
                        aria-label="Cancelar gravação"
                        title="Cancelar gravação"
                        className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-destructive hover:bg-destructive/10 transition-colors disabled:opacity-50"
                      >
                        <IconTrash size={18} stroke={1.75} />
                      </button>
                      <div className="flex items-center gap-2 text-sm font-medium text-destructive">
                        <span className="h-2.5 w-2.5 rounded-full bg-destructive animate-pulse" />
                        <span className="font-mono tabular-nums">{formattedRecordingTime}</span>
                      </div>
                      <span className="w-2 shrink-0" />
                    </div>
                    <Button
                      type="button"
                      size="sm"
                      onClick={() => void handleFinishAndSendVoice()}
                      disabled={sending}
                      aria-label="Enviar áudio"
                      title="Enviar áudio"
                      className="h-11 w-11 rounded-full p-0 shrink-0 shadow-sm"
                    >
                      <IconSend size={20} stroke={1.75} />
                    </Button>
                  </div>
                ) : (
                  <div className="flex items-center justify-between gap-2 rounded-lg border border-destructive/40 bg-destructive/5 px-3 py-2">
                    <div className="flex items-center gap-2 text-xs font-medium text-destructive">
                      <span className="h-2.5 w-2.5 rounded-full bg-destructive animate-pulse" />
                      <span>
                        Gravando nota de voz (PTT)...{" "}
                        <span className="font-mono">{formattedRecordingTime}</span>
                      </span>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={handleCancelVoiceRecording}
                        disabled={sending}
                        className="h-8 px-2.5 text-xs gap-1"
                      >
                        <IconTrash size={14} />
                        <span>Cancelar</span>
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        onClick={() => void handleFinishAndSendVoice()}
                        disabled={sending}
                        className="h-8 px-3 text-xs gap-1.5"
                      >
                        <IconPlayerStopFilled size={13} />
                        <span>Enviar Áudio</span>
                      </Button>
                    </div>
                  </div>
                )}
              </>
            ) : (
              <>
                {replyTarget && onCancelReply ? (
                  <ChatReplyComposerBanner reply={replyTarget} onCancel={onCancelReply} />
                ) : null}
                <ChatMessageComposer
                  ref={messageComposerRef}
                  workspaceId={workspaceId}
                  entityKey={entityKey}
                  sending={sending}
                  placeholder={placeholder}
                  mentionParticipants={mentionParticipants}
                  templateContext={templateContext}
                  hasActiveReply={Boolean(replyTarget)}
                  onCancelReply={onCancelReply}
                  onSend={handleSendTextMessage}
                  onOpenLocalFilePicker={handleOpenLocalFilePicker}
                  onOpenStoragePicker={handleOpenStoragePicker}
                  onOpenContactStampPicker={handleOpenContactStampPicker}
                  onStartVoiceRecording={handleStartVoiceRecording}
                  onSelectSticker={(sticker) => void handleSendSticker(sticker)}
                  onOpenStickerPackManager={() => setStickerManagerOpen(true)}
                  onSaveReceivedSticker={(item: ConversaStickerStandaloneItem) =>
                    setSaveStickerTarget({
                      storedFileId: item.stored_file_id,
                      mediaUrl: item.media_url,
                      label: item.label,
                    })
                  }
                  canManageStickers={canManageStickers}
                  onPasteFiles={handlePasteComposerFiles}
                />
              </>
            )}
          </div>
        )}

        {queuedAttachments.length > 0 && (
          <div className="absolute inset-0 z-20 flex flex-col bg-background">
            {activeError && (
              <div
                role="alert"
                className="mx-4 mt-2 flex items-center justify-between gap-2 rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive shrink-0"
              >
                <div className="flex items-center gap-2">
                  <IconAlertTriangle className="h-4 w-4 shrink-0" />
                  <span>{activeError}</span>
                </div>
                <button
                  type="button"
                  onClick={clearActiveError}
                  aria-label="Fechar alerta de erro"
                  className="text-destructive hover:opacity-80"
                >
                  <IconX size={14} />
                </button>
              </div>
            )}

            <ChatAttachmentPreviewStage
              workspaceId={workspaceId}
              items={queuedAttachments}
              activeIndex={activeAttachmentIdx}
              sending={sending}
              mentionParticipants={mentionParticipants}
              replyTarget={replyTarget}
              onCancelReply={onCancelReply}
              onSelectIndex={setActiveAttachmentIdx}
              onUpdateCaption={handleUpdateAttachmentCaption}
              onRemoveItem={handleRemoveQueuedAttachment}
              onCancelAll={handleCancelAllAttachments}
              onAddLocalFiles={handleOpenLocalFilePicker}
              onAddStorageFile={handleOpenStoragePicker}
              onPasteMoreFiles={handlePasteStageFiles}
              onSendAll={handleSendQueuedAttachments}
            />
          </div>
        )}

        <StorageFilePickerModal
          open={pickerOpen}
          workspaceId={workspaceId}
          onClose={() => setPickerOpen(false)}
          onSelectFile={(f) => {
            const currentLen = queuedAttachmentsRef.current.length;
            const initialCaption =
              currentLen === 0 && entityKeyRef.current
                ? consumeComposerDraft(entityKeyRef.current)
                : "";
            const initialMentions =
              initialCaption && currentLen === 0 && entityKeyRef.current
                ? consumeComposerSelectedMentions(entityKeyRef.current)
                : [];
            const att = storedFileToAttachment(f, initialCaption);
            if (initialMentions.length > 0) {
              att.captionMentions = initialMentions;
            }
            setQueuedAttachments((prev) => [...prev, att]);
            setActiveAttachmentIdx(currentLen);
          }}
        />

        <ContactStampPickerModal
          open={contactStampOpen}
          workspaceId={workspaceId}
          extraParticipants={mentionParticipants}
          sending={sending}
          onClose={() => setContactStampOpen(false)}
          onInsert={(stamp) => {
            setContactStampOpen(false);
            messageComposerRef.current?.insertText(stamp);
          }}
          onSendNow={async (stamp) => {
            const ok = await handleSendTextMessage(stamp);
            if (ok) {
              setContactStampOpen(false);
            }
          }}
        />

        <StickerPackManagerModal
          open={stickerManagerOpen}
          onClose={() => setStickerManagerOpen(false)}
          workspaceId={workspaceId}
        />

        <ChatStickerSaveToPackModal
          open={Boolean(saveStickerTarget)}
          onClose={() => setSaveStickerTarget(null)}
          workspaceId={workspaceId}
          target={saveStickerTarget}
        />
      </>
    );
  }
);
ChatConversationComposer.displayName = "ChatConversationComposer";
