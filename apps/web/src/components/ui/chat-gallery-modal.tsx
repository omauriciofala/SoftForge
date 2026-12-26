import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  IconArrowForwardUp,
  IconCheck,
  IconChevronLeft,
  IconChevronRight,
  IconCornerUpLeft,
  IconDownload,
  IconExternalLink,
  IconFileCode,
  IconFileDescription,
  IconFileSpreadsheet,
  IconFileText,
  IconFileTypePdf,
  IconFileZip,
  IconFolders,
  IconHeadphones,
  IconLayoutGrid,
  IconLayoutSidebarRightCollapse,
  IconLayoutSidebarRightExpand,
  IconLink,
  IconPhoto,
  IconPlayerPlayFilled,
  IconPlus,
  IconX,
  IconZoomIn,
  IconZoomOut,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { ChatAudioPlayer } from "@/features/conversa_inbox/components/ChatAudioPlayer";
import { cn } from "@/lib/utils";

export type GalleryTab = "media" | "audios" | "docs" | "links";

export interface GalleryMediaItem {
  index: number;
  messageId: string;
  kind: "image" | "video";
  url: string;
  /** Miniatura local: a grade nunca traz o original do Drive (ADR-0022). */
  thumbnailUrl?: string | null;
  storageTier?: string | null;
  fileName: string;
  caption: string | null;
  senderName: string;
  createdAt: string;
  storedFileId?: string | null;
  storedFileCode?: string | null;
  externalId?: string | null;
  metadataJson?: Record<string, unknown>;
}

export interface GalleryAudioItem {
  messageId: string;
  url: string;
  fileName: string;
  mimeType: string | null;
  senderName: string;
  createdAt: string;
}

export interface GalleryDocItem {
  messageId: string;
  url: string | null;
  fileName: string;
  ext: string;
  mimeType: string | null;
  thumbnailUrl?: string | null;
  pageCount?: number | null;
  fileSizeBytes?: number | null;
  storedFileId?: string | null;
  storedFileCode?: string | null;
  senderName: string;
  createdAt: string;
}

export interface GalleryLinkItem {
  messageId: string;
  url: string;
  href: string;
  domain: string;
  title: string;
  text: string;
  senderName: string;
  createdAt: string;
}

export interface ChatGallerySourceMessage {
  id: string;
  direction: "inbound" | "outbound";
  sender_name?: string | null;
  sender_type?: string | null;
  message_type: string;
  body: string;
  caption?: string | null;
  album_id?: string | null;
  media_url?: string | null;
  media_mime_type?: string | null;
  media_filename?: string | null;
  media_thumbnail_url?: string | null;
  media_storage_tier?: string | null;
  media_page_count?: number | null;
  media_file_size_bytes?: number | null;
  media_deleted?: boolean;
  stored_file_id?: string | null;
  stored_file_code?: string | null;
  external_id?: string | null;
  metadata_json?: Record<string, unknown> | null;
  created_at: string;
}

export function authenticateStorageUrlIfNeeded(url?: string | null): string | null {
  if (!url) return null;
  const trimmed = url.trim();
  if (!trimmed) return null;
  const lower = trimmed.toLowerCase();
  if (lower.startsWith("javascript:") || lower.startsWith("vbscript:") || lower.startsWith("data:")) {
    return null;
  }
  if (typeof window === "undefined") return trimmed;
  let isLocalStorageApi =
    trimmed.startsWith("/api/v1/storage/files/") && !trimmed.startsWith("//");
  if (!isLocalStorageApi && (lower.startsWith("http://") || lower.startsWith("https://"))) {
    try {
      const parsed = new URL(trimmed);
      if (
        parsed.origin === window.location.origin &&
        parsed.pathname.startsWith("/api/v1/storage/files/")
      ) {
        isLocalStorageApi = true;
      }
    } catch {
      return trimmed;
    }
  }
  if (!isLocalStorageApi) return trimmed;
  const token = window.localStorage.getItem("softforge_access_token");
  if (!token || trimmed.includes("token=")) return trimmed;
  const sep = trimmed.includes("?") ? "&" : "?";
  return `${trimmed}${sep}token=${encodeURIComponent(token)}`;
}

export function formatFullDateTimePtBr(isoStr: string): string {
  if (!isoStr) return "";
  const d = new Date(isoStr);
  if (Number.isNaN(d.getTime())) return "";
  return (
    d.toLocaleDateString("pt-BR", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
    }) +
    " às " +
    d.toLocaleTimeString("pt-BR", {
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    })
  );
}

export function formatMonthYearGroupPtBr(isoStr: string): string {
  if (!isoStr) return "Sem data";
  const d = new Date(isoStr);
  if (Number.isNaN(d.getTime())) return "Sem data";
  const str = d.toLocaleDateString("pt-BR", {
    month: "long",
    year: "numeric",
  });
  return str.charAt(0).toUpperCase() + str.slice(1);
}

const CHAT_MEDIA_PLACEHOLDERS = new Set([
  "[document]",
  "[audio]",
  "[image]",
  "[video]",
  "[sticker]",
  "[media]",
]);

const MIME_EXTENSION_MAP: Record<string, string> = {
  "application/pdf": "PDF",
  "application/msword": "DOC",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "DOCX",
  "application/vnd.ms-excel": "XLS",
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "XLSX",
  "application/vnd.ms-powerpoint": "PPT",
  "application/vnd.openxmlformats-officedocument.presentationml.presentation": "PPTX",
  "application/zip": "ZIP",
  "application/x-rar-compressed": "RAR",
  "text/csv": "CSV",
  "text/plain": "TXT",
};

