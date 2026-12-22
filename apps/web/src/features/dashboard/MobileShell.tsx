import React, { createContext, useContext, useMemo, useState } from "react";
import { IconApps, IconDeviceDesktop, IconMenu2, IconMoon, IconSun } from "@tabler/icons-react";
import { useOptionalShellDrawerTrigger } from "@/components/ui/shell-drawer-context";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import { Button } from "@/components/ui/button";
import { useTheme } from "@/core/theme";
import { useColorMode } from "@/core/theme/colorMode";
import {
  type AppMetadata,
  type RegisteredApp,
  type RegisteredFeature,
  getFeatureBasePath,
  getMobileNavFeaturesForApp,
} from "@/features/registry";
import { MobileHomeScreen } from "./MobileHomeScreen";

export interface MobileViewportContextValue {
  isMobileFullscreen: boolean;
  setMobileFullscreen: (active: boolean) => void;
}

export const MobileViewportContext = createContext<MobileViewportContextValue>({
  isMobileFullscreen: false,
  setMobileFullscreen: () => {},
});

export function useMobileViewport(): MobileViewportContextValue {
  return useContext(MobileViewportContext);
}

export const AGENT_CLI_FEATURE_IDS = new Set<string>([
  "terminal_agy",
  "terminal_claude",
  "terminal_codex",
  "terminal_opencode",
  "terminal_hermes",
]);

export interface MobileShellProps {
  activeAppId: string;
  activeAppMeta: AppMetadata;
  activeFeature?: RegisteredFeature;
  registeredApps: RegisteredApp[];
  accessibleFeatures: RegisteredFeature[];
  navigate: (to: string, opts?: { replace?: boolean }) => void;
  children: React.ReactNode;
}

