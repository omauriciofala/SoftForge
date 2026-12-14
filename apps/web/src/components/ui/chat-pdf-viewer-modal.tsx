import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  IconAlertCircle,
  IconArrowForwardUp,
  IconChevronLeft,
  IconChevronRight,
  IconChevronsLeft,
  IconChevronsRight,
  IconDownload,
  IconExternalLink,
  IconFileTypePdf,
  IconLoader2,
  IconRefresh,
  IconZoomIn,
  IconZoomOut,
} from "@tabler/icons-react";
import type { PDFDocumentProxy, RenderTask } from "pdfjs-dist";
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

interface PdfPageMeta {
  pageNumber: number;
  baseWidth: number;
  baseHeight: number;
}

const MIN_ZOOM = 0.5;
const MAX_ZOOM = 2.0;
const ZOOM_STEP = 0.25;
const DEFAULT_FALLBACK_WIDTH = 760;

interface PdfPageCanvasProps {
  pdfDoc: PDFDocumentProxy;
  meta: PdfPageMeta;
  availableWidth: number;
  zoom: number;
  registerPageElement: (pageNumber: number, el: HTMLDivElement | null) => void;
}

const PdfPageCanvas: React.FC<PdfPageCanvasProps> = ({
  pdfDoc,
  meta,
  availableWidth,
  zoom,
  registerPageElement,
}) => {
  const wrapperRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [isVisible, setIsVisible] = useState<boolean>(
    () => typeof IntersectionObserver === "undefined"
  );
  const [rendered, setRendered] = useState(false);

  const displayWidth = Math.max(240, Math.round(availableWidth * zoom));
  const aspectRatio = meta.baseWidth > 0 ? meta.baseHeight / meta.baseWidth : 1.414;
  const displayHeight = Math.max(120, Math.round(displayWidth * aspectRatio));

  const setRefs = useCallback(
    (node: HTMLDivElement | null) => {
      wrapperRef.current = node;
      registerPageElement(meta.pageNumber, node);
    },
    [meta.pageNumber, registerPageElement]
  );

  useEffect(() => {
    const node = wrapperRef.current;
    if (!node || typeof IntersectionObserver === "undefined") {
      setIsVisible(true);
      return;
    }

    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setIsVisible(true);
        }
      },
      { rootMargin: "600px 0px" }
    );

    observer.observe(node);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (!isVisible) return;
    const canvas = canvasRef.current;
    if (!canvas) return;

    let cancelled = false;
    let activeRenderTask: RenderTask | null = null;

    const renderPage = async () => {
      try {
        const page = await pdfDoc.getPage(meta.pageNumber);
        if (cancelled) return;

        const dpr =
          typeof window !== "undefined" ? Math.min(window.devicePixelRatio || 1, 2) : 1;
        const scale = (displayWidth / Math.max(meta.baseWidth, 1)) * dpr;
        const viewport = page.getViewport({ scale });

        canvas.width = Math.max(1, Math.round(displayWidth * dpr));
        canvas.height = Math.max(1, Math.round(displayHeight * dpr));
        canvas.style.width = `${displayWidth}px`;
        canvas.style.height = `${displayHeight}px`;

        activeRenderTask = page.render({
          canvas,
          viewport,
        });
        await activeRenderTask.promise;
        if (!cancelled) {
          setRendered(true);
        }
      } catch (err: unknown) {
        const errName = (err as { name?: string } | null)?.name;
        if (errName !== "RenderingCancelledException" && !cancelled) {
          setRendered(false);
        }
      }
    };

    void renderPage();

    return () => {
      cancelled = true;
      try {
        activeRenderTask?.cancel();
      } catch {
        // ignore cancellation errors on unmount
      }
    };
  }, [pdfDoc, meta.pageNumber, meta.baseWidth, displayWidth, displayHeight, isVisible]);

  return (
    <div
      ref={setRefs}
      data-testid={`chat-pdf-page-${meta.pageNumber}`}
      data-page-number={meta.pageNumber}
      data-rendered={rendered ? "true" : "false"}
      className="relative mx-auto overflow-hidden rounded-md border border-border bg-white shadow-sm"
      style={{
        width: `${displayWidth}px`,
        height: `${displayHeight}px`,
      }}
    >
      <canvas
        ref={canvasRef}
        aria-label={`Página ${meta.pageNumber} de ${fileNameHint(pdfDoc.numPages)}`}
        className="block h-full w-full"
      />
    </div>
  );
};

