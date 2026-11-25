import React, { useEffect, useState } from "react";
import {
  authenticateStorageUrlIfNeeded,
  renderChatDocumentIcon,
} from "@/components/ui/chat-gallery-modal";
import {
  getChatDocumentCardClass,
  getChatDocumentIconBoxClass,
} from "@/features/conversa_inbox/components/chatBubbleStyles";
import { cn } from "@/lib/utils";

export function formatDocumentFileSize(bytes?: number | null): string | null {
  if (typeof bytes !== "number" || !Number.isFinite(bytes) || bytes < 0) {
    return null;
  }
  if (bytes < 1024) {
    return `${Math.round(bytes)} B`;
  }
  if (bytes < 1024 * 1024) {
    return `${Math.round(bytes / 1024)} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function isPdfDocument(ext?: string | null, mimeType?: string | null): boolean {
  if ((ext || "").trim().toUpperCase() === "PDF") {
    return true;
  }
  const cleanMime = (mimeType || "").split(";")[0].trim().toLowerCase();
  return cleanMime === "application/pdf" || cleanMime === "application/x-pdf";
}

export interface ChatDocumentCardProps {
  title: string;
  ext: string;
  mimeType?: string | null;
  mediaUrl?: string | null;
  thumbnailUrl?: string | null;
  pageCount?: number | null;
  fileSizeBytes?: number | null;
  storedFileCode?: string | null;
  isOutbound: boolean;
  onClick?: () => void;
  testId?: string;
}

/** Cartão de documento estilo WhatsApp Web sem botões inline (clique direto no cartão). */
export const ChatDocumentCard: React.FC<ChatDocumentCardProps> = ({
  title,
  ext,
  mimeType,
  mediaUrl,
  thumbnailUrl,
  pageCount,
  fileSizeBytes,
  isOutbound,
  onClick,
  testId,
}) => {
  const [thumbFailed, setThumbFailed] = useState(false);

  useEffect(() => {
    setThumbFailed(false);
  }, [thumbnailUrl]);

  const cleanExt = (ext || "DOC").trim().toUpperCase();
  const isPdf = isPdfDocument(cleanExt, mimeType);
  const authThumbUrl = thumbnailUrl ? authenticateStorageUrlIfNeeded(thumbnailUrl) : null;
  const formattedSize = formatDocumentFileSize(fileSizeBytes);
  const pageLabel =
    isPdf && typeof pageCount === "number" && pageCount > 0
      ? `${pageCount} ${pageCount === 1 ? "página" : "páginas"}`
      : null;

  const pdfMetaLine = [pageLabel, formattedSize, "PDF"].filter(Boolean).join(" · ");
  const compactMetaLine =
    [pageLabel, formattedSize, cleanExt].filter(Boolean).join(" · ") || cleanExt;

  if (!mediaUrl) {
    return (
      <div
        data-testid={testId || "chat-document-card"}
        data-variant="missing"
        className={cn(
          "flex items-center justify-between gap-3 rounded-xl p-2.5 my-1 border",
          getChatDocumentCardClass(isOutbound)
        )}
      >
        <div className="flex items-center gap-2.5 min-w-0 flex-1">
          <div
            className={cn(
              "h-9 w-9 rounded-lg flex items-center justify-center shrink-0 border",
              getChatDocumentIconBoxClass(isOutbound)
            )}
          >
            {renderChatDocumentIcon(cleanExt, false)}
          </div>
          <div className="min-w-0 flex-1">
            <div className="text-xs font-semibold truncate" title={title}>
              {title}
            </div>
            <div className="text-[10px] opacity-80 truncate">{compactMetaLine}</div>
          </div>
        </div>
        <span className="text-[10px] opacity-70 italic shrink-0">Sem arquivo</span>
      </div>
    );
  }

  if (isPdf && authThumbUrl && !thumbFailed) {
    return (
      <button
        type="button"
        onClick={onClick}
        data-testid={testId || "chat-document-card"}
        data-variant="pdf-thumb"
        title={`Visualizar ${title}`}
        className={cn(
          "block w-full min-w-[230px] max-w-[300px] overflow-hidden rounded-xl border text-left my-1 transition-opacity hover:opacity-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring cursor-pointer",
          getChatDocumentCardClass(isOutbound)
        )}
      >
        <div className="h-36 w-full overflow-hidden border-b border-border/60 bg-white">
          <img
            src={authThumbUrl}
            alt={title}
            loading="lazy"
            onError={() => setThumbFailed(true)}
            className="h-full w-full object-cover object-top"
          />
        </div>
        <div className="flex items-start gap-2.5 px-3 py-2.5">
          <div
            className={cn(
              "mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border",
              getChatDocumentIconBoxClass(isOutbound)
            )}
          >
            {renderChatDocumentIcon("PDF", false)}
          </div>
          <div className="min-w-0 flex-1">
            <div className="text-xs font-semibold line-clamp-2 break-words" title={title}>
              {title}
            </div>
            <div className="mt-0.5 text-[10px] opacity-80 truncate">{pdfMetaLine}</div>
          </div>
        </div>
      </button>
    );
  }

  return (
    <button
      type="button"
      onClick={onClick}
      data-testid={testId || "chat-document-card"}
      data-variant="compact"
      title={`Abrir ${title}`}
      className={cn(
        "flex w-full min-w-[210px] max-w-[300px] items-center gap-2.5 rounded-xl p-2.5 my-1 border text-left transition-colors hover:bg-background/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring cursor-pointer",
        getChatDocumentCardClass(isOutbound)
      )}
    >
      <div
        className={cn(
          "h-9 w-9 rounded-lg flex items-center justify-center shrink-0 border",
          getChatDocumentIconBoxClass(isOutbound)
        )}
      >
        {renderChatDocumentIcon(cleanExt, false)}
      </div>
      <div className="min-w-0 flex-1">
        <div className="text-xs font-semibold truncate" title={title}>
          {title}
        </div>
        <div className="text-[10px] opacity-80 truncate">{compactMetaLine}</div>
      </div>
    </button>
  );
};
