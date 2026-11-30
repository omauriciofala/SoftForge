import React, {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  IconFileCode,
  IconFileDescription,
  IconFileSpreadsheet,
  IconFileText,
  IconFileTypePdf,
  IconFileZip,
  IconFolders,
  IconMoodSmile,
  IconMusic,
  IconPlus,
  IconSend,
  IconVideo,
  IconX,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { ChatAudioPlayer } from "@/features/conversa_inbox/components/ChatAudioPlayer";
import { ChatEmojiStickerPopover } from "@/features/conversa_inbox/components/ChatEmojiStickerPopover";
import { applySeamlessAutoGrow } from "@/features/conversa_inbox/components/ChatMessageComposer";
import {
  ChatMentionAutocompletePopover,
  ChatReplyComposerBanner,
  detectActiveMentionQuery,
  filterMentionParticipants,
  type GroupMentionParticipant,
  pruneSelectedGroupMentions,
  type QuotedReplyDraft,
  type SelectedGroupMention,
} from "@/features/conversa_inbox/components/chatReplyAndMentionUtils";
import { type StoredFileItem, withAuthMediaUrl } from "@/features/storage/types";
import { cn } from "@/lib/utils";

export interface QueuedChatAttachment {
  id: string;
  name: string;
  mediaType: "image" | "video" | "audio" | "document";
  mimeType: string;
  base64?: string;
  previewUrl?: string;
  thumbUrl?: string;
  storedFileId?: string;
  storedFileCode?: string;
  sizeBytes: number;
  caption: string;
  captionMentions?: SelectedGroupMention[];
}

export function formatAttachmentSize(bytes: number): string {
  if (!bytes || bytes <= 0) return "";
  if (bytes < 1024) return `${bytes} B`;
  const kb = bytes / 1024;
  if (kb < 1024) return `${kb.toFixed(1)} KB`;
  return `${(kb / 1024).toFixed(2)} MB`;
}

export function extractAttachmentExt(filename: string, mimeType?: string): string {
  const dotIdx = filename.lastIndexOf(".");
  if (dotIdx > 0 && dotIdx < filename.length - 1) {
    return filename.slice(dotIdx + 1).toUpperCase().slice(0, 8);
  }
  return mimeType?.split("/").pop()?.toUpperCase().slice(0, 8) || "DOC";
}

const ATTACHMENT_EXT_MIME_MAP: Record<string, string> = {
  pdf: "application/pdf",
  doc: "application/msword",
  docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  xls: "application/vnd.ms-excel",
  xlsx: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  ppt: "application/vnd.ms-powerpoint",
  pptx: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
  odt: "application/vnd.oasis.opendocument.text",
  ods: "application/vnd.oasis.opendocument.spreadsheet",
  odp: "application/vnd.oasis.opendocument.presentation",
  csv: "text/csv",
  txt: "text/plain",
  md: "text/markdown",
  rtf: "application/rtf",
  json: "application/json",
  xml: "application/xml",
  html: "text/html",
  htm: "text/html",
  zip: "application/zip",
  rar: "application/vnd.rar",
  "7z": "application/x-7z-compressed",
  tar: "application/x-tar",
  gz: "application/gzip",
  dwg: "application/acad",
  dxf: "application/dxf",
  kml: "application/vnd.google-earth.kml+xml",
  kmz: "application/vnd.google-earth.kmz",
  ofx: "application/x-ofx",
  pfx: "application/x-pkcs12",
  p12: "application/x-pkcs12",
  cer: "application/pkix-cert",
  crt: "application/x-x509-ca-cert",
  apk: "application/vnd.android.package-archive",
  sql: "application/sql",
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  png: "image/png",
  webp: "image/webp",
  gif: "image/gif",
  svg: "image/svg+xml",
  heic: "image/heic",
  mp4: "video/mp4",
  m4v: "video/mp4",
  webm: "video/webm",
  mov: "video/quicktime",
  ogg: "audio/ogg",
  opus: "audio/ogg",
  mp3: "audio/mpeg",
  wav: "audio/wav",
  m4a: "audio/mp4",
  aac: "audio/aac",
};

export function inferMimeTypeFromFilename(
  filename: string,
  rawMime?: string | null
): string {
  const cleanMime = (rawMime || "").split(";")[0].trim();
  const lowMime = cleanMime.toLowerCase();
  if (
    cleanMime &&
    lowMime !== "application/octet-stream" &&
    lowMime !== "binary/octet-stream" &&
    lowMime !== "application/unknown" &&
    lowMime !== "application/x-download"
  ) {
    return cleanMime;
  }
  const cleanName = (filename || "").split("?")[0].trim();
  const dotIdx = cleanName.lastIndexOf(".");
  if (dotIdx >= 0 && dotIdx < cleanName.length - 1) {
    const ext = cleanName.slice(dotIdx + 1).toLowerCase();
    if (ATTACHMENT_EXT_MIME_MAP[ext]) {
      return ATTACHMENT_EXT_MIME_MAP[ext];
    }
  }
  return "application/octet-stream";
}

export function inferChatMediaType(
  mimeType: string,
  filename: string
): QueuedChatAttachment["mediaType"] {
  const mime = (mimeType || "").toLowerCase();
  if (mime.startsWith("image/")) return "image";
  if (mime.startsWith("video/")) return "video";
  if (mime.startsWith("audio/")) return "audio";

  const ext = extractAttachmentExt(filename, mimeType).toLowerCase();
  if (["jpg", "jpeg", "png", "webp", "gif", "bmp", "svg", "avif"].includes(ext)) {
    return "image";
  }
  if (["mp4", "webm", "mov", "m4v"].includes(ext)) {
    return "video";
  }
  if (["mp3", "ogg", "opus", "wav", "m4a", "aac"].includes(ext)) {
    return "audio";
  }
  return "document";
}

function makeAttachmentUid(): string {
  return `att_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
}

function readSingleFileAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve) => {
    const reader = new FileReader();
    reader.onload = () => {
      resolve(typeof reader.result === "string" ? reader.result : "");
    };
    reader.onerror = () => resolve("");
    reader.readAsDataURL(file);
  });
}

export const MAX_ATTACHMENT_BATCH = 10;

export async function readFilesToAttachments(
  files: File[],
  initialCaption = "",
  maxSizeBytes = 25 * 1024 * 1024,
  maxBatchCount = MAX_ATTACHMENT_BATCH
): Promise<{ items: QueuedChatAttachment[]; rejected: string[] }> {
  const items: QueuedChatAttachment[] = [];
  const rejected: string[] = [];
  const cappedFiles = files.slice(0, maxBatchCount);
  if (files.length > maxBatchCount) {
    for (let k = maxBatchCount; k < files.length; k += 1) {
      rejected.push(`${files[k].name || "arquivo"} (limite de ${maxBatchCount} por vez)`);
    }
  }

  for (let i = 0; i < cappedFiles.length; i += 1) {
    const file = cappedFiles[i];
    if (file.size > maxSizeBytes) {
      rejected.push(file.name || "arquivo");
      continue;
    }
    const dataUrl = await readSingleFileAsDataUrl(file);
    if (!dataUrl) continue;

    let displayName = (file.name || "").trim();
    if (!displayName || displayName === "image.png" || displayName === "blob") {
      const ext = (file.type || "image/png").split("/")[1]?.split(";")[0] || "png";
      const now = new Date();
      const stamp = `${String(now.getHours()).padStart(2, "0")}${String(
        now.getMinutes()
      ).padStart(2, "0")}${String(now.getSeconds()).padStart(2, "0")}`;
      displayName = `captura-${stamp}.${ext}`;
    }

    const mime = inferMimeTypeFromFilename(displayName, file.type);
    const mediaType = inferChatMediaType(mime, displayName);

    items.push({
      id: makeAttachmentUid(),
      name: displayName,
      mediaType,
      mimeType: mime,
      base64: dataUrl,
      previewUrl: dataUrl,
      thumbUrl: mediaType === "image" ? dataUrl : undefined,
      sizeBytes: file.size,
      caption: items.length === 0 ? initialCaption : "",
    });
  }

  return { items, rejected };
}

export function storedFileToAttachment(
  f: StoredFileItem,
  initialCaption = ""
): QueuedChatAttachment {
  const mime = inferMimeTypeFromFilename(f.filename, f.content_type);
  const mediaType = inferChatMediaType(mime, f.filename);
  const authUrl = f.download_url ? withAuthMediaUrl(f.download_url) : undefined;
  const thumbUrl =
    mediaType === "image" && authUrl
      ? `${authUrl}${authUrl.includes("?") ? "&" : "?"}thumb=1`
      : undefined;

  return {
    id: makeAttachmentUid(),
    name: f.filename,
    mediaType,
    mimeType: mime,
    previewUrl: authUrl,
    thumbUrl,
    storedFileId: f.id,
    storedFileCode: f.code,
    sizeBytes: f.file_size_bytes,
    caption: initialCaption,
  };
}

function renderDocTypeIcon(ext: string, sizeClass = "h-8 w-8") {
  const upper = ext.toUpperCase();
  const cls = cn(sizeClass, "text-primary shrink-0");
  if (upper === "PDF") return <IconFileTypePdf className={cls} />;
  if (["XLS", "XLSX", "CSV", "ODS"].includes(upper)) {
    return <IconFileSpreadsheet className={cls} />;
  }
  if (["XML", "JSON", "KML", "KMZ", "HTML"].includes(upper)) {
    return <IconFileCode className={cls} />;
  }
  if (["ZIP", "RAR", "7Z", "TAR", "GZ"].includes(upper)) {
    return <IconFileZip className={cls} />;
  }
  if (["DOC", "DOCX", "TXT", "RTF", "ODT"].includes(upper)) {
    return <IconFileText className={cls} />;
  }
  return <IconFileDescription className={cls} />;
}

export interface ChatAttachmentPreviewStageProps {
  workspaceId?: string;
  items: QueuedChatAttachment[];
  activeIndex: number;
  sending: boolean;
  mentionParticipants?: GroupMentionParticipant[];
  replyTarget?: QuotedReplyDraft | null;
  onCancelReply?: () => void;
  onSelectIndex: (index: number) => void;
  onUpdateCaption: (
    id: string,
    caption: string,
    captionMentions?: SelectedGroupMention[]
  ) => void;
  onRemoveItem: (id: string) => void;
  onCancelAll: () => void;
  onAddLocalFiles: () => void;
  onAddStorageFile: () => void;
  onPasteMoreFiles?: (files: File[]) => void;
  onSendAll: () => Promise<void> | void;
}

/**
 * Palco de Pré-visualização de Anexos estilo WhatsApp Web para /crm/inbox e /crm/grupos:
 * - Exibe miniatura/prévia real grande da imagem, player de vídeo/áudio ou cartão rico de documento
 * - Tira inferior com miniaturas clicáveis (52x52), remoção individual e botões '+' para adicionar mais
 * - Caixa de legenda individual auto-expansível SEM barra/setinhas de rolagem
 */
export const ChatAttachmentPreviewStage: React.FC<ChatAttachmentPreviewStageProps> =
  React.memo(
    ({
      workspaceId,
      items,
      activeIndex,
      sending,
      mentionParticipants,
      replyTarget,
      onCancelReply,
      onSelectIndex,
      onUpdateCaption,
      onRemoveItem,
      onCancelAll,
      onAddLocalFiles,
      onAddStorageFile,
      onPasteMoreFiles,
      onSendAll,
    }) => {
      const safeIndex = Math.min(Math.max(activeIndex, 0), Math.max(items.length - 1, 0));
      const activeItem = items[safeIndex] || null;
      const captionRef = useRef<HTMLTextAreaElement | null>(null);
      const captionEmojiBtnRef = useRef<HTMLButtonElement | null>(null);
      const [imgDims, setImgDims] = useState<Record<string, string>>({});
      const [caretPos, setCaretPos] = useState<number>(0);
      const [mentionIdx, setMentionIdx] = useState<number>(0);
      const [dismissedMentionStart, setDismissedMentionStart] = useState<number | null>(null);
      const [captionEmojiOpen, setCaptionEmojiOpen] = useState<boolean>(false);

      useLayoutEffect(() => {
        applySeamlessAutoGrow(captionRef.current);
      }, [activeItem?.id, activeItem?.caption]);

      useEffect(() => {
        captionRef.current?.focus();
        setCaretPos((activeItem?.caption || "").length);
        setMentionIdx(0);
        setDismissedMentionStart(null);
        setCaptionEmojiOpen(false);
      }, [activeItem?.id]);

      const activeCaptionText = activeItem?.caption || "";
      const activeMention = useMemo(() => {
        if (!mentionParticipants?.length || !activeItem) return null;
        return detectActiveMentionQuery(activeCaptionText, caretPos);
      }, [mentionParticipants, activeItem, activeCaptionText, caretPos]);

      const filteredMentions = useMemo(() => {
        if (!activeMention || !mentionParticipants?.length) return [];
        if (dismissedMentionStart === activeMention.start) return [];
        return filterMentionParticipants(mentionParticipants, activeMention.query);
      }, [activeMention, mentionParticipants, dismissedMentionStart]);

      const showMentionPopover = filteredMentions.length > 0;

      useEffect(() => {
        setMentionIdx(0);
      }, [activeMention?.start, activeMention?.query, filteredMentions.length]);

      const handleSelectCaptionMention = useCallback(
        (participant: GroupMentionParticipant) => {
          if (!activeItem || !activeMention) return;
          const label = (participant.display_name || "").trim();
          const inserted = `@${label} `;
          const curr = activeItem.caption || "";
          const nextCaption =
            curr.slice(0, activeMention.start) + inserted + curr.slice(activeMention.end);
          const nextCaret = activeMention.start + inserted.length;
          const baseMentions = activeItem.captionMentions || [];
          const nextMentions =
            label && participant.mention_token?.trim()
              ? pruneSelectedGroupMentions(nextCaption, [
                  ...baseMentions,
                  {
                    label,
                    jid: (participant.jid || "").trim(),
                    mention_token: participant.mention_token.trim(),
                  },
                ])
              : pruneSelectedGroupMentions(nextCaption, baseMentions);
          onUpdateCaption(activeItem.id, nextCaption, nextMentions);
          setCaretPos(nextCaret);
          setMentionIdx(0);
          setDismissedMentionStart(null);
          requestAnimationFrame(() => {
            const el = captionRef.current;
            if (el) {
              el.focus();
              el.setSelectionRange(nextCaret, nextCaret);
            }
          });
        },
        [activeItem, activeMention, onUpdateCaption]
      );

      useEffect(() => {
        const onResize = () => applySeamlessAutoGrow(captionRef.current);
        window.addEventListener("resize", onResize);
        return () => window.removeEventListener("resize", onResize);
      }, []);

      useEffect(() => {
        const onKeyDown = (ev: KeyboardEvent) => {
          if (ev.key === "Escape" && !sending) {
            if (ev.defaultPrevented || document.querySelector('[role="dialog"]')) return;
            ev.preventDefault();
            onCancelAll();
          }
        };
        window.addEventListener("keydown", onKeyDown);
        return () => window.removeEventListener("keydown", onKeyDown);
      }, [onCancelAll, sending]);

      const handleCaptionKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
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
            if (chosen) handleSelectCaptionMention(chosen);
            return;
          }
          if (e.key === "Escape" && activeMention) {
            e.preventDefault();
            e.nativeEvent.stopImmediatePropagation();
            setDismissedMentionStart(activeMention.start);
            return;
          }
        }
        if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
          e.preventDefault();
          if (!sending) {
            void onSendAll();
          }
        }
      };

      const handleCaptionPaste = (e: React.ClipboardEvent<HTMLTextAreaElement>) => {
        if (!onPasteMoreFiles) return;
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
          onPasteMoreFiles(pastedFiles);
        }
      };

      const handleImageLoad = useCallback(
        (id: string, ev: React.SyntheticEvent<HTMLImageElement>) => {
          const el = ev.currentTarget;
          if (el.naturalWidth > 0 && el.naturalHeight > 0) {
            const label = `${el.naturalWidth} × ${el.naturalHeight} px`;
            setImgDims((prev) => (prev[id] === label ? prev : { ...prev, [id]: label }));
          }
        },
        []
      );

      if (!activeItem) return null;

      const ext = extractAttachmentExt(activeItem.name, activeItem.mimeType);
      const sizeStr = formatAttachmentSize(activeItem.sizeBytes);
      const dimsStr = imgDims[activeItem.id];

      return (
        <div
          role="region"
          aria-label="Pré-visualização de anexo"
          data-testid="chat-attachment-preview-stage"
          className="flex-1 min-h-0 flex flex-col bg-muted/25 dark:bg-background overflow-hidden"
        >
          {/* Barra Superior do Palco */}
          <div className="h-11 px-4 border-b border-border/60 bg-card/70 flex items-center justify-between gap-3 shrink-0">
            <div className="flex items-center gap-2.5 min-w-0">
              <button
                type="button"
                onClick={onCancelAll}
                disabled={sending}
                title="Cancelar envio de anexos (Esc)"
                aria-label="Fechar pré-visualização de anexo"
                className="p-1.5 rounded-md text-muted-foreground hover:bg-muted hover:text-foreground transition-colors disabled:opacity-50"
              >
                <IconX size={16} />
              </button>
              <div className="min-w-0">
                <div className="text-xs font-semibold text-foreground truncate">
                  {activeItem.name}
                </div>
                <div className="text-[10px] font-mono text-muted-foreground truncate">
                  {[
                    ext,
                    sizeStr,
                    dimsStr,
                    activeItem.storedFileCode ? activeItem.storedFileCode : null,
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </div>
              </div>
            </div>

            {items.length > 1 && (
              <span className="text-[11px] font-mono text-muted-foreground shrink-0">
                {safeIndex + 1} de {items.length} arquivos
              </span>
            )}
          </div>

          {/* Palco Central de Mídia (Imagem, Vídeo, Áudio ou Documento) */}
          <div className="flex-1 min-h-0 flex items-center justify-center p-4 md:p-6 overflow-auto">
            {activeItem.mediaType === "image" && activeItem.previewUrl ? (
              <img
                src={activeItem.previewUrl}
                alt={activeItem.name}
                onLoad={(ev) => handleImageLoad(activeItem.id, ev)}
                data-testid="attachment-stage-image"
                className="max-h-full max-w-full rounded-xl object-contain shadow-md border border-border/50 bg-card"
              />
            ) : activeItem.mediaType === "video" && activeItem.previewUrl ? (
              <video
                key={activeItem.id}
                controls
                src={activeItem.previewUrl}
                data-testid="attachment-stage-video"
                className="max-h-full max-w-full rounded-xl shadow-md border border-border/50 bg-black"
              />
            ) : activeItem.mediaType === "audio" ? (
              <div className="w-full max-w-md rounded-2xl border border-border bg-card p-6 shadow-2xs flex flex-col items-center text-center gap-3">
                <div className="h-14 w-14 rounded-2xl bg-primary/10 border border-primary/20 flex items-center justify-center text-primary">
                  <IconMusic className="h-7 w-7" />
                </div>
                <div className="min-w-0 max-w-full">
                  <div className="text-sm font-semibold text-foreground break-words">
                    {activeItem.name}
                  </div>
                  <div className="text-xs font-mono text-muted-foreground mt-0.5">
                    Áudio · {ext}
                    {sizeStr ? ` · ${sizeStr}` : ""}
                  </div>
                </div>
                {activeItem.previewUrl ? (
                  <ChatAudioPlayer
                    key={activeItem.id}
                    messageId={activeItem.id}
                    src={activeItem.previewUrl}
                    direction="outbound"
                    className="w-full mt-1"
                  />
                ) : null}
              </div>
            ) : (
              <div
                data-testid="attachment-stage-document"
                className="w-full max-w-md rounded-2xl border border-border bg-card p-7 shadow-2xs flex flex-col items-center text-center gap-3"
              >
                <div className="h-16 w-16 rounded-2xl bg-primary/10 border border-primary/20 flex items-center justify-center">
                  {renderDocTypeIcon(ext, "h-8 w-8")}
                </div>
                <div className="min-w-0 max-w-full space-y-1">
                  <div className="text-sm font-semibold text-foreground break-words">
                    {activeItem.name}
                  </div>
                  <div className="text-xs font-mono text-muted-foreground uppercase">
                    Documento · {ext}
                    {sizeStr ? ` · ${sizeStr}` : ""}
                    {activeItem.storedFileCode ? ` · ${activeItem.storedFileCode}` : ""}
                  </div>
                </div>
                <p className="text-[11px] text-muted-foreground">
                  Pré-visualização pronta para envio na conversa
                </p>
              </div>
            )}
          </div>

          {/* Barra de Legenda Individual (Auto-expansível SEM barra/setinhas de rolagem) */}
          <div className="px-4 pt-2.5 pb-2 border-t border-border/60 bg-card/80 shrink-0 space-y-2">
            {replyTarget && onCancelReply ? (
              <div className="max-w-3xl mx-auto">
                <ChatReplyComposerBanner reply={replyTarget} onCancel={onCancelReply} />
              </div>
            ) : null}
            <div className="max-w-3xl mx-auto flex items-end gap-2">
              <div className="relative shrink-0">
                <ChatEmojiStickerPopover
                  open={captionEmojiOpen}
                  onClose={() => setCaptionEmojiOpen(false)}
                  workspaceId={workspaceId || ""}
                  mode="emoji-only"
                  recentScopeKey={workspaceId || "global"}
                  ignoreOutsideRef={captionEmojiBtnRef}
                  onSelectEmoji={(emoji) => {
                    if (!activeItem) return;
                    const curr = activeItem.caption || "";
                    const pos = Math.max(0, Math.min(caretPos, curr.length));
                    const nextCaption = `${curr.slice(0, pos)}${emoji}${curr.slice(pos)}`;
                    const nextCaret = pos + emoji.length;
                    const prevMentions = activeItem.captionMentions || [];
                    const nextMentions = pruneSelectedGroupMentions(nextCaption, prevMentions);
                    if (nextMentions.length > 0 || prevMentions.length > 0) {
                      onUpdateCaption(activeItem.id, nextCaption, nextMentions);
                    } else {
                      onUpdateCaption(activeItem.id, nextCaption);
                    }
                    setCaretPos(nextCaret);
                    setDismissedMentionStart(null);
                    requestAnimationFrame(() => {
                      const el = captionRef.current;
                      if (el) {
                        el.focus();
                        el.setSelectionRange(nextCaret, nextCaret);
                      }
                    });
                  }}
                />
                <Button
                  ref={captionEmojiBtnRef}
                  type="button"
                  variant={captionEmojiOpen ? "default" : "outline"}
                  size="sm"
                  onClick={() => setCaptionEmojiOpen((prev) => !prev)}
                  disabled={sending}
                  title="Inserir emoji na legenda"
                  aria-label="Inserir emoji na legenda"
                  data-testid="attachment-caption-emoji-btn"
                  className="h-9 w-9 p-0 shrink-0"
                >
                  <IconMoodSmile size={16} />
                </Button>
              </div>
              <div className="relative flex-1 min-w-0 flex items-center">
                {showMentionPopover && (
                  <ChatMentionAutocompletePopover
                    workspaceId={workspaceId || ""}
                    participants={filteredMentions}
                    activeIndex={Math.min(mentionIdx, filteredMentions.length - 1)}
                    onSelect={handleSelectCaptionMention}
                    onHoverIndex={setMentionIdx}
                  />
                )}
                <textarea
                  ref={captionRef}
                  rows={1}
                  value={activeItem.caption}
                  onChange={(e) => {
                    const nextVal = e.target.value;
                    const nextCaret = e.target.selectionStart ?? nextVal.length;
                    const prevMentions = activeItem.captionMentions || [];
                    const nextMentions = pruneSelectedGroupMentions(nextVal, prevMentions);
                    setDismissedMentionStart(null);
                    setCaretPos(nextCaret);
                    if (nextMentions.length > 0 || prevMentions.length > 0) {
                      onUpdateCaption(activeItem.id, nextVal, nextMentions);
                    } else {
                      onUpdateCaption(activeItem.id, nextVal);
                    }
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
                  onKeyDown={handleCaptionKeyDown}
                  onPaste={handleCaptionPaste}
                  disabled={sending}
                  placeholder="Adicione uma legenda opcional (Enter envia · Shift+Enter quebra linha)..."
                  aria-label="Legenda do anexo"
                  className="flex min-h-[36px] w-full resize-none overflow-hidden [scrollbar-width:none] [-ms-overflow-style:none] [&::-webkit-scrollbar]:hidden rounded-md border border-input bg-background px-3 py-2 pr-8 text-xs leading-5 shadow-2xs transition-colors placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring disabled:cursor-not-allowed disabled:opacity-50"
                />
                {activeItem.caption.length > 0 && !sending ? (
                  <button
                    type="button"
                    onClick={() => {
                      onUpdateCaption(activeItem.id, "", []);
                      setCaretPos(0);
                      setDismissedMentionStart(null);
                      captionRef.current?.focus();
                    }}
                    title="Limpar legenda"
                    aria-label="Limpar legenda"
                    className="absolute right-2 bottom-2 flex h-5 w-5 items-center justify-center rounded-sm text-muted-foreground hover:bg-muted hover:text-foreground transition-colors"
                  >
                    <IconX size={13} stroke={2} />
                  </button>
                ) : null}
              </div>
            </div>
          </div>

          {/* Tira Inferior de Miniaturas (Estilo WhatsApp Web) + Botão Enviar */}
          <div className="px-4 py-2.5 border-t border-border/50 bg-card/95 flex items-center justify-between gap-3 shrink-0">
            <div className="flex items-center gap-2 overflow-x-auto [scrollbar-width:none] [-ms-overflow-style:none] [&::-webkit-scrollbar]:hidden py-0.5 min-w-0">
              {items.map((item, idx) => {
                const isSelected = idx === safeIndex;
                const itemExt = extractAttachmentExt(item.name, item.mimeType);
                const thumbSrc = item.thumbUrl || item.previewUrl;

                return (
                  <div key={item.id} className="relative group shrink-0">
                    <button
                      type="button"
                      onClick={() => onSelectIndex(idx)}
                      disabled={sending}
                      title={item.name}
                      aria-label={`Selecionar anexo ${item.name}`}
                      aria-current={isSelected ? "true" : undefined}
                      className={cn(
                        "h-[52px] w-[52px] rounded-lg overflow-hidden flex flex-col items-center justify-center bg-muted/60 transition-all border",
                        isSelected
                          ? "ring-2 ring-primary border-primary opacity-100"
                          : "border-border opacity-75 hover:opacity-100"
                      )}
                    >
                      {item.mediaType === "image" && thumbSrc ? (
                        <img
                          src={thumbSrc}
                          alt={item.name}
                          className="h-full w-full object-cover"
                        />
                      ) : item.mediaType === "video" ? (
                        <IconVideo className="h-5 w-5 text-primary" />
                      ) : item.mediaType === "audio" ? (
                        <IconMusic className="h-5 w-5 text-primary" />
                      ) : (
                        <>
                          {renderDocTypeIcon(itemExt, "h-4 w-4")}
                          <span className="text-[9px] font-mono font-bold text-muted-foreground mt-0.5 truncate max-w-[42px]">
                            {itemExt}
                          </span>
                        </>
                      )}
                    </button>

                    {!sending && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onRemoveItem(item.id);
                        }}
                        title={`Remover ${item.name}`}
                        aria-label={`Remover ${item.name}`}
                        className={cn(
                          "absolute -top-1.5 -right-1.5 h-5 w-5 rounded-full bg-card border border-border text-muted-foreground hover:bg-destructive hover:text-destructive-foreground hover:border-destructive flex items-center justify-center shadow-2xs transition-opacity focus-visible:opacity-100 group-focus-within:opacity-100",
                          isSelected ? "opacity-100" : "opacity-0 group-hover:opacity-100"
                        )}
                      >
                        <IconX size={11} stroke={2.5} />
                      </button>
                    )}
                  </div>
                );
              })}

              <button
                type="button"
                onClick={onAddLocalFiles}
                disabled={sending}
                title="Adicionar mais arquivos do computador"
                aria-label="Adicionar mais arquivos do computador"
                className="h-[52px] w-[52px] rounded-lg border border-dashed border-border bg-background hover:bg-muted/60 hover:border-primary/50 text-muted-foreground hover:text-foreground flex items-center justify-center shrink-0 transition-colors disabled:opacity-50"
              >
                <IconPlus size={18} />
              </button>

              <button
                type="button"
                onClick={onAddStorageFile}
                disabled={sending}
                title="Adicionar arquivo do App Arquivos (ARQ-XXXX)"
                aria-label="Adicionar arquivo de Arquivos"
                className="h-[52px] w-[52px] rounded-lg border border-dashed border-border bg-background hover:bg-muted/60 hover:border-primary/50 text-muted-foreground hover:text-foreground flex items-center justify-center shrink-0 transition-colors disabled:opacity-50"
              >
                <IconFolders size={17} />
              </button>
            </div>

            <Button
              type="button"
              size="sm"
              disabled={sending || items.length === 0}
              onClick={() => void onSendAll()}
              className="h-9 px-4 shrink-0"
            >
              <IconSend className="mr-1.5 h-4 w-4" />
              {sending
                ? "Enviando..."
                : items.length > 1
                  ? `Enviar (${items.length})`
                  : "Enviar"}
            </Button>
          </div>
        </div>
      );
    }
  );
ChatAttachmentPreviewStage.displayName = "ChatAttachmentPreviewStage";
