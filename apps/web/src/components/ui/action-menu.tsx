import * as React from "react";
import { createPortal } from "react-dom";
import { IconDotsVertical } from "@tabler/icons-react";
import { cn } from "@/lib/utils";

export interface ActionMenuContextValue {
  closeMenu: () => void;
}

export const ActionMenuContext = React.createContext<ActionMenuContextValue>({
  closeMenu: () => undefined,
});

export interface UseActionMenuPortalOptions {
  align?: "left" | "right" | "trigger-center";
  side?: "bottom" | "top";
  onOpenChange?: (open: boolean) => void;
  highlightTableRow?: boolean;
}

export function useActionMenuPortal({
  align = "left",
  side = "bottom",
  onOpenChange,
  highlightTableRow = false,
}: UseActionMenuPortalOptions) {
  const [open, setOpen] = React.useState(false);
  const [coords, setCoords] = React.useState<{
    top?: number;
    left?: number;
  }>({});
  const triggerRef = React.useRef<HTMLButtonElement | null>(null);
  const menuRef = React.useRef<HTMLDivElement | null>(null);

  const updateOpen = React.useCallback(
    (next: boolean) => {
      setOpen(next);
      onOpenChange?.(next);
    },
    [onOpenChange]
  );

  const updatePosition = React.useCallback(() => {
    if (!triggerRef.current || typeof window === "undefined") return;
    const VIEWPORT_PAD = 8;
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const rect = triggerRef.current.getBoundingClientRect();
    const menuWidth = Math.min(
      menuRef.current?.offsetWidth || 176,
      Math.max(0, vw - VIEWPORT_PAD * 2)
    );
    const menuHeight = Math.min(
      menuRef.current?.offsetHeight || 150,
      Math.max(0, vh - VIEWPORT_PAD * 2)
    );

    const spaceBelow = vh - rect.bottom - VIEWPORT_PAD;
    const spaceAbove = rect.top - VIEWPORT_PAD;
    const preferTop = side === "top";
    const shouldOpenTop =
      (preferTop && (spaceAbove >= menuHeight || spaceAbove >= spaceBelow)) ||
      (!preferTop && spaceBelow < menuHeight + 4 && spaceAbove > spaceBelow);

    const idealTop = shouldOpenTop ? rect.top - menuHeight - 4 : rect.bottom + 4;
    const maxTop = Math.max(VIEWPORT_PAD, vh - menuHeight - VIEWPORT_PAD);
    const clampedTop = Math.max(VIEWPORT_PAD, Math.min(idealTop, maxTop));

    let idealLeft = rect.left;
    if (align === "right") {
      idealLeft = rect.right - menuWidth;
    } else if (align === "trigger-center") {
      idealLeft = rect.left + rect.width / 2;
    }

    const maxLeft = Math.max(VIEWPORT_PAD, vw - menuWidth - VIEWPORT_PAD);
    const clampedLeft = Math.max(VIEWPORT_PAD, Math.min(idealLeft, maxLeft));

    setCoords({ top: clampedTop, left: clampedLeft });
  }, [align, side]);

  React.useLayoutEffect(() => {
    if (!open) return;
    updatePosition();
  }, [open, updatePosition]);

  React.useEffect(() => {
    if (!highlightTableRow) return;
    const tr = triggerRef.current?.closest("tr");
    if (!tr) return;
    if (open) {
      tr.setAttribute("data-row-active", "true");
    } else {
      tr.removeAttribute("data-row-active");
    }
    return () => {
      tr.removeAttribute("data-row-active");
    };
  }, [open, highlightTableRow]);

  React.useEffect(() => {
    if (!open) return;

    const handleOutside = (e: MouseEvent) => {
      const target = e.target as Node;
      if (
        triggerRef.current &&
        !triggerRef.current.contains(target) &&
        menuRef.current &&
        !menuRef.current.contains(target)
      ) {
        updateOpen(false);
      }
    };

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        updateOpen(false);
      }
    };

    const handleScrollOrResize = () => {
      updatePosition();
    };

    let resizeObserver: ResizeObserver | undefined;
    if (typeof ResizeObserver !== "undefined" && menuRef.current) {
      resizeObserver = new ResizeObserver(() => {
        updatePosition();
      });
      resizeObserver.observe(menuRef.current);
    }

    document.addEventListener("mousedown", handleOutside);
    window.addEventListener("keydown", handleKeyDown);
    window.addEventListener("scroll", handleScrollOrResize, true);
    window.addEventListener("resize", handleScrollOrResize);

    return () => {
      resizeObserver?.disconnect();
      document.removeEventListener("mousedown", handleOutside);
      window.removeEventListener("keydown", handleKeyDown);
      window.removeEventListener("scroll", handleScrollOrResize, true);
      window.removeEventListener("resize", handleScrollOrResize);
    };
  }, [open, updateOpen, updatePosition]);

  return {
    open,
    updateOpen,
    coords,
    triggerRef,
    menuRef,
    updatePosition,
  };
}