export const MobileShell: React.FC<MobileShellProps> = ({
  activeAppId,
  activeAppMeta,
  activeFeature,
  registeredApps,
  accessibleFeatures,
  navigate,
  children,
}) => {
  const [isMobileFullscreen, setMobileFullscreen] = useState(false);
  const shellDrawer = useOptionalShellDrawerTrigger();
  const { activeTheme } = useTheme();
  const { isDark, toggleLightDark } = useColorMode(activeTheme?.custom_primary_color);

  const mobileNavFeatures = useMemo(
    () => getMobileNavFeaturesForApp(activeAppId, accessibleFeatures),
    [activeAppId, accessibleFeatures]
  );

  const contextValue = useMemo(
    () => ({ isMobileFullscreen, setMobileFullscreen }),
    [isMobileFullscreen]
  );

  const isHomeRoute = activeAppId === "home";
  const isRouteMobileReady =
    isHomeRoute || (Boolean(activeAppMeta.mobileReady) && Boolean(activeFeature?.mobileReady));

  if (isHomeRoute) {
    return (
      <MobileViewportContext.Provider value={contextValue}>
        <MobileHomeScreen
          registeredApps={registeredApps}
          onNavigate={(to) => navigate(to)}
        />
      </MobileViewportContext.Provider>
    );
  }

  if (!isRouteMobileReady) {
    return (
      <MobileViewportContext.Provider value={contextValue}>
        <div
          data-testid="mobile-desktop-only-guard"
          className="min-h-dvh flex flex-col items-center justify-center bg-background px-6 py-10 pt-safe pb-safe text-center space-y-4"
        >
          <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-muted text-muted-foreground">
            <IconDeviceDesktop size={28} stroke={1.6} />
          </div>
          <div className="space-y-1 max-w-sm">
            <h1 className="text-base font-bold text-foreground">
              Disponível na versão Desktop
            </h1>
            <p className="text-xs text-muted-foreground leading-relaxed">
              O módulo{" "}
              <strong className="text-foreground">
                {activeFeature?.label || activeAppMeta.label}
              </strong>{" "}
              ainda não possui visão otimizada para celular.
            </p>
          </div>
          <Button
            type="button"
            size="sm"
            onClick={() => navigate("/home")}
            className="min-h-[44px] px-4 text-xs"
          >
            Voltar para Início
          </Button>
        </div>
      </MobileViewportContext.Provider>
    );
  }

  return (
    <MobileViewportContext.Provider value={contextValue}>
      <div
        data-testid="mobile-shell"
        className="h-dvh flex flex-col bg-background text-foreground overflow-hidden"
      >
        {!isMobileFullscreen && (
          <header
            data-testid="mobile-shell-header"
            className="pt-safe border-b border-border bg-card shrink-0"
          >
            <div className="min-h-14 px-3 flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 min-w-0">
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => navigate("/home")}
                  aria-label="Início"
                  title="Voltar para aplicativos"
                  className="h-10 w-10 p-0 shrink-0"
                >
                  <IconApps size={20} stroke={1.8} />
                </Button>
                <span className="text-sm font-bold text-foreground truncate">
                  {activeFeature?.mobileNav?.label || activeFeature?.label || activeAppMeta.label}
                </span>
              </div>

              <div className="flex items-center gap-1 shrink-0">
                {shellDrawer?.showDrawerButton && (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    data-testid="mobile-drawer-trigger"
                    onClick={shellDrawer.onToggleDrawer}
                    aria-expanded={shellDrawer.isDrawerOpen}
                    aria-label={shellDrawer.ariaLabel || "Abrir painel de configurações"}
                    title={shellDrawer.title || "Abrir painel de configurações"}
                    className={`h-10 w-10 p-0 shrink-0 ${
                      shellDrawer.isDrawerOpen ? "text-primary bg-primary/10" : ""
                    }`}
                  >
                    <IconMenu2 size={18} stroke={1.8} />
                  </Button>
                )}
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={toggleLightDark}
                  aria-label={isDark ? "Alternar para modo claro" : "Alternar para modo escuro"}
                  className="h-10 w-10 p-0 shrink-0"
                >
                  {isDark ? <IconSun size={18} /> : <IconMoon size={18} />}
                </Button>
              </div>
            </div>
          </header>
        )}

        <main
          className={
            activeFeature?.customShellLayout
              ? "flex-1 min-h-0 flex flex-col overflow-hidden"
              : "flex-1 min-h-0 overflow-y-auto px-4 py-3 pb-safe"
          }
        >
          <ErrorBoundary key={activeFeature?.id || "mobile"} fallbackTitle="Falha ao carregar visão">
            {children}
          </ErrorBoundary>
        </main>

        {!isMobileFullscreen && mobileNavFeatures.length > 0 && (
          <nav
            aria-label="Navegação mobile"
            data-testid="mobile-bottom-nav"
            className="pb-safe border-t border-border bg-card shrink-0"
          >
            <div
              className="grid"
              style={{
                gridTemplateColumns: `repeat(${mobileNavFeatures.length}, minmax(0, 1fr))`,
              }}
            >
              {mobileNavFeatures.map((feat) => {
                const Icon = feat.icon;
                const isActive =
                  activeFeature?.id === feat.id ||
                  (feat.id === "terminal_agy" &&
                    Boolean(activeFeature?.id && AGENT_CLI_FEATURE_IDS.has(activeFeature.id)));
                const label = feat.mobileNav?.label || feat.label;
                return (
                  <button
                    key={feat.id}
                    type="button"
                    onClick={() => navigate(getFeatureBasePath(feat))}
                    aria-current={isActive ? "page" : undefined}
                    className={`flex flex-col items-center justify-center gap-0.5 py-2 min-h-[56px] text-[11px] transition-colors ${
                      isActive
                        ? "text-primary font-semibold"
                        : "text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    <Icon size={20} stroke={isActive ? 2.1 : 1.7} />
                    <span className="truncate max-w-full px-1">{label}</span>
                  </button>
                );
              })}
            </div>
          </nav>
        )}
      </div>
    </MobileViewportContext.Provider>
  );
};
