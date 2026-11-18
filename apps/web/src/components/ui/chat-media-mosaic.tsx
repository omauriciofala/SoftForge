import React from "react";
import { authenticateStorageUrlIfNeeded } from "@/components/ui/chat-gallery-modal";
import { cn } from "@/lib/utils";

const MEDIA_PLACEHOLDERS = new Set([
  "[document]",
  "[audio]",
  "[image]",
  "[video]",
  "[sticker]",
  "[media]",
]);

export interface ChatMosaicCandidateMessage {
  id: string;
  direction: "inbound" | "outbound";
  sender_name?: string | null;
  sender_jid?: string | null;
  message_type: string;
  body: string;
  caption?: string | null;
  album_id?: string | null;
  media_url?: string | null;
  media_mime_type?: string | null;
  media_filename?: string | null;
  media_deleted?: boolean;
  stored_file_id?: string | null;
  stored_file_code?: string | null;
  created_at: string;
}

export type TimelineRenderGroup<T extends ChatMosaicCandidateMessage> =
  | {
      kind: "single";
      message: T;
      showDateDivider: boolean;
    }
  | {
      kind: "image_album";
      messages: T[];
      primaryMessage: T;
      lastMessage: T;
      sharedCaption: string | null;
      showDateDivider: boolean;
    };

export interface ChatImageMosaicItem {
  id: string;
  mediaUrl: string;
  alt: string;
  storedFileCode?: string | null;
}

/**
 * Extrai a legenda real de uma mensagem de mídia (`image`, `video`, `audio`),
 * ignorando placeholders legados como `[image]`.
 */
export function resolveChatMediaCaption(
  m: Pick<ChatMosaicCandidateMessage, "body" | "caption">
): string | null {
  if (m.caption !== undefined) {
    const cleanCap = (m.caption || "").trim();
    return cleanCap && !MEDIA_PLACEHOLDERS.has(cleanCap.toLowerCase()) ? cleanCap : null;
  }
  const cleanBody = (m.body || "").trim();
  if (!cleanBody || MEDIA_PLACEHOLDERS.has(cleanBody.toLowerCase())) {
    return null;
  }
  return cleanBody;
}

function isMosaicEligibleImage(m: ChatMosaicCandidateMessage): boolean {
  return m.message_type === "image" && Boolean(m.media_url) && !m.media_deleted;
}

function resolveAuthorKey(m: ChatMosaicCandidateMessage): string {
  return (m.sender_jid || m.sender_name || "").trim();
}

function canMergeIntoAlbumRun<T extends ChatMosaicCandidateMessage>(
  run: readonly T[],
  next: T,
  getDayKey: (iso: string) => string
): boolean {
  const prev = run[run.length - 1];
  if (!prev) return false;
  if (!isMosaicEligibleImage(prev) || !isMosaicEligibleImage(next)) return false;

  const prevDay = getDayKey(prev.created_at);
  const nextDay = getDayKey(next.created_at);
  if (prevDay && nextDay && prevDay !== nextDay) return false;

  if (prev.direction !== next.direction) return false;
  if (resolveAuthorKey(prev) !== resolveAuthorKey(next)) return false;

  const prevAlbum = (prev.album_id || "").trim();
  const nextAlbum = (next.album_id || "").trim();
  if (prevAlbum || nextAlbum) {
    return Boolean(prevAlbum && nextAlbum && prevAlbum === nextAlbum);
  }

  const prevMs = new Date(prev.created_at).getTime();
  const nextMs = new Date(next.created_at).getTime();
  if (Number.isNaN(prevMs) || Number.isNaN(nextMs)) return false;
  if (Math.abs(nextMs - prevMs) > 60_000) return false;

  const distinctCaptions = new Set<string>();
  for (const item of run) {
    const cap = resolveChatMediaCaption(item);
    if (cap) distinctCaptions.add(cap);
  }
  const nextCap = resolveChatMediaCaption(next);
  if (nextCap) distinctCaptions.add(nextCap);

  return distinctCaptions.size <= 1;
}

function resolveSharedAlbumCaption<T extends ChatMosaicCandidateMessage>(
  items: readonly T[]
): string | null {
  const uniqueCaptions: string[] = [];
  for (const item of items) {
    const cap = resolveChatMediaCaption(item);
    if (cap && !uniqueCaptions.includes(cap)) {
      uniqueCaptions.push(cap);
    }
  }
  if (uniqueCaptions.length === 0) return null;
  return uniqueCaptions.join("\n");
}

