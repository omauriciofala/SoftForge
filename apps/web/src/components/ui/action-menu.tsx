import * as React from "react";
import { createPortal } from "react-dom";
import { IconDotsVertical } from "@tabler/icons-react";
import { cn } from "@/lib/utils";

interface ActionMenuContextValue {
  closeMenu: () => void;
}

const ActionMenuContext = React.createContext<ActionMenuContextValue>({
  closeMenu: () => undefined,
});

export interface ActionMenuProps {
  children: React.ReactNode;
  align?: "left" | "right";
  side?: "bottom" | "top";
  title?: string;
  onOpenChange?: (open: boolean) => void;
  className?: string;
}

// Regra Pétrea 2 (DESIGN.md §4): Dropdown renderizado via createPortal(..., document.body) com position: fixed e auto-flip para nunca gerar scroll na tabela.
export const ActionMenu: React.FC<ActionMenuProps> = ({
  children,
  align = "left",
  side = "bottom",
  title = "Ações do registro",
  onOpenChange,
  className,
}) => {
  const [open, setOpen] = React.useState(false);
  const [coords, setCoords] = React.useState<{
    top?: number;
    bottom?: number;
    left?: number;
    right?: number;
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
    const rect = triggerRef.current.getBoundingClientRect();
    const estimatedHeight = menuRef.current?.offsetHeight || 150;
    const spaceBelow = window.innerHeight - rect.bottom;
    const spaceAbove = rect.top;

    const shouldOpenTop =
      side === "top" || (spaceBelow < estimatedHeight + 16 && spaceAbove > spaceBelow);

    const nextCoords: {
      top?: number;
      bottom?: number;
      left?: number;
      right?: number;
    } = {};

    if (shouldOpenTop) {
      nextCoords.bottom = Math.max(8, window.innerHeight - rect.top + 4);
    } else {
      nextCoords.top = Math.max(8, rect.bottom + 4);
    }

    if (align === "right") {
      nextCoords.right = Math.max(8, window.innerWidth - rect.right);
    } else {
      nextCoords.left = Math.max(8, Math.min(rect.left, window.innerWidth - 208));
    }

    setCoords(nextCoords);
  }, [align, side]);

  React.useLayoutEffect(() => {
    if (!open) return;
    updatePosition();
  }, [open, updatePosition]);

  React.useEffect(() => {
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
  }, [open]);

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

    document.addEventListener("mousedown", handleOutside);
    window.addEventListener("keydown", handleKeyDown);
    window.addEventListener("scroll", handleScrollOrResize, true);
    window.addEventListener("resize", handleScrollOrResize);

    return () => {
      document.removeEventListener("mousedown", handleOutside);
      window.removeEventListener("keydown", handleKeyDown);
      window.removeEventListener("scroll", handleScrollOrResize, true);
      window.removeEventListener("resize", handleScrollOrResize);
    };
  }, [open, updateOpen, updatePosition]);

  return (
    <ActionMenuContext.Provider value={{ closeMenu: () => updateOpen(false) }}>
      <div className={cn("relative inline-flex", className)}>
        <button
          ref={triggerRef}
          type="button"
          title={title}
          aria-label={title}
          aria-expanded={open}
          onClick={(e) => {
            e.stopPropagation();
            updateOpen(!open);
          }}
          className={cn(
            "flex h-8 w-8 items-center justify-center rounded-md border border-border bg-background text-muted-foreground shadow-2xs transition-colors hover:bg-muted hover:text-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring",
            open && "border-primary bg-primary/10 text-primary ring-1 ring-primary/30"
          )}
        >
          <IconDotsVertical size={16} stroke={1.8} />
        </button>

        {open &&
          typeof document !== "undefined" &&
          createPortal(
            <div
              ref={menuRef}
              style={coords}
              onClick={(e) => e.stopPropagation()}
              className="fixed z-[100] min-w-48 rounded-md border border-border bg-card p-1 text-card-foreground shadow-xl animate-in fade-in-0 zoom-in-95 duration-100"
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
        "flex w-full items-center gap-2.5 rounded px-2.5 py-1.5 text-left text-xs font-medium transition-colors",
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

