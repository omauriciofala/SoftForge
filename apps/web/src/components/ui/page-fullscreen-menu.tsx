import * as React from "react";
import { createPortal } from "react-dom";
import {
  IconArrowsMaximize,
  IconArrowsMinimize,
  IconCheck,
  IconExternalLink,
  IconLink,
} from "@tabler/icons-react";
import { cn } from "@/lib/utils";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "./action-menu";

export interface PageFullscreenContextValue {
  isFullscreen: boolean;
  setFullscreen: (next: boolean) => void;
  toggleFullscreen: () => void;
  registerFullscreenControl: () => () => void;
}

const PageFullscreenContext = React.createContext<PageFullscreenContextValue | null>(
  null
);

function hasHigherOverlayOpen(): boolean {
  if (typeof document === "undefined") return false;
  return Boolean(
    document.querySelector(
      '[role="dialog"], [aria-modal="true"], .fixed.inset-0.z-50, .fixed.z-\\[100\\], .fixed.z-\\[9999\\], .absolute.z-50'
    )
  );
}

export const PageFullscreenProvider: React.FC<{ children: React.ReactNode }> = ({
  children,
}) => {
  const [isFullscreen, setIsFullscreen] = React.useState(false);
  const mountedControlsRef = React.useRef(0);

  const setFullscreen = React.useCallback((next: boolean) => {
    setIsFullscreen(next);
  }, []);

  const toggleFullscreen = React.useCallback(() => {
    setIsFullscreen((prev) => !prev);
  }, []);

  const registerFullscreenControl = React.useCallback(() => {
    mountedControlsRef.current += 1;
    return () => {
      mountedControlsRef.current = Math.max(0, mountedControlsRef.current - 1);
      if (mountedControlsRef.current === 0) {
        setIsFullscreen(false);
      }
    };
  }, []);

  React.useEffect(() => {
    if (!isFullscreen || typeof document === "undefined") return;

    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !hasHigherOverlayOpen()) {
        e.stopPropagation();
        setIsFullscreen(false);
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [isFullscreen]);

  const value = React.useMemo<PageFullscreenContextValue>(
    () => ({
      isFullscreen,
      setFullscreen,
      toggleFullscreen,
      registerFullscreenControl,
    }),
    [isFullscreen, setFullscreen, toggleFullscreen, registerFullscreenControl]
  );

  return (
    <PageFullscreenContext.Provider value={value}>
      {children}
    </PageFullscreenContext.Provider>
  );
};

export function usePageFullscreen(): PageFullscreenContextValue {
  const ctx = React.useContext(PageFullscreenContext);
  const [fallbackFullscreen, setFallbackFullscreen] = React.useState(false);

  React.useEffect(() => {
    if (ctx || !fallbackFullscreen || typeof document === "undefined") return;

    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !hasHigherOverlayOpen()) {
        e.stopPropagation();
        setFallbackFullscreen(false);
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [ctx, fallbackFullscreen]);

  const fallbackValue = React.useMemo<PageFullscreenContextValue>(
    () => ({
      isFullscreen: fallbackFullscreen,
      setFullscreen: setFallbackFullscreen,
      toggleFullscreen: () => setFallbackFullscreen((prev) => !prev),
      registerFullscreenControl: () => () => undefined,
    }),
    [fallbackFullscreen]
  );

  return ctx ?? fallbackValue;
}

export interface PageFullscreenMenuProps {
  /** Habilita o modo Tela Cheia / Restaurar no Menu Kebab (padrão: false — opt-in) */
  enableFullscreen?: boolean;
  /** Itens adicionais específicos da página exibidos dentro do mesmo Menu Kebab */
  menuItems?: React.ReactNode;
  /** Título acessível do botão Kebab (padrão: "Opções da página") */
  title?: string;
  className?: string;
}

function copyTextWithFallback(text: string): Promise<void> {
  if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) {
    return navigator.clipboard.writeText(text).catch(() => {
      fallbackExecCopy(text);
    });
  }
  fallbackExecCopy(text);
  return Promise.resolve();
}

function fallbackExecCopy(text: string): void {
  if (typeof document === "undefined") return;
  const textarea = document.createElement("textarea");
  textarea.value = text;
  textarea.setAttribute("readonly", "true");
  textarea.style.position = "fixed";
  textarea.style.opacity = "0";
  document.body.appendChild(textarea);
  textarea.select();
  try {
    document.execCommand("copy");
  } catch {
    // Ignora em ambientes sem suporte a execCommand
  } finally {
    document.body.removeChild(textarea);
  }
}

export const PageFullscreenMenu: React.FC<PageFullscreenMenuProps> = ({
  enableFullscreen = false,
  menuItems,
  title = "Opções da página",
  className,
}) => {
  const {
    isFullscreen,
    setFullscreen,
    toggleFullscreen,
    registerFullscreenControl,
  } = usePageFullscreen();
  const [copiedNotice, setCopiedNotice] = React.useState(false);
  const copiedTimerRef = React.useRef<number | null>(null);

  React.useEffect(() => {
    if (!enableFullscreen) return;
    return registerFullscreenControl();
  }, [enableFullscreen, registerFullscreenControl]);

  React.useEffect(() => {
    return () => {
      if (copiedTimerRef.current !== null && typeof window !== "undefined") {
        window.clearTimeout(copiedTimerRef.current);
      }
    };
  }, []);

  const handleCopyLink = React.useCallback(() => {
    if (typeof window === "undefined") return;
    const currentUrl = window.location.href;
    void copyTextWithFallback(currentUrl).then(() => {
      setCopiedNotice(true);
      if (copiedTimerRef.current !== null) {
        window.clearTimeout(copiedTimerRef.current);
      }
      copiedTimerRef.current = window.setTimeout(() => {
        setCopiedNotice(false);
        copiedTimerRef.current = null;
      }, 2000);
    });
  }, []);

  const handleOpenNewTab = React.useCallback(() => {
    if (typeof window === "undefined") return;
    window.open(window.location.href, "_blank", "noopener,noreferrer");
  }, []);

  if (!enableFullscreen && !menuItems) {
    return null;
  }

  return (
    <div className={cn("inline-flex items-center gap-1.5 shrink-0", className)}>
      {enableFullscreen && isFullscreen && (
        <button
          type="button"
          data-testid="page-fullscreen-restore-btn"
          onClick={() => setFullscreen(false)}
          title="Restaurar"
          aria-label="Restaurar"
          className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-primary/40 bg-primary/10 text-primary hover:bg-primary/20 transition-colors shadow-2xs"
        >
          <IconArrowsMinimize size={16} stroke={1.8} />
        </button>
      )}

      <ActionMenu align="right" title={title}>
        {enableFullscreen && (
          <ActionMenuItem
            icon={
              isFullscreen ? (
                <IconArrowsMinimize size={14} />
              ) : (
                <IconArrowsMaximize size={14} />
              )
            }
            label={isFullscreen ? "Restaurar" : "Tela Cheia"}
            onClick={toggleFullscreen}
          />
        )}
        <ActionMenuItem
          icon={<IconLink size={14} />}
          label="Copiar link"
          onClick={handleCopyLink}
        />
        <ActionMenuItem
          icon={<IconExternalLink size={14} />}
          label="Abrir em nova aba"
          onClick={handleOpenNewTab}
        />
        {menuItems ? (
          <>
            <ActionMenuSeparator />
            {menuItems}
          </>
        ) : null}
      </ActionMenu>

      {copiedNotice &&
        typeof document !== "undefined" &&
        createPortal(
          <div
            role="status"
            aria-live="polite"
            className="fixed bottom-5 right-5 z-[110] m-0 flex items-center gap-2 rounded-md border border-border bg-card px-3 py-2 text-xs font-medium text-foreground shadow-lg animate-in fade-in duration-150"
          >
            <IconCheck size={14} className="text-primary shrink-0" />
            <span>Link copiado</span>
          </div>,
          document.body
        )}
    </div>
  );
};