/**
 * Agrupa sequências contíguas de 2+ imagens do mesmo álbum/remetente em balões em ladrilho
 * estilo WhatsApp Web, mantendo mensagens avulsas em balões individuais.
 */
export function groupTimelineMessages<T extends ChatMosaicCandidateMessage>(
  messages: readonly T[],
  getDayKey: (iso: string) => string
): TimelineRenderGroup<T>[] {
  const result: TimelineRenderGroup<T>[] = [];
  let idx = 0;

  while (idx < messages.length) {
    const first = messages[idx];
    const firstDayKey = getDayKey(first.created_at);
    const prevDayKey = idx > 0 ? getDayKey(messages[idx - 1].created_at) : "";
    const showDateDivider = Boolean(firstDayKey) && (idx === 0 || firstDayKey !== prevDayKey);

    if (isMosaicEligibleImage(first)) {
      const run: T[] = [first];
      let nextIdx = idx + 1;
      while (nextIdx < messages.length && canMergeIntoAlbumRun(run, messages[nextIdx], getDayKey)) {
        run.push(messages[nextIdx]);
        nextIdx += 1;
      }
      if (run.length >= 2) {
        result.push({
          kind: "image_album",
          messages: run,
          primaryMessage: run[0],
          lastMessage: run[run.length - 1],
          sharedCaption: resolveSharedAlbumCaption(run),
          showDateDivider,
        });
        idx = nextIdx;
        continue;
      }
    }

    result.push({
      kind: "single",
      message: first,
      showDateDivider,
    });
    idx += 1;
  }

  return result;
}

/**
 * Grade de imagens em ladrilho estilo WhatsApp Web (`2`, `3`, `4` e `5+` com overlay `+N`),
 * abrindo diretamente a imagem clicada no Lightbox.
 */
export const ChatImageMosaic: React.FC<{
  items: readonly ChatImageMosaicItem[];
  onSelectMessage: (messageId: string) => void;
  isOutbound?: boolean;
}> = ({ items, onSelectMessage, isOutbound = false }) => {
  if (items.length === 0) return null;

  const totalCount = items.length;
  const visibleItems = items.slice(0, 4);
  const extraOverflow = totalCount > 4 ? totalCount - 3 : 0;

  const gridClass =
    totalCount === 2
      ? "grid grid-cols-2 gap-1 w-64 sm:w-72"
      : totalCount === 3
        ? "grid grid-cols-2 grid-rows-2 gap-1 w-64 sm:w-72 h-56 sm:h-64"
        : "grid grid-cols-2 grid-rows-2 gap-1 w-64 sm:w-72 h-60 sm:h-72";

  return (
    <div
      className={cn(
        "rounded-xl overflow-hidden my-1 border",
        isOutbound ? "border-primary-foreground/20" : "border-border/50",
        gridClass
      )}
      role="group"
      aria-label={`Álbum com ${totalCount} imagens`}
    >
      {visibleItems.map((tile, tileIdx) => {
        const isFirstOfThree = totalCount === 3 && tileIdx === 0;
        const isFourthOverflowTile = extraOverflow > 0 && tileIdx === 3;
        const imgSrc = authenticateStorageUrlIfNeeded(tile.mediaUrl) || tile.mediaUrl;

        return (
          <button
            key={tile.id}
            type="button"
            onClick={() => onSelectMessage(tile.id)}
            aria-label={
              isFourthOverflowTile
                ? `Ver todas as ${totalCount} imagens do álbum na Galeria (+${extraOverflow})`
                : `Ampliar imagem ${tileIdx + 1} de ${totalCount} na Galeria (Lightbox)`
            }
            title="Ampliar imagem na Galeria (Lightbox)"
            className={cn(
              "relative overflow-hidden bg-muted/30 group cursor-zoom-in focus:outline-none focus-visible:ring-2 focus-visible:ring-ring",
              totalCount === 2 ? "aspect-square" : "h-full w-full",
              isFirstOfThree && "row-span-2"
            )}
          >
            <img
              src={imgSrc}
              alt={tile.alt}
              loading="lazy"
              className="h-full w-full object-cover transition-transform duration-200 group-hover:scale-[1.03]"
            />
            {isFourthOverflowTile && (
              <span className="absolute inset-0 bg-black/55 flex items-center justify-center text-white text-xl font-semibold tracking-tight">
                +{extraOverflow}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
};
