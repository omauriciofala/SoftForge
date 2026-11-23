import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import {
  IconBook,
  IconGridDots,
  IconSearch,
} from "@tabler/icons-react";
import { ClearableInput } from "@/components/ui/clearable-input";
import {
  openOrFocusAppTab,
  useOpenAppTabs,
} from "@/core/router";
import {
  getAppMetadata,
  getFeatureBasePath,
  getRegisteredApps,
  type RegisteredApp,
  type RegisteredFeature,
} from "@/features/registry";
import { cn } from "@/lib/utils";

export interface AppLauncherProps {
  apps?: RegisteredApp[];
  features: RegisteredFeature[];
  activeAppId?: string;
  activeFeatureId?: string;
  onNavigate: (path: string) => void;
  onOpenDocs?: () => void;
  triggerClassName?: string;
}

interface LauncherItem {
  id: string;
  kind: "app" | "slice" | "docs";
  appId: string;
  href: string;
  label: string;
  subtitle: string;
  icon: React.ComponentType<any>;
  keywords: string[];
  openInNewTab: boolean;
  onClick?: () => void;
}

export const AppLauncher: React.FC<AppLauncherProps> = ({
  apps,
  features,
  activeAppId = "core",
  activeFeatureId,
  onNavigate,
  onOpenDocs,
  triggerClassName,
}) => {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const containerRef = useRef<HTMLDivElement>(null);
  const popoverRef = useRef<HTMLDivElement>(null);
  const searchInputRef = useRef<HTMLInputElement>(null);
  const [popoverCoords, setPopoverCoords] = useState<{ top: number; right: number }>({
    top: 52,
    right: 24,
  });
  const openAppTabs = useOpenAppTabs(open);

  const updatePopoverPosition = useCallback(() => {
    if (!containerRef.current || typeof window === "undefined") return;
    const rect = containerRef.current.getBoundingClientRect();
    setPopoverCoords({
      top: Math.round(rect.bottom + 8),
      right: Math.max(8, Math.round(window.innerWidth - rect.right)),
    });
  }, []);

  useLayoutEffect(() => {
    if (!open) return;
    updatePopoverPosition();
    window.addEventListener("resize", updatePopoverPosition);
    window.addEventListener("scroll", updatePopoverPosition, true);
    return () => {
      window.removeEventListener("resize", updatePopoverPosition);
      window.removeEventListener("scroll", updatePopoverPosition, true);
    };
  }, [open, updatePopoverPosition]);

  const resolvedApps = useMemo(
    () => apps ?? getRegisteredApps(features),
    [apps, features]
  );

  // Nível 1: Aplicativos Macro exibidos na grade padrão do botão de 9 pontos (oculta apps showInLauncher === false)
  const macroAppItems = useMemo<LauncherItem[]>(() => {
    const list: LauncherItem[] = resolvedApps
      .filter((app) => app.showInLauncher !== false)
      .map((app) => {
      const featureKeywords = app.features.flatMap((f) => [
        f.label,
        f.slug,
        f.id,
        ...(f.aliases || []),
      ]);
      return {
        id: `app:${app.id}`,
        kind: "app",
        appId: app.id,
        href: app.defaultPath,
        label: app.label,
        subtitle: app.subtitle,
        icon: app.icon,
        keywords: [
          app.label,
          app.subtitle,
          app.description,
          app.slug,
          app.id,
          ...(app.aliases || []),
          ...featureKeywords,
        ]
          .filter(Boolean)
          .map((k) => k.toLowerCase()),
        openInNewTab: app.id !== activeAppId,
      };
    });

    if (onOpenDocs) {
      list.push({
        id: "docs",
        kind: "docs",
        appId: "core",
        href: "/docs",
        label: "Documentação",
        subtitle: "OpenAPI 3.1",
        icon: IconBook,
        keywords: [
          "documentacao",
          "documentação",
          "docs",
          "openapi",
          "swagger",
          "manual",
          "api",
        ],
        openInNewTab: false,
        onClick: onOpenDocs,
      });
    }

    return list;
  }, [resolvedApps, onOpenDocs, activeAppId]);

  // Nível 2: Slices individuais pesquisáveis via Ctrl+K
  const sliceSearchItems = useMemo<LauncherItem[]>(() => {
    return features.map((f) => {
      const appMeta = getAppMetadata(f.appId);
      const subKeywords = f.subNav
        ? f.subNav.flatMap((g) => [
            g.label,
            ...g.items.flatMap((item) => [item.title, item.id, item.summary || ""]),
          ])
        : [];
      return {
        id: `slice:${f.id}`,
        kind: "slice",
        appId: f.appId,
        href: getFeatureBasePath(f),
        label: f.label,
        subtitle: appMeta.label,
        icon: f.icon,
        keywords: [
          f.label,
          f.slug,
          f.id,
          appMeta.label,
          ...(f.aliases || []),
          ...subKeywords,
        ]
          .filter(Boolean)
          .map((k) => k.toLowerCase()),
        openInNewTab: f.appId !== activeAppId,
      };
    });
  }, [features, activeAppId]);

  const isSearching = search.trim().length > 0;

  const displayedItems = useMemo<LauncherItem[]>(() => {
    const q = search.trim().toLowerCase();
    if (!q) {
      return macroAppItems;
    }
    const matchedApps = macroAppItems.filter((item) =>
      item.keywords.some((kw) => kw.includes(q))
    );
    const matchedSlices = sliceSearchItems.filter((item) =>
      item.keywords.some((kw) => kw.includes(q))
    );
    return [...matchedApps, ...matchedSlices];
  }, [macroAppItems, sliceSearchItems, search]);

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
      const target = e.target as Node;
      if (
        containerRef.current &&
        !containerRef.current.contains(target) &&
        popoverRef.current &&
        !popoverRef.current.contains(target)
      ) {
        setOpen(false);
      }
    };

    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, [open]);

  const handleSelectItem = (item: LauncherItem) => {
    setOpen(false);
    if (item.onClick) {
      item.onClick();
      return;
    }
    const parentApp = resolvedApps.find((a) => a.id === item.appId);
    const defaultAppHref = parentApp?.defaultPath || item.href;

    openOrFocusAppTab(item.appId, defaultAppHref, {
      currentAppId: activeAppId,
      navigateToSliceHref: item.kind === "slice" ? item.href : undefined,
      onSameTabNavigate: onNavigate,
    });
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
            : "text-muted-foreground hover:bg-muted hover:text-foreground",
          !open && triggerClassName
        )}
      >
        <IconGridDots size={18} stroke={1.8} />
      </button>

      {open &&
        typeof document !== "undefined" &&
        createPortal(
          <div
            ref={popoverRef}
            role="dialog"
            aria-label="Aplicativos do Sistema"
            style={{
              top: `${popoverCoords.top}px`,
              right: `${popoverCoords.right}px`,
            }}
            className="fixed z-[9999] m-0 w-[calc(100vw-16px)] max-w-[476px] sm:w-[476px] rounded-xl border border-border bg-card text-card-foreground shadow-2xl animate-in fade-in-0 zoom-in-95 duration-150 overflow-hidden"
          >
          {/* Cabeçalho + Caixa de Pesquisa (Ctrl+K) */}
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
                if (e.key === "Enter" && displayedItems.length > 0) {
                  e.preventDefault();
                  handleSelectItem(displayedItems[0]);
                }
              }}
              leftIcon={<IconSearch size={14} stroke={1.7} />}
              placeholder="Pesquisar aplicativo ou módulo..."
              aria-label="Pesquisar aplicativo"
            />
          </div>

          {/* Grade de 4 Colunas estilo Google Apps */}
          <div className="p-3 max-h-[420px] overflow-y-auto">
            {displayedItems.length > 0 ? (
              <div className="grid grid-cols-4 gap-1.5">
                {displayedItems.map((item) => {
                  const Icon = item.icon;
                  const isActive =
                    item.kind === "app"
                      ? activeAppId === item.appId
                      : activeFeatureId === item.id.replace("slice:", "");
                  const isOpenInOtherTab =
                    item.appId !== activeAppId && openAppTabs.has(item.appId);

                  return (
                    <a
                      key={item.id}
                      href={item.href}
                      onClick={(e) => {
                        if (!e.metaKey && !e.ctrlKey && !e.shiftKey && e.button === 0) {
                          e.preventDefault();
                          handleSelectItem(item);
                        } else {
                          setOpen(false);
                        }
                      }}
                      title={
                        isActive
                          ? `${item.label} (${item.subtitle}) — Ativo`
                          : isOpenInOtherTab
                            ? `${item.label} (${item.subtitle}) — Aba aberta (clique para alternar)`
                            : `${item.label} (${item.subtitle})`
                      }
                      className={cn(
                        "relative group flex flex-col items-center justify-start gap-1.5 rounded-lg p-2.5 text-center transition-all",
                        isActive
                          ? "bg-primary/10 ring-1 ring-primary/30"
                          : "hover:bg-muted/70"
                      )}
                    >
                      {isOpenInOtherTab && (
                        <span
                          title="Aba aberta"
                          className="absolute right-2 top-2 h-2 w-2 rounded-full bg-emerald-500 ring-2 ring-card"
                        />
                      )}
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
                      <div className="space-y-0.5 min-w-0 w-full">
                        <span
                          className={cn(
                            "block text-[11px] leading-tight line-clamp-1 transition-colors",
                            isActive
                              ? "font-semibold text-primary"
                              : "font-medium text-foreground group-hover:text-primary"
                          )}
                        >
                          {item.label}
                        </span>
                        <span className="block text-[9px] text-muted-foreground truncate">
                          {isSearching && item.kind === "slice"
                            ? `Módulo · ${item.subtitle}`
                            : item.subtitle}
                        </span>
                      </div>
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
        </div>,
        document.body
      )}
    </div>
  );
};
