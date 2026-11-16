import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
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
  IconHeadphones,
  IconLayoutGrid,
  IconLink,
  IconPhoto,
  IconPlayerPlayFilled,
  IconX,
  IconZoomIn,
  IconZoomOut,
} from "@tabler/icons-react";
import { cn } from "@/lib/utils";

export type GalleryTab = "media" | "audios" | "docs" | "links";

export interface GalleryMediaItem {
  index: number;
  messageId: string;
  kind: "image" | "video";
  url: string;
  fileName: string;
  caption: string | null;
  senderName: string;
  createdAt: string;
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
  media_url?: string | null;
  media_mime_type?: string | null;
  media_deleted?: boolean;
  created_at: string;
}

function authenticateStorageUrlIfNeeded(url?: string | null): string | null {
  if (!url) return null;
  const trimmed = url.trim();
  if (!trimmed) return null;
  const lower = trimmed.toLowerCase();
  if (lower.startsWith("javascript:") || lower.startsWith("vbscript:")) {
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

export function extractFilenameFromMediaUrl(mediaUrl?: string | null): string | null {
  if (!mediaUrl) return null;
  const raw = mediaUrl.split("?")[0].replace(/\/+$/, "").split("/").pop();
  if (!raw) return null;
  try {
    return decodeURIComponent(raw).trim() || null;
  } catch {
    return raw.trim() || null;
  }
}

export function resolveChatDocumentMeta(
  body: string,
  mediaUrl?: string | null,
  mimeType?: string | null
) {
  const urlName = extractFilenameFromMediaUrl(mediaUrl);
  const cleanBody = (body || "").trim();
  const isPlaceholder = !cleanBody || cleanBody === "[document]";
  const fileName = !isPlaceholder ? cleanBody : urlName || "Documento anexo";
  const displayTitle =
    urlName && cleanBody !== urlName && !isPlaceholder && !cleanBody.includes(".")
      ? urlName
      : fileName;
  const caption = !isPlaceholder && displayTitle !== cleanBody ? cleanBody : null;

  const dotIdx = displayTitle.lastIndexOf(".");
  const ext =
    dotIdx > 0 && dotIdx < displayTitle.length - 1
      ? displayTitle.slice(dotIdx + 1).toUpperCase().slice(0, 8)
      : mimeType?.split("/").pop()?.toUpperCase().slice(0, 8) || "DOC";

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
    const isPlaceholder = ["[document]", "[audio]", "[image]", "[video]"].includes(
      cleanBody
    );

    const authUrl = m.media_deleted ? null : authenticateStorageUrlIfNeeded(m.media_url);

    if (authUrl && (m.message_type === "image" || m.message_type === "video")) {
      const urlFile = extractFilenameFromMediaUrl(m.media_url);
      mediaItems.push({
        index: mediaItems.length,
        messageId: m.id,
        kind: m.message_type === "video" ? "video" : "image",
        url: authUrl,
        fileName:
          urlFile ||
          `${m.message_type === "video" ? "video" : "foto"}-${m.id.slice(0, 8)}.${
            m.message_type === "video" ? "mp4" : "jpg"
          }`,
        caption: !isPlaceholder && cleanBody ? cleanBody : null,
        senderName,
        createdAt: m.created_at,
      });
    } else if (authUrl && m.message_type === "audio") {
      const urlFile = extractFilenameFromMediaUrl(m.media_url);
      audioItems.push({
        messageId: m.id,
        url: authUrl,
        fileName: urlFile || `audio-${m.id.slice(0, 8)}.ogg`,
        mimeType: m.media_mime_type || "audio/ogg",
        senderName,
        createdAt: m.created_at,
      });
    } else if (m.message_type === "document" && !m.media_deleted) {
      const docMeta = resolveChatDocumentMeta(
        m.body,
        m.media_url,
        m.media_mime_type
      );
      docItems.push({
        messageId: m.id,
        url: authUrl,
        fileName: docMeta.displayTitle,
        ext: docMeta.ext,
        mimeType: m.media_mime_type || null,
        senderName,
        createdAt: m.created_at,
      });
    }

    if (cleanBody && !isPlaceholder) {
      const links = extractLinksFromMessageText(cleanBody);
      for (const lnk of links) {
        linkItems.push({
          messageId: m.id,
          url: lnk.url,
          href: lnk.href,
          domain: lnk.domain,
          title: lnk.title,
          text: cleanBody,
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
  onJumpToMessage?: (messageId: string) => void;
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
  onJumpToMessage,
}) => {
  const [tab, setTab] = useState<GalleryTab>(initialTab);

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
                                    preload="metadata"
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
                                  src={item.url}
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
                          <audio
                            controls
                            src={audio.url}
                            className="mt-1.5 h-8 w-full max-w-md"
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
                  {reversedDocs.map((doc, idx) => (
                    <li
                      key={`${doc.messageId}-${idx}`}
                      className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-card px-3.5 py-2.5 transition-colors hover:bg-muted/30"
                    >
                      <div className="flex min-w-0 flex-1 items-center gap-3">
                        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary border border-primary/20">
                          {renderChatDocumentIcon(doc.ext, false)}
                        </span>
                        <div className="min-w-0">
                          <p
                            className="truncate text-xs font-semibold text-foreground"
                            title={doc.fileName}
                          >
                            {doc.fileName}
                          </p>
                          <p className="truncate text-[11px] text-muted-foreground">
                            <span className="font-mono uppercase">{doc.ext}</span> ·{" "}
                            {doc.senderName} · {formatFullDateTimePtBr(doc.createdAt)}
                          </p>
                        </div>
                      </div>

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
                          </>
                        )}
                      </div>
                    </li>
                  ))}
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

export const ChatMediaLightbox: React.FC<{
  items: GalleryMediaItem[];
  activeIndex: number | null;
  onClose: () => void;
  onChangeIndex: (nextIndex: number) => void;
  onJumpToMessage?: (messageId: string) => void;
  onOpenGalleryGrid?: () => void;
}> = ({
  items,
  activeIndex,
  onClose,
  onChangeIndex,
  onJumpToMessage,
  onOpenGalleryGrid,
}) => {
  const [zoom, setZoom] = useState(1);
  const stripRef = useRef<HTMLDivElement>(null);

  const isOpen =
    activeIndex !== null && activeIndex >= 0 && activeIndex < items.length;
  const current = isOpen ? items[activeIndex] ?? null : null;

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
    if (!isOpen) return;
    const container = stripRef.current;
    if (!container || activeIndex === null) return;
    const activeThumb = container.querySelector<HTMLElement>(
      `[data-lb-idx="${activeIndex}"]`
    );
    activeThumb?.scrollIntoView({
      behavior: "smooth",
      inline: "center",
      block: "nearest",
    });
  }, [isOpen, activeIndex]);

  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
      } else if (e.key === "ArrowLeft") {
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

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Visualizador de mídia em tela cheia"
      className="fixed inset-0 m-0 z-50 flex flex-col bg-background/95 backdrop-blur-md text-foreground select-none"
    >
      {/* Barra superior */}
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-border bg-card px-4 py-2.5">
        <div className="flex min-w-0 items-center gap-2.5">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <p className="truncate text-xs font-semibold text-foreground">
                {current.senderName}
              </p>
              <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] font-medium text-muted-foreground border border-border">
                {activeIndex + 1} / {items.length}
              </span>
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
      </header>

      {/* Palco central */}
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
              className="max-h-[72dvh] max-w-[88vw] rounded-lg border border-border bg-card shadow-xl"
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
                "max-h-[72dvh] max-w-[88vw] rounded-md object-contain shadow-xl transition-transform duration-150",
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

      {/* Legenda da mídia */}
      {current.caption && (
        <div className="mx-auto max-h-28 w-full max-w-3xl overflow-y-auto px-4 pb-2 text-center text-xs leading-relaxed text-foreground select-text">
          <div className="inline-block rounded-md border border-border bg-card px-3.5 py-2 text-left shadow-2xs">
            {current.caption}
          </div>
        </div>
      )}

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
