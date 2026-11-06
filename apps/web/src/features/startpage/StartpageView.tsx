import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  IconArrowRight,
  IconBook,
  IconHome,
  IconRefresh,
  IconSearch,
  IconSettings,
  IconShieldCheck,
  IconSparkles,
  IconX,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { SliceSettingsDrawer } from "@/components/ui/slice-settings-drawer";
import { Switch } from "@/components/ui/switch";
import {
  openOrFocusAppTab,
  useOpenAppTabs,
  useRouter,
} from "@/core/router";
import { useAuth } from "@/features/auth/AuthContext";
import {
  getAppMetadata,
  getFeatureBasePath,
  getRegisteredApps,
  getRegisteredFeatures,
  type FeatureMetadata,
} from "@/features/registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { cn } from "@/lib/utils";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "startpage",
  appId: "home",
  slug: "inicio",
  aliases: ["startpage", "launchpad"],
  label: "Início",
  icon: IconHome,
  category: "core",
  order: 1,
  showInSidebar: true,
  customShellLayout: true,
};

export type HomeElementId =
  | "clock"
  | "date"
  | "greeting"
  | "search_bar"
  | "apps_grid";

export interface HomeElementConfigMeta {
  id: HomeElementId;
  label: string;
  description: string;
  defaultEnabled: boolean;
}

/**
 * Catálogo declarativo de elementos da Home (/app/home/inicio).
 * Qualquer novo elemento adicionado a esta lista passa a ter automaticamente
 * controle Liga/Desliga (<Switch />) no Menu Drawer de configuração da Home.
 */
export const HOME_ELEMENTS_CATALOG: HomeElementConfigMeta[] = [
  {
    id: "clock",
    label: "Relógio ao Vivo (HH:MM)",
    description: "Exibe o relógio digital em destaque no topo da Home.",
    defaultEnabled: true,
  },
  {
    id: "date",
    label: "Data por Extenso",
    description: "Exibe o dia da semana, dia, mês e ano abaixo do relógio.",
    defaultEnabled: true,
  },
  {
    id: "greeting",
    label: "Saudação por Turno",
    description: "Exibe Bom dia, Boa tarde ou Boa noite com o seu nome.",
    defaultEnabled: true,
  },
  {
    id: "search_bar",
    label: "Barra de Busca Central",
    description: "Caixa de pesquisa global de aplicativos, telas, cadastros e consulta à IA.",
    defaultEnabled: true,
  },
  {
    id: "apps_grid",
    label: "Botões de Aplicativos",
    description: "Exibe a grade de ícones de acesso rápido aos aplicativos do sistema.",
    defaultEnabled: true,
  },
];

const HOME_CONFIG_STORAGE_PREFIX = "softforge_home_elements_config_";

interface StartpageAppTile {
  id: string;
  appId: string;
  href: string;
  label: string;
  subtitle: string;
  description: string;
  icon: React.ComponentType<any>;
  keywords: string[];
  openInNewTab: boolean;
}

interface StartpageScreenMatch {
  id: string;
  appId: string;
  appLabel: string;
  href: string;
  label: string;
  subtitle: string;
  icon: React.ComponentType<any>;
  keywords: string[];
}

