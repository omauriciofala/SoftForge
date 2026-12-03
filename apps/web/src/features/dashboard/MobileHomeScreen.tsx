import React from "react";
import { IconBolt, IconLogout, IconMoon, IconSun, IconUser } from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { useTheme } from "@/core/theme";
import { useColorMode } from "@/core/theme/colorMode";
import { useAuth } from "@/features/auth/AuthContext";
import {
  getMobileAppDefaultPath,
  getMobileReadyApps,
  type RegisteredApp,
} from "@/features/registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";

export interface MobileHomeScreenProps {
  registeredApps: RegisteredApp[];
  onNavigate: (to: string) => void;
}

export const MobileHomeScreen: React.FC<MobileHomeScreenProps> = ({
  registeredApps,
  onNavigate,
}) => {
  const { user, logout } = useAuth();
  const { workspaces, activeWorkspace, setActiveWorkspace } = useWorkspaces();
  const { activeTheme } = useTheme();
  const { isDark, toggleLightDark } = useColorMode(activeTheme?.custom_primary_color);

  const mobileApps = getMobileReadyApps(registeredApps);

  return (
    <div data-testid="mobile-home-view" className="min-h-dvh flex flex-col bg-background">
      {/* Cabeçalho enxuto com Workspace Switcher, Tema, Perfil e Sair */}
      <header
        data-testid="mobile-home-header"
        className="pt-safe border-b border-border bg-card shrink-0"
      >
        <div className="px-4 py-2 space-y-2.5">
          <div className="min-h-14 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2.5 min-w-0">
            {activeTheme?.custom_logo_url ? (
              <div className="h-9 w-9 rounded-lg border border-border bg-background p-1 flex items-center justify-center shrink-0">
                <img
                  src={activeTheme.custom_logo_url}
                  alt={activeWorkspace?.name || "Workspace"}
                  className="h-full w-full object-contain"
                />
              </div>
            ) : (
              <div className="h-9 w-9 rounded-lg bg-primary text-primary-foreground flex items-center justify-center shrink-0">
                <IconBolt size={18} stroke={2.1} />
              </div>
            )}
            <div className="min-w-0">
              <div className="text-sm font-bold text-foreground truncate">
                {activeWorkspace?.name || "SoftForge"}
              </div>
              <div className="text-[11px] text-muted-foreground truncate">
                {user?.full_name || user?.email || "Operador"}
              </div>
            </div>
          </div>

          <div className="flex items-center gap-1 shrink-0">
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={toggleLightDark}
              aria-label={isDark ? "Alternar para modo claro" : "Alternar para modo escuro"}
              className="h-10 w-10 p-0"
            >
              {isDark ? <IconSun size={18} /> : <IconMoon size={18} />}
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => onNavigate("/conta/perfil")}
              aria-label="Minha Conta e Perfil"
              className="h-10 w-10 p-0"
            >
              <IconUser size={18} />
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => logout()}
              aria-label="Sair"
              className="h-10 w-10 p-0 text-muted-foreground hover:text-destructive"
            >
              <IconLogout size={18} />
            </Button>
          </div>
        </div>

        {workspaces.length > 1 && activeWorkspace ? (
          <div className="w-full">
            <SearchableSelect
              value={activeWorkspace.id}
              onChange={(wsId) => {
                const target = workspaces.find((w) => w.id === wsId);
                if (target) setActiveWorkspace(target);
              }}
              options={workspaces.map((w) => ({
                value: w.id,
                label: w.name,
              }))}
              placeholder="Trocar workspace..."
            />
          </div>
        ) : null}
        </div>
      </header>

      {/* Grade de Ícones Estilo App Nativo (exclusivamente apps mobileReady) */}
      <main className="flex-1 px-4 py-6 pb-safe overflow-y-auto">
        <div className="mb-4 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
          Aplicativos
        </div>
        <div className="grid grid-cols-3 sm:grid-cols-4 gap-3.5">
          {mobileApps.map((app) => {
            const Icon = app.icon;
            return (
              <button
                key={app.id}
                type="button"
                onClick={() => onNavigate(getMobileAppDefaultPath(app))}
                data-testid={`mobile-home-app-${app.id}`}
                className="flex flex-col items-center justify-center gap-2 rounded-2xl border border-border bg-card p-3.5 min-h-[96px] shadow-2xs active:scale-[0.98] transition-transform hover:border-primary/40"
              >
                <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-primary/10 text-primary">
                  <Icon size={24} stroke={1.8} />
                </div>
                <span className="text-xs font-semibold text-foreground text-center leading-tight">
                  {app.label}
                </span>
              </button>
            );
          })}
        </div>
      </main>
    </div>
  );
};

export const MobileHomeView = MobileHomeScreen;
