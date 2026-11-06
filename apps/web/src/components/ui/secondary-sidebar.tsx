import * as React from "react";
import { IconSearch } from "@tabler/icons-react";
import { cn } from "@/lib/utils";
import type { SubNavGroup } from "@/features/registry";
import { ClearableInput } from "./clearable-input";

export interface SecondarySidebarProps {
  title: string;
  featureSlug: string;
  icon?: React.ComponentType<any>;
  groups: SubNavGroup[];
  activeSubId: string;
  onNavigate: (to: string) => void;
  searchPlaceholder?: string;
  className?: string;
}

/**
 * Sub-Sidebar Contextual Minimalista (2ª coluna lateral entre a Sidebar Principal e o Conteúdo).
 * Sem cabeçalho redundante de título/ícone/slug, sem botão de recolher e sem rodapé de rota:
 * exibe apenas a busca rápida no topo e a lista de sub-rotas agrupadas.
 */
export const SecondarySidebar: React.FC<SecondarySidebarProps> = ({
  title,
  featureSlug,
  groups,
  activeSubId,
  onNavigate,
  searchPlaceholder = "Filtrar...",
  className,
}) => {
  const [query, setQuery] = React.useState("");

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
      aria-label={`Sub-navegação de ${title}`}
      className={cn(
        "w-56 sticky top-[var(--sf-shell-top-offset,56px)] h-[calc(100vh-var(--sf-shell-top-offset,56px))] border-r border-border bg-muted/20 dark:bg-card/40 flex flex-col shrink-0 z-10",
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

      {/* Lista de Grupos e Sub-rotas compactada responsivamente para caber em calc(100vh-3.5rem) */}
      <nav className="px-2 py-2 space-y-2">
        {filteredGroups.map((group) => (
          <div key={group.id} className="space-y-0.5">
            <div className="px-2 pb-0.5 text-[10px] font-bold uppercase tracking-wider text-muted-foreground/85 truncate">
              {group.label}
            </div>

            {group.items.map((item) => {
              const isActive = item.id === activeSubId;
              const base = featureSlug.startsWith("/")
                ? featureSlug.replace(/\/+$/, "")
                : `/${featureSlug.replace(/^\/+|\/+$/g, "")}`;
              const href = `${base}/${item.id}`;
              const ItemIcon = item.icon;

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
                    "flex items-center justify-between gap-1.5 rounded-md px-2 py-1.5 [@media(max-height:860px)]:py-1 text-[13px] transition-all group",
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
                </a>
              );
            })}
          </div>
        ))}
      </nav>
    </aside>
  );
};