export const StartpageView: React.FC = () => {
  const { user } = useAuth();
  const { activeWorkspace } = useWorkspaces();
  const { navigate } = useRouter();
  const openAppTabs = useOpenAppTabs(true);

  const [search, setSearch] = useState("");
  const [selectedIndex, setSelectedIndex] = useState(0);
  const [disabledSlices, setDisabledSlices] = useState<Set<string>>(new Set());
  const [now, setNow] = useState<Date>(() => new Date());
  const [isHomeDrawerOpen, setIsHomeDrawerOpen] = useState(false);
  const [isRbacDrawerOpen, setIsRbacDrawerOpen] = useState(false);
  const [elementsVisibility, setElementsVisibility] = useState<Record<string, boolean>>({});
  const searchInputRef = useRef<HTMLInputElement>(null);

  const storageKey = `${HOME_CONFIG_STORAGE_PREFIX}${activeWorkspace?.id || "default"}_${user?.id || "anon"}`;

  // Carrega preferências dos elementos da Home do localStorage e sincroniza com custom_params da fatia
  useEffect(() => {
    if (typeof window === "undefined") return;
    try {
      const raw = window.localStorage.getItem(storageKey);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (parsed && typeof parsed === "object") {
          setElementsVisibility(parsed);
        }
      } else {
        setElementsVisibility({});
      }
    } catch {
      setElementsVisibility({});
    }
  }, [storageKey]);

  const isElementEnabled = useCallback(
    (key: string, defaultEnabled = true): boolean => {
      if (Object.prototype.hasOwnProperty.call(elementsVisibility, key)) {
        return Boolean(elementsVisibility[key]);
      }
      return defaultEnabled;
    },
    [elementsVisibility]
  );

  const handleToggleElement = useCallback(
    (key: string, nextValue: boolean) => {
      setElementsVisibility((prev) => {
        const next = { ...prev, [key]: nextValue };
        if (typeof window !== "undefined") {
          try {
            window.localStorage.setItem(storageKey, JSON.stringify(next));
          } catch {
            // ignore
          }
        }
        return next;
      });
    },
    [storageKey]
  );

  const handleResetHomeElements = useCallback(() => {
    setElementsVisibility({});
    if (typeof window !== "undefined") {
      try {
        window.localStorage.removeItem(storageKey);
      } catch {
        // ignore
      }
    }
  }, [storageKey]);

  useEffect(() => {
    const timer = window.setInterval(() => {
      setNow(new Date());
    }, 1000);
    return () => window.clearInterval(timer);
  }, []);

  const registeredFeatures = useMemo(() => getRegisteredFeatures(), []);

  const fetchSliceConfigs = useCallback(async () => {
    if (!activeWorkspace) {
      setDisabledSlices(new Set());
      return;
    }
    try {
      const res = await AXIOS_INSTANCE.get<Array<{ slice_id: string; is_enabled: boolean }>>(
        `/api/v1/workspaces/${activeWorkspace.id}/slices`
      );
      if (Array.isArray(res.data)) {
        setDisabledSlices(
          new Set<string>(
            res.data.filter((s) => s.is_enabled === false).map((s) => s.slice_id)
          )
        );
      }
    } catch {
      // Fallback silencioso
    }
  }, [activeWorkspace]);

  useEffect(() => {
    fetchSliceConfigs();
  }, [fetchSliceConfigs]);

  const accessibleFeatures = useMemo(
    () =>
      registeredFeatures.filter((f) => {
        if (activeWorkspace?.role !== "owner" && disabledSlices.has(f.id)) {
          return false;
        }
        return true;
      }),
    [registeredFeatures, activeWorkspace?.role, disabledSlices]
  );

  const registeredApps = useMemo(
    () => getRegisteredApps(accessibleFeatures),
    [accessibleFeatures]
  );

  const appTiles = useMemo<StartpageAppTile[]>(() => {
    const tiles: StartpageAppTile[] = registeredApps
      .filter((app) => app.id !== "home")
      .map((app) => {
        const featureKeywords = app.features.flatMap((f) => [
          f.label,
          f.slug,
          f.id,
          ...(f.aliases || []),
        ]);

        return {
          id: `app:${app.id}`,
          appId: app.id,
          href: app.defaultPath,
          label: app.label,
          subtitle: app.subtitle,
          description: app.description,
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
          openInNewTab: app.id !== "home",
        };
      });

    tiles.push({
      id: "docs",
      appId: "home",
      href: "/docs",
      label: "Documentação",
      subtitle: "OpenAPI 3.1",
      description: "Referência interativa de contratos REST e Schemas da API",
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
    });

    return tiles;
  }, [registeredApps]);

  const screenCatalog = useMemo<StartpageScreenMatch[]>(() => {
    const items: StartpageScreenMatch[] = [];

    for (const f of accessibleFeatures) {
      if (f.id === "startpage") continue;
      const appMeta = getAppMetadata(f.appId);
      const baseHref = getFeatureBasePath(f);

      items.push({
        id: `slice:${f.id}`,
        appId: f.appId,
        appLabel: appMeta.label,
        href: baseHref,
        label: f.label,
        subtitle: `${appMeta.label} · ${baseHref}`,
        icon: f.icon,
        keywords: [
          f.label,
          f.slug,
          f.id,
          appMeta.label,
          appMeta.subtitle,
          ...(f.aliases || []),
        ]
          .filter(Boolean)
          .map((k) => k.toLowerCase()),
      });

      if (f.subNav) {
        for (const group of f.subNav) {
          for (const sub of group.items) {
            const subHref = getFeatureBasePath(f, sub.id);
            items.push({
              id: `sub:${f.id}:${sub.id}`,
              appId: f.appId,
              appLabel: appMeta.label,
              href: subHref,
              label: `${sub.title} (${f.label})`,
              subtitle: sub.summary
                ? `${appMeta.label} · ${sub.summary}`
                : `${appMeta.label} · ${group.label}`,
              icon: sub.icon || f.icon,
              keywords: [
                sub.title,
                sub.id,
                sub.summary || "",
                group.label,
                f.label,
                appMeta.label,
              ]
                .filter(Boolean)
                .map((k) => k.toLowerCase()),
            });
          }
        }
      }
    }

    return items;
  }, [accessibleFeatures]);

  const normalizedQuery = search.trim().toLowerCase();

  const visibleAppTiles = useMemo(
    () => appTiles.filter((tile) => isElementEnabled(`tile:${tile.id}`, true)),
    [appTiles, isElementEnabled]
  );

  const filteredApps = useMemo(() => {
    if (!normalizedQuery) return visibleAppTiles;
    return visibleAppTiles.filter((tile) =>
      tile.keywords.some((kw) => kw.includes(normalizedQuery))
    );
  }, [visibleAppTiles, normalizedQuery]);

  const matchingScreens = useMemo(() => {
    if (!normalizedQuery) return [];
    return screenCatalog
      .filter((item) => item.keywords.some((kw) => kw.includes(normalizedQuery)))
      .slice(0, 8);
  }, [screenCatalog, normalizedQuery]);

  useEffect(() => {
    setSelectedIndex(0);
  }, [normalizedQuery]);

  // Atalho "/" para focar na busca da Startpage quando não estiver digitando em outro campo
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const isInputFocused =
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.isContentEditable);

      if (e.key === "/" && !isInputFocused && !e.metaKey && !e.ctrlKey) {
        e.preventDefault();
        searchInputRef.current?.focus();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, []);

  const handleOpenApp = (tile: StartpageAppTile) => {
    if (tile.id === "docs") {
      navigate("/docs");
      return;
    }
    const parentApp = registeredApps.find((a) => a.id === tile.appId);
    const defaultAppHref = parentApp?.defaultPath || tile.href;

    openOrFocusAppTab(tile.appId, defaultAppHref, {
      currentAppId: "home",
      navigateToSliceHref: tile.appId === "home" ? tile.href : undefined,
      onSameTabNavigate: navigate,
    });
  };

  const handleOpenScreen = (screen: StartpageScreenMatch) => {
    const parentApp = registeredApps.find((a) => a.id === screen.appId);
    const defaultAppHref = parentApp?.defaultPath || screen.href;

    openOrFocusAppTab(screen.appId, defaultAppHref, {
      currentAppId: "home",
      navigateToSliceHref: screen.href,
      onSameTabNavigate: navigate,
    });
  };

  const handleAskAssistant = () => {
    const q = search.trim();
    if (!q) {
      navigate("/app/home/assistente");
      return;
    }
    navigate(`/app/home/assistente?q=${encodeURIComponent(q)}`);
  };

  const firstName = useMemo(() => {
    if (!user?.full_name) return "Operador";
    return user.full_name.trim().split(/\s+/)[0];
  }, [user?.full_name]);

  const formattedTime = useMemo(
    () =>
      now.toLocaleTimeString("pt-BR", {
        hour: "2-digit",
        minute: "2-digit",
      }),
    [now]
  );

  const formattedDate = useMemo(() => {
    const raw = now.toLocaleDateString("pt-BR", {
      weekday: "long",
      day: "numeric",
      month: "long",
      year: "numeric",
    });
    return raw.charAt(0).toUpperCase() + raw.slice(1);
  }, [now]);

  const periodGreeting = useMemo(() => {
    const h = now.getHours();
    if (h >= 5 && h < 12) return "Bom dia";
    if (h >= 12 && h < 18) return "Boa tarde";
    return "Boa noite";
  }, [now]);

  const showClock = isElementEnabled("clock", true);
  const showDate = isElementEnabled("date", true);
  const showGreeting = isElementEnabled("greeting", true);
  const showSearchBar = isElementEnabled("search_bar", true);
  const showAppsGrid = isElementEnabled("apps_grid", true);
  const hasAnyHeaderElement = showClock || showDate || showGreeting;
  const hasAnyVisibleElement = hasAnyHeaderElement || showSearchBar || showAppsGrid;

  return (
    <div className="relative flex-1 flex flex-col items-center justify-center min-h-[calc(100vh-var(--sf-shell-top-offset,56px))] px-6 py-12 bg-background overflow-y-auto">
      {/* Botão de Engrenagem no canto superior direito para abrir o Menu Drawer da Home */}
      <div className="absolute top-4 right-6 z-10 flex items-center gap-2">
        <button
          type="button"
          onClick={() => setIsHomeDrawerOpen(true)}
          title="Configurar elementos da Home"
          aria-label="Configurar elementos da Home"
          className="inline-flex h-8 w-8 items-center justify-center rounded-md border border-border bg-card text-muted-foreground hover:text-primary hover:border-primary/40 transition-colors shadow-2xs"
        >
          <IconSettings size={16} stroke={1.8} />
        </button>
      </div>

      <div className="w-full max-w-4xl mx-auto flex flex-col items-center space-y-10">
        {/* Relógio, Data por Extenso e Saudação Curta */}
        {hasAnyHeaderElement && (
          <div className="text-center space-y-1.5">
            {showClock && (
              <div className="text-5xl sm:text-6xl font-bold tracking-tight tabular-nums text-foreground leading-none">
                {formattedTime}
              </div>
            )}
            {showDate && (
              <p className="text-sm font-medium text-muted-foreground">
                {formattedDate}
              </p>
            )}
            {showGreeting && (
              <h1 className="text-lg sm:text-xl font-semibold tracking-tight text-foreground pt-1">
                {periodGreeting}, {firstName}
              </h1>
            )}
          </div>
        )}

        {/* Caixa de Busca Grande no Centro da Tela */}
        {showSearchBar && (
        <div className="w-full max-w-2xl space-y-3">
          <div className="relative flex items-center">
            <IconSearch
              size={20}
              stroke={1.8}
              className="pointer-events-none absolute left-4 text-muted-foreground"
            />
            <input
              ref={searchInputRef}
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "ArrowDown" && matchingScreens.length > 0) {
                  e.preventDefault();
                  setSelectedIndex((prev) => (prev + 1) % matchingScreens.length);
                } else if (e.key === "ArrowUp" && matchingScreens.length > 0) {
                  e.preventDefault();
                  setSelectedIndex((prev) =>
                    prev - 1 < 0 ? matchingScreens.length - 1 : prev - 1
                  );
                } else if (e.key === "Enter") {
                  e.preventDefault();
                  if (matchingScreens[selectedIndex]) {
                    handleOpenScreen(matchingScreens[selectedIndex]);
                  } else if (filteredApps[0]) {
                    handleOpenApp(filteredApps[0]);
                  } else if (search.trim()) {
                    handleAskAssistant();
                  }
                } else if (e.key === "Escape" && search) {
                  setSearch("");
                }
              }}
              placeholder="Pesquisar aplicativos, telas, cadastros ou comandos..."
              aria-label="Pesquisar no sistema"
              className="h-14 w-full rounded-xl border border-border bg-card pl-12 pr-24 text-base text-foreground shadow-sm transition-all placeholder:text-muted-foreground focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/20"
            />
            <div className="absolute right-3 flex items-center gap-1.5">
              {search ? (
                <button
                  type="button"
                  onClick={() => {
                    setSearch("");
                    searchInputRef.current?.focus();
                  }}
                  title="Limpar busca (Esc)"
                  aria-label="Limpar busca"
                  className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-muted-foreground hover:bg-muted hover:text-foreground transition-colors"
                >
                  <IconX size={16} stroke={1.8} />
                </button>
              ) : (
                <kbd
                  title="Pressione / para focar na busca"
                  className="hidden sm:inline-flex items-center px-2 py-1 rounded border border-border bg-muted/40 text-[11px] font-mono text-muted-foreground"
                >
                  /
                </kbd>
              )}
            </div>
          </div>

          {/* Sugestões Rápidas de Telas / Cadastros e Ação para o Assistente IA */}
          {normalizedQuery.length > 0 && (
            <div className="rounded-xl border border-border bg-card shadow-md overflow-hidden divide-y divide-border">
              {matchingScreens.length > 0 && (
                <div className="p-2 space-y-1">
                  <div className="px-2.5 py-1 text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                    Telas e Módulos Encontrados ({matchingScreens.length})
                  </div>
                  {matchingScreens.map((screen, idx) => {
                    const ScreenIcon = screen.icon;
                    const isSelected = idx === selectedIndex;
                    const isOpenInOtherTab =
                      screen.appId !== "home" && openAppTabs.has(screen.appId);

                    return (
                      <button
                        key={screen.id}
                        type="button"
                        onClick={() => handleOpenScreen(screen)}
                        onMouseEnter={() => setSelectedIndex(idx)}
                        className={cn(
                          "w-full flex items-center justify-between gap-3 px-3 py-2.5 rounded-lg text-left transition-colors",
                          isSelected
                            ? "bg-primary/10 text-foreground"
                            : "hover:bg-muted/60 text-foreground"
                        )}
                      >
                        <div className="flex items-center gap-3 min-w-0">
                          <div
                            className={cn(
                              "flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border transition-colors",
                              isSelected
                                ? "border-primary/30 bg-primary text-primary-foreground"
                                : "border-border bg-muted/40 text-muted-foreground"
                            )}
                          >
                            <ScreenIcon size={18} stroke={1.8} />
                          </div>
                          <div className="min-w-0">
                            <div className="text-sm font-medium truncate">
                              {screen.label}
                            </div>
                            <div className="text-xs text-muted-foreground truncate">
                              {screen.subtitle}
                            </div>
                          </div>
                        </div>
                        <div className="flex items-center gap-2 shrink-0 text-xs text-muted-foreground">
                          {isOpenInOtherTab && (
                            <span className="text-[11px] font-medium text-emerald-600 dark:text-emerald-400">
                              Aba aberta
                            </span>
                          )}
                          <IconArrowRight size={15} stroke={1.8} />
                        </div>
                      </button>
                    );
                  })}
                </div>
              )}

              {/* Atalho direto para perguntar ao Assistente IA */}
              <div className="p-2 bg-muted/20">
                <button
                  type="button"
                  onClick={handleAskAssistant}
                  className="w-full flex items-center justify-between gap-3 px-3 py-2.5 rounded-lg text-left hover:bg-primary/10 transition-colors group"
                >
                  <div className="flex items-center gap-3 min-w-0">
                    <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-primary/15 text-primary group-hover:bg-primary group-hover:text-primary-foreground transition-colors">
                      <IconSparkles size={18} stroke={1.8} />
                    </div>
                    <div className="min-w-0">
                      <div className="text-sm font-medium text-foreground truncate">
                        Perguntar ao Assistente IA: &ldquo;{search.trim()}&rdquo;
                      </div>
                      <div className="text-xs text-muted-foreground truncate">
                        Abrir o Assistente IA com esta consulta preenchida
                      </div>
                    </div>
                  </div>
                  <IconArrowRight
                    size={16}
                    stroke={1.8}
                    className="text-muted-foreground group-hover:text-primary shrink-0"
                  />
                </button>
              </div>
            </div>
          )}
        </div>
        )}

        {/* Grade de Ícones dos Aplicativos do Sistema */}
        {showAppsGrid && (
        <div className="w-full">
          {filteredApps.length > 0 ? (
            <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-3.5">
              {filteredApps.map((tile) => {
                const AppIcon = tile.icon;
                const isOpenInOtherTab =
                  tile.appId !== "home" && openAppTabs.has(tile.appId);

                return (
                  <a
                    key={tile.id}
                    href={tile.href}
                    onClick={(e) => {
                      if (!e.metaKey && !e.ctrlKey && !e.shiftKey && e.button === 0) {
                        e.preventDefault();
                        handleOpenApp(tile);
                      }
                    }}
                    className={cn(
                      "group relative flex flex-col items-center text-center p-5 rounded-xl border bg-card transition-all select-none",
                      isOpenInOtherTab
                        ? "border-emerald-500/35 hover:border-emerald-500/60 hover:shadow-md"
                        : "border-border hover:border-primary/40 hover:shadow-md"
                    )}
                  >
                    {isOpenInOtherTab && (
                      <span
                        title="Aba aberta na barra superior — clique para alternar"
                        className="absolute top-3 right-3 inline-flex items-center gap-1 text-[10px] font-medium text-emerald-600 dark:text-emerald-400"
                      >
                        <span className="h-2 w-2 rounded-full bg-emerald-500 animate-pulse" />
                        Aberta
                      </span>
                    )}

                    <div
                      className={cn(
                        "flex h-14 w-14 items-center justify-center rounded-2xl mb-3 transition-colors",
                        isOpenInOtherTab
                          ? "bg-emerald-500/12 text-emerald-600 dark:text-emerald-400 group-hover:bg-emerald-600 group-hover:text-white"
                          : "bg-primary/10 text-primary group-hover:bg-primary group-hover:text-primary-foreground"
                      )}
                    >
                      <AppIcon size={28} stroke={1.75} />
                    </div>

                    <span className="text-sm font-semibold tracking-tight text-foreground group-hover:text-primary transition-colors">
                      {tile.label}
                    </span>
                    <span className="text-xs text-muted-foreground mt-0.5 line-clamp-1">
                      {tile.subtitle}
                    </span>
                  </a>
                );
              })}
            </div>
          ) : (
            <div className="rounded-xl border border-dashed border-border bg-card/50 p-8 text-center space-y-2">
              <p className="text-sm font-medium text-foreground">
                {normalizedQuery
                  ? `Nenhum aplicativo encontrado para "${search}"`
                  : "Todos os botões de aplicativos estão ocultos"}
              </p>
              <p className="text-xs text-muted-foreground">
                {normalizedQuery
                  ? "Pressione Enter para consultar o Assistente IA ou limpe o filtro de pesquisa."
                  : "Ative os aplicativos desejados no menu de engrenagem no canto superior direito."}
              </p>
            </div>
          )}
        </div>
        )}

        {!hasAnyVisibleElement && (
          <div className="rounded-xl border border-dashed border-border bg-card/40 p-8 text-center space-y-3 max-w-md">
            <p className="text-sm font-medium text-foreground">
              Todos os elementos da Home estão desativados
            </p>
            <p className="text-xs text-muted-foreground">
              Use o botão de engrenagem no canto superior direito para reativar os elementos desejados.
            </p>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setIsHomeDrawerOpen(true)}
              className="h-8 text-xs gap-1.5"
            >
              <IconSettings size={14} />
              <span>Configurar Home</span>
            </Button>
          </div>
        )}
      </div>

      {/* ZONA 5: Menu Drawer Lateral Direito de Configuração da Home */}
      {isHomeDrawerOpen && (
        <div className="fixed inset-0 m-0 z-50 flex justify-end bg-black/50 backdrop-blur-[1px] animate-in fade-in duration-150">
          <div
            className="flex-1"
            onClick={() => setIsHomeDrawerOpen(false)}
            aria-hidden="true"
          />
          <aside
            role="dialog"
            aria-modal="true"
            aria-label="Configurações da Home"
            className="relative w-full max-w-md bg-card text-card-foreground border-l border-border shadow-2xl flex flex-col h-full animate-in slide-in-from-right duration-200"
          >
            {/* Cabeçalho do Drawer */}
            <div className="px-5 py-4 border-b border-border flex items-center justify-between gap-3 bg-muted/20">
              <div className="flex items-center gap-2.5 min-w-0">
                <div className="h-8 w-8 rounded-lg bg-primary/10 text-primary flex items-center justify-center shrink-0">
                  <IconSettings size={18} stroke={2} />
                </div>
                <div className="min-w-0">
                  <h2 className="text-sm font-bold tracking-tight truncate">
                    Configurações da Home
                  </h2>
                  <p className="text-[11px] text-muted-foreground truncate">
                    Personalize os elementos visíveis em /app/home/inicio
                  </p>
                </div>
              </div>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setIsHomeDrawerOpen(false)}
                className="h-8 w-8 p-0 text-muted-foreground hover:text-foreground"
                title="Fechar configurações (Esc)"
              >
                <IconX size={16} />
              </Button>
            </div>

            {/* Corpo do Drawer */}
            <div className="flex-1 overflow-y-auto p-5 space-y-6">
              {/* Seção 1: Liga / Desliga dos Elementos Principais da Home */}
              <div className="space-y-3">
                <div>
                  <h3 className="text-xs font-bold uppercase tracking-wider text-foreground">
                    1. Elementos da Startpage
                  </h3>
                  <p className="text-[11px] text-muted-foreground mt-0.5">
                    Ligue ou desligue cada componente exibido na tela inicial. Novos widgets adicionados à Home aparecem automaticamente nesta lista.
                  </p>
                </div>

                <div className="rounded-lg border border-border bg-muted/15 divide-y divide-border">
                  {HOME_ELEMENTS_CATALOG.map((elem) => {
                    const checked = isElementEnabled(elem.id, elem.defaultEnabled);
                    return (
                      <div
                        key={elem.id}
                        className="p-3.5 flex items-start justify-between gap-3"
                      >
                        <div className="space-y-0.5 min-w-0">
                          <div className="text-xs font-semibold text-foreground">
                            {elem.label}
                          </div>
                          <div className="text-[11px] text-muted-foreground leading-relaxed">
                            {elem.description}
                          </div>
                        </div>
                        <Switch
                          checked={checked}
                          onCheckedChange={(next) => handleToggleElement(elem.id, next)}
                        />
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* Seção 2: Liga / Desliga Individual de cada Botão de Aplicativo na Grade */}
              {showAppsGrid && (
                <div className="space-y-3">
                  <div>
                    <h3 className="text-xs font-bold uppercase tracking-wider text-foreground">
                      2. Aplicativos Visíveis na Grade
                    </h3>
                    <p className="text-[11px] text-muted-foreground mt-0.5">
                      Escolha quais botões de aplicativos devem aparecer nos atalhos da Home.
                    </p>
                  </div>

                  <div className="rounded-lg border border-border bg-muted/15 divide-y divide-border">
                    {appTiles.map((tile) => {
                      const TileIcon = tile.icon;
                      const tileKey = `tile:${tile.id}`;
                      const checked = isElementEnabled(tileKey, true);
                      return (
                        <div
                          key={tile.id}
                          className="p-3 flex items-center justify-between gap-3"
                        >
                          <div className="flex items-center gap-2.5 min-w-0">
                            <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-primary/10 text-primary">
                              <TileIcon size={15} stroke={1.8} />
                            </div>
                            <div className="min-w-0">
                              <div className="text-xs font-medium text-foreground truncate">
                                {tile.label}
                              </div>
                              <div className="text-[10px] text-muted-foreground truncate">
                                {tile.subtitle}
                              </div>
                            </div>
                          </div>
                          <Switch
                            checked={checked}
                            onCheckedChange={(next) => handleToggleElement(tileKey, next)}
                          />
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* Seção 3: Permissões e Governança RBAC da Fatia (Exclusivo Owner) */}
              {activeWorkspace?.role === "owner" && (
                <div className="space-y-2.5 pt-2 border-t border-border">
                  <div className="flex items-center justify-between gap-2">
                    <div>
                      <h3 className="text-xs font-bold uppercase tracking-wider text-foreground">
                        3. Governança & Permissões RBAC
                      </h3>
                      <p className="text-[11px] text-muted-foreground">
                        Configurações avançadas do módulo para o Workspace.
                      </p>
                    </div>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => {
                        setIsHomeDrawerOpen(false);
                        setIsRbacDrawerOpen(true);
                      }}
                      className="h-8 text-xs gap-1.5 shrink-0"
                    >
                      <IconShieldCheck size={14} />
                      <span>Permissões RBAC</span>
                    </Button>
                  </div>
                </div>
              )}
            </div>

            {/* Rodapé do Drawer */}
            <div className="p-4 border-t border-border bg-muted/20 flex items-center justify-between gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={handleResetHomeElements}
                className="h-8 text-xs gap-1.5"
              >
                <IconRefresh size={14} />
                <span>Restaurar Padrão</span>
              </Button>
              <Button
                type="button"
                size="sm"
                onClick={() => setIsHomeDrawerOpen(false)}
                className="h-8 text-xs"
              >
                Concluir
              </Button>
            </div>
          </aside>
        </div>
      )}

      {/* Drawer RBAC da Fatia (Owner) */}
      {activeWorkspace?.role === "owner" && (
        <SliceSettingsDrawer
          isOpen={isRbacDrawerOpen}
          onClose={() => setIsRbacDrawerOpen(false)}
          sliceId="startpage"
          sliceLabel="Início (Home)"
          sliceSlug="app/home/inicio"
        />
      )}
    </div>
  );
};

export default StartpageView;
