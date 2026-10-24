import React, { useEffect, useMemo, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { SecondarySidebar } from "@/components/ui/secondary-sidebar";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import { LanguageSwitcher } from "@/core/i18n";
import { updateDocumentTitle, useRouter } from "@/core/router";
import { useTheme } from "@/core/theme";
import { useAuth } from "@/features/auth/AuthContext";
import { NotificationBell } from "@/features/notifications/NotificationBell";
import { getRegisteredFeatures, resolveFeatureBySlug } from "@/features/registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";

// Icones oficiais do Tabler (layout shell)
import {
  IconBook,
  IconChevronRight,
  IconLogout,
  IconMoon,
  IconPlus,
  IconSearch,
  IconSun,
} from "@tabler/icons-react";

export type DashboardTab = string;

export interface DashboardLayoutProps {
  onOpenDocs?: () => void;
}

export const DashboardLayout: React.FC<DashboardLayoutProps> = ({ onOpenDocs }) => {
  const { user, logout } = useAuth();
  const { workspaces, activeWorkspace, setActiveWorkspace, createWorkspace } = useWorkspaces();
  const { activeTheme } = useTheme();
  const { pathname, segments, navigate } = useRouter();

  const registeredFeatures = useMemo(() => getRegisteredFeatures(), []);
  const navItems = useMemo(
    () => registeredFeatures.filter((f) => f.showInSidebar !== false),
    [registeredFeatures]
  );

  const defaultFeature = navItems[0] || registeredFeatures[0];
  const matchedFromUrl = useMemo(
    () => resolveFeatureBySlug(segments[0], registeredFeatures),
    [segments, registeredFeatures]
  );

  const activeFeature = matchedFromUrl || defaultFeature;
  const activeTab: DashboardTab = activeFeature?.id || "audit";

  const activeSubNavItems = useMemo(
    () => (activeFeature?.subNav ? activeFeature.subNav.flatMap((g) => g.items) : []),
    [activeFeature?.subNav]
  );

  const activeSubItem = useMemo(() => {
    if (!activeSubNavItems.length) return undefined;
    const requested = segments[1]?.toLowerCase();
    return (
      activeSubNavItems.find((i) => i.id.toLowerCase() === requested) ||
      activeSubNavItems[0]
    );
  }, [activeSubNavItems, segments]);

  // Sincroniza URL canônica caso esteja em "/" ou em um alias técnico (ex: /projects -> /projetos)
  useEffect(() => {
    if (!activeFeature) return;
    const defaultSubSuffix =
      activeSubNavItems.length > 0 && !segments[1] ? `/${activeSubNavItems[0].id}` : "";
    const subPath =
      segments.length > 1 ? `/${segments.slice(1).join("/")}` : defaultSubSuffix;
    const canonicalPath = `/${activeFeature.slug}${subPath}`;
    if (
      pathname === "/" ||
      !matchedFromUrl ||
      segments[0] !== activeFeature.slug ||
      (activeSubNavItems.length > 0 && !segments[1])
    ) {
      navigate(canonicalPath, { replace: true });
    }
  }, [activeFeature, activeSubNavItems, matchedFromUrl, pathname, segments, navigate]);

  // Atualiza título da aba do navegador dinamicamente
  useEffect(() => {
    const baseTitle = activeFeature?.label || "Dashboard";
    const fullSectionTitle = activeSubItem
      ? `${activeSubItem.title} · ${baseTitle}`
      : baseTitle;
    updateDocumentTitle(fullSectionTitle, activeWorkspace?.name);
  }, [activeFeature?.label, activeSubItem, activeWorkspace?.name]);

  const [isCreatingWs, setIsCreatingWs] = useState(false);
  const [newWsName, setNewWsName] = useState("");
  const [isDark, setIsDark] = useState<boolean>(() => {
    if (typeof window !== "undefined") {
      return document.documentElement.classList.contains("dark");
    }
    return false;
  });

  const toggleDarkMode = () => {
    const next = !isDark;
    setIsDark(next);
    if (next) {
      document.documentElement.classList.add("dark");
    } else {
      document.documentElement.classList.remove("dark");
    }
  };

  const handleCreateWorkspace = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newWsName.trim()) return;
    try {
      await createWorkspace(newWsName.trim());
      setNewWsName("");
      setIsCreatingWs(false);
    } catch (err) {
      console.error(err);
    }
  };

  const renderActiveView = () => {
    if (!activeFeature) {
      return null;
    }
    const ActiveComponent = activeFeature.Component;
    return <ActiveComponent />;
  };

  const currentNav = activeFeature;
  const userInitials = user?.full_name
    ? user.full_name
        .split(" ")
        .map((n) => n[0])
        .slice(0, 2)
        .join("")
        .toUpperCase()
    : "U";

  return (
    <div className="flex min-h-screen bg-background text-foreground font-sans">
      {/* Sidebar Navigation - Compactada responsivamente (~510px) para caber em 100% da altura da tela sem scroll */}
      <aside className="w-60 sticky top-0 h-screen border-r border-border bg-card flex flex-col justify-between shrink-0 shadow-sm z-20">
        <div className="flex flex-col min-h-0">
          {/* Brand Header (h-14 / 56px alinhado com Sub-Sidebar e Topbar) */}
          <div className="h-14 px-3.5 border-b border-border flex items-center justify-between shrink-0">
            <a
              href={defaultFeature ? `/${defaultFeature.slug}` : "/"}
              onClick={(e) => {
                if (!e.metaKey && !e.ctrlKey && !e.shiftKey && e.button === 0) {
                  e.preventDefault();
                  if (defaultFeature) navigate(`/${defaultFeature.slug}`);
                }
              }}
              className="flex items-center gap-2 truncate"
            >
              {activeTheme?.custom_logo_url ? (
                <img
                  src={activeTheme.custom_logo_url}
                  alt="Logo Tenant"
                  className="h-7 w-7 object-contain rounded-md"
                />
              ) : (
                <div className="h-7 w-7 rounded-md bg-primary text-primary-foreground flex items-center justify-center font-black text-xs shrink-0 shadow-sm">
                  ⚡
                </div>
              )}
              <div className="flex flex-col leading-tight truncate">
                <span className="font-bold text-xs tracking-tight truncate">
                  {activeTheme?.theme_name ? activeTheme.theme_name.split(" ")[0] : "SoftForge"}
                </span>
                <span className="text-[9px] text-muted-foreground uppercase tracking-wider font-semibold">
                  Dashboard
                </span>
              </div>
            </a>
            <Badge variant="outline" className="text-[9px] font-mono px-1.5 py-0 border-border text-muted-foreground">
              {activeTheme?.theme_engine || "tabler"}
            </Badge>
          </div>

          {/* Workspace Switcher - Linha única compacta */}
          <div className="px-2.5 py-2 border-b border-border bg-muted/30 shrink-0">
            {isCreatingWs ? (
              <form onSubmit={handleCreateWorkspace} className="space-y-1.5">
                <Input
                  placeholder="Nome do Workspace..."
                  value={newWsName}
                  onChange={(e) => setNewWsName(e.target.value)}
                  className="h-7 text-xs bg-background"
                  autoFocus
                />
                <div className="flex gap-1">
                  <Button type="submit" size="sm" className="h-6 text-[10px] flex-1">
                    Criar
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    className="h-6 text-[10px]"
                    onClick={() => setIsCreatingWs(false)}
                  >
                    Cancelar
                  </Button>
                </div>
              </form>
            ) : (
              <div className="flex items-center gap-1.5">
                {workspaces.length > 0 ? (
                  <select
                    value={activeWorkspace?.id || ""}
                    onChange={(e) => {
                      const ws = workspaces.find((w) => w.id === e.target.value);
                      if (ws) setActiveWorkspace(ws);
                    }}
                    title="Selecionar Workspace ativo"
                    className="flex-1 min-w-0 h-7 bg-background border border-border rounded-md px-2 text-xs font-medium focus:ring-1 focus:ring-primary focus:outline-none truncate shadow-2xs transition-colors"
                  >
                    {workspaces.map((ws) => (
                      <option key={ws.id} value={ws.id}>
                        {ws.name} ({ws.role})
                      </option>
                    ))}
                  </select>
                ) : (
                  <span className="flex-1 text-xs text-muted-foreground truncate">
                    Sem workspace
                  </span>
                )}
                <button
                  type="button"
                  onClick={() => setIsCreatingWs(true)}
                  title="Criar novo Workspace"
                  className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-border bg-background text-primary hover:bg-primary/10 transition-colors shadow-2xs"
                >
                  <IconPlus size={13} stroke={2.2} />
                </button>
              </div>
            )}
          </div>

          {/* Navigation Items - Densidade responsiva para caber em 100% da tela */}
          <nav className="px-2 py-1.5 space-y-0.5">
            {navItems.map((item) => {
              const Icon = item.icon;
              const isActive = activeTab === item.id;
              const href = `/${item.slug}`;
              return (
                <a
                  key={item.id}
                  href={href}
                  onClick={(e) => {
                    if (!e.metaKey && !e.ctrlKey && !e.shiftKey && e.button === 0) {
                      e.preventDefault();
                      navigate(href);
                    }
                  }}
                  className={`w-full flex items-center justify-between gap-1.5 px-2.5 py-1.5 [@media(max-height:820px)]:py-1 rounded-md text-xs transition-all text-left group ${
                    isActive
                      ? "bg-primary/10 text-primary font-semibold border-l-2 border-primary shadow-2xs"
                      : "text-muted-foreground hover:bg-muted/70 hover:text-foreground"
                  }`}
                >
                  <span className="flex items-center gap-2 truncate">
                    <Icon
                      size={16}
                      stroke={isActive ? 2 : 1.6}
                      className={`shrink-0 transition-transform ${
                        isActive ? "text-primary" : "text-muted-foreground group-hover:text-foreground"
                      }`}
                    />
                    <span className="truncate leading-tight">{item.label}</span>
                  </span>
                  <span className="text-[9px] font-mono opacity-0 group-hover:opacity-60 transition-opacity shrink-0">
                    /{item.slug}
                  </span>
                </a>
              );
            })}
          </nav>
        </div>

        {/* Sidebar Footer - Linha única compacta com Usuário + Docs + Logout */}
        <div className="px-2.5 py-2 border-t border-border bg-muted/20 flex items-center justify-between gap-1.5 shrink-0">
          <div className="flex items-center gap-2 min-w-0 flex-1">
            <div className="h-7 w-7 rounded-full bg-primary/10 text-primary font-bold text-[11px] flex items-center justify-center shrink-0 border border-primary/20">
              {userInitials}
            </div>
            <div className="truncate min-w-0">
              <p className="text-[11px] font-semibold truncate leading-tight">{user?.full_name}</p>
              <p className="text-[9px] text-muted-foreground truncate leading-tight">{user?.email}</p>
            </div>
          </div>

          <div className="flex items-center gap-1 shrink-0">
            {onOpenDocs && (
              <Button
                variant="outline"
                size="sm"
                onClick={onOpenDocs}
                className="h-7 w-7 p-0 border-border bg-background text-muted-foreground hover:text-primary hover:bg-muted"
                title="Documentação OpenAPI (/docs)"
              >
                <IconBook size={14} stroke={1.7} />
              </Button>
            )}
            <Button
              variant="ghost"
              size="sm"
              onClick={logout}
              className="h-7 w-7 p-0 text-muted-foreground hover:text-destructive hover:bg-destructive/10"
              title="Encerrar Sessão"
            >
              <IconLogout size={15} stroke={1.7} />
            </Button>
          </div>
        </div>
      </aside>

      {/* Coluna Direita: Topbar existente no topo + [Sub-Sidebar Contextual | Main Content] abaixo da Topbar */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Topbar - Estilo Tabler (h-14 / 56px alinhado com Brand Header) */}
        <header className="h-14 sticky top-0 z-20 border-b border-border bg-card/95 backdrop-blur px-6 flex items-center justify-between shrink-0 shadow-2xs">
          {/* Breadcrumb / Title */}
          <div className="flex items-center gap-2 text-xs">
            <span className="text-muted-foreground font-medium">Dashboard</span>
            <IconChevronRight size={14} className="text-muted-foreground" stroke={1.5} />
            <span className="font-semibold text-foreground">
              {currentNav?.label || "Geral"}
            </span>
            {(activeSubItem || segments[1]) && (
              <>
                <IconChevronRight size={14} className="text-muted-foreground" stroke={1.5} />
                <span className="font-medium text-primary">
                  {activeSubItem?.title || segments[1]}
                </span>
              </>
            )}
            <span className="hidden sm:inline-block ml-1 font-mono text-[10px] bg-muted/60 text-muted-foreground px-1.5 py-0.5 rounded border border-border">
              {pathname}
            </span>
            {activeWorkspace && (
              <span className="ml-1 font-mono text-[10px] bg-primary/10 text-primary px-2 py-0.5 rounded-full border border-primary/20">
                {activeWorkspace.name}
              </span>
            )}
          </div>

          {/* Quick Search & Actions */}
          <div className="flex items-center gap-3">
            {/* Search Pill - Tabler Style */}
            <div className="hidden md:flex items-center gap-2 px-3 py-1.5 rounded-md bg-muted/40 border border-border text-xs text-muted-foreground">
              <IconSearch size={14} stroke={1.5} />
              <span className="text-muted-foreground">Buscar rápido...</span>
              <kbd className="ml-2 px-1.5 py-0.2 bg-background border border-border rounded text-[10px] font-mono text-muted-foreground shadow-2xs">
                ⌘K
              </kbd>
            </div>

            {/* Alternador Claro / Escuro */}
            <Button
              variant="ghost"
              size="sm"
              className="h-8 w-8 p-0 text-muted-foreground hover:text-foreground"
              onClick={toggleDarkMode}
              title={isDark ? "Alternar para modo claro" : "Alternar para modo escuro"}
            >
              {isDark ? <IconSun size={17} stroke={1.5} /> : <IconMoon size={17} stroke={1.5} />}
            </Button>

            <LanguageSwitcher />
            <NotificationBell onOpenFullView={() => navigate("/notificacoes")} />
          </div>
        </header>

        {/* Área abaixo da Topbar: Sub-Sidebar Contextual (entre a Sidebar e o Conteúdo) + Dynamic Body */}
        <div className="flex-1 flex min-w-0">
          {activeFeature?.subNav && activeFeature.subNav.length > 0 && activeWorkspace && (
            <SecondarySidebar
              title={activeFeature.label}
              featureSlug={activeFeature.slug}
              icon={activeFeature.icon}
              groups={activeFeature.subNav}
              activeSubId={activeSubItem?.id || segments[1] || ""}
              onNavigate={(to) => navigate(to)}
              searchPlaceholder={
                activeFeature.subNavSearchPlaceholder || "Filtrar seção..."
              }
            />
          )}

          <main className="flex-1 p-6 bg-background min-w-0">
            <div className="max-w-6xl mx-auto space-y-6">
              {!activeWorkspace ? (
                <Card className="text-center py-16 border-border shadow-sm">
                  <CardHeader>
                    <CardTitle className="text-xl font-bold">Nenhum Workspace Selecionado</CardTitle>
                    <CardDescription>
                      Crie ou selecione um tenant na barra lateral para começar a gerenciar sua aplicação.
                    </CardDescription>
                  </CardHeader>
                  <CardContent>
                    <Button onClick={() => setIsCreatingWs(true)} className="gap-1.5 shadow-sm">
                      <IconPlus size={16} stroke={2} /> Criar Workspace
                    </Button>
                  </CardContent>
                </Card>
              ) : (
                <ErrorBoundary fallbackTitle="Falha ao carregar visão">
                  {renderActiveView()}
                </ErrorBoundary>
              )}
            </div>
          </main>
        </div>
      </div>
    </div>
  );
};
