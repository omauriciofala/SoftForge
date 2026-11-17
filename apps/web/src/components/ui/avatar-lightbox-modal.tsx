import React, { useCallback, useEffect, useRef, useState } from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import {
  IconDownload,
  IconX,
  IconZoomIn,
  IconZoomOut,
  IconZoomReset,
} from "@tabler/icons-react";
import { ContactAvatar } from "@/components/ui/contact-avatar";
import { cn } from "@/lib/utils";

function isSafeMediaHref(url: string | null | undefined): url is string {
  if (!url) return false;
  return /^(https?:\/\/|blob:|\/(?!\/))/i.test(url.trim());
}

export interface AvatarLightboxModalProps {
  open: boolean;
  src: string | null;
  fallbackSrc?: string | null;
  title: string;
  subtitle?: string | null;
  onClose: () => void;
}

export const AvatarLightboxModal: React.FC<AvatarLightboxModalProps> = ({
  open,
  src,
  fallbackSrc,
  title,
  subtitle,
  onClose,
}) => {
  const [zoom, setZoom] = useState<number>(1);
  const [offset, setOffset] = useState<{ x: number; y: number }>({ x: 0, y: 0 });
  const [dragging, setDragging] = useState<boolean>(false);
  const [dragOrigin, setDragOrigin] = useState<{ x: number; y: number }>({ x: 0, y: 0 });
  const [activeSrc, setActiveSrc] = useState<string | null>(src);
  const didDragRef = useRef<boolean>(false);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (open) {
      setZoom(1);
      setOffset({ x: 0, y: 0 });
      setActiveSrc(src || fallbackSrc || null);
    }
  }, [open, src, fallbackSrc]);

  useEffect(() => {
    if (!open) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "+" || e.key === "=") {
        setZoom((z) => Math.min(3.5, Number((z + 0.5).toFixed(2))));
      } else if (e.key === "-") {
        setZoom((z) => {
          const next = Math.max(1, Number((z - 0.5).toFixed(2)));
          if (next === 1) setOffset({ x: 0, y: 0 });
          return next;
        });
      } else if (e.key === "0") {
        setZoom(1);
        setOffset({ x: 0, y: 0 });
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open]);

  if (!open || !activeSrc) return null;

  const handleWheel = (e: React.WheelEvent) => {
    const delta = e.deltaY < 0 ? 0.25 : -0.25;
    setZoom((z) => {
      const next = Math.min(3.5, Math.max(1, Number((z + delta).toFixed(2))));
      if (next === 1) setOffset({ x: 0, y: 0 });
      return next;
    });
  };

  const handleToggleDoubleZoom = () => {
    if (zoom > 1) {
      setZoom(1);
      setOffset({ x: 0, y: 0 });
    } else {
      setZoom(2);
    }
  };

  const safeDownloadName = `${(title || "avatar")
    .trim()
    .replace(/[^a-zA-Z0-9_-]+/g, "_")
    .slice(0, 48)}.jpg`;

  const safeHref = isSafeMediaHref(activeSrc) ? activeSrc : undefined;

  return (
    <DialogPrimitive.Root
      open={open}
      onOpenChange={(nextOpen) => {
        if (!nextOpen) {
          onCloseRef.current();
        }
      }}
    >
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-50 bg-black/90 backdrop-blur-sm" />
        <DialogPrimitive.Content
          aria-describedby={undefined}
          className="fixed inset-0 z-50 flex flex-col select-none outline-none overflow-hidden"
          onClick={(e) => {
            if (e.target === e.currentTarget) {
              onCloseRef.current();
            }
          }}
        >
          <DialogPrimitive.Title className="sr-only">
            Foto de perfil de {title}
          </DialogPrimitive.Title>

          {/* Barra Superior Estilo WhatsApp Web */}
          <header className="h-14 px-4 flex items-center justify-between gap-4 border-b border-white/10 bg-black/50 text-white shrink-0">
            <div className="flex items-center gap-3 min-w-0">
              <img
                src={activeSrc}
                alt={title}
                className="h-9 w-9 rounded-full object-cover border border-white/20 shrink-0"
              />
              <div className="min-w-0">
                <div className="text-sm font-semibold truncate">{title}</div>
                {subtitle && (
                  <div className="text-[11px] font-mono text-white/70 truncate">
                    {subtitle}
                  </div>
                )}
              </div>
            </div>

            <div className="flex items-center gap-1.5 shrink-0">
              <button
                type="button"
                onClick={() =>
                  setZoom((z) => {
                    const next = Math.max(1, Number((z - 0.5).toFixed(2)));
                    if (next === 1) setOffset({ x: 0, y: 0 });
                    return next;
                  })
                }
                disabled={zoom <= 1}
                title="Diminuir zoom (-)"
                aria-label="Diminuir zoom"
                className="inline-flex h-8 w-8 items-center justify-center rounded-md text-white/80 hover:bg-white/15 hover:text-white disabled:opacity-40 transition-colors"
              >
                <IconZoomOut size={17} />
              </button>

              <span className="min-w-[46px] text-center text-xs font-mono text-white/90">
                {Math.round(zoom * 100)}%
              </span>

              <button
                type="button"
                onClick={() =>
                  setZoom((z) => Math.min(3.5, Number((z + 0.5).toFixed(2))))
                }
                disabled={zoom >= 3.5}
                title="Aumentar zoom (+)"
                aria-label="Aumentar zoom"
                className="inline-flex h-8 w-8 items-center justify-center rounded-md text-white/80 hover:bg-white/15 hover:text-white disabled:opacity-40 transition-colors"
              >
                <IconZoomIn size={17} />
              </button>

              <button
                type="button"
                onClick={() => {
                  setZoom(1);
                  setOffset({ x: 0, y: 0 });
                }}
                disabled={zoom === 1}
                title="Restaurar tamanho original (0)"
                aria-label="Restaurar zoom"
                className="inline-flex h-8 w-8 items-center justify-center rounded-md text-white/80 hover:bg-white/15 hover:text-white disabled:opacity-40 transition-colors"
              >
                <IconZoomReset size={17} />
              </button>

              {safeHref && (
                <a
                  href={safeHref}
                  download={safeDownloadName}
                  title="Baixar imagem"
                  aria-label="Baixar imagem"
                  className="inline-flex h-8 w-8 items-center justify-center rounded-md text-white/80 hover:bg-white/15 hover:text-white transition-colors"
                >
                  <IconDownload size={17} />
                </a>
              )}

              <button
                type="button"
                onClick={() => onCloseRef.current()}
                title="Fechar visualização (ESC)"
                aria-label="Fechar visualização"
                className="inline-flex h-8 w-8 items-center justify-center rounded-md text-white/80 hover:bg-white/15 hover:text-white transition-colors ml-1"
              >
                <IconX size={18} />
              </button>
            </div>
          </header>

          {/* Área Central com Zoom e Pan */}
          <div
            className="flex-1 flex items-center justify-center overflow-hidden p-6"
            onWheel={handleWheel}
            onClick={(e) => {
              if (e.target === e.currentTarget) {
                onCloseRef.current();
              }
            }}
            onMouseDown={(e) => {
              didDragRef.current = false;
              if (zoom <= 1) return;
              setDragging(true);
              setDragOrigin({ x: e.clientX - offset.x, y: e.clientY - offset.y });
            }}
            onMouseMove={(e) => {
              if (!dragging || zoom <= 1) return;
              didDragRef.current = true;
              setOffset({ x: e.clientX - dragOrigin.x, y: e.clientY - dragOrigin.y });
            }}
            onMouseUp={() => setDragging(false)}
            onMouseLeave={() => setDragging(false)}
          >
            <img
              src={activeSrc}
              alt={title}
              draggable={false}
              onClick={(e) => {
                e.stopPropagation();
                if (didDragRef.current) {
                  didDragRef.current = false;
                  return;
                }
                handleToggleDoubleZoom();
              }}
              onError={() => {
                if (fallbackSrc && activeSrc !== fallbackSrc) {
                  setActiveSrc(fallbackSrc);
                }
              }}
              style={{
                transform: `translate3d(${offset.x}px, ${offset.y}px, 0) scale(${zoom})`,
              }}
              className={cn(
                "max-h-[78vh] max-w-[88vw] rounded-xl object-contain shadow-2xl border border-white/10 transition-transform duration-150",
                zoom > 1 ? "cursor-grab active:cursor-grabbing" : "cursor-zoom-in"
              )}
            />
          </div>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
};

