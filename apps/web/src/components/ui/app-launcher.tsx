import React, { useEffect, useMemo, useRef, useState } from "react";
import { IconBook, IconGridDots, IconSearch } from "@tabler/icons-react";
import { ClearableInput } from "@/components/ui/clearable-input";
import type { RegisteredFeature } from "@/features/registry";
import { cn } from "@/lib/utils";

export interface AppLauncherProps {
  features: RegisteredFeature[];
  activeFeatureId?: string;
  onNavigate: (path: string) => void;
  onOpenDocs?: () => void;
}

interface LauncherAppItem {
  id: string;
  slug: string;
  label: string;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  icon: React.ComponentType<any>;
  keywords: string[];
  onClick?: () => void;
}

export const AppLauncher: React.FC<AppLauncherProps> = ({
  features,
  activeFeatureId,
  onNavigate,
  onOpenDocs,
}) => {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const containerRef = useRef<HTMLDivElement>(null);
  const searchInputRef = useRef<HTMLInputElement>(null);

  const appItems = useMemo<LauncherAppItem[]>(() => {
    const list: LauncherAppItem[] = features.map((f) => {
      const subKeywords = f.subNav
        ? f.subNav.flatMap((g) => [
            g.label,
            ...g.items.flatMap((item) => [item.title, item.id, item.summary || ""]),
          ])
        : [];
      return {
        id: f.id,
        slug: f.slug,
        label: f.label,
        icon: f.icon,
        keywords: [f.label, f.slug, f.id, ...(f.aliases || []), ...subKeywords]
          .filter(Boolean)
          .map((k) => k.toLowerCase()),
      };
    });

    if (onOpenDocs) {
      list.push({
        id: "docs",
        slug: "docs",
        label: "Documentação",
        icon: IconBook,
        keywords: ["documentacao", "documentação", "docs", "openapi", "swagger", "manual", "api"],
        onClick: onOpenDocs,
      });
    }

    return list;
  }, [features, onOpenDocs]);

  const filteredApps = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return appItems;
    return appItems.filter((app) => app.keywords.some((kw) => kw.includes(q)));
  }, [appItems, search]);

  useEffect(() => {
    if (open) {
      const timer = window.setTimeout(() => {
        searchInputRef.current?.focus();
      }, 20);
      return () => window.clearTimeout(timer);
    } else {
      setSearch("");
    }
  }, [open]);

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen((prev) => !prev);
        return;
      }
      if (e.key === "Escape" && open) {
        setOpen(false);
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open]);

  useEffect(() => {
    if (!open) return;

    const handleClickOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };

    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, [open]);

  const handleSelectApp = (app: LauncherAppItem) => {
    setOpen(false);
    if (app.onClick) {
      app.onClick();
    } else {
      onNavigate(`/${app.slug}`);
    }
  };

  return (
    <div ref={containerRef} className="relative inline-flex items-center">
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        title="Aplicativos do Sistema (Ctrl+K)"
        aria-label="Menu de Aplicativos"
        aria-expanded={open}
        aria-haspopup="dialog"
        className={cn(
          "inline-flex h-8 w-8 items-center justify-center rounded-md transition-colors focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring",
          open
            ? "bg-primary/15 text-primary shadow-2xs"
            : "text-muted-foreground hover:bg-muted hover:text-foreground"
        )}
      >
        <IconGridDots size={18} stroke={1.8} />
      </button>

      {open && (
        <div
          role="dialog"
          aria-label="Aplicativos do Sistema"
          className="absolute right-0 top-[calc(100%+8px)] z-50 w-[330px] sm:w-[372px] rounded-xl border border-border bg-card text-card-foreground shadow-xl animate-in fade-in-0 zoom-in-95 duration-150 overflow-hidden"
        >
          {/* Cabeçalho + Caixa de Pesquisa */}
          <div className="p-3 border-b border-border bg-muted/20 space-y-2">
            <div className="flex items-center justify-between px-0.5">
              <span className="text-xs font-semibold tracking-tight text-foreground">
                Aplicativos do Sistema
              </span>
              <kbd className="px-1.5 py-0.5 bg-background border border-border rounded text-[10px] font-mono text-muted-foreground shadow-2xs">
                Ctrl+K
              </kbd>
            </div>
            <ClearableInput
              ref={searchInputRef}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onClear={() => setSearch("")}
              onKeyDown={(e) => {
                if (e.key === "Enter" && filteredApps.length > 0) {
                  e.preventDefault();
                  handleSelectApp(filteredApps[0]);
                }
              }}
              leftIcon={<IconSearch size={14} stroke={1.7} />}
              placeholder="Pesquisar aplicativo..."
              aria-label="Pesquisar aplicativo"
            />
          </div>

          {/* Grade de 3 Colunas estilo Google Apps */}
          <div className="p-3">
            {filteredApps.length > 0 ? (
              <div className="grid grid-cols-3 gap-1.5">
                {filteredApps.map((app) => {
                  const Icon = app.icon;
                  const isActive = activeFeatureId === app.id;
                  const href = `/${app.slug}`;

                  return (
                    <a
                      key={app.id}
                      href={href}
                      onClick={(e) => {
                        if (!e.metaKey && !e.ctrlKey && !e.shiftKey && e.button === 0) {
                          e.preventDefault();
                          handleSelectApp(app);
                        } else {
                          setOpen(false);
                        }
                      }}
                      title={app.label}
                      className={cn(
                        "group flex flex-col items-center justify-start gap-1.5 rounded-lg p-2.5 text-center transition-all",
                        isActive
                          ? "bg-primary/10 ring-1 ring-primary/30"
                          : "hover:bg-muted/70"
                      )}
                    >
                      <div
                        className={cn(
                          "flex h-10 w-10 shrink-0 items-center justify-center rounded-xl transition-all",
                          isActive
                            ? "bg-primary text-primary-foreground shadow-xs"
                            : "bg-primary/10 text-primary group-hover:bg-primary group-hover:text-primary-foreground group-hover:scale-105"
                        )}
                      >
                        <Icon size={20} stroke={1.8} />
                      </div>
                      <span
                        className={cn(
                          "text-[11px] leading-tight line-clamp-2 transition-colors",
                          isActive
                            ? "font-semibold text-primary"
                            : "font-medium text-foreground group-hover:text-primary"
                        )}
                      >
                        {app.label}
                      </span>
                    </a>
                  );
                })}
              </div>
            ) : (
              <div className="py-8 text-center space-y-1">
                <p className="text-xs font-medium text-foreground">
                  Nenhum aplicativo encontrado
                </p>
                <p className="text-[11px] text-muted-foreground">
                  Tente outro termo para &ldquo;{search}&rdquo;.
                </p>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
