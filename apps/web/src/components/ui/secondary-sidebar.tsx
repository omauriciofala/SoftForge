import * as React from "react";
import {
  IconChevronLeft,
  IconChevronRight,
  IconSearch,
} from "@tabler/icons-react";
import { cn } from "@/lib/utils";
import type { SubNavGroup } from "@/features/registry";
import { ClearableInput } from "./clearable-input";

const STORAGE_COLLAPSED_KEY = "softforge_secondary_sidebar_collapsed";

export interface SecondarySidebarProps {
  title: string;
  featureSlug: string;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  icon?: React.ComponentType<any>;
  groups: SubNavGroup[];
  activeSubId: string;
  onNavigate: (to: string) => void;
  searchPlaceholder?: string;
  className?: string;
}

export const SecondarySidebar: React.FC<SecondarySidebarProps> = ({
  title,
  featureSlug,
  icon: FeatureIcon,
  groups,
  activeSubId,
  onNavigate,
  searchPlaceholder = "Filtrar seção...",
  className,
}) => {
  const [collapsed, setCollapsed] = React.useState<boolean>(() => {
    if (typeof window !== "undefined") {
      return localStorage.getItem(STORAGE_COLLAPSED_KEY) === "1";
    }
    return false;
  });
  const [query, setQuery] = React.useState("");

  const toggleCollapsed = () => {
    const next = !collapsed;
    setCollapsed(next);
    if (typeof window !== "undefined") {
      localStorage.setItem(STORAGE_COLLAPSED_KEY, next ? "1" : "0");
    }
  };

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
            (item.badge && item.badge.toLowerCase().includes(q)) ||
            (item.summary && item.summary.toLowerCase().includes(q))
        ),
      }))
      .filter((g) => g.items.length > 0);
  }, [groups, query]);

  const totalItems = React.useMemo(
    () => groups.reduce((acc, g) => acc + g.items.length, 0),
    [groups]
  );

  return (
    <aside
      aria-label={`Sub-navegação de ${title}`}
      className={cn(
        "sticky top-14 h-[calc(100vh-3.5rem)] border-r border-border bg-muted/25 dark:bg-card/50 flex flex-col justify-between shrink-0 transition-all duration-200 z-10",
        collapsed ? "w-13" : "w-60",
        className
      )}
    >
      <div className="flex flex-col min-h-0">
        {/* Topo compacto da Sub-Sidebar (limitado no topo pela Topbar existente) */}
        <div
          className={cn(
            "py-2 border-b border-border bg-card/70 flex items-center shrink-0",
            collapsed ? "justify-center px-1" : "justify-between px-3"
          )}
        >
          {!collapsed && (
            <div className="flex items-center gap-2 min-w-0 pr-2">
              {FeatureIcon && (
                <div className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-primary/10 text-primary border border-primary/20">
                  <FeatureIcon size={14} stroke={1.8} />
                </div>
              )}
              <div className="flex flex-col leading-tight min-w-0">
                <span className="text-xs font-bold tracking-tight text-foreground truncate">
                  {title}
                </span>
                <span className="text-[9px] font-mono text-muted-foreground truncate">
                  /{featureSlug} • {totalItems} seções
                </span>
              </div>
            </div>
          )}

          <button
            type="button"
            onClick={toggleCollapsed}
            title={collapsed ? "Expandir sub-barra lateral" : "Recolher sub-barra lateral"}
            aria-label={collapsed ? "Expandir sub-barra lateral" : "Recolher sub-barra lateral"}
            className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md border border-border bg-background text-muted-foreground hover:bg-muted hover:text-foreground transition-colors shadow-2xs"
          >
            {collapsed ? (
              <IconChevronRight size={13} stroke={2} />
            ) : (
              <IconChevronLeft size={13} stroke={2} />
            )}
          </button>
        </div>

        {/* Busca rápida nas seções (somente quando expandida) */}
        {!collapsed && (
          <div className="px-2.5 py-1.5 border-b border-border bg-card/40 shrink-0">
            <ClearableInput
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onClear={() => setQuery("")}
              placeholder={searchPlaceholder}
              leftIcon={<IconSearch size={12} />}
              className="h-7 text-xs"
            />
          </div>
        )}

        {/* Lista de Grupos e Sub-rotas compactada responsivamente para caber em calc(100vh-3.5rem) */}
        <nav className="px-2 py-1.5 space-y-1.5">
          {filteredGroups.map((group) => (
            <div key={group.id} className="space-y-0.5">
              {!collapsed ? (
                <div className="px-2 pb-0.5 text-[9px] font-bold uppercase tracking-wider text-muted-foreground/85 truncate">
                  {group.label}
                </div>
              ) : (
                <div className="mx-auto my-0.5 h-px w-6 bg-border" />
              )}

              {group.items.map((item) => {
                const isActive = item.id === activeSubId;
                const href = `/${featureSlug}/${item.id}`;
                const ItemIcon = item.icon;

                if (collapsed) {
                  return (
                    <a
                      key={item.id}
                      href={href}
                      title={`${item.title} (${href})`}
                      onClick={(e) => {
                        if (!e.metaKey && !e.ctrlKey && !e.shiftKey && e.button === 0) {
                          e.preventDefault();
                          onNavigate(href);
                        }
                      }}
                      className={cn(
                        "mx-auto flex h-7 w-7 items-center justify-center rounded-md text-[11px] font-bold transition-all",
                        isActive
                          ? "bg-primary text-primary-foreground shadow-2xs"
                          : "text-muted-foreground hover:bg-muted hover:text-foreground"
                      )}
                    >
                      {ItemIcon ? (
                        <ItemIcon size={14} stroke={1.8} />
                      ) : (
                        <span>{item.title.slice(0, 2).toUpperCase()}</span>
                      )}
                    </a>
                  );
                }

                return (
                  <a
                    key={item.id}
                    href={href}
                    title={item.summary || item.title}
                    onClick={(e) => {
                      if (!e.metaKey && !e.ctrlKey && !e.shiftKey && e.button === 0) {
                        e.preventDefault();
                        onNavigate(href);
                      }
                    }}
                    className={cn(
                      "flex items-center justify-between gap-1.5 rounded-md px-2 py-1.5 [@media(max-height:860px)]:py-1 text-xs transition-all group",
                      isActive
                        ? "bg-primary/10 text-primary font-semibold border-l-2 border-primary shadow-2xs"
                        : "text-muted-foreground hover:bg-muted/70 hover:text-foreground"
                    )}
                  >
                    <span className="flex items-center gap-2 min-w-0 truncate">
                      {ItemIcon ? (
                        <ItemIcon
                          size={14}
                          stroke={isActive ? 2 : 1.6}
                          className={cn(
                            "shrink-0",
                            isActive
                              ? "text-primary"
                              : "text-muted-foreground group-hover:text-foreground"
                          )}
                        />
                      ) : (
                        <span
                          className={cn(
                            "h-1.5 w-1.5 rounded-full shrink-0",
                            isActive ? "bg-primary" : "bg-muted-foreground/40"
                          )}
                        />
                      )}
                      <span className="truncate leading-tight">{item.title}</span>
                    </span>

                    {item.badge && (
                      <span
                        className={cn(
                          "rounded px-1.5 py-0.2 font-mono text-[9px] shrink-0",
                          isActive
                            ? "bg-primary/15 text-primary font-bold"
                            : "bg-muted text-muted-foreground"
                        )}
                      >
                        {item.badge}
                      </span>
                    )}
                  </a>
                );
              })}
            </div>
          ))}
        </nav>
      </div>

      {/* Rodapé com a rota contextual ativa */}
      {!collapsed && (
        <div className="px-2.5 py-1.5 border-t border-border bg-card/50 flex items-center justify-between text-[9px] font-mono text-muted-foreground shrink-0">
          <span className="truncate">
            /{featureSlug}/{activeSubId}
          </span>
          <span className="uppercase text-[8px] px-1.5 py-0.2 rounded bg-muted border border-border">
            Sub-Nav
          </span>
        </div>
      )}
    </aside>
  );
};
