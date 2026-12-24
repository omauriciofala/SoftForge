import * as React from "react";
import { IconSearch } from "@tabler/icons-react";
import { cn } from "@/lib/utils";
import type { SubNavGroup } from "@/features/registry";
import { ClearableInput } from "./clearable-input";

export interface SecondarySidebarItemCounter {
  count: number;
  className?: string;
  title?: string;
  testId?: string;
}

export interface SecondarySidebarProps {
  title: string;
  featureSlug: string;
  icon?: React.ComponentType<any>;
  groups: SubNavGroup[];
  activeSubId: string;
  onNavigate: (to: string) => void;
  searchPlaceholder?: string;
  itemCounters?: Record<string, SecondarySidebarItemCounter>;
  storageKey?: string;
  className?: string;
}

/**
 * Sub-Sidebar Contextual Minimalista (2ª coluna lateral entre a Sidebar Principal e o Conteúdo).
 * Sem cabeçalho redundante de título/ícone/slug, sem botão de recolher e sem rodapé de rota:
 * exibe apenas a busca rápida no topo e a lista de sub-rotas agrupadas.
 */
const SECONDARY_SIDEBAR_STORAGE_KEY = "softforge_secondary_sidebar_width";
const SECONDARY_SIDEBAR_DEFAULT_WIDTH = 224;
const SECONDARY_SIDEBAR_MIN_WIDTH = 180;
const SECONDARY_SIDEBAR_MAX_WIDTH = 480;