export function extractFilenameFromMediaUrl(mediaUrl?: string | null): string | null {
  if (!mediaUrl) return null;
  if (/\/api\/v1\/storage\/files\/[^/]+\/download(?:[?#]|$)/i.test(mediaUrl)) {
    return null;
  }
  const raw = mediaUrl.split("?")[0].replace(/\/+$/, "").split("/").pop();
  if (!raw || raw.toLowerCase() === "download") return null;
  try {
    return decodeURIComponent(raw).trim() || null;
  } catch {
    return raw.trim() || null;
  }
}

export function resolveChatDocumentMeta(
  body: string,
  mediaUrl?: string | null,
  mimeType?: string | null,
  mediaFilename?: string | null,
  explicitCaption?: string | null
) {
  const realFileName =
    (mediaFilename || "").trim() || extractFilenameFromMediaUrl(mediaUrl);
  const cleanBody = (body || "").trim();
  const isPlaceholder =
    !cleanBody || CHAT_MEDIA_PLACEHOLDERS.has(cleanBody.toLowerCase());
  const displayTitle = realFileName || (!isPlaceholder ? cleanBody : "Documento anexo");

  let caption: string | null = null;
  if (explicitCaption !== undefined) {
    const cleanCap = (explicitCaption || "").trim();
    caption =
      cleanCap && !CHAT_MEDIA_PLACEHOLDERS.has(cleanCap.toLowerCase()) ? cleanCap : null;
  } else if (!isPlaceholder && cleanBody !== displayTitle) {
    caption = cleanBody;
  }

  const dotIdx = displayTitle.lastIndexOf(".");
  const normalizedMime = (mimeType || "").split(";")[0].trim().toLowerCase();
  const ext =
    dotIdx > 0 && dotIdx < displayTitle.length - 1
      ? displayTitle.slice(dotIdx + 1).toUpperCase().slice(0, 8)
      : MIME_EXTENSION_MAP[normalizedMime] ||
        normalizedMime.split("/").pop()?.toUpperCase().slice(0, 8) ||
        "DOC";

  return { displayTitle, caption, ext };
}

export function renderChatDocumentIcon(ext: string, isOutbound = false) {
  const upper = ext.toUpperCase();
  const iconClass = cn(
    "h-5 w-5 shrink-0",
    isOutbound ? "text-primary-foreground" : "text-primary"
  );
  if (upper === "PDF") return <IconFileTypePdf className={iconClass} />;
  if (["XLS", "XLSX", "CSV", "ODS"].includes(upper)) {
    return <IconFileSpreadsheet className={iconClass} />;
  }
  if (["XML", "JSON", "KML", "KMZ", "HTML"].includes(upper)) {
    return <IconFileCode className={iconClass} />;
  }
  if (["ZIP", "RAR", "7Z", "TAR", "GZ"].includes(upper)) {
    return <IconFileZip className={iconClass} />;
  }
  if (["DOC", "DOCX", "TXT", "RTF", "ODT"].includes(upper)) {
    return <IconFileText className={iconClass} />;
  }
  return <IconFileDescription className={iconClass} />;
}

export function extractLinksFromMessageText(text?: string | null): {
  url: string;
  href: string;
  domain: string;
  title: string;
}[] {
  if (!text) return [];
  const regex = /(?:https?:\/\/|www\.)[^\s<>"`]+/gi;
  const matches = text.match(regex) || [];
  const seen = new Set<string>();
  const results: { url: string; href: string; domain: string; title: string }[] = [];

  for (let rawUrl of matches) {
    while (rawUrl.length > 0) {
      const last = rawUrl[rawUrl.length - 1];
      if (last && [".", ",", ";", ":", "!", "?", "'", '"', ")"].includes(last)) {
        rawUrl = rawUrl.slice(0, -1);
      } else {
        break;
      }
    }
    if (!rawUrl || (/^www\./i.test(rawUrl) && !rawUrl.slice(4).includes("."))) {
      continue;
    }
    const href = /^https?:\/\//i.test(rawUrl) ? rawUrl : `https://${rawUrl}`;
    if (seen.has(href)) continue;
    seen.add(href);

    let domain = rawUrl;
    let title = rawUrl;
    try {
      const parsed = new URL(href);
      domain = parsed.hostname.replace(/^www\./i, "");
      const pathPart =
        parsed.pathname && parsed.pathname !== "/"
          ? decodeURIComponent(parsed.pathname).replace(/\/+$/, "")
          : "";
      title = pathPart ? `${domain}${pathPart}` : domain;
    } catch {
      // Fallback para URL bruta
    }
    results.push({ url: rawUrl, href, domain, title });
  }

  return results;
}

export function buildConversationGallery(
  messages: readonly ChatGallerySourceMessage[],
  defaultIncomingName = "Contato"
): {
  mediaItems: GalleryMediaItem[];
  audioItems: GalleryAudioItem[];
  docItems: GalleryDocItem[];
  linkItems: GalleryLinkItem[];
  totalCount: number;
} {
  const mediaItems: GalleryMediaItem[] = [];
  const audioItems: GalleryAudioItem[] = [];
  const docItems: GalleryDocItem[] = [];
  const linkItems: GalleryLinkItem[] = [];

  for (const m of messages) {
    const senderName =
      m.direction === "outbound"
        ? m.sender_type === "ai"
          ? "Agente IA"
          : m.sender_name?.trim() || "Você"
        : m.sender_name?.trim() || defaultIncomingName;

    const cleanBody = (m.body || "").trim();
    const isPlaceholder = CHAT_MEDIA_PLACEHOLDERS.has(cleanBody.toLowerCase());

    const authUrl = m.media_deleted ? null : authenticateStorageUrlIfNeeded(m.media_url);
    const preferredFileName =
      (m.media_filename || "").trim() || extractFilenameFromMediaUrl(m.media_url);
    const resolvedCaption =
      m.caption !== undefined
        ? m.caption?.trim() && !CHAT_MEDIA_PLACEHOLDERS.has(m.caption.trim().toLowerCase())
          ? m.caption.trim()
          : null
        : !isPlaceholder && cleanBody
          ? cleanBody
          : null;

    if (authUrl && (m.message_type === "image" || m.message_type === "video")) {
      mediaItems.push({
        index: mediaItems.length,
        messageId: m.id,
        kind: m.message_type === "video" ? "video" : "image",
        url: authUrl,
        thumbnailUrl: authenticateStorageUrlIfNeeded(m.media_thumbnail_url),
        storageTier: m.media_storage_tier ?? null,
        fileName:
          preferredFileName ||
          `${m.message_type === "video" ? "video" : "foto"}-${m.id.slice(0, 8)}.${
            m.message_type === "video" ? "mp4" : "jpg"
          }`,
        caption: resolvedCaption,
        senderName,
        createdAt: m.created_at,
        storedFileId: m.stored_file_id ?? null,
        storedFileCode: m.stored_file_code ?? null,
        externalId: m.external_id ?? null,
        metadataJson:
          m.metadata_json && typeof m.metadata_json === "object"
            ? { ...m.metadata_json }
            : {},
      });
    } else if (authUrl && m.message_type === "audio") {
      audioItems.push({
        messageId: m.id,
        url: authUrl,
        fileName: preferredFileName || `audio-${m.id.slice(0, 8)}.ogg`,
        mimeType: m.media_mime_type || "audio/ogg",
        senderName,
        createdAt: m.created_at,
      });
    } else if (m.message_type === "document" && !m.media_deleted) {
      const docMeta = resolveChatDocumentMeta(
        m.body,
        m.media_url,
        m.media_mime_type,
        m.media_filename,
        m.caption
      );
      const authThumbUrl = authenticateStorageUrlIfNeeded(m.media_thumbnail_url);
      docItems.push({
        messageId: m.id,
        url: authUrl,
        fileName: docMeta.displayTitle,
        ext: docMeta.ext,
        mimeType: m.media_mime_type || null,
        thumbnailUrl: authThumbUrl,
        pageCount: m.media_page_count ?? null,
        fileSizeBytes: m.media_file_size_bytes ?? null,
        storedFileId: m.stored_file_id ?? null,
        storedFileCode: m.stored_file_code ?? null,
        senderName,
        createdAt: m.created_at,
      });
    }

    const linkSourceText =
      m.message_type === "document"
        ? resolveChatDocumentMeta(
            m.body,
            m.media_url,
            m.media_mime_type,
            m.media_filename,
            m.caption
          ).caption || ""
        : resolvedCaption || "";

    if (linkSourceText) {
      const links = extractLinksFromMessageText(linkSourceText);
      for (const lnk of links) {
        linkItems.push({
          messageId: m.id,
          url: lnk.url,
          href: lnk.href,
          domain: lnk.domain,
          title: lnk.title,
          text: linkSourceText,
          senderName,
          createdAt: m.created_at,
        });
      }
    }
  }

  return {
    mediaItems,
    audioItems,
    docItems,
    linkItems,
    totalCount:
      mediaItems.length + audioItems.length + docItems.length + linkItems.length,
  };
}

export const ChatGalleryModal: React.FC<{
  open: boolean;
  title?: string;
  initialTab?: GalleryTab;
  mediaItems: GalleryMediaItem[];
  audioItems: GalleryAudioItem[];
  docItems: GalleryDocItem[];
  linkItems: GalleryLinkItem[];
  onClose: () => void;
  onSelectMedia: (mediaIndex: number) => void;
  onOpenDocument?: (doc: GalleryDocItem) => void;
  onJumpToMessage?: (messageId: string) => void;
  onForwardMessage?: (messageId: string) => void;
}> = ({
  open,
  title,
  initialTab = "media",
  mediaItems,
  audioItems,
  docItems,
  linkItems,
  onClose,
  onSelectMedia,
  onOpenDocument,
  onJumpToMessage,
  onForwardMessage,
}) => {
  const [tab, setTab] = useState<GalleryTab>(initialTab);
  const [failedDocThumbs, setFailedDocThumbs] = useState<Record<string, boolean>>({});

  useEffect(() => {
    if (open) {
      if (
        initialTab === "media" &&
        mediaItems.length === 0 &&
        docItems.length > 0
      ) {
        setTab("docs");
      } else {
        setTab(initialTab);
      }
    }
  }, [open, initialTab, mediaItems.length, docItems.length]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  const groupedMedia = useMemo(() => {
    const groups: { monthLabel: string; items: GalleryMediaItem[] }[] = [];
    const reversed = [...mediaItems].reverse();
    for (const item of reversed) {
      const monthLabel = formatMonthYearGroupPtBr(item.createdAt);
      const last = groups[groups.length - 1];
      if (!last || last.monthLabel !== monthLabel) {
        groups.push({ monthLabel, items: [item] });
      } else {
        last.items.push(item);
      }
    }
    return groups;
  }, [mediaItems]);

  const reversedAudios = useMemo(() => [...audioItems].reverse(), [audioItems]);
  const reversedDocs = useMemo(() => [...docItems].reverse(), [docItems]);
  const reversedLinks = useMemo(() => [...linkItems].reverse(), [linkItems]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 m-0 z-50 flex items-center justify-center bg-black/60 p-3 backdrop-blur-xs sm:p-6"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="chat-gallery-modal-title"
        onClick={(e) => e.stopPropagation()}
        className="flex max-h-[88dvh] w-full max-w-4xl flex-col overflow-hidden rounded-xl border border-border bg-card text-foreground shadow-2xl"
      >
        {/* Cabeçalho */}
        <header className="flex items-center justify-between border-b border-border px-4 py-3 sm:px-5 bg-card">
          <div className="flex min-w-0 items-center gap-2.5">
            <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary border border-primary/20">
              <IconPhoto className="h-4 w-4" />
            </span>
            <div className="min-w-0">
              <h2
                id="chat-gallery-modal-title"
                className="truncate text-sm font-bold leading-tight text-foreground"
              >
                Galeria da conversa
              </h2>
              <p className="truncate text-[11px] text-muted-foreground">
                {title ? `${title} · ` : ""}
                {mediaItems.length} mídia(s) · {audioItems.length} áudio(s) ·{" "}
                {docItems.length} documento(s) · {linkItems.length} link(s)
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Fechar galeria"
            className="rounded-md p-1.5 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
          >
            <IconX className="h-4 w-4" />
          </button>
        </header>

        {/* Abas */}
        <div className="flex flex-wrap items-center gap-1 border-b border-border bg-muted/30 px-4 py-2 sm:px-5">
          <button
            type="button"
            onClick={() => setTab("media")}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition-colors",
              tab === "media"
                ? "bg-primary text-primary-foreground shadow-2xs"
                : "text-muted-foreground hover:bg-muted hover:text-foreground"
            )}
          >
            <IconPhoto className="h-3.5 w-3.5" />
            <span>Fotos &amp; Vídeos ({mediaItems.length})</span>
          </button>

          <button
            type="button"
            onClick={() => setTab("audios")}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition-colors",
              tab === "audios"
                ? "bg-primary text-primary-foreground shadow-2xs"
                : "text-muted-foreground hover:bg-muted hover:text-foreground"
            )}
          >
            <IconHeadphones className="h-3.5 w-3.5" />
            <span>Áudios ({audioItems.length})</span>
          </button>

          <button
            type="button"
            onClick={() => setTab("docs")}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition-colors",
              tab === "docs"
                ? "bg-primary text-primary-foreground shadow-2xs"
                : "text-muted-foreground hover:bg-muted hover:text-foreground"
            )}
          >
            <IconFileText className="h-3.5 w-3.5" />
            <span>Documentos ({docItems.length})</span>
          </button>

          <button
            type="button"
            onClick={() => setTab("links")}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition-colors",
              tab === "links"
                ? "bg-primary text-primary-foreground shadow-2xs"
                : "text-muted-foreground hover:bg-muted hover:text-foreground"
            )}
          >
            <IconLink className="h-3.5 w-3.5" />
            <span>Links ({linkItems.length})</span>
          </button>
        </div>

        {/* Conteúdo */}
        <div className="min-h-[280px] flex-1 overflow-y-auto p-4 sm:p-5 bg-background">
          {tab === "media" && (
            <>
              {groupedMedia.length === 0 ? (
                <div className="flex h-56 flex-col items-center justify-center gap-2 text-center text-xs text-muted-foreground">
                  <IconPhoto className="h-8 w-8 opacity-40" />
                  <p>Nenhuma foto ou vídeo encontrado nesta conversa.</p>
                </div>
              ) : (
                <div className="space-y-5">
                  {groupedMedia.map((group) => (
                    <section key={group.monthLabel}>
                      <h3 className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground mb-2.5 border-b border-border pb-1">
                        {group.monthLabel} ({group.items.length})
                      </h3>
                      <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 md:grid-cols-4">
                        {group.items.map((item) => (
                          <div
                            key={`${item.messageId}-${item.index}`}
                            className="group relative aspect-square overflow-hidden rounded-lg border border-border bg-muted/30"
                          >
                            <button
                              type="button"
                              onClick={() => {
                                onClose();
                                onSelectMedia(item.index);
                              }}
                              className="block h-full w-full text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                              title={`${item.senderName} — ${formatFullDateTimePtBr(item.createdAt)}`}
                            >
                              {item.kind === "video" ? (
                                <>
                                  <video
                                    src={item.url}
                                    poster={item.thumbnailUrl || undefined}
                                    preload={item.storageTier === "cloud_only" ? "none" : "metadata"}
                                    muted
                                    className="h-full w-full object-cover transition-transform duration-200 group-hover:scale-105"
                                  />
                                  <span className="absolute left-2 top-2 inline-flex items-center gap-1 rounded bg-card/90 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-foreground shadow-2xs border border-border">
                                    <IconPlayerPlayFilled className="h-2.5 w-2.5" />
                                    VÍDEO
                                  </span>
                                </>
                              ) : (
                                <img
                                  src={item.thumbnailUrl || item.url}
                                  alt={item.caption || item.fileName}
                                  loading="lazy"
                                  className="h-full w-full object-cover transition-transform duration-200 group-hover:scale-105"
                                />
                              )}
                            </button>

                            <div className="pointer-events-none absolute inset-x-0 bottom-0 flex items-end justify-between gap-1 bg-card/95 border-t border-border px-2 py-1.5 opacity-0 transition-opacity group-hover:opacity-100">
                              <div className="min-w-0">
                                <p className="truncate text-[11px] font-semibold text-foreground">
                                  {item.senderName}
                                </p>
                                <p className="truncate font-mono text-[10px] text-muted-foreground">
                                  {formatFullDateTimePtBr(item.createdAt)}
                                </p>
                              </div>
                              {onJumpToMessage && (
                                <button
                                  type="button"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    onClose();
                                    onJumpToMessage(item.messageId);
                                  }}
                                  title="Ir para a mensagem na conversa"
                                  className="pointer-events-auto shrink-0 rounded border border-border bg-background p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
                                >
                                  <IconCornerUpLeft className="h-3.5 w-3.5" />
                                </button>
                              )}
                            </div>
                          </div>
                        ))}
                      </div>
                    </section>
                  ))}
                </div>
              )}
            </>
          )}

          {tab === "audios" && (
            <>
              {reversedAudios.length === 0 ? (
                <div className="flex h-56 flex-col items-center justify-center gap-2 text-center text-xs text-muted-foreground">
                  <IconHeadphones className="h-8 w-8 opacity-40" />
                  <p>Nenhum áudio encontrado nesta conversa.</p>
                </div>
              ) : (
                <ul className="space-y-2.5">
                  {reversedAudios.map((audio, idx) => (
                    <li
                      key={`${audio.messageId}-${idx}`}
                      className="flex flex-col gap-2.5 rounded-lg border border-border bg-card px-3.5 py-3 transition-colors hover:bg-muted/30 sm:flex-row sm:items-center sm:justify-between"
                    >
                      <div className="flex min-w-0 flex-1 items-center gap-3">
                        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary border border-primary/20">
                          <IconHeadphones className="h-4 w-4" />
                        </span>
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                            <span className="truncate text-xs font-semibold text-foreground">
                              {audio.senderName}
                            </span>
                            <span className="truncate text-[11px] text-muted-foreground font-mono">
                              {formatFullDateTimePtBr(audio.createdAt)}
                            </span>
                          </div>
                          <ChatAudioPlayer
                            messageId={audio.messageId}
                            src={audio.url}
                            direction="outbound"
                            compact
                            className="mt-1.5 max-w-md"
                          />
                        </div>
                      </div>

                      <div className="flex shrink-0 items-center gap-1.5 self-end sm:self-center">
                        {onJumpToMessage && (
                          <button
                            type="button"
                            onClick={() => {
                              onClose();
                              onJumpToMessage(audio.messageId);
                            }}
                            className="inline-flex h-7 items-center gap-1 rounded-md border border-border bg-background px-2.5 text-[11px] font-medium text-foreground transition-colors hover:bg-muted"
                          >
                            <IconCornerUpLeft className="h-3 w-3" />
                            <span>Mensagem</span>
                          </button>
                        )}
                        <a
                          href={audio.url}
                          download={audio.fileName}
                          target="_blank"
                          rel="noreferrer noopener"
                          className="inline-flex h-7 items-center gap-1 rounded-md bg-primary px-2.5 text-[11px] font-semibold text-primary-foreground transition-opacity hover:opacity-90"
                        >
                          <IconDownload className="h-3 w-3" />
                          <span>Baixar</span>
                        </a>
                        {onForwardMessage && (
                          <button
                            type="button"
                            onClick={() => {
                              onClose();
                              onForwardMessage(audio.messageId);
                            }}
                            title="Encaminhar áudio"
                            className="inline-flex h-7 items-center gap-1 rounded-md border border-border bg-background px-2.5 text-[11px] font-medium text-foreground transition-colors hover:bg-muted"
                          >
                            <IconArrowForwardUp className="h-3 w-3" />
                            <span>Encaminhar</span>
                          </button>
                        )}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </>
          )}

          {tab === "docs" && (
            <>
              {reversedDocs.length === 0 ? (
                <div className="flex h-56 flex-col items-center justify-center gap-2 text-center text-xs text-muted-foreground">
                  <IconFileText className="h-8 w-8 opacity-40" />
                  <p>Nenhum documento compartilhado nesta conversa.</p>
                </div>
              ) : (
                <ul className="space-y-2">
                  {reversedDocs.map((doc, idx) => {
                    const hasPdfThumb =
                      doc.ext.toUpperCase() === "PDF" &&
                      Boolean(doc.thumbnailUrl) &&
                      !failedDocThumbs[doc.messageId];
                    const pageInfo =
                      typeof doc.pageCount === "number" && doc.pageCount > 0
                        ? ` · ${doc.pageCount} ${doc.pageCount === 1 ? "página" : "páginas"}`
                        : "";
                    return (
                    <li
                      key={`${doc.messageId}-${idx}`}
                      className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-card px-3.5 py-2.5 transition-colors hover:bg-muted/30"
                    >
                      <button
                        type="button"
                        onClick={() => {
                          if (onOpenDocument && doc.url) {
                            onOpenDocument(doc);
                          } else if (doc.url && typeof window !== "undefined") {
                            window.open(doc.url, "_blank", "noopener,noreferrer");
                          }
                        }}
                        className="flex min-w-0 flex-1 items-center gap-3 text-left cursor-pointer"
                      >
                        {hasPdfThumb ? (
                          <span className="flex h-12 w-10 shrink-0 items-center justify-center overflow-hidden rounded border border-border bg-white">
                            <img
                              src={doc.thumbnailUrl!}
                              alt={doc.fileName}
                              loading="lazy"
                              onError={() =>
                                setFailedDocThumbs((prev) => ({
                                  ...prev,
                                  [doc.messageId]: true,
                                }))
                              }
                              className="h-full w-full object-cover object-top"
                            />
                          </span>
                        ) : (
                          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary border border-primary/20">
                            {renderChatDocumentIcon(doc.ext, false)}
                          </span>
                        )}
                        <div className="min-w-0">
                          <p
                            className="truncate text-xs font-semibold text-foreground"
                            title={doc.fileName}
                          >
                            {doc.fileName}
                          </p>
                          <p className="truncate text-[11px] text-muted-foreground">
                            <span className="font-mono uppercase">{doc.ext}</span>
                            {pageInfo} · {doc.senderName} · {formatFullDateTimePtBr(doc.createdAt)}
                          </p>
                        </div>
                      </button>

                      <div className="flex shrink-0 items-center gap-1.5">
                        {onJumpToMessage && (
                          <button
                            type="button"
                            onClick={() => {
                              onClose();
                              onJumpToMessage(doc.messageId);
                            }}
                            className="inline-flex h-7 items-center gap-1 rounded-md border border-border bg-background px-2.5 text-[11px] font-medium text-foreground transition-colors hover:bg-muted"
                          >
                            <IconCornerUpLeft className="h-3 w-3" />
                            <span>Mensagem</span>
                          </button>
                        )}
                        {doc.url && (
                          <>
                            <a
                              href={doc.url}
                              target="_blank"
                              rel="noreferrer noopener"
                              className="inline-flex h-7 items-center gap-1 rounded-md border border-border bg-background px-2.5 text-[11px] font-medium text-foreground transition-colors hover:bg-muted"
                            >
                              <IconExternalLink className="h-3 w-3" />
                              <span>Abrir</span>
                            </a>
                            <a
                              href={doc.url}
                              download={doc.fileName}
                              target="_blank"
                              rel="noreferrer noopener"
                              className="inline-flex h-7 items-center gap-1 rounded-md bg-primary px-2.5 text-[11px] font-semibold text-primary-foreground transition-opacity hover:opacity-90"
                            >
                              <IconDownload className="h-3 w-3" />
                              <span>Baixar</span>
                            </a>
                            {onForwardMessage && (
                              <button
                                type="button"
                                onClick={() => {
                                  onClose();
                                  onForwardMessage(doc.messageId);
                                }}
                                title="Encaminhar documento"
                                className="inline-flex h-7 items-center gap-1 rounded-md border border-border bg-background px-2.5 text-[11px] font-medium text-foreground transition-colors hover:bg-muted"
                              >
                                <IconArrowForwardUp className="h-3 w-3" />
                                <span>Encaminhar</span>
                              </button>
                            )}
                          </>
                        )}
                      </div>
                    </li>
                    );
                  })}
                </ul>
              )}
            </>
          )}

          {tab === "links" && (
            <>
              {reversedLinks.length === 0 ? (
                <div className="flex h-56 flex-col items-center justify-center gap-2 text-center text-xs text-muted-foreground">
                  <IconLink className="h-8 w-8 opacity-40" />
                  <p>Nenhum link compartilhado nesta conversa.</p>
                </div>
              ) : (
                <ul className="space-y-2">
                  {reversedLinks.map((lnk, idx) => (
                    <li
                      key={`${lnk.messageId}-${idx}`}
                      className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-card px-3.5 py-2.5 transition-colors hover:bg-muted/30"
                    >
                      <div className="flex min-w-0 flex-1 items-start gap-3">
                        <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary border border-primary/20">
                          <IconLink className="h-4 w-4" />
                        </span>
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-1.5">
                            <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[10px] font-semibold text-foreground border border-border">
                              {lnk.domain}
                            </span>
                            <span className="truncate text-[11px] text-muted-foreground">
                              {lnk.senderName} · {formatFullDateTimePtBr(lnk.createdAt)}
                            </span>
                          </div>
                          <a
                            href={lnk.href}
                            target="_blank"
                            rel="noreferrer noopener"
                            className="mt-0.5 block truncate text-xs font-semibold text-primary hover:underline"
                          >
                            {lnk.url}
                          </a>
                          <p className="mt-0.5 line-clamp-1 text-[11.5px] text-muted-foreground">
                            {lnk.text}
                          </p>
                        </div>
                      </div>

                      <div className="flex shrink-0 items-center gap-1.5">
                        {onJumpToMessage && (
                          <button
                            type="button"
                            onClick={() => {
                              onClose();
                              onJumpToMessage(lnk.messageId);
                            }}
                            className="inline-flex h-7 items-center gap-1 rounded-md border border-border bg-background px-2.5 text-[11px] font-medium text-foreground transition-colors hover:bg-muted"
                          >
                            <IconCornerUpLeft className="h-3 w-3" />
                            <span>Mensagem</span>
                          </button>
                        )}
                        <a
                          href={lnk.href}
                          target="_blank"
                          rel="noreferrer noopener"
                          className="inline-flex h-7 items-center gap-1 rounded-md bg-primary px-2.5 text-[11px] font-semibold text-primary-foreground transition-opacity hover:opacity-90"
                        >
                          <IconExternalLink className="h-3 w-3" />
                          <span>Abrir</span>
                        </a>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
};

function normalizeEditableMetadata(
  raw?: Record<string, unknown> | null
): Record<string, string> {
  if (!raw || typeof raw !== "object") return {};
  const out: Record<string, string> = {};
  for (const [k, v] of Object.entries(raw)) {
    const cleanKey = k.trim();
    if (!cleanKey || cleanKey === "gateway_filenames" || cleanKey === "gateway_filename") {
      continue;
    }
    if (v === null || v === undefined) continue;
    out[cleanKey] = typeof v === "string" ? v : String(v);
  }
  return out;
}

export const ChatMediaLightbox: React.FC<{
  items: GalleryMediaItem[];
  activeIndex: number | null;
  onClose: () => void;
  onChangeIndex: (nextIndex: number) => void;
  onJumpToMessage?: (messageId: string) => void;
  onOpenGalleryGrid?: () => void;
  onForwardMessage?: (messageId: string) => void;
  onSaveMediaDetails?: (
    item: GalleryMediaItem,
    payload: { caption: string; metadata_json: Record<string, unknown> }
  ) => Promise<void>;
  onOpenStoredFileStudio?: (fileCodeOrId: string) => void;
}> = ({
  items,
  activeIndex,
  onClose,
  onChangeIndex,
  onJumpToMessage,
  onOpenGalleryGrid,
  onForwardMessage,
  onSaveMediaDetails,
  onOpenStoredFileStudio,
}) => {
  const [zoom, setZoom] = useState(1);
  const [isSidebarOpen, setIsSidebarOpen] = useState(false);
  const [draftCaption, setDraftCaption] = useState("");
  const [draftMetadata, setDraftMetadata] = useState<Record<string, string>>({});
  const [newAttrKey, setNewAttrKey] = useState("");
  const [newAttrValue, setNewAttrValue] = useState("");
  const [savingDetails, setSavingDetails] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saveFeedback, setSaveFeedback] = useState<string | null>(null);
  const stripRef = useRef<HTMLDivElement>(null);
  const captionTextareaRef = useRef<HTMLTextAreaElement>(null);

  const isOpen =
    activeIndex !== null && activeIndex >= 0 && activeIndex < items.length;
  const current = isOpen ? items[activeIndex] ?? null : null;

  const initialMetadata = useMemo(
    () => normalizeEditableMetadata(current?.metadataJson),
    [current?.metadataJson]
  );

  useEffect(() => {
    if (!current) return;
    setDraftCaption(current.caption || "");
    setDraftMetadata(normalizeEditableMetadata(current.metadataJson));
    setNewAttrKey("");
    setNewAttrValue("");
    setSaveError(null);
    setSaveFeedback(null);
  }, [current?.messageId, current?.caption, current?.metadataJson, current]);

  useEffect(() => {
    const el = captionTextareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.max(76, Math.min(240, el.scrollHeight))}px`;
  }, [draftCaption, isSidebarOpen, current?.messageId]);

  const isDirty = useMemo(() => {
    if (!current) return false;
    if (draftCaption.trim() !== (current.caption || "").trim()) return true;
    if (newAttrKey.trim() || newAttrValue.trim()) return true;
    return JSON.stringify(draftMetadata) !== JSON.stringify(initialMetadata);
  }, [current, draftCaption, draftMetadata, initialMetadata, newAttrKey, newAttrValue]);

  const handleAddAttribute = () => {
    const cleanKey = newAttrKey.trim();
    if (!cleanKey) return;
    setDraftMetadata((prev) => ({
      ...prev,
      [cleanKey]: newAttrValue.trim(),
    }));
    setNewAttrKey("");
    setNewAttrValue("");
  };

  const handleSaveDetails = async () => {
    if (!current || !onSaveMediaDetails || savingDetails) return;
    const mergedMeta: Record<string, string> = { ...draftMetadata };
    if (newAttrKey.trim()) {
      mergedMeta[newAttrKey.trim()] = newAttrValue.trim();
    }
    setSavingDetails(true);
    setSaveError(null);
    setSaveFeedback(null);
    try {
      await onSaveMediaDetails(current, {
        caption: draftCaption.trim(),
        metadata_json: mergedMeta,
      });
      setDraftMetadata(mergedMeta);
      setNewAttrKey("");
      setNewAttrValue("");
      setSaveFeedback("Salvo");
      window.setTimeout(() => setSaveFeedback(null), 2500);
    } catch (err: any) {
      setSaveError(
        err?.response?.data?.message ||
          err?.message ||
          "Erro ao salvar legenda e metadados."
      );
    } finally {
      setSavingDetails(false);
    }
  };

  const adjustZoom = useCallback((delta: number, reset = false) => {
    setZoom((prev) => {
      if (reset) return 1;
      const next = Math.round((prev + delta) * 100) / 100;
      return Math.min(4, Math.max(0.5, next));
    });
  }, []);

  const stepPrev = useCallback(() => {
    if (!isOpen || items.length <= 1 || activeIndex === null) return;
    setZoom(1);
    onChangeIndex((activeIndex - 1 + items.length) % items.length);
  }, [isOpen, items.length, activeIndex, onChangeIndex]);

  const stepNext = useCallback(() => {
    if (!isOpen || items.length <= 1 || activeIndex === null) return;
    setZoom(1);
    onChangeIndex((activeIndex + 1) % items.length);
  }, [isOpen, items.length, activeIndex, onChangeIndex]);

  useEffect(() => {
    setZoom(1);
  }, [activeIndex]);

  useEffect(() => {
    if (isOpen) {
      setIsSidebarOpen(false);
    }
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen) return;
    const container = stripRef.current;
    if (!container || activeIndex === null) return;
    const activeThumb = container.querySelector<HTMLElement>(
      `[data-lb-idx="${activeIndex}"]`
    );
    if (typeof activeThumb?.scrollIntoView === "function") {
      activeThumb.scrollIntoView({
        behavior: "smooth",
        inline: "center",
        block: "nearest",
      });
    }
  }, [isOpen, activeIndex]);

  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
        return;
      }
      const target = e.target as HTMLElement | null;
      const isEditingField = Boolean(
        target &&
          (target.tagName === "TEXTAREA" ||
            target.tagName === "INPUT" ||
            target.tagName === "SELECT" ||
            target.isContentEditable)
      );
      if (isEditingField) {
        return;
      }
      if (e.key === "ArrowLeft") {
        e.preventDefault();
        stepPrev();
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        stepNext();
      } else if (e.key === "+" || e.key === "=") {
        e.preventDefault();
        adjustZoom(0.25);
      } else if (e.key === "-") {
        e.preventDefault();
        adjustZoom(-0.25);
      } else if (e.key === "0") {
        e.preventDefault();
        adjustZoom(0, true);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose, stepPrev, stepNext, adjustZoom]);

  if (!isOpen || !current || activeIndex === null) return null;

  const canEdit = Boolean(onSaveMediaDetails);
  const metadataEntries = Object.entries(draftMetadata);

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Visualizador de mídia em tela cheia"
      className="fixed inset-0 m-0 z-50 flex flex-col bg-background/95 backdrop-blur-md text-foreground select-none"
    >
      {/* Barra superior */}
      <header className="max-md:pt-safe border-b border-border bg-card shrink-0">
        <div className="flex flex-wrap items-center justify-between gap-2 md:gap-3 px-3 md:px-4 py-2.5">
        <div className="flex min-w-0 items-center gap-2.5">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <p className="truncate text-xs font-semibold text-foreground">
                {current.senderName}
              </p>
              <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] font-medium text-muted-foreground border border-border">
                {activeIndex + 1} / {items.length}
              </span>
              {current.storedFileCode && (
                <span className="rounded bg-primary/10 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-primary border border-primary/20">
                  {current.storedFileCode}
                </span>
              )}
            </div>
            <p className="truncate font-mono text-[11px] text-muted-foreground">
              {formatFullDateTimePtBr(current.createdAt)}
              {current.fileName ? ` · ${current.fileName}` : ""}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {current.kind === "image" && (
            <div className="flex items-center rounded-md border border-border bg-muted/40 p-0.5">
              <button
                type="button"
                onClick={() => adjustZoom(-0.25)}
                title="Diminuir zoom (-)"
                aria-label="Diminuir zoom"
                className="rounded px-2 py-1 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
              >
                <IconZoomOut className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                onClick={() => adjustZoom(0, true)}
                title="Restaurar zoom (100%)"
                className="min-w-[48px] rounded px-1.5 py-1 text-center font-mono text-[11px] font-medium text-foreground transition-colors hover:bg-muted"
              >
                {Math.round(zoom * 100)}%
              </button>
              <button
                type="button"
                onClick={() => adjustZoom(0.25)}
                title="Aumentar zoom (+)"
                aria-label="Aumentar zoom"
                className="rounded px-2 py-1 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
              >
                <IconZoomIn className="h-3.5 w-3.5" />
              </button>
            </div>
          )}

          {onJumpToMessage && (
            <button
              type="button"
              onClick={() => {
                onClose();
                onJumpToMessage(current.messageId);
              }}
              title="Localizar mensagem na conversa"
              className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border bg-background px-2.5 text-xs font-medium text-foreground transition-colors hover:bg-muted"
            >
              <IconCornerUpLeft className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Ir para a mensagem</span>
            </button>
          )}

          {onOpenGalleryGrid && (
            <button
              type="button"
              onClick={() => {
                onClose();
                onOpenGalleryGrid();
              }}
              title="Ver todas as mídias, documentos e links em grade"
              className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border bg-background px-2.5 text-xs font-medium text-foreground transition-colors hover:bg-muted"
            >
              <IconLayoutGrid className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Grade</span>
            </button>
          )}

          <a
            href={current.url}
            download={current.fileName}
            title="Baixar arquivo original"
            className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border bg-background px-2.5 text-xs font-medium text-foreground transition-colors hover:bg-muted"
          >
            <IconDownload className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">Baixar</span>
          </a>

          {onForwardMessage && (
            <button
              type="button"
              data-testid="lightbox-forward-btn"
              onClick={() => {
                onClose();
                onForwardMessage(current.messageId);
              }}
              title="Encaminhar mídia"
              className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border bg-background px-2.5 text-xs font-medium text-foreground transition-colors hover:bg-muted"
            >
              <IconArrowForwardUp className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Encaminhar</span>
            </button>
          )}

          <button
            type="button"
            onClick={() => setIsSidebarOpen((prev) => !prev)}
            title={isSidebarOpen ? "Ocultar detalhes e legenda" : "Mostrar detalhes e legenda"}
            aria-label="Alternar painel lateral de detalhes"
            className={cn(
              "inline-flex h-8 items-center gap-1.5 rounded-md border px-2.5 text-xs font-medium transition-colors",
              isSidebarOpen
                ? "border-primary/40 bg-primary/10 text-primary"
                : "border-border bg-background text-foreground hover:bg-muted"
            )}
          >
            {isSidebarOpen ? (
              <IconLayoutSidebarRightCollapse className="h-3.5 w-3.5" />
            ) : (
              <IconLayoutSidebarRightExpand className="h-3.5 w-3.5" />
            )}
            <span className="hidden md:inline">Detalhes</span>
          </button>

          <button
            type="button"
            onClick={onClose}
            title="Fechar (Esc)"
            aria-label="Fechar visualizador"
            className="inline-flex h-8 w-8 items-center justify-center rounded-md border border-border bg-background text-muted-foreground transition-colors hover:bg-destructive hover:text-destructive-foreground"
          >
            <IconX className="h-4 w-4" />
          </button>
        </div>
        </div>
      </header>

      {/* Corpo principal: Palco à esquerda + Sidebar de Legenda/Metadados à direita */}
      <div className="relative flex min-h-0 flex-1 overflow-hidden">
        <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
          <div
            className="relative flex min-h-0 flex-1 items-center justify-center overflow-hidden p-4 sm:p-8"
            onClick={(e) => {
              if (e.target === e.currentTarget) {
                onClose();
              }
            }}
            onWheel={(e) => {
              if (current.kind !== "image") return;
              e.preventDefault();
              adjustZoom(e.deltaY < 0 ? 0.2 : -0.2);
            }}
          >
            {items.length > 1 && (
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  stepPrev();
                }}
                title="Anterior (←)"
                aria-label="Mídia anterior"
                className="absolute left-3 top-1/2 z-10 flex h-11 w-11 -translate-y-1/2 items-center justify-center rounded-full border border-border bg-card text-foreground shadow-lg transition-transform hover:scale-105 hover:bg-muted sm:left-5"
              >
                <IconChevronLeft className="h-5 w-5" />
              </button>
            )}

            <div className="flex max-h-full max-w-full items-center justify-center overflow-auto">
              {current.kind === "video" ? (
                <video
                  key={current.url}
                  src={current.url}
                  controls
                  autoPlay
                  playsInline
                  className="max-h-[72dvh] max-w-full rounded-lg border border-border bg-card shadow-xl"
                />
              ) : (
                <img
                  key={current.url}
                  src={current.url}
                  alt={current.caption || current.fileName}
                  onDoubleClick={() => setZoom((prev) => (prev > 1 ? 1 : 2))}
                  style={{
                    transform: `scale(${zoom})`,
                    transformOrigin: "center center",
                  }}
                  className={cn(
                    "max-h-[72dvh] max-w-full rounded-md object-contain shadow-xl transition-transform duration-150",
                    zoom > 1 ? "cursor-zoom-out" : "cursor-zoom-in"
                  )}
                />
              )}
            </div>

            {items.length > 1 && (
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  stepNext();
                }}
                title="Próxima (→)"
                aria-label="Próxima mídia"
                className="absolute right-3 top-1/2 z-10 flex h-11 w-11 -translate-y-1/2 items-center justify-center rounded-full border border-border bg-card text-foreground shadow-lg transition-transform hover:scale-105 hover:bg-muted sm:right-5"
              >
                <IconChevronRight className="h-5 w-5" />
              </button>
            )}
          </div>

          {/* Legenda inferior exibida apenas quando a sidebar lateral estiver fechada */}
          {!isSidebarOpen && current.caption && (
            <div className="mx-auto max-h-28 w-full max-w-3xl overflow-y-auto px-4 pb-2 text-center text-xs leading-relaxed text-foreground select-text">
              <div className="inline-block rounded-md border border-border bg-card px-3.5 py-2 text-left shadow-2xs">
                {current.caption}
              </div>
            </div>
          )}
        </div>

        {/* Sidebar direita retrátil: Legenda herdada + Atributos & Metadados */}
        {isSidebarOpen && (
          <aside
            data-testid="lightbox-details-sidebar"
            aria-label="Atributos e legenda da mídia"
            className="w-80 shrink-0 border-l border-border bg-card flex flex-col overflow-y-auto p-4 space-y-4 select-text max-md:fixed max-md:inset-0 max-md:w-full max-md:border-l-0 max-md:z-30 max-md:pt-safe max-md:pb-safe max-md:shadow-2xl"
          >
            <div className="flex items-center justify-between border-b border-border pb-2.5 gap-2">
              <div className="min-w-0">
                <h3 className="text-xs font-bold text-foreground">
                  Detalhes &amp; Legenda
                </h3>
                <p className="text-[11px] text-muted-foreground">
                  Herdada da mensagem e servida na API (/api/wa)
                </p>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                {saveFeedback && (
                  <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-600 dark:text-emerald-400">
                    <IconCheck className="h-3.5 w-3.5" />
                    <span>{saveFeedback}</span>
                  </span>
                )}
                <button
                  type="button"
                  onClick={() => setIsSidebarOpen(false)}
                  title="Fechar detalhes"
                  aria-label="Fechar detalhes da mídia"
                  className="md:hidden inline-flex h-8 w-8 items-center justify-center rounded-md border border-border bg-background text-muted-foreground hover:bg-muted hover:text-foreground"
                >
                  <IconX className="h-4 w-4" />
                </button>
              </div>
            </div>

            {saveError && (
              <div
                role="alert"
                className="rounded-md border border-destructive/30 bg-destructive/10 px-2.5 py-2 text-xs text-destructive"
              >
                {saveError}
              </div>
            )}

            {/* Campo Legenda (editável quando onSaveMediaDetails fornecido) */}
            <div className="space-y-1.5">
              <label
                htmlFor="lightbox-caption-input"
                className="block text-xs font-semibold text-foreground"
              >
                Legenda
              </label>
              <textarea
                ref={captionTextareaRef}
                id="lightbox-caption-input"
                data-testid="lightbox-caption-input"
                value={draftCaption}
                onChange={(e) => setDraftCaption(e.target.value)}
                readOnly={!canEdit}
                rows={3}
                placeholder="Digite a legenda da imagem (ex.: identificador da caixa/ponto na obra)..."
                className="w-full rounded-lg border border-input bg-background px-3 py-2 text-xs leading-relaxed text-foreground placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring resize-none overflow-y-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
              />
            </div>

            {/* Seção expansível de Atributos / Metadados (metadata_json) */}
            <div className="space-y-2 pt-2 border-t border-border/60">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-foreground">
                  Atributos &amp; Metadados
                </span>
                <span className="font-mono text-[11px] text-muted-foreground">
                  ({metadataEntries.length})
                </span>
              </div>

              {metadataEntries.length === 0 ? (
                <p className="text-[11px] text-muted-foreground">
                  Nenhum atributo extra registrado nesta imagem.
                </p>
              ) : (
                <div className="space-y-1.5">
                  {metadataEntries.map(([k, val]) => (
                    <div
                      key={k}
                      className="flex items-center gap-1.5 rounded-md border border-border/70 bg-muted/30 px-2 py-1.5"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground truncate">
                          {k}
                        </div>
                        {canEdit ? (
                          <input
                            type="text"
                            aria-label={`Valor do atributo ${k}`}
                            value={val}
                            onChange={(e) =>
                              setDraftMetadata((prev) => ({
                                ...prev,
                                [k]: e.target.value,
                              }))
                            }
                            className="w-full bg-transparent text-xs text-foreground focus:outline-none"
                          />
                        ) : (
                          <div className="text-xs text-foreground break-words">
                            {val}
                          </div>
                        )}
                      </div>
                      {canEdit && (
                        <button
                          type="button"
                          onClick={() =>
                            setDraftMetadata((prev) => {
                              const next = { ...prev };
                              delete next[k];
                              return next;
                            })
                          }
                          title={`Remover atributo ${k}`}
                          aria-label={`Remover atributo ${k}`}
                          className="p-1 rounded text-muted-foreground hover:text-destructive hover:bg-muted shrink-0"
                        >
                          <IconX className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              )}

              {canEdit && (
                <div className="grid grid-cols-[1fr_1fr_auto] gap-1.5 pt-1">
                  <ClearableInput
                    placeholder="Atributo"
                    aria-label="Nome do novo atributo"
                    value={newAttrKey}
                    onChange={(e) => setNewAttrKey(e.target.value)}
                    onClear={() => setNewAttrKey("")}
                    className="h-8 text-xs"
                  />
                  <ClearableInput
                    placeholder="Valor"
                    aria-label="Valor do novo atributo"
                    value={newAttrValue}
                    onChange={(e) => setNewAttrValue(e.target.value)}
                    onClear={() => setNewAttrValue("")}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") {
                        e.preventDefault();
                        handleAddAttribute();
                      }
                    }}
                    className="h-8 text-xs"
                  />
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={handleAddAttribute}
                    disabled={!newAttrKey.trim()}
                    title="Adicionar atributo"
                    aria-label="Adicionar atributo"
                    className="h-8 w-8 p-0 shrink-0"
                  >
                    <IconPlus className="h-3.5 w-3.5" />
                  </Button>
                </div>
              )}
            </div>

            {canEdit && (
              <div className="pt-1 flex items-center justify-end gap-2">
                <Button
                  type="button"
                  size="sm"
                  onClick={() => void handleSaveDetails()}
                  disabled={savingDetails || !isDirty}
                  className="w-full h-8 text-xs"
                >
                  {savingDetails ? "Salvando..." : "Salvar"}
                </Button>
              </div>
            )}

            {/* Metadados Técnicos do Arquivo */}
            <div className="space-y-2 pt-3 border-t border-border/60 text-xs">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                Informações da Mídia
              </div>
              <div className="space-y-1.5 text-[11px]">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-muted-foreground">Autor:</span>
                  <span className="font-medium text-foreground truncate">
                    {current.senderName}
                  </span>
                </div>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-muted-foreground">Enviada em:</span>
                  <span className="font-mono text-foreground">
                    {formatFullDateTimePtBr(current.createdAt)}
                  </span>
                </div>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-muted-foreground">Arquivo:</span>
                  <span
                    className="font-mono text-foreground truncate max-w-[165px]"
                    title={current.fileName}
                  >
                    {current.fileName}
                  </span>
                </div>
                {current.storedFileCode && (
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-muted-foreground">Código Acervo:</span>
                    <span className="font-mono font-semibold text-primary">
                      {current.storedFileCode}
                    </span>
                  </div>
                )}
              </div>

              {(current.storedFileCode || current.storedFileId) &&
                onOpenStoredFileStudio && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() =>
                      onOpenStoredFileStudio(
                        current.storedFileCode || current.storedFileId!
                      )
                    }
                    className="w-full h-8 text-xs gap-1.5 mt-1"
                  >
                    <IconFolders className="h-3.5 w-3.5" />
                    <span>Abrir no Estúdio de Arquivos</span>
                  </Button>
                )}
            </div>
          </aside>
        )}
      </div>

      {/* Tira de miniaturas (filmstrip) */}
      {items.length > 1 && (
        <div
          ref={stripRef}
          className="flex items-center justify-start gap-2 overflow-x-auto border-t border-border bg-card px-4 py-2.5 sm:justify-center"
        >
          {items.map((item, idx) => {
            const active = idx === activeIndex;
            return (
              <button
                key={`${item.messageId}-${idx}`}
                type="button"
                data-lb-idx={idx}
                onClick={() => {
                  setZoom(1);
                  onChangeIndex(idx);
                }}
                title={`${item.senderName} — ${formatFullDateTimePtBr(item.createdAt)}`}
                className={cn(
                  "relative h-14 w-14 shrink-0 overflow-hidden rounded-md border-2 transition-all",
                  active
                    ? "scale-105 border-primary opacity-100 ring-2 ring-primary/40"
                    : "border-border opacity-60 hover:opacity-95"
                )}
              >
                {item.kind === "video" ? (
                  <>
                    <video
                      src={item.url}
                      preload="metadata"
                      muted
                      className="h-full w-full object-cover"
                    />
                    <span className="absolute inset-0 flex items-center justify-center bg-black/40">
                      <IconPlayerPlayFilled className="h-4 w-4 text-white" />
                    </span>
                  </>
                ) : (
                  <img
                    src={item.url}
                    alt={item.fileName}
                    loading="lazy"
                    className="h-full w-full object-cover"
                  />
                )}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
};
