import * as React from "react";
import { createPortal } from "react-dom";
import { IconChevronDown } from "@tabler/icons-react";
import { ActionMenuContext, useActionMenuPortal } from "@/components/ui/action-menu";
import { cn } from "@/lib/utils";

export interface ChevronActionMenuProps {
  children: React.ReactNode;
  align?: "left" | "right" | "trigger-center";
  side?: "bottom" | "top";
  title?: string;
  revealOnHover?: boolean;
  hoverGroup?: "bubble" | "default";
  placement?: "corner" | "inline";
  surface?: "default" | "media";
  tone?: "default" | "outbound";
  onOpenChange?: (open: boolean) => void;
  triggerTestId?: string;
  menuTestId?: string;
  className?: string;
}

/** Menu Contextual de Seta (⌄) em Portal fixed com auto-flip e suporte a `revealOnHover` / `surface="media"`. */
export const ChevronActionMenu: React.FC<ChevronActionMenuProps> = ({
  children,
  align = "right",
  side = "bottom",
  title = "Opções",
  revealOnHover = true,
  hoverGroup = "default",
  placement = "corner",
  surface = "default",
  tone = "default",
  onOpenChange,
  triggerTestId,
  menuTestId,
  className,
}) => {
  const { open, updateOpen, coords, triggerRef, menuRef } = useActionMenuPortal({
    align,
    side,
    onOpenChange,
    highlightTableRow: false,
  });

  const placementClass =
    placement === "inline"
      ? "relative inline-flex shrink-0"
      : "absolute top-1.5 right-1.5 z-20";

  const visibilityClass =
    !revealOnHover || open
      ? "opacity-100"
      : hoverGroup === "bubble"
        ? "opacity-0 group-hover/bubble:opacity-100 focus-within:opacity-100 [@media(hover:none)]:opacity-100"
        : "opacity-0 group-hover:opacity-100 focus-within:opacity-100 [@media(hover:none)]:opacity-100";

  const surfaceButtonClass =
    surface === "media"
      ? open
        ? "bg-black/80 text-white border border-white/40 ring-1 ring-white/50 backdrop-blur-xs shadow-sm"
        : "bg-black/55 hover:bg-black/75 text-white border border-white/25 backdrop-blur-xs shadow-sm"
      : tone === "outbound"
        ? open
          ? "border border-primary bg-primary/10 text-primary shadow-2xs"
          : "bg-card/90 border border-primary/25 text-muted-foreground hover:text-foreground hover:bg-card shadow-2xs"
        : open
          ? "border border-primary bg-primary/10 text-primary shadow-2xs"
          : "bg-card/90 border border-border/70 text-muted-foreground hover:text-foreground hover:bg-muted shadow-2xs";

  return (
    <ActionMenuContext.Provider value={{ closeMenu: () => updateOpen(false) }}>
      <div
        data-open={open ? "true" : "false"}
        data-surface={surface}
        className={cn(placementClass, "transition-opacity", visibilityClass, className)}
      >
        <button
          ref={triggerRef}
          type="button"
          title={title}
          aria-label={title}
          aria-haspopup="menu"
          aria-expanded={open}
          data-testid={triggerTestId}
          data-surface={surface}
          onClick={(e) => {
            e.stopPropagation();
            updateOpen(!open);
          }}
          className={cn(
            "flex h-5 w-5 items-center justify-center rounded-md transition-colors focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring",
            surfaceButtonClass
          )}
        >
          <IconChevronDown size={13} stroke={2.2} />
        </button>

        {open &&
          typeof document !== "undefined" &&
          createPortal(
            <div
              ref={menuRef}
              role="menu"
              data-testid={menuTestId || "chevron-action-menu-content"}
              style={coords}
              onClick={(e) => e.stopPropagation()}
              className="fixed z-[100] w-max min-w-40 max-w-[calc(100vw-16px)] max-h-[calc(100vh-16px)] overflow-y-auto rounded-md border border-border bg-card p-1 text-card-foreground shadow-xl animate-in fade-in-0 zoom-in-95 duration-100"
            >
              {children}
            </div>,
            document.body
          )}
      </div>
    </ActionMenuContext.Provider>
  );
};
