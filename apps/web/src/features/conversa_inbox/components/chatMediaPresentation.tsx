import React from "react";
import {
  IconFileText,
  IconMicrophone,
  IconPhoto,
  IconSticker,
  IconVideo,
} from "@tabler/icons-react";
import { withAuthMediaUrl } from "@/features/storage/types";
import { cn } from "@/lib/utils";

export type PreviewMediaKind =
  | "audio"
  | "image"
  | "video"
  | "document"
  | "sticker"
  | "text";

export interface ParsedLastMessagePreview {
  senderPrefix: string | null;
  kind: PreviewMediaKind;
  label: string;
  rawRest: string;
}

const MIME_TO_EXT: Record<string, string> = {
  "audio/ogg": "ogg",
  "audio/opus": "ogg",
  "audio/mpeg": "mp3",
  "audio/mp3": "mp3",
  "audio/mp4": "m4a",
  "audio/aac": "aac",
  "audio/wav": "wav",
  "audio/x-wav": "wav",
  "audio/webm": "webm",
  "image/jpeg": "jpg",
  "image/jpg": "jpg",
  "image/png": "png",
  "image/webp": "webp",
  "image/gif": "gif",
  "video/mp4": "mp4",
  "video/webm": "webm",
  "video/quicktime": "mov",
  "application/pdf": "pdf",
  "application/msword": "doc",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
  "application/vnd.ms-excel": "xls",
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
  "application/zip": "zip",
  "text/plain": "txt",
  "text/csv": "csv",
};

const FALLBACK_EXT_BY_TYPE: Record<string, string> = {
  audio: "ogg",
  image: "jpg",
  video: "mp4",
  document: "bin",
  sticker: "webp",
};