export interface FichaAvatarHeroProps {
  entityKey: string;
  workspaceId?: string | null;
  name: string;
  seed: string;
  avatarTarget?: string | null;
  avatarUrl?: string | null;
  subtitle?: string | null;
  zoomLabel: string;
  staticLabel: string;
  zoomTitle: string;
  emptyTitle: string;
}

const FichaAvatarHeroInner: React.FC<Omit<FichaAvatarHeroProps, "entityKey">> = ({
  workspaceId,
  name,
  seed,
  avatarTarget,
  avatarUrl,
  subtitle,
  zoomLabel,
  staticLabel,
  zoomTitle,
  emptyTitle,
}) => {
  const [hasAvatar, setHasAvatar] = useState<boolean>(false);
  const [fullSrc, setFullSrc] = useState<string | null>(null);
  const [previewFallbackSrc, setPreviewFallbackSrc] = useState<string | null>(null);
  const [lightboxOpen, setLightboxOpen] = useState<boolean>(false);

  const handleImageStatusChange = useCallback(
    (loaded: boolean, resolvedSrc: string | null, fallbackSrc: string | null) => {
      setHasAvatar(loaded);
      setFullSrc(resolvedSrc);
      setPreviewFallbackSrc(fallbackSrc);
    },
    []
  );

  const handleCloseLightbox = useCallback(() => {
    setLightboxOpen(false);
  }, []);

  return (
    <>
      <button
        type="button"
        disabled={!hasAvatar}
        onClick={() => {
          if (hasAvatar) {
            setLightboxOpen(true);
          }
        }}
        title={hasAvatar ? zoomTitle : emptyTitle}
        aria-label={hasAvatar ? zoomLabel : staticLabel}
        className={cn(
          "group relative rounded-full focus:outline-none focus-visible:ring-2 focus-visible:ring-primary",
          hasAvatar ? "cursor-zoom-in" : "cursor-default"
        )}
      >
        <ContactAvatar
          workspaceId={workspaceId}
          name={name}
          seed={seed}
          avatarTarget={avatarTarget}
          avatarUrl={avatarUrl}
          size="2xl"
          shape="circle"
          preferFullRes
          onImageStatusChange={handleImageStatusChange}
          className="shadow-sm"
        />
        {hasAvatar && (
          <span className="pointer-events-none absolute inset-0 rounded-full bg-black/45 opacity-0 group-hover:opacity-100 transition-opacity flex flex-col items-center justify-center gap-1 text-white">
            <IconZoomIn size={22} />
            <span className="text-[10px] font-semibold tracking-wide">
              Ver foto
            </span>
          </span>
        )}
      </button>

      <AvatarLightboxModal
        open={lightboxOpen && hasAvatar}
        src={fullSrc}
        fallbackSrc={previewFallbackSrc}
        title={name}
        subtitle={subtitle}
        onClose={handleCloseLightbox}
      />
    </>
  );
};

export const FichaAvatarHero: React.FC<FichaAvatarHeroProps> = ({
  entityKey,
  ...rest
}) => <FichaAvatarHeroInner key={entityKey} {...rest} />;

export default AvatarLightboxModal;
