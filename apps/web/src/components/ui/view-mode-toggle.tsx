import * as React from "react";
import { IconLayoutGrid, IconList } from "@tabler/icons-react";
import { cn } from "@/lib/utils";

export type ViewMode = "grid" | "list";

/**
 * Normaliza valores persistidos (incluindo legado `"table"` de /arquivos) para `ViewMode`.
 */
export function normalizeViewMode(
  raw: string | null | undefined,
  fallback: ViewMode = "grid"
): ViewMode {
  if (raw === "grid") return "grid";
  if (raw === "list" || raw === "table") return "list";
  return fallback;
}

/**
 * Hook SSR-safe para persistir o modo de visualização (Grade ↔ Lista) no `localStorage`.
 */
export function usePersistedViewMode(
  storageKey: string,
  defaultMode: ViewMode = "grid"
): [ViewMode, React.Dispatch<React.SetStateAction<ViewMode>>] {
  const [viewMode, setViewMode] = React.useState<ViewMode>(() => {
    if (typeof window === "undefined") return defaultMode;
    try {
      return normalizeViewMode(window.localStorage.getItem(storageKey), defaultMode);
    } catch {
      return defaultMode;
    }
  });

  React.useEffect(() => {
    if (typeof window === "undefined") return;
    try {
      window.localStorage.setItem(storageKey, viewMode);
    } catch {
      // Ignora falhas de armazenamento privado
    }
  }, [storageKey, viewMode]);

  return [viewMode, setViewMode];
}

export interface ViewModeToggleProps {
  value: ViewMode;
  onChange: (mode: ViewMode) => void;
  gridLabel?: string;
  listLabel?: string;
  ariaLabel?: string;
  className?: string;
}

/**
 * Alternador canônico Grade ↔ Lista (Padrão Tabler).
 */
export const ViewModeToggle: React.FC<ViewModeToggleProps> = ({
  value,
  onChange,
  gridLabel = "Grade",
  listLabel = "Lista",
  ariaLabel = "Modo de visualização",
  className,
}) => {
  return (
    <div
      role="group"
      aria-label={ariaLabel}
      className={cn(
        "inline-flex h-8 shrink-0 items-center gap-0.5 rounded-md border border-border bg-muted/40 p-0.5",
        className
      )}
    >
      <button
        type="button"
        onClick={() => onChange("grid")}
        aria-label={gridLabel}
        title={gridLabel}
        aria-pressed={value === "grid"}
        className={cn(
          "inline-flex h-full w-7 items-center justify-center rounded transition-colors",
          value === "grid"
            ? "border border-border bg-background text-primary shadow-2xs"
            : "border border-transparent text-muted-foreground hover:text-foreground"
        )}
      >
        <IconLayoutGrid size={15} stroke={1.8} />
      </button>
      <button
        type="button"
        onClick={() => onChange("list")}
        aria-label={listLabel}
        title={listLabel}
        aria-pressed={value === "list"}
        className={cn(
          "inline-flex h-full w-7 items-center justify-center rounded transition-colors",
          value === "list"
            ? "border border-border bg-background text-primary shadow-2xs"
            : "border border-transparent text-muted-foreground hover:text-foreground"
        )}
      >
        <IconList size={15} stroke={1.8} />
      </button>
    </div>
  );
};