function normalizeMatchText(raw: string): string {
  return (raw || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .trim();
}

function splitGroupSenderPrefix(raw: string): {
  senderPrefix: string | null;
  body: string;
} {
  const trimmed = raw.trim();
  if (!trimmed) return { senderPrefix: null, body: "" };
  // Evita confundir URLs (http://) ou horários (10:30) com "Remetente: mensagem"
  const match = trimmed.match(/^([^\n:]{1,48}):\s*(.+)$/);
  if (!match) return { senderPrefix: null, body: trimmed };
  const candidatePrefix = match[1].trim();
  const rest = match[2].trim();
  if (
    !candidatePrefix ||
    !rest ||
    /^https?$/i.test(candidatePrefix) ||
    /^\d{1,2}$/.test(candidatePrefix) ||
    candidatePrefix.startsWith("[")
  ) {
    return { senderPrefix: null, body: trimmed };
  }
  return { senderPrefix: candidatePrefix, body: rest };
}

function stripLeadingPrefix(text: string, prefixPattern: RegExp): string | null {
  const m = text.match(prefixPattern);
  if (!m) return null;
  return text.slice(m[0].length).trim();
}

export function parseLastMessagePreview(
  raw?: string | null
): ParsedLastMessagePreview {
  const clean = (raw || "").trim();
  if (!clean) {
    return { senderPrefix: null, kind: "text", label: "", rawRest: "" };
  }

  const { senderPrefix, body } = splitGroupSenderPrefix(clean);
  const norm = normalizeMatchText(body);

  if (
    norm === "[audio]" ||
    norm === "audio" ||
    norm === "mensagem de voz" ||
    norm === "[ptt]" ||
    norm === "[voice]" ||
    body.startsWith("🎵")
  ) {
    return {
      senderPrefix,
      kind: "audio",
      label: "Mensagem de voz",
      rawRest: body,
    };
  }

  const audioCaption = stripLeadingPrefix(body, /^(?:\[(?:[áa]udio|ptt|voice)\])\s*/i);
  if (audioCaption !== null) {
    return {
      senderPrefix,
      kind: "audio",
      label: audioCaption || "Mensagem de voz",
      rawRest: body,
    };
  }

  if (norm === "[image]" || norm === "[imagem]" || norm === "[foto]") {
    return {
      senderPrefix,
      kind: "image",
      label: "Foto",
      rawRest: body,
    };
  }
  const imgCaption = stripLeadingPrefix(
    body,
    /^(?:\[(?:image|imagem|foto)\]|📷)\s*/i
  );
  if (imgCaption !== null) {
    return {
      senderPrefix,
      kind: "image",
      label: imgCaption || "Foto",
      rawRest: body,
    };
  }

  if (norm === "[video]" || norm === "video") {
    return {
      senderPrefix,
      kind: "video",
      label: "Vídeo",
      rawRest: body,
    };
  }
  const vidCaption = stripLeadingPrefix(body, /^(?:\[(?:v[íi]deo)\]|🎥)\s*/i);
  if (vidCaption !== null) {
    return {
      senderPrefix,
      kind: "video",
      label: vidCaption || "Vídeo",
      rawRest: body,
    };
  }

  if (norm === "[document]" || norm === "[documento]") {
    return {
      senderPrefix,
      kind: "document",
      label: "Documento",
      rawRest: body,
    };
  }
  const docCaption = stripLeadingPrefix(
    body,
    /^(?:\[(?:document|documento)\]|📄)\s*/i
  );
  if (docCaption !== null) {
    return {
      senderPrefix,
      kind: "document",
      label: docCaption || "Documento",
      rawRest: body,
    };
  }

  if (norm === "[sticker]" || norm === "[figurinha]" || norm === "figurinha") {
    return {
      senderPrefix,
      kind: "sticker",
      label: "Figurinha",
      rawRest: body,
    };
  }

  return {
    senderPrefix,
    kind: "text",
    label: body,
    rawRest: body,
  };
}

export function matchesLastMessageSearch(
  preview: string | null | undefined,
  query: string
): boolean {
  const normQuery = normalizeMatchText(query);
  if (!normQuery) return true;
  if (!preview) return false;

  if (normalizeMatchText(preview).includes(normQuery)) {
    return true;
  }

  const parsed = parseLastMessagePreview(preview);
  const labelNorm = normalizeMatchText(parsed.label);
  if (labelNorm.includes(normQuery)) {
    return true;
  }
  if (parsed.senderPrefix && normalizeMatchText(parsed.senderPrefix).includes(normQuery)) {
    return true;
  }

  const synonyms: Record<PreviewMediaKind, string[]> = {
    audio: ["mensagem de voz", "audio", "áudio", "voz"],
    image: ["foto", "imagem", "image"],
    video: ["video", "vídeo"],
    document: ["documento", "arquivo", "document"],
    sticker: ["figurinha", "sticker"],
    text: [],
  };

  return synonyms[parsed.kind].some((term) => normalizeMatchText(term).includes(normQuery));
}

export interface ChatLastMessagePreviewProps {
  preview?: string | null;
  fallback?: string;
  className?: string;
}

export const ChatLastMessagePreview: React.FC<ChatLastMessagePreviewProps> = ({
  preview,
  fallback = "",
  className,
}) => {
  const parsed = parseLastMessagePreview(preview);
  if (!parsed.label && !parsed.senderPrefix) {
    return <span className={cn("truncate", className)}>{fallback}</span>;
  }

  let mediaIcon: React.ReactNode = null;
  if (parsed.kind === "audio") {
    mediaIcon = <IconMicrophone size={13} className="text-primary shrink-0" />;
  } else if (parsed.kind === "image") {
    mediaIcon = <IconPhoto size={13} className="text-muted-foreground shrink-0" />;
  } else if (parsed.kind === "video") {
    mediaIcon = <IconVideo size={13} className="text-muted-foreground shrink-0" />;
  } else if (parsed.kind === "document") {
    mediaIcon = <IconFileText size={13} className="text-muted-foreground shrink-0" />;
  } else if (parsed.kind === "sticker") {
    mediaIcon = <IconSticker size={13} className="text-muted-foreground shrink-0" />;
  }

  return (
    <span
      data-media-kind={parsed.kind}
      className={cn(
        "inline-flex items-center gap-1 min-w-0 max-w-full align-bottom",
        className
      )}
    >
      {parsed.senderPrefix && (
        <span className="shrink-0 truncate max-w-[110px]">
          {parsed.senderPrefix}:
        </span>
      )}
      {mediaIcon}
      <span className="truncate">{parsed.label}</span>
    </span>
  );
};

function slugifyAsciiSegment(raw: string, fallback = "contato"): string {
  const ascii = (raw || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 40);
  return ascii || fallback;
}

function extractExtensionFromFilename(filename?: string | null): string | null {
  const clean = (filename || "").split("?")[0].trim();
  const base = clean.split("/").pop() || "";
  const dotIdx = base.lastIndexOf(".");
  if (dotIdx > 0 && dotIdx < base.length - 1) {
    const ext = base
      .slice(dotIdx + 1)
      .toLowerCase()
      .replace(/[^a-z0-9]/g, "")
      .slice(0, 8);
    if (ext) return ext;
  }
  return null;
}

function extractExtensionFromUrl(mediaUrl?: string | null): string | null {
  if (!mediaUrl) return null;
  if (/\/api\/v1\/storage\/files\/[^/]+\/download(?:[?#]|$)/i.test(mediaUrl)) {
    return null;
  }
  return extractExtensionFromFilename(mediaUrl);
}

export function resolveMediaExtension(params: {
  mediaType: string;
  mediaFilename?: string | null;
  mediaMimeType?: string | null;
  mediaUrl?: string | null;
}): string {
  const fromName = extractExtensionFromFilename(params.mediaFilename);
  if (fromName) return fromName;

  const cleanMime = (params.mediaMimeType || "").split(";")[0].trim().toLowerCase();
  if (cleanMime && MIME_TO_EXT[cleanMime]) {
    return MIME_TO_EXT[cleanMime];
  }
  if (cleanMime.includes("/")) {
    const sub = cleanMime.split("/")[1].replace(/[^a-z0-9]/g, "").slice(0, 8);
    if (sub && sub !== "octetstream") return sub;
  }

  const fromUrl = extractExtensionFromUrl(params.mediaUrl);
  if (fromUrl) return fromUrl;

  const mtype = (params.mediaType || "").toLowerCase();
  return FALLBACK_EXT_BY_TYPE[mtype] || "bin";
}

function formatFilenameTimestamp(iso?: string | null): string {
  const dt = iso ? new Date(iso) : new Date();
  const safe = Number.isNaN(dt.getTime()) ? new Date() : dt;
  const yyyy = safe.getFullYear();
  const mm = String(safe.getMonth() + 1).padStart(2, "0");
  const dd = String(safe.getDate()).padStart(2, "0");
  const hh = String(safe.getHours()).padStart(2, "0");
  const min = String(safe.getMinutes()).padStart(2, "0");
  return `${yyyy}-${mm}-${dd}-${hh}${min}`;
}

export function buildFriendlyMediaFilename(params: {
  mediaType: string;
  contactName?: string | null;
  createdAt?: string | null;
  mediaFilename?: string | null;
  mediaMimeType?: string | null;
  mediaUrl?: string | null;
}): string {
  const mtype = (params.mediaType || "document").toLowerCase();
  const ext = resolveMediaExtension({
    mediaType: mtype,
    mediaFilename: params.mediaFilename,
    mediaMimeType: params.mediaMimeType,
    mediaUrl: params.mediaUrl,
  });

  const cleanName = (params.mediaFilename || "").trim();
  const dotIdx = cleanName.lastIndexOf(".");
  const rawStem = dotIdx > 0 ? cleanName.slice(0, dotIdx) : cleanName;
  const isGenericStem =
    !rawStem ||
    /^(?:blob|file|media|audio|image|video|document|arquivo|download)$/i.test(rawStem) ||
    /^[0-9a-f]{8}-[0-9a-f-]{16,}$/i.test(rawStem);

  if (mtype !== "audio" && !isGenericStem) {
    const safeStem = slugifyAsciiSegment(rawStem, mtype);
    return `${safeStem}.${ext}`;
  }

  const prefixMap: Record<string, string> = {
    audio: "audio",
    image: "foto",
    video: "video",
    document: "documento",
    sticker: "figurinha",
  };
  const prefix = prefixMap[mtype] || "midia";
  const contactSlug = slugifyAsciiSegment(params.contactName || "", "contato");
  const stamp = formatFilenameTimestamp(params.createdAt);
  return `${prefix}-${contactSlug}-${stamp}.${ext}`;
}

export async function downloadChatMediaFile(
  mediaUrl: string,
  filename: string
): Promise<void> {
  const authUrl = withAuthMediaUrl(mediaUrl);
  if (!authUrl || typeof document === "undefined") return;

  const triggerAnchor = (href: string, revokeAfter = false) => {
    const link = document.createElement("a");
    link.href = href;
    link.download = filename;
    link.rel = "noopener noreferrer";
    link.style.display = "none";
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    if (revokeAfter && typeof URL !== "undefined" && typeof URL.revokeObjectURL === "function") {
      window.setTimeout(() => {
        if (typeof URL !== "undefined" && typeof URL.revokeObjectURL === "function") {
          URL.revokeObjectURL(href);
        }
      }, 1000);
    }
  };

  if (
    typeof fetch === "function" &&
    typeof URL !== "undefined" &&
    typeof URL.createObjectURL === "function"
  ) {
    try {
      const response = await fetch(authUrl);
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }
      const blob = await response.blob();
      const objectUrl = URL.createObjectURL(blob);
      triggerAnchor(objectUrl, true);
      return;
    } catch {
      // Fallback direto para URL autenticada caso ocorra CORS/erro transitório
    }
  }

  triggerAnchor(authUrl, false);
}