export const SecondarySidebar: React.FC<SecondarySidebarProps> = ({
  title,
  featureSlug,
  groups,
  activeSubId,
  onNavigate,
  searchPlaceholder = "Filtrar...",
  itemCounters,
  storageKey = SECONDARY_SIDEBAR_STORAGE_KEY,
  className,
}) => {
  const [query, setQuery] = React.useState("");
  const sidebarRef = React.useRef<HTMLElement | null>(null);
  const [width, setWidth] = React.useState<number>(() => {
    if (typeof window === "undefined") return SECONDARY_SIDEBAR_DEFAULT_WIDTH;
    const saved = Number(window.localStorage.getItem(storageKey));
    if (
      Number.isFinite(saved) &&
      saved >= SECONDARY_SIDEBAR_MIN_WIDTH &&
      saved <= SECONDARY_SIDEBAR_MAX_WIDTH
    ) {
      return saved;
    }
    return SECONDARY_SIDEBAR_DEFAULT_WIDTH;
  });
  const [isResizing, setIsResizing] = React.useState(false);

  const handleStartResize = React.useCallback((e: React.MouseEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    const el = sidebarRef.current;
    if (!el) return;

    const startLeft = el.getBoundingClientRect().left;
    setIsResizing(true);
    const prevUserSelect = document.body.style.userSelect;
    const prevCursor = document.body.style.cursor;
    document.body.style.userSelect = "none";
    document.body.style.cursor = "col-resize";

    const onMouseMove = (moveEvent: MouseEvent) => {
      const nextWidth = Math.min(
        SECONDARY_SIDEBAR_MAX_WIDTH,
        Math.max(SECONDARY_SIDEBAR_MIN_WIDTH, Math.round(moveEvent.clientX - startLeft))
      );
      setWidth(nextWidth);
      try {
        window.localStorage.setItem(storageKey, String(nextWidth));
      } catch {
        // ignore
      }
    };

    const onMouseUp = () => {
      setIsResizing(false);
      document.body.style.userSelect = prevUserSelect;
      document.body.style.cursor = prevCursor;
      window.removeEventListener("mousemove", onMouseMove);
      window.removeEventListener("mouseup", onMouseUp);
    };

    window.addEventListener("mousemove", onMouseMove);
    window.addEventListener("mouseup", onMouseUp);
  }, [storageKey]);

  const handleResetWidth = React.useCallback(() => {
    setWidth(SECONDARY_SIDEBAR_DEFAULT_WIDTH);
    try {
      window.localStorage.removeItem(storageKey);
    } catch {
      // ignore
    }
  }, [storageKey]);

  const filteredGroups = React.useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return groups;
    return groups
      .map((g) => ({
        ...g,
        items: g.items.filter(
          (item) =>
            item.title.toLowerCase().includes(q) ||
            item.id.toLowerCase().includes(q) ||
            (item.summary && item.summary.toLowerCase().includes(q))
        ),
      }))
      .filter((g) => g.items.length > 0);
  }, [groups, query]);

  return (
    <aside
      ref={sidebarRef}
      style={{ width: `${width}px` }}
      aria-label={`Sub-navegação de ${title}`}
      className={cn(
        "relative sticky top-[var(--sf-shell-top-offset,48px)] h-[calc(100vh-var(--sf-shell-top-offset,48px))] border-r border-border bg-muted/20 dark:bg-card/40 flex flex-col shrink-0 z-10",
        className
      )}
    >
      {/* Busca rápida nas seções (ZONA 3.1 • 44px / h-11) */}
      <div className="h-11 px-2.5 flex items-center border-b border-border bg-card/40 shrink-0">
        <ClearableInput
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onClear={() => setQuery("")}
          placeholder={searchPlaceholder}
          leftIcon={<IconSearch size={12} />}
          className="h-7 text-xs w-full"
        />
      </div>

      {/* Lista de Grupos e Sub-rotas compactada responsivamente para caber em calc(100vh-3rem) */}
      <nav className="flex-1 overflow-y-auto px-2 py-2.5 space-y-5 [@media(max-height:860px)]:space-y-4">
        {filteredGroups.map((group) => (
          <div key={group.id} className="space-y-0.5">
            <div className="px-2 pb-1 text-[10px] font-bold uppercase tracking-wider text-muted-foreground/85 truncate">
              {group.label}
            </div>

            {group.items.map((item) => {
              const isActive = item.id === activeSubId;
              const base = featureSlug.startsWith("/")
                ? featureSlug.replace(/\/+$/, "")
                : `/${featureSlug.replace(/^\/+|\/+$/g, "")}`;
              const href = `${base}/${item.id}`;
              const ItemIcon = item.icon;
              const counter = itemCounters?.[item.id];

              return (
                <a
                  key={item.id}
                  href={href}
                  title={item.summary || item.title}
                  onClick={(e) => {
                    if (!e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey && e.button === 0) {
                      e.preventDefault();
                      onNavigate(href);
                    }
                  }}
                  className={cn(
                    "flex items-center justify-between gap-1.5 rounded-md py-1.5 [@media(max-height:860px)]:py-1 text-[13px] transition-all group",
                    ItemIcon ? "px-2.5" : "pl-4 pr-2.5",
                    isActive
                      ? "bg-primary/10 text-primary font-semibold border-l-2 border-primary shadow-2xs"
                      : "text-muted-foreground hover:bg-muted/70 hover:text-foreground"
                  )}
                >
                  <span className="flex items-center gap-2 min-w-0 truncate">
                    {ItemIcon ? (
                      <ItemIcon
                        size={15}
                        stroke={isActive ? 2 : 1.7}
                        className={cn(
                          "shrink-0",
                          isActive
                            ? "text-primary"
                            : "text-muted-foreground group-hover:text-foreground"
                        )}
                      />
                    ) : null}
                    <span className="truncate leading-tight">{item.title}</span>
                  </span>
                  {counter && counter.count > 0 && (
                    <span
                      data-testid={counter.testId}
                      title={counter.title}
                      className={cn(
                        "inline-flex h-[18px] min-w-[18px] shrink-0 items-center justify-center rounded px-1.5 text-[11px] font-semibold leading-none tabular-nums",
                        counter.className || "bg-muted text-muted-foreground"
                      )}
                    >
                      {counter.count}
                    </span>
                  )}
                </a>
              );
            })}
          </div>
        ))}
      </nav>

      {/* Alça de Redimensionamento na Borda Direita (Drag Handle) */}
      <div
        role="separator"
        aria-orientation="vertical"
        aria-label="Arraste para redimensionar a largura da sub-sidebar (duplo clique para restaurar)"
        title="Arraste para ajustar a largura (duplo clique para restaurar)"
        onMouseDown={handleStartResize}
        onDoubleClick={handleResetWidth}
        className={cn(
          "absolute top-0 -right-1 bottom-0 w-2 cursor-col-resize z-30 group flex items-center justify-center transition-colors",
          isResizing ? "bg-primary/25" : "hover:bg-primary/15"
        )}
      >
        <div
          className={cn(
            "h-full w-[2px] transition-colors",
            isResizing ? "bg-primary" : "bg-transparent group-hover:bg-primary/70"
          )}
        />
      </div>
    </aside>
  );
};
