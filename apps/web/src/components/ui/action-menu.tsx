import * as React from "react";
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

export const ActionMenu: React.FC<ActionMenuProps> = ({
  children,
  align = "left",
  side = "bottom",
  title = "Ações do registro",
  onOpenChange,
  className,
}) => {
  const [open, setOpen] = React.useState(false);
  const containerRef = React.useRef<HTMLDivElement | null>(null);

  const updateOpen = React.useCallback(
    (next: boolean) => {
      setOpen(next);
      onOpenChange?.(next);
    },
    [onOpenChange]
  );

  React.useEffect(() => {
    const handleOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        updateOpen(false);
      }
    };
    if (open) {
      document.addEventListener("mousedown", handleOutside);
    }
    return () => document.removeEventListener("mousedown", handleOutside);
  }, [open, updateOpen]);

  return (
    <ActionMenuContext.Provider value={{ closeMenu: () => updateOpen(false) }}>
      <div ref={containerRef} className={cn("relative inline-flex", className)}>
        <button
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

        {open && (
          <div
            className={cn(
              "absolute z-50 min-w-48 rounded-md border border-border bg-card p-1 shadow-lg animate-in fade-in duration-100",
              side === "top" ? "bottom-[calc(100%+4px)]" : "top-[calc(100%+4px)]",
              align === "left" ? "left-0" : "right-0"
            )}
          >
            {children}
          </div>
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
