import React from "react";
import { IconBolt, IconLogout, IconMoon, IconSun, IconUser } from "@tabler/icons-react";
import {
  ActionMenu,
  ActionMenuItem,
  ActionMenuSeparator,
} from "@/components/ui/action-menu";
import { getInitials } from "@/components/ui/contact-avatar";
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

  // Guarda a URL que falhou, para uma foto nova voltar a ser tentada.
  const [failedAvatarUrl, setFailedAvatarUrl] = React.useState<string | null>(null);
  const avatarUrl = user?.avatar_url;
  const showAvatar = Boolean(avatarUrl) && avatarUrl !== failedAvatarUrl;

  return (
    <div data-testid="mobile-home-view" className="min-h-dvh flex flex-col bg-background">
      {/* Cabeçalho enxuto com Workspace Switcher e menu da conta */}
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

          <ActionMenu
            title="Menu da conta"
            align="right"
            triggerClassName="h-11 w-11 rounded-full border-0 bg-transparent shadow-none ring-0 hover:bg-transparent"
            triggerContent={
              <span className="flex h-[38px] w-[38px] items-center justify-center overflow-hidden rounded-full border border-primary/20 bg-primary/10 text-xs font-bold text-primary">
                {showAvatar ? (
                  <img
                    src={avatarUrl ?? undefined}
                    alt=""
                    onError={() => setFailedAvatarUrl(avatarUrl ?? null)}
                    className="h-full w-full object-cover"
                  />
                ) : (
                  getInitials(user?.full_name || user?.email || "Operador")
                )}
              </span>
            }
          >
            <ActionMenuItem
              icon={<IconUser size={16} />}
              label="Minha Conta"
              onClick={() => onNavigate("/conta/perfil")}
              className="min-h-11"
            />
            <ActionMenuItem
              icon={isDark ? <IconSun size={16} /> : <IconMoon size={16} />}
              label={isDark ? "Modo claro" : "Modo escuro"}
              onClick={toggleLightDark}
              className="min-h-11"
            />
            <ActionMenuSeparator />
            <ActionMenuItem
              icon={<IconLogout size={16} />}
              label="Sair"
              variant="danger"
              onClick={() => logout()}
              className="min-h-11"
            />
          </ActionMenu>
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