export interface ActionMenuProps {
  children: React.ReactNode;
  align?: "left" | "right" | "trigger-center";
  side?: "bottom" | "top";
  title?: string;
  onOpenChange?: (open: boolean) => void;
  className?: string;
  /** Substitui os três pontinhos do botão que abre o menu. */
  triggerContent?: React.ReactNode;
  /** Classes aplicadas por último ao botão, sobrepondo o visual padrão. */
  triggerClassName?: string;
}

// Regra Pétrea 2 (DESIGN.md §4): Dropdown renderizado via createPortal(..., document.body) com position: fixed e auto-flip para nunca gerar scroll na tabela.
export const ActionMenu: React.FC<ActionMenuProps> = ({
  children,
  align = "left",
  side = "bottom",
  title = "Ações do registro",
  onOpenChange,
  className,
  triggerContent,
  triggerClassName,
}) => {
  const { open, updateOpen, coords, triggerRef, menuRef } = useActionMenuPortal({
    align,
    side,
    onOpenChange,
    highlightTableRow: true,
  });

  return (
    <ActionMenuContext.Provider value={{ closeMenu: () => updateOpen(false) }}>
      <div className={cn("relative inline-flex shrink-0", className)}>
        <button
          ref={triggerRef}
          type="button"
          data-sf-action-menu-trigger="true"
          title={title}
          aria-label={title}
          aria-expanded={open}
          onClick={(e) => {
            e.stopPropagation();
            updateOpen(!open);
          }}
          className={cn(
            "flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-border bg-background text-muted-foreground shadow-2xs transition-colors hover:bg-muted hover:text-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring",
            open && "border-primary bg-primary/10 text-primary ring-1 ring-primary/30",
            triggerClassName
          )}
        >
          {triggerContent ?? <IconDotsVertical size={15} stroke={1.8} />}
        </button>

        {open &&
          typeof document !== "undefined" &&
          createPortal(
            <div
              ref={menuRef}
              data-testid="action-menu-content"
              style={coords}
              onClick={(e) => e.stopPropagation()}
              className="fixed z-[100] w-max min-w-44 max-w-[calc(100vw-16px)] max-h-[calc(100vh-16px)] overflow-y-auto rounded-md border border-border bg-card p-1 text-card-foreground shadow-xl animate-in fade-in-0 zoom-in-95 duration-100"
            >
              {children}
            </div>,
            document.body
          )}
      </div>
    </ActionMenuContext.Provider>
  );
};

export interface ActionMenuItemProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  icon: React.ReactNode;
  label?: string;
  variant?: "default" | "danger";
}

// Regra Pétrea 1 (DESIGN.md §4): Todo <ActionMenuItem /> exige ícone à esquerda + rótulo textual visível à direita (proibido item apenas com ícone).
export const ActionMenuItem: React.FC<ActionMenuItemProps> = ({
  icon,
  label,
  children,
  variant = "default",
  onClick,
  className,
  ...props
}) => {
  const { closeMenu } = React.useContext(ActionMenuContext);
  const textContent = label || children;

  return (
    <button
      type="button"
      onClick={(e) => {
        e.stopPropagation();
        onClick?.(e);
        closeMenu();
      }}
      className={cn(
        "flex w-full items-center gap-2.5 whitespace-nowrap rounded px-2.5 py-1.5 text-left text-xs font-medium transition-colors",
        variant === "danger"
          ? "text-destructive hover:bg-destructive/10"
          : "text-foreground hover:bg-muted",
        className
      )}
      {...props}
    >
      <span
        className={cn(
          "flex h-4 w-4 shrink-0 items-center justify-center",
          variant === "danger" ? "text-destructive" : "text-muted-foreground"
        )}
      >
        {icon}
      </span>
      <span className="truncate">{textContent}</span>
    </button>
  );
};

export const ActionMenuSeparator: React.FC = () => (
  <div className="my-1 h-px bg-border" role="separator" />
);

export const ActionMenuDivider = ActionMenuSeparator;

