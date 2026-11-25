import React, { useEffect, useMemo, useState } from "react";
import {
  IconAlertCircle,
  IconArrowForwardUp,
  IconDownload,
  IconExternalLink,
  IconFileTypePdf,
  IconLoader2,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { formatDocumentFileSize } from "@/components/ui/chat-document-card";
import { authenticateStorageUrlIfNeeded } from "@/components/ui/chat-gallery-modal";
import { Modal } from "@/components/ui/modal";

export interface ChatPdfViewerModalProps {
  open: boolean;
  onClose: () => void;
  url: string | null;
  fileName: string;
  pageCount?: number | null;
  fileSizeBytes?: number | null;
  onDownload?: () => void;
  onForward?: () => void;
}

/** Visualizador modal interno de PDFs via Blob URL (evita bloqueio de iframe com `X-Frame-Options: DENY`). */
export const ChatPdfViewerModal: React.FC<ChatPdfViewerModalProps> = ({
  open,
  onClose,
  url,
  fileName,
  pageCount,
  fileSizeBytes,
  onDownload,
  onForward,
}) => {
  const [blobUrl, setBlobUrl] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const authUrl = useMemo(
    () => (url ? authenticateStorageUrlIfNeeded(url) || url : null),
    [url]
  );

  const subtitle = useMemo(() => {
    const parts: string[] = [];
    if (typeof pageCount === "number" && pageCount > 0) {
      parts.push(`${pageCount} ${pageCount === 1 ? "página" : "páginas"}`);
    }
    const formattedSize = formatDocumentFileSize(fileSizeBytes);
    if (formattedSize) {
      parts.push(formattedSize);
    }
    parts.push("PDF");
    return parts.join(" · ");
  }, [pageCount, fileSizeBytes]);

  useEffect(() => {
    if (!open || !authUrl) {
      setBlobUrl(null);
      setLoading(false);
      setError(null);
      return;
    }

    let cancelled = false;
    let createdUrl: string | null = null;
    const controller = new AbortController();

    const loadPdf = async () => {
      setLoading(true);
      setError(null);
      setBlobUrl(null);
      try {
        const headers: Record<string, string> = {};
        if (typeof window !== "undefined") {
          const token = window.localStorage.getItem("softforge_access_token");
          const isRelativeApi = authUrl.startsWith("/api/") && !authUrl.startsWith("//");
          const isSameOriginApi =
            !isRelativeApi &&
            authUrl.startsWith(window.location.origin) &&
            authUrl.includes("/api/");
          if (token && (isRelativeApi || isSameOriginApi)) {
            headers.Authorization = `Bearer ${token}`;
          }
        }

        const resp = await fetch(authUrl, {
          signal: controller.signal,
          headers,
        });
        if (!resp.ok) {
          throw new Error(`Falha ao carregar PDF (HTTP ${resp.status})`);
        }
        const rawData =
          typeof resp.arrayBuffer === "function"
            ? await resp.arrayBuffer()
            : await resp.blob();
        const pdfBlob = new Blob([rawData], { type: "application/pdf" });
        createdUrl = URL.createObjectURL(pdfBlob);
        if (!cancelled) {
          setBlobUrl(createdUrl);
        } else {
          URL.revokeObjectURL(createdUrl);
          createdUrl = null;
        }
      } catch (err) {
        if (cancelled) return;
        const msg =
          err instanceof Error && err.message
            ? err.message
            : "Não foi possível carregar o documento PDF no visualizador.";
        setError(msg);
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    };

    void loadPdf();

    return () => {
      cancelled = true;
      controller.abort();
      if (createdUrl) {
        URL.revokeObjectURL(createdUrl);
      }
    };
  }, [open, authUrl]);

  const handleOpenNewTab = () => {
    if (!authUrl || typeof window === "undefined") return;
    window.open(authUrl, "_blank", "noopener,noreferrer");
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="xl"
      allowFullscreenToggle
      title={fileName || "Documento PDF"}
      subtitle={subtitle}
      icon={<IconFileTypePdf size={18} />}
      bodyClassName="p-3 sm:p-4"
      headerActions={
        <div className="flex items-center gap-1.5">
          {authUrl && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={handleOpenNewTab}
              className="gap-1.5"
            >
              <IconExternalLink size={14} />
              <span>Abrir</span>
            </Button>
          )}
          {onDownload && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={onDownload}
              className="gap-1.5"
            >
              <IconDownload size={14} />
              <span>Baixar</span>
            </Button>
          )}
          {onForward && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => {
                onClose();
                onForward();
              }}
              className="gap-1.5"
            >
              <IconArrowForwardUp size={14} />
              <span>Encaminhar</span>
            </Button>
          )}
        </div>
      }
    >
      {loading && (
        <div
          data-testid="chat-pdf-viewer-loading"
          className="flex h-[70vh] flex-col items-center justify-center gap-2 text-xs text-muted-foreground"
        >
          <IconLoader2 className="h-6 w-6 animate-spin text-primary" />
          <span>Carregando PDF...</span>
        </div>
      )}

      {!loading && error && (
        <div
          data-testid="chat-pdf-viewer-error"
          className="flex h-[50vh] flex-col items-center justify-center gap-3 text-center px-4"
        >
          <IconAlertCircle className="h-8 w-8 text-destructive" />
          <div className="space-y-1 max-w-md">
            <p className="text-sm font-semibold text-foreground">
              Visualização direta indisponível
            </p>
            <p className="text-xs text-muted-foreground">{error}</p>
          </div>
          {authUrl && (
            <Button type="button" size="sm" onClick={handleOpenNewTab} className="gap-1.5">
              <IconExternalLink size={14} />
              <span>Abrir</span>
            </Button>
          )}
        </div>
      )}

      {!loading && !error && blobUrl && (
        <iframe
          src={blobUrl}
          title={fileName || "Documento PDF"}
          data-testid="chat-pdf-viewer-iframe"
          className="h-[75vh] w-full rounded-lg border border-border bg-white"
        />
      )}
    </Modal>
  );
};