function fileNameHint(totalPages: number): string {
  return `${totalPages} ${totalPages === 1 ? "página" : "páginas"}`;
}

function disposePdfDocument(doc: PDFDocumentProxy | null): void {
  if (!doc) return;
  const destroyable = doc as PDFDocumentProxy & { destroy?: () => Promise<void> | void };
  if (typeof destroyable.destroy === "function") {
    void destroyable.destroy();
    return;
  }
  if (typeof doc.cleanup === "function") {
    void doc.cleanup();
  }
  if (typeof doc.loadingTask?.destroy === "function") {
    void doc.loadingTask.destroy();
  }
}

/**
 * Leitor PDF contínuo proporcional à largura disponível do modal via `pdfjs-dist`,
 * ocupando até a base em janelas `xl` (90vh) e Tela Cheia (100vh).
 */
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
  const [pdfDoc, setPdfDoc] = useState<PDFDocumentProxy | null>(null);
  const [pagesMeta, setPagesMeta] = useState<PdfPageMeta[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [zoom, setZoom] = useState<number>(1);
  const [currentPage, setCurrentPage] = useState<number>(1);
  const [pageInput, setPageInput] = useState<string>("1");
  const [availableWidth, setAvailableWidth] = useState<number>(DEFAULT_FALLBACK_WIDTH);
  const [retryNonce, setRetryNonce] = useState<number>(0);

  const scrollContainerRef = useRef<HTMLDivElement | null>(null);
  const pageElementsRef = useRef<Map<number, HTMLDivElement>>(new Map());
  const pageInputRef = useRef<HTMLInputElement | null>(null);
  const skipNextBlurRef = useRef<boolean>(false);
  const rawBytesRef = useRef<Uint8Array | null>(null);

  const registerPageElement = useCallback(
    (pageNumber: number, el: HTMLDivElement | null) => {
      if (el) {
        pageElementsRef.current.set(pageNumber, el);
      } else {
        pageElementsRef.current.delete(pageNumber);
      }
    },
    []
  );

  const authUrl = useMemo(
    () => (url ? authenticateStorageUrlIfNeeded(url) || url : null),
    [url]
  );

  const effectiveTotalPages = pdfDoc?.numPages ?? pagesMeta.length ?? pageCount ?? 0;
  const clampedCurrentPage =
    effectiveTotalPages > 0 ? Math.min(Math.max(currentPage, 1), effectiveTotalPages) : 0;

  useEffect(() => {
    if (!open || clampedCurrentPage <= 0) {
      setPageInput("1");
      return;
    }
    if (typeof document !== "undefined" && document.activeElement === pageInputRef.current) {
      return;
    }
    setPageInput(String(clampedCurrentPage));
  }, [open, clampedCurrentPage]);

  const subtitle = useMemo(() => {
    const parts: string[] = [];
    if (typeof effectiveTotalPages === "number" && effectiveTotalPages > 0) {
      parts.push(`${effectiveTotalPages} ${effectiveTotalPages === 1 ? "página" : "páginas"}`);
    }
    const formattedSize = formatDocumentFileSize(fileSizeBytes);
    if (formattedSize) {
      parts.push(formattedSize);
    }
    parts.push("PDF");
    return parts.join(" · ");
  }, [effectiveTotalPages, fileSizeBytes]);

  useEffect(() => {
    const container = scrollContainerRef.current;
    if (!open || !container) return;

    const updateWidth = (rawWidth?: number) => {
      const measured = rawWidth ?? container.clientWidth;
      if (measured > 0) {
        setAvailableWidth(Math.max(240, Math.floor(measured - 32)));
      }
    };

    updateWidth();

    if (typeof ResizeObserver === "undefined") {
      return;
    }

    const observer = new ResizeObserver((entries) => {
      const entryWidth = entries[0]?.contentRect?.width;
      updateWidth(entryWidth);
    });
    observer.observe(container);

    return () => observer.disconnect();
  }, [open, loading, pdfDoc]);

  useEffect(() => {
    if (!open || !authUrl) {
      rawBytesRef.current = null;
      setPdfDoc(null);
      setPagesMeta([]);
      setLoading(false);
      setError(null);
      setZoom(1);
      setCurrentPage(1);
      return;
    }

    let cancelled = false;
    const controller = new AbortController();
    let loadedDoc: PDFDocumentProxy | null = null;
    let loadingTask: { promise: Promise<PDFDocumentProxy>; destroy?: () => Promise<void> } | null =
      null;

    const loadPdf = async () => {
      setLoading(true);
      setError(null);
      setPdfDoc(null);
      setPagesMeta([]);
      setCurrentPage(1);
      setZoom(1);
      rawBytesRef.current = null;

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

        const buffer =
          typeof resp.arrayBuffer === "function"
            ? await resp.arrayBuffer()
            : await (await resp.blob()).arrayBuffer();
        if (cancelled) return;

        const bytes = new Uint8Array(buffer);
        rawBytesRef.current = bytes;

        const pdfjs = await import("pdfjs-dist");
        try {
          const workerMod = await import("pdfjs-dist/build/pdf.worker.min.mjs?url");
          if (pdfjs.GlobalWorkerOptions && workerMod?.default) {
            pdfjs.GlobalWorkerOptions.workerSrc = workerMod.default;
          }
        } catch {
          // Ambiente de testes pode mockar pdfjs-dist sem carregar o worker real
        }

        if (cancelled) return;

        loadingTask = pdfjs.getDocument({ data: bytes.slice() });
        const doc = await loadingTask.promise;
        if (cancelled) {
          disposePdfDocument(doc);
          return;
        }
        loadedDoc = doc;

        const metas: PdfPageMeta[] = [];
        for (let pageNumber = 1; pageNumber <= doc.numPages; pageNumber += 1) {
          const page = await doc.getPage(pageNumber);
          if (cancelled) {
            disposePdfDocument(doc);
            return;
          }
          const baseViewport = page.getViewport({ scale: 1 });
          metas.push({
            pageNumber,
            baseWidth: baseViewport.width || 595,
            baseHeight: baseViewport.height || 842,
          });
        }

        if (cancelled) {
          disposePdfDocument(doc);
          return;
        }

        setPagesMeta(metas);
        setPdfDoc(doc);
        setCurrentPage(metas.length > 0 ? 1 : 0);
        setLoading(false);
      } catch (err: unknown) {
        if ((err as { name?: string } | null)?.name === "AbortError" || cancelled) {
          return;
        }
        const msg =
          err instanceof Error && err.message
            ? err.message
            : "Não foi possível renderizar este arquivo PDF diretamente.";
        setError(msg);
        setLoading(false);
      }
    };

    void loadPdf();

    return () => {
      cancelled = true;
      controller.abort();
      try {
        void loadingTask?.destroy?.();
      } catch {
        // ignore cleanup error
      }
      try {
        disposePdfDocument(loadedDoc);
      } catch {
        // ignore cleanup error
      }
    };
  }, [open, authUrl, retryNonce]);

  const handleScroll = useCallback(() => {
    const container = scrollContainerRef.current;
    if (!container || pagesMeta.length === 0) return;

    const anchorY = container.scrollTop + Math.max(80, container.clientHeight * 0.25);
    let nextPage = 1;
    let bestDistance = Number.POSITIVE_INFINITY;

    for (const meta of pagesMeta) {
      const el = pageElementsRef.current.get(meta.pageNumber);
      if (!el) continue;
      const top = el.offsetTop - container.offsetTop;
      const bottom = top + el.offsetHeight;
      if (anchorY >= top && anchorY <= bottom) {
        nextPage = meta.pageNumber;
        break;
      }
      const dist = Math.abs(top - anchorY);
      if (dist < bestDistance) {
        bestDistance = dist;
        nextPage = meta.pageNumber;
      }
    }

    setCurrentPage((prev) => (prev === nextPage ? prev : nextPage));
  }, [pagesMeta]);

  const handleOpenNewTab = useCallback(() => {
    if (!authUrl || typeof window === "undefined") return;
    if (rawBytesRef.current && typeof URL.createObjectURL === "function") {
      const tempBlobUrl = URL.createObjectURL(
        new Blob([rawBytesRef.current as BlobPart], { type: "application/pdf" })
      );
      window.open(tempBlobUrl, "_blank", "noopener,noreferrer");
      window.setTimeout(() => {
        try {
          URL.revokeObjectURL(tempBlobUrl);
        } catch {
          // ignore
        }
      }, 60000);
      return;
    }
    window.open(authUrl, "_blank", "noopener,noreferrer");
  }, [authUrl]);

  const handleZoomOut = useCallback(() => {
    setZoom((prev) => Math.max(MIN_ZOOM, Number((prev - ZOOM_STEP).toFixed(2))));
  }, []);

  const handleZoomReset = useCallback(() => {
    setZoom(1);
  }, []);

  const handleZoomIn = useCallback(() => {
    setZoom((prev) => Math.min(MAX_ZOOM, Number((prev + ZOOM_STEP).toFixed(2))));
  }, []);

  const goToPage = useCallback(
    (targetPage: number) => {
      if (effectiveTotalPages <= 0) return;
      const clamped = Math.min(Math.max(Math.trunc(targetPage), 1), effectiveTotalPages);
      setCurrentPage(clamped);
      setPageInput(String(clamped));

      const container = scrollContainerRef.current;
      const el = pageElementsRef.current.get(clamped);
      if (container && el) {
        const targetTop = Math.max(0, el.offsetTop - container.offsetTop - 16);
        if (typeof container.scrollTo === "function") {
          container.scrollTo({ top: targetTop, behavior: "smooth" });
        } else {
          container.scrollTop = targetTop;
        }
      }
    },
    [effectiveTotalPages]
  );

  const commitPageInput = useCallback(() => {
    if (skipNextBlurRef.current) {
      skipNextBlurRef.current = false;
      return;
    }
    const parsed = Number.parseInt(pageInput.trim(), 10);
    if (Number.isFinite(parsed)) {
      goToPage(parsed);
      return;
    }
    setPageInput(String(clampedCurrentPage || 1));
  }, [pageInput, goToPage, clampedCurrentPage]);

  useEffect(() => {
    if (!open || typeof window === "undefined") return;

    const handleKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (e.key === "Escape" && target === pageInputRef.current) {
        e.preventDefault();
        e.stopPropagation();
        const isFocused = document.activeElement === pageInputRef.current;
        skipNextBlurRef.current = isFocused;
        setPageInput(String(clampedCurrentPage || 1));
        pageInputRef.current?.blur();
        return;
      }

      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable)
      ) {
        return;
      }

      if (loading || Boolean(error) || effectiveTotalPages <= 0) {
        return;
      }

      if (e.key === "PageDown") {
        if (clampedCurrentPage < effectiveTotalPages) {
          e.preventDefault();
          goToPage(clampedCurrentPage + 1);
        }
      } else if (e.key === "PageUp") {
        if (clampedCurrentPage > 1) {
          e.preventDefault();
          goToPage(clampedCurrentPage - 1);
        }
      } else if (e.key === "+" || e.key === "=") {
        e.preventDefault();
        handleZoomIn();
      } else if (e.key === "-") {
        e.preventDefault();
        handleZoomOut();
      } else if (e.key === "0") {
        e.preventDefault();
        handleZoomReset();
      }
    };

    window.addEventListener("keydown", handleKeyDown, true);
    return () => window.removeEventListener("keydown", handleKeyDown, true);
  }, [
    open,
    loading,
    error,
    effectiveTotalPages,
    clampedCurrentPage,
    goToPage,
    handleZoomIn,
    handleZoomOut,
    handleZoomReset,
  ]);

  const hasFileActions = Boolean(authUrl || onDownload || onForward);

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="xl"
      allowFullscreenToggle
      title={fileName || "Documento PDF"}
      subtitle={subtitle}
      icon={<IconFileTypePdf size={18} />}
      bodyClassName="p-0 flex flex-col overflow-hidden min-h-0"
      headerActions={
        <div data-testid="chat-pdf-viewer-toolbar" className="flex items-center gap-1.5">
          <div className="flex items-center rounded-md border border-border bg-muted/40 p-0.5">
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={handleZoomOut}
              disabled={loading || Boolean(error) || zoom <= MIN_ZOOM}
              aria-label="Diminuir zoom"
              title="Diminuir zoom (-)"
              className="h-7 w-7 p-0"
            >
              <IconZoomOut size={14} />
            </Button>
            <Button
              type="button"
              variant={zoom === 1 ? "secondary" : "ghost"}
              size="sm"
              onClick={handleZoomReset}
              disabled={loading || Boolean(error)}
              aria-label="Ajustar à largura"
              title="Ajustar à largura (100%)"
              className="h-7 min-w-[48px] px-2 font-mono text-[11px] tabular-nums"
            >
              {Math.round(zoom * 100)}%
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={handleZoomIn}
              disabled={loading || Boolean(error) || zoom >= MAX_ZOOM}
              aria-label="Aumentar zoom"
              title="Aumentar zoom (+)"
              className="h-7 w-7 p-0"
            >
              <IconZoomIn size={14} />
            </Button>
          </div>

          {hasFileActions && <span aria-hidden="true" className="mx-0.5 h-5 w-px bg-border" />}

          {authUrl && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={handleOpenNewTab}
              aria-label="Abrir"
              title="Abrir em nova aba"
              className="h-8 gap-1.5 px-2 lg:px-2.5"
            >
              <IconExternalLink size={14} />
              <span className="hidden lg:inline">Abrir</span>
            </Button>
          )}
          {onDownload && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={onDownload}
              aria-label="Baixar"
              title="Baixar PDF"
              className="h-8 gap-1.5 px-2 lg:px-2.5"
            >
              <IconDownload size={14} />
              <span className="hidden lg:inline">Baixar</span>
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
              aria-label="Encaminhar"
              title="Encaminhar PDF"
              className="h-8 gap-1.5 px-2 lg:px-2.5"
            >
              <IconArrowForwardUp size={14} />
              <span className="hidden lg:inline">Encaminhar</span>
            </Button>
          )}
        </div>
      }
      footer={
        <div
          data-testid="chat-pdf-viewer-footer"
          className="flex w-full items-center justify-center gap-1.5 text-xs"
        >
          {loading ? (
            <span
              data-testid="chat-pdf-page-indicator"
              className="font-mono text-xs text-muted-foreground tabular-nums"
            >
              Carregando documento...
            </span>
          ) : error ? (
            <span
              data-testid="chat-pdf-page-indicator"
              className="font-mono text-xs text-muted-foreground tabular-nums"
            >
              Falha ao renderizar
            </span>
          ) : effectiveTotalPages > 0 ? (
            <>
              <span
                data-testid="chat-pdf-page-indicator"
                aria-live="polite"
                className="sr-only"
              >
                {`Página ${clampedCurrentPage} de ${effectiveTotalPages}`}
              </span>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => goToPage(1)}
                disabled={clampedCurrentPage <= 1 || effectiveTotalPages <= 1}
                aria-label="Primeira página"
                title="Primeira página"
                className="h-7 w-7 p-0"
              >
                <IconChevronsLeft size={14} />
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => goToPage(clampedCurrentPage - 1)}
                disabled={clampedCurrentPage <= 1 || effectiveTotalPages <= 1}
                aria-label="Página anterior"
                title="Página anterior (PageUp)"
                className="h-7 w-7 p-0"
              >
                <IconChevronLeft size={14} />
              </Button>

              <div className="flex items-center gap-1.5 px-1 font-mono text-xs text-muted-foreground tabular-nums">
                <span aria-hidden="true">Página</span>
                <input
                  ref={pageInputRef}
                  type="text"
                  inputMode="numeric"
                  aria-label="Ir para página"
                  data-testid="chat-pdf-page-input"
                  value={pageInput}
                  disabled={effectiveTotalPages <= 1}
                  onChange={(e) => {
                    skipNextBlurRef.current = false;
                    setPageInput(e.target.value.replace(/[^0-9]/g, ""));
                  }}
                  onBlur={commitPageInput}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      commitPageInput();
                      pageInputRef.current?.blur();
                    }
                  }}
                  className="h-7 w-12 rounded-md border border-input bg-background px-1.5 text-center font-mono text-xs text-foreground tabular-nums focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring disabled:cursor-not-allowed disabled:opacity-60"
                />
                <span aria-hidden="true">de {effectiveTotalPages}</span>
              </div>

              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => goToPage(clampedCurrentPage + 1)}
                disabled={clampedCurrentPage >= effectiveTotalPages || effectiveTotalPages <= 1}
                aria-label="Próxima página"
                title="Próxima página (PageDown)"
                className="h-7 w-7 p-0"
              >
                <IconChevronRight size={14} />
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => goToPage(effectiveTotalPages)}
                disabled={clampedCurrentPage >= effectiveTotalPages || effectiveTotalPages <= 1}
                aria-label="Última página"
                title="Última página"
                className="h-7 w-7 p-0"
              >
                <IconChevronsRight size={14} />
              </Button>
            </>
          ) : (
            <span
              data-testid="chat-pdf-page-indicator"
              className="font-mono text-xs text-muted-foreground tabular-nums"
            >
              Documento PDF
            </span>
          )}
        </div>
      }
    >
      <div
        ref={scrollContainerRef}
        onScroll={handleScroll}
        data-testid="chat-pdf-viewer-scroll"
        className="flex-1 min-h-0 overflow-y-auto bg-muted/40 px-4 py-4"
      >
        {loading && (
          <div
            data-testid="chat-pdf-viewer-loading"
            className="flex min-h-[60vh] flex-col items-center justify-center gap-2 text-xs text-muted-foreground"
          >
            <IconLoader2 className="h-6 w-6 animate-spin text-primary" />
            <span>Carregando PDF...</span>
          </div>
        )}

        {!loading && error && (
          <div
            role="alert"
            data-testid="chat-pdf-viewer-error"
            className="flex min-h-[60vh] flex-col items-center justify-center gap-3 text-center px-4"
          >
            <IconAlertCircle className="h-8 w-8 text-destructive" />
            <div className="space-y-1 max-w-md">
              <p className="text-sm font-semibold text-foreground">
                Visualização direta indisponível
              </p>
              <p className="text-xs text-muted-foreground">{error}</p>
            </div>
            <div className="flex items-center gap-2">
              {authUrl && (
                <Button type="button" size="sm" onClick={handleOpenNewTab} className="gap-1.5">
                  <IconExternalLink size={14} />
                  <span>Abrir</span>
                </Button>
              )}
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setRetryNonce((prev) => prev + 1)}
                className="gap-1.5"
              >
                <IconRefresh size={14} />
                <span>Tentar novamente</span>
              </Button>
            </div>
          </div>
        )}

        {!loading && !error && pdfDoc && pagesMeta.length > 0 && (
          <div data-testid="chat-pdf-viewer-pages" className="space-y-4 pb-4 min-h-[65vh]">
            {pagesMeta.map((meta) => (
              <PdfPageCanvas
                key={meta.pageNumber}
                pdfDoc={pdfDoc}
                meta={meta}
                availableWidth={availableWidth}
                zoom={zoom}
                registerPageElement={registerPageElement}
              />
            ))}
          </div>
        )}
      </div>
    </Modal>
  );
};
