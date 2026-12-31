import React, { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { IconArrowsMaximize, IconArrowsMinimize, IconX } from "@tabler/icons-react";
import { Button } from "./button";

export type ModalSize = "sm" | "md" | "lg" | "xl" | "full";

export interface ModalProps {
  open: boolean;
  onClose: () => void;
  title: React.ReactNode;
  subtitle?: React.ReactNode;
  icon?: React.ReactNode;
  /**
   * Tamanho inicial do modal:
   * - "sm": max-w-md (448px)
   * - "md": max-w-lg (512px)
   * - "lg": max-w-2xl (672px)
   * - "xl": max-w-5xl (1024px)
   * - "full": 100vw × 100vh (Tela Cheia cobrindo toda a área do navegador)
   */
  size?: ModalSize;
  /**
   * Exibe botão no cabeçalho permitindo expandir para Tela Cheia (100vw × 100vh)
   * ou restaurar para janela centralizada ampla.
   * Por padrão é habilitado automaticamente quando size === "full" ou size === "xl".
   */
  allowFullscreenToggle?: boolean;
  /** Conteúdo extra à direita do cabeçalho (antes dos botões de expandir/fechar) */
  headerActions?: React.ReactNode;
  /** Sub-barra fixa abaixo do cabeçalho (ex.: busca rápida, filtros e contadores) */
  subHeader?: React.ReactNode;
  /** Rodapé fixo na base do modal (ex.: resumo à esquerda e botões de ação à direita) */
  footer?: React.ReactNode;
  /** Permite fechar ao pressionar a tecla Esc (padrão: true) */
  closeOnEsc?: boolean;
  /** Permite fechar ao clicar no backdrop escuro quando não está em tela cheia (padrão: false) */
  closeOnBackdrop?: boolean;
  /** Classes adicionais para o container do corpo (body) */
  bodyClassName?: string;
  children: React.ReactNode;
}

const SIZE_CLASSES: Record<Exclude<ModalSize, "full">, string> = {
  sm: "w-full max-w-md max-h-[90vh]",
  md: "w-full max-w-lg max-h-[90vh]",
  lg: "w-full max-w-2xl max-h-[90vh]",
  xl: "w-full max-w-5xl max-h-[90vh]",
};

export const Modal: React.FC<ModalProps> = ({
  open,
  onClose,
  title,
  subtitle,
  icon,
  size = "md",
  allowFullscreenToggle,
  headerActions,
  subHeader,
  footer,
  closeOnEsc = true,
  closeOnBackdrop = false,
  bodyClassName = "",
  children,
}) => {
  const [isFullscreen, setIsFullscreen] = useState<boolean>(size === "full");

  useEffect(() => {
    if (open) {
      setIsFullscreen(size === "full");
    }
  }, [open, size]);

  useEffect(() => {
    if (!open) return;

    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const handleKeyDown = (e: KeyboardEvent) => {
      if (closeOnEsc && e.key === "Escape") {
        e.stopPropagation();
        onClose();
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [open, closeOnEsc, onClose]);

  if (!open || typeof document === "undefined") {
    return null;
  }

  const showFullscreenToggle =
    allowFullscreenToggle !== undefined
      ? allowFullscreenToggle
      : size === "full" || size === "xl";

  const containerClasses = isFullscreen
    ? "w-screen h-screen max-md:h-dvh max-w-none max-h-none rounded-none border-0"
    : `${
        size === "full" ? "w-[94vw] max-w-6xl h-[88vh]" : SIZE_CLASSES[size]
      } rounded-xl border border-border shadow-2xl`;

  const modalNode = (
    <div
      role="dialog"
      aria-modal="true"
      className={`fixed inset-0 m-0 z-50 flex items-center justify-center bg-black/60 animate-in fade-in duration-150 ${
        isFullscreen ? "p-0" : "p-3 sm:p-5"
      }`}
      onMouseDown={(e) => {
        if (closeOnBackdrop && !isFullscreen && e.target === e.currentTarget) {
          onClose();
        }
      }}
    >
      <div
        className={`flex flex-col bg-card text-card-foreground overflow-hidden transition-all duration-150 ${containerClasses}`}
      >
        {/* Cabeçalho Fixo */}
        <div className="flex items-center justify-between gap-3 border-b border-border px-5 py-3.5 bg-muted/25 shrink-0">
          <div className="flex items-center gap-2.5 min-w-0">
            {icon && (
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-primary/10 text-primary">
                {icon}
              </div>
            )}
            <div className="min-w-0">
              <h3 className="text-sm sm:text-base font-bold text-foreground truncate">
                {title}
              </h3>
              {subtitle && (
                <div className="text-xs text-muted-foreground truncate mt-0.5">
                  {subtitle}
                </div>
              )}
            </div>
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            {headerActions}
            {showFullscreenToggle && (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setIsFullscreen((prev) => !prev)}
                title={isFullscreen ? "Restaurar janela" : "Expandir para Tela Cheia"}
                aria-label={isFullscreen ? "Restaurar janela" : "Expandir para Tela Cheia"}
                className="h-8 w-8 p-0 text-muted-foreground hover:text-foreground"
              >
                {isFullscreen ? (
                  <IconArrowsMinimize size={16} />
                ) : (
                  <IconArrowsMaximize size={16} />
                )}
              </Button>
            )}
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={onClose}
              title="Fechar (Esc)"
              aria-label="Fechar"
              className="h-8 w-8 p-0 text-muted-foreground hover:text-foreground"
            >
              <IconX size={16} />
            </Button>
          </div>
        </div>

        {/* Sub-Barra Fixa Opcional (Busca / Filtros / Resumo) */}
        {subHeader && (
          <div className="border-b border-border bg-muted/10 px-5 py-2.5 shrink-0">
            {subHeader}
          </div>
        )}

        {/* Corpo Principal do Modal */}
        <div
          className={`flex-1 overflow-y-auto overflow-x-auto text-xs ${
            bodyClassName || "p-5"
          }`}
        >
          {children}
        </div>

        {/* Rodapé Fixo Opcional */}
        {footer && (
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border px-5 py-3 bg-muted/25 shrink-0">
            {footer}
          </div>
        )}
      </div>
    </div>
  );

  return createPortal(modalNode, document.body);
};

export default Modal;
