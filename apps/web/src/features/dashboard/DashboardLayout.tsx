import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { isDevelopmentEnvironment, resolveDevelopmentEnvironmentUrl } from "@/lib/utils";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { AppLauncher } from "@/components/ui/app-launcher";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  PageFullscreenProvider,
  usePageFullscreen,
} from "@/components/ui/page-fullscreen-menu";
import { SecondarySidebar } from "@/components/ui/secondary-sidebar";
import {
  ShellDrawerHost,
  ShellDrawerProvider,
} from "@/components/ui/shell-drawer-context";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import { LanguageSwitcher } from "@/core/i18n";
import {
  closeSessionAppTab,
  openOrFocusAppTab,
  type SessionAppTab,
  updateDocumentFavicon,
  updateDocumentTitle,
  useRegisterActiveAppTab,
  useRouter,
  useSessionAppTabs,
  writeSessionAppTabs,
} from "@/core/router";
import {
  BreadcrumbProvider,
  useActiveBreadcrumbTrail,
} from "@/core/router/breadcrumb";
import { useIsMobile } from "@/core/mobile/useIsMobile";
import { useTheme } from "@/core/theme";
import { useColorMode } from "@/core/theme/colorMode";
import { MobileShell } from "./MobileShell";
import { useAuth } from "@/features/auth/AuthContext";
import { NotificationBell } from "@/features/notifications/NotificationBell";
import {
  getAppMetadata,
  getFeatureBasePath,
  getRegisteredApps,
  getRegisteredFeatures,
  groupSidebarNavItems,
  parseAppRouteSegments,
  resolveFeatureBySlug,
} from "@/features/registry";
import {
  type DynamicAppSidebarContribution,
  getSidebarPluginForApp,
  type RegisteredAppSidebarPlugin,
} from "@/features/sidebar-registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { SessionAppTabBar } from "./SessionAppTabBar";
import {
  type AgentSidebarFeatureId,
  formatAgentRunningTasksTooltip,
  useAgentRunningTasksByFeature,
} from "./agentWorkingTasks";
import {
  buildDevTasksSubNavCounters,
  formatDevTasksAttentionTooltip,
  useDevTasksStageCounts,
} from "./devTasksCounts";

// Icones oficiais do Tabler (layout shell)
import {
  IconBook,
  IconBrush,
  IconChevronDown,
  IconChevronRight,
  IconCode,
  IconExternalLink,
  IconLayoutSidebarLeftCollapse,
  IconLayoutSidebarLeftExpand,
  IconLoader2,
  IconLogout,
  IconMoon,
  IconPlus,
  IconRobotFace,
  IconSun,
  IconUpload,
  IconUserEdit,
} from "@tabler/icons-react";

const LazyAttachmentModal = React.lazy(() =>
  import("@/features/storage/AttachmentModal").then((m) => ({
    default: m.AttachmentModal,
  }))
);

const agentTerminalDrawerModules = import.meta.glob<{
  AgentTerminalDrawer: React.ComponentType<{ open: boolean; onClose: () => void }>;
}>("../terminal/components/AgentTerminalDrawer.tsx");

const LazyAgentTerminalDrawer =
  Object.keys(agentTerminalDrawerModules).length > 0
    ? React.lazy(() =>
        Object.values(agentTerminalDrawerModules)[0]().then((m) => ({
          default: m.AgentTerminalDrawer,
        }))
      )
    : null;

const voiceCallsOverlayModules = import.meta.glob<{
  VoiceCallsGlobalOverlay: React.ComponentType;
}>("../conversa_inbox/components/VoiceCallsGlobalOverlay.tsx");

const LazyVoiceCallsGlobalOverlay =
  Object.keys(voiceCallsOverlayModules).length > 0
    ? React.lazy(() =>
        Object.values(voiceCallsOverlayModules)[0]().then((m) => ({
          default: m.VoiceCallsGlobalOverlay,
        }))
      )
    : null;

const designModeModules =
  typeof __SF_DESIGN_MODE__ !== "undefined" && __SF_DESIGN_MODE__
    ? import.meta.glob<{
        DesignModeRoot: React.ComponentType<{
          active: boolean;
          onClose: () => void;
        }>;
      }>("../design_mode/DesignModeProvider.tsx")
    : {};

const LazyDesignModeRoot =
  typeof __SF_DESIGN_MODE__ !== "undefined" &&
  __SF_DESIGN_MODE__ &&
  Object.keys(designModeModules).length > 0
    ? React.lazy(() =>
        Object.values(designModeModules)[0]().then((m) => ({
          default: m.DesignModeRoot,
        }))
      )
    : null;

const STORAGE_PRIMARY_COLLAPSED_KEY = "softforge_primary_sidebar_collapsed";

export type DashboardTab = string;

export interface DashboardLayoutProps {
  onOpenDocs?: () => void;
}

const DynamicSidebarBridge: React.FC<{
  plugin: RegisteredAppSidebarPlugin;
  workspaceId?: string;
  workspaceRole?: "owner" | "admin" | "member" | "viewer";
  pathname: string;
  navigate: (to: string, opts?: { replace?: boolean }) => void;
  onChange: (next: DynamicAppSidebarContribution | null) => void;
}> = ({ plugin, workspaceId, workspaceRole, pathname, navigate, onChange }) => {
  const contribution = plugin.useAppSidebarContribution({
    workspaceId,
    workspaceRole,
    pathname,
    navigate,
  });
  useEffect(() => {
    onChange(contribution);
  }, [contribution, onChange]);
  useEffect(() => () => onChange(null), [onChange]);
  return <>{contribution?.modals ?? null}</>;
};

const DashboardLayoutInner: React.FC<DashboardLayoutProps> = ({ onOpenDocs }) => {
  const { user, logout } = useAuth();
  const { workspaces, activeWorkspace, setActiveWorkspace, createWorkspace } = useWorkspaces();
  const { activeTheme } = useTheme();
  const { pathname, segments, navigate } = useRouter();
  const dynamicTrail = useActiveBreadcrumbTrail();
  const { isFullscreen: isPageFullscreen, setFullscreen: setPageFullscreen } =
    usePageFullscreen();

  const registeredFeatures = useMemo(() => getRegisteredFeatures(), []);
  const [disabledSlices, setDisabledSlices] = useState<Set<string>>(new Set());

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
        const disabled = new Set<string>(
          res.data.filter((s) => s.is_enabled === false).map((s) => s.slice_id)
        );
        setDisabledSlices(disabled);
      }
    } catch {
      // Fallback silencioso
    }
  }, [activeWorkspace]);

  useEffect(() => {
    fetchSliceConfigs();
  }, [fetchSliceConfigs]);

  useEffect(() => {
    const handler = () => {
      fetchSliceConfigs();
    };
    window.addEventListener("softforge:slice-settings-updated", handler);
    return () => window.removeEventListener("softforge:slice-settings-updated", handler);
  }, [fetchSliceConfigs]);

  const accessibleFeatures = useMemo(
    () =>
      registeredFeatures.filter((f) => {
        if (
          f.allowedRoles &&
          activeWorkspace?.role &&
          !f.allowedRoles.includes(activeWorkspace.role)
        ) {
          return false;
        }
        if (
          activeWorkspace?.role !== "owner" &&
          disabledSlices.has(f.id) &&
          f.id !== "legendarios"
        ) {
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

  const launcherFeatures = useMemo(
    () => accessibleFeatures.filter((f) => !disabledSlices.has(f.id)),
    [accessibleFeatures, disabledSlices]
  );

  const launcherApps = useMemo(
    () => getRegisteredApps(launcherFeatures),
    [launcherFeatures]
  );

  // Resolução Multi-App a partir dos segmentos da URL:
  // - `/<app_slug>/<slice_slug>[/<sub_slug>]` -> App dedicado (ex.: `/crm/wpp`, `/arq/meus`, `/ia/tarefas/todas`)
  // - `/app/<app_slug>/<slice_slug>[/<sub_slug>]` -> Rota legada redirecionada automaticamente
  // - `/<slice_slug>[/<sub_slug>]` -> App Core (ou redirecionamento canônico caso o slice pertença a outro App)
  const routeResolution = useMemo(() => {
    const first = segments[0]?.toLowerCase();
    const parsed = parseAppRouteSegments(segments, registeredApps);

    if (parsed.isAppRoute) {
      if (parsed.isLegacyAppPrefix && parsed.appSegment?.toLowerCase() === "obras") {
        return {
          appId: registeredApps[0]?.id || "core",
          matchedFeature: undefined,
          subSegment: undefined,
          restSegments: [],
          isExplicitAppRoute: false,
        };
      }

      const matchedApp = parsed.matchedApp || registeredApps[0];
      const targetAppId = matchedApp?.id || "core";
      let matchedFeature = parsed.sliceSegment
        ? resolveFeatureBySlug(parsed.sliceSegment, accessibleFeatures, targetAppId) ||
          resolveFeatureBySlug(parsed.sliceSegment, accessibleFeatures)
        : undefined;
      let resolvedSubSegment = parsed.subSegment;
      let resolvedRestSegments = parsed.restSegments;

      if (targetAppId === "design" && !matchedFeature && parsed.sliceSegment) {
        const requestedSub = parsed.sliceSegment.toLowerCase();
        const subOwner = accessibleFeatures.find(
          (f) =>
            f.appId === "design" &&
            f.subNav?.some((g) =>
              g.items.some((item) => item.id.toLowerCase() === requestedSub)
            )
        );
        if (subOwner) {
          matchedFeature = subOwner;
          resolvedSubSegment = parsed.sliceSegment;
          resolvedRestSegments = [parsed.sliceSegment, ...parsed.restSegments];
        }
      }

      return {
        appId: matchedFeature?.appId || targetAppId,
        matchedFeature,
        subSegment: resolvedSubSegment,
        restSegments: resolvedRestSegments,
        isExplicitAppRoute: true,
      };
    }

    const isRetiredObrasAppRoute = first === "obras";
    const matchedFeature = isRetiredObrasAppRoute
      ? undefined
      : resolveFeatureBySlug(first, accessibleFeatures);
    const defaultRootAppId = registeredApps.some((a) => a.id === "home")
      ? "home"
      : "core";
    const isContaBillingFallback =
      !matchedFeature &&
      (first === "pix" ||
        first === "billing" ||
        first === "faturamento" ||
        first === "pagamentos");
    const resolvedAppId =
      matchedFeature?.appId ||
      (isContaBillingFallback
        ? "conta"
        : first && !isRetiredObrasAppRoute
          ? "core"
          : defaultRootAppId);
    return {
      appId: resolvedAppId,
      matchedFeature,
      subSegment: isRetiredObrasAppRoute ? undefined : segments[1],
      restSegments: isRetiredObrasAppRoute ? [] : segments.slice(1),
      isExplicitAppRoute: false,
    };
  }, [segments, registeredApps, accessibleFeatures]);

  const activeAppId = routeResolution.appId;
  const activeAppMeta = useMemo(() => getAppMetadata(activeAppId), [activeAppId]);

  // Sidebar exibe EXCLUSIVAMENTE os Slices pertencentes ao App ativo (`activeAppId`)
  const navItems = useMemo(
    () =>
      accessibleFeatures.filter(
        (f) => f.appId === activeAppId && f.showInSidebar !== false
      ),
    [accessibleFeatures, activeAppId]
  );

  const navSections = useMemo(() => groupSidebarNavItems(navItems), [navItems]);

  const defaultFeature =
    navItems[0] ||
    accessibleFeatures.find((f) => f.appId === activeAppId) ||
    accessibleFeatures[0];
  const activeFeature = routeResolution.matchedFeature || defaultFeature;
  const activeTab: DashboardTab = activeFeature?.id || "audit";

  useEffect(() => {
    setPageFullscreen(false);
  }, [activeTab, setPageFullscreen]);

  const activeSubNavItems = useMemo(
    () => (activeFeature?.subNav ? activeFeature.subNav.flatMap((g) => g.items) : []),
    [activeFeature?.subNav]
  );

  const activeSubItem = useMemo(() => {
    if (!activeSubNavItems.length) return undefined;
    const requested = routeResolution.subSegment?.toLowerCase();
    return (
      activeSubNavItems.find((i) => i.id.toLowerCase() === requested) ||
      activeSubNavItems[0]
    );
  }, [activeSubNavItems, routeResolution.subSegment]);

  const rawCaseSegments = useMemo(
    () =>
      pathname
        .split("/")
        .map((s) => s.trim())
        .filter(Boolean),
    [pathname]
  );

  const preservedRestSegments = useMemo(() => {
    const count = routeResolution.restSegments.length;
    if (count === 0) return [];
    if (activeSubItem) return routeResolution.restSegments;
    return rawCaseSegments.slice(-count);
  }, [routeResolution.restSegments, activeSubItem, rawCaseSegments]);

  // Sincroniza URL canônica (`/inicio`, `/equipe/membros`, `/d/sf-design` ou `/app/conversa/canais`)
  useEffect(() => {
    if (!activeFeature) return;
    const featureBasePath = getFeatureBasePath(activeFeature);
    const defaultSubId = activeSubNavItems[0]?.id;
    const shouldOmitDefaultSub =
      Boolean(activeFeature.omitDefaultSubNavSlug) &&
      (!routeResolution.subSegment ||
        (Boolean(defaultSubId) &&
          routeResolution.subSegment.toLowerCase() === defaultSubId.toLowerCase()));
    const defaultSubSuffix =
      activeSubNavItems.length > 0 && !routeResolution.subSegment && !shouldOmitDefaultSub
        ? `/${activeSubNavItems[0].id}`
        : "";
    const subPath = shouldOmitDefaultSub
      ? ""
      : preservedRestSegments.length > 0
        ? `/${preservedRestSegments.join("/")}`
        : defaultSubSuffix;
    const canonicalPath = `${featureBasePath}${subPath}`;

    if (pathname !== canonicalPath) {
      navigate(canonicalPath, { replace: true });
    }
  }, [
    activeFeature,
    activeSubNavItems,
    routeResolution.subSegment,
    preservedRestSegments,
    pathname,
    navigate,
  ]);

  // Registra a aba ativa na barra de abas internas da sessão (memorizando a última tela visitada por App)
  useRegisterActiveAppTab(activeAppId, pathname, navigate);

  const sessionTabs = useSessionAppTabs();
  const loadedWorkspaceTabsRef = useRef<string | null>(null);
  const lastSavedTabsJsonRef = useRef<string>("");

  // Carrega as abas abertas persistidas no banco de dados (workspace_members.open_tabs) para reproduzir em qualquer navegador
  useEffect(() => {
    if (!activeWorkspace) {
      loadedWorkspaceTabsRef.current = null;
      return;
    }
    let cancelled = false;
    const wsId = activeWorkspace.id;

    (async () => {
      try {
        const res = await AXIOS_INSTANCE.get<{ tabs?: SessionAppTab[] }>(
          `/api/v1/workspaces/${wsId}/session-tabs`
        );
        if (cancelled) return;
        const dbTabs = Array.isArray(res.data?.tabs) ? res.data.tabs : [];

        // Se o usuário abriu diretamente uma rota de módulo (activeAppId !== "home"), garante que ela esteja presente
        const merged = [...dbTabs];
        if (activeAppId !== "home" && pathname && pathname !== "/") {
          const idx = merged.findIndex(
            (t) => (t.app_id === "terminal" ? "agentico" : t.app_id) === activeAppId
          );
          if (idx >= 0) {
            merged[idx] = { app_id: activeAppId, last_path: pathname };
          } else {
            merged.push({ app_id: activeAppId, last_path: pathname });
          }
        }

        writeSessionAppTabs(merged);
        lastSavedTabsJsonRef.current = JSON.stringify(dbTabs);
        loadedWorkspaceTabsRef.current = wsId;
      } catch {
        if (!cancelled) {
          loadedWorkspaceTabsRef.current = wsId;
        }
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [activeWorkspace?.id]);

  // Persiste no banco de dados sempre que a lista de abas abertas ou a última rota de um App mudar
  useEffect(() => {
    if (!activeWorkspace || loadedWorkspaceTabsRef.current !== activeWorkspace.id) {
      return;
    }
    const serialized = JSON.stringify(sessionTabs);
    if (serialized === lastSavedTabsJsonRef.current) {
      return;
    }
    lastSavedTabsJsonRef.current = serialized;

    const timer = window.setTimeout(() => {
      AXIOS_INSTANCE.put(`/api/v1/workspaces/${activeWorkspace.id}/session-tabs`, {
        tabs: sessionTabs,
      }).catch(() => {
        // Fallback silencioso
      });
    }, 250);

    return () => window.clearTimeout(timer);
  }, [sessionTabs, activeWorkspace]);

  const handleCloseAppTab = useCallback(
    (appIdToClose: string, e?: React.MouseEvent) => {
      if (e) {
        e.preventDefault();
        e.stopPropagation();
      }
      const remaining = closeSessionAppTab(appIdToClose);
      if (activeAppId === appIdToClose) {
        const nextTab = remaining[remaining.length - 1];
        if (nextTab?.last_path) {
          navigate(nextTab.last_path);
        } else {
          navigate("/home/inicio");
        }
      }
    },
    [activeAppId, navigate]
  );

  // Atualiza título e favicon da aba do navegador dinamicamente com o módulo (App/Slice) ativo
  useEffect(() => {
    const sliceTitle = activeFeature?.label || "Dashboard";
    const sectionWithSub =
      activeSubItem &&
      activeSubItem.title.trim().toLowerCase() !== sliceTitle.trim().toLowerCase()
        ? `${activeSubItem.title} · ${sliceTitle}`
        : sliceTitle;
    const leafLabel = dynamicTrail[dynamicTrail.length - 1]?.label;
    const sectionWithLeaf = leafLabel ? `${leafLabel} · ${sectionWithSub}` : sectionWithSub;
    const fullTitle =
      activeAppId !== "core"
        ? `${sectionWithLeaf} — ${activeAppMeta.label}`
        : sectionWithLeaf;
    updateDocumentTitle(fullTitle, activeWorkspace?.name);

    const moduleIcon =
      activeAppId !== "core"
        ? activeAppMeta.icon
        : activeFeature?.icon || activeAppMeta.icon;
    updateDocumentFavicon(moduleIcon);
  }, [
    activeFeature?.label,
    activeFeature?.icon,
    activeSubItem,
    dynamicTrail,
    activeAppId,
    activeAppMeta.label,
    activeAppMeta.icon,
    activeWorkspace?.name,
    activeTheme,
  ]);

  const [isCreatingWs, setIsCreatingWs] = useState(false);
  const [newWsName, setNewWsName] = useState("");
  const [isQuickShareOpen, setIsQuickShareOpen] = useState(false);
  const [hasOpenedQuickShare, setHasOpenedQuickShare] = useState(false);
  const [isAgentDrawerOpen, setIsAgentDrawerOpen] = useState(false);
  const [hasOpenedAgentDrawer, setHasOpenedAgentDrawer] = useState(false);
  const [isDesignModeOpen, setIsDesignModeOpen] = useState(false);
  const [hasOpenedDesignMode, setHasOpenedDesignMode] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(() => {
    if (typeof window !== "undefined") {
      return localStorage.getItem(STORAGE_PRIMARY_COLLAPSED_KEY) === "1";
    }
    return false;
  });

  const hasAgenticoWorkingSupport = useMemo(
    () =>
      activeAppId === "agentico" &&
      !sidebarCollapsed &&
      accessibleFeatures.some((f) => f.id === "dev_tasks") &&
      accessibleFeatures.some(
        (f) =>
          f.id === "terminal_hermes" ||
          f.id === "terminal_agy" ||
          f.id === "terminal_claude" ||
          f.id === "terminal_codex" ||
          f.id === "terminal_opencode"
      ),
    [activeAppId, sidebarCollapsed, accessibleFeatures]
  );

  const agentRunningTasksByFeature = useAgentRunningTasksByFeature({
    workspaceId: activeWorkspace?.id,
    enabled: hasAgenticoWorkingSupport,
  });

  const hasDevTasksFeature = useMemo(
    () => accessibleFeatures.some((f) => f.id === "dev_tasks"),
    [accessibleFeatures]
  );
  const hasAgenticoTab = useMemo(
    () => sessionTabs.some((t) => t.app_id === "agentico"),
    [sessionTabs]
  );
  const devTasksCounts = useDevTasksStageCounts({
    workspaceId: activeWorkspace?.id,
    enabled: hasDevTasksFeature && (activeAppId === "agentico" || hasAgenticoTab),
  });
  const devTasksAttentionTooltip = useMemo(
    () => formatDevTasksAttentionTooltip(devTasksCounts),
    [devTasksCounts]
  );
  const devTasksSubNavCounters = useMemo(
    () => buildDevTasksSubNavCounters(devTasksCounts),
    [devTasksCounts]
  );

  const activeSidebarPlugin = useMemo(() => getSidebarPluginForApp(activeAppId), [activeAppId]);
  const [sidebarContribution, setSidebarContribution] =
    useState<DynamicAppSidebarContribution | null>(null);
  const [expandedSidebarItems, setExpandedSidebarItems] = useState<Record<string, boolean>>({});
  const handleSidebarContributionChange = useCallback(
    (next: DynamicAppSidebarContribution | null) => {
      setSidebarContribution(next);
    },
    []
  );
  useEffect(() => {
    if (!activeSidebarPlugin) {
      setSidebarContribution(null);
    }
  }, [activeSidebarPlugin]);
  const isMobile = useIsMobile();
  const { isDark, toggleLightDark } = useColorMode(activeTheme?.custom_primary_color);

  const toggleSidebarCollapsed = () => {
    const next = !sidebarCollapsed;
    setSidebarCollapsed(next);
    if (typeof window !== "undefined") {
      localStorage.setItem(STORAGE_PRIMARY_COLLAPSED_KEY, next ? "1" : "0");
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
    return (
      <React.Suspense
        fallback={
          <div
            role="status"
            aria-live="polite"
            className="flex flex-1 min-h-[240px] items-center justify-center py-12"
          >
            <div className="flex items-center gap-2.5 text-xs font-medium text-muted-foreground">
              <span className="h-4 w-4 animate-spin rounded-full border-2 border-primary border-t-transparent" />
              <span>Carregando módulo...</span>
            </div>
          </div>
        }
      >
        <ActiveComponent />
      </React.Suspense>
    );
  };

  const currentNav = activeFeature;
  const ActiveAppIcon = activeAppMeta.icon;
  const brandTitle =
    activeAppId === "core"
      ? activeTheme?.theme_name
        ? activeTheme.theme_name.split(" ")[0]
        : activeAppMeta.label
      : activeAppMeta.label;

  const userInitials = user?.full_name
    ? user.full_name
        .split(" ")
        .map((n) => n[0])
        .slice(0, 2)
        .join("")
        .toUpperCase()
    : "U";

  const isFixedViewportApp =
    activeFeature?.id === "ai_chat" ||
    activeFeature?.id === "conversa_inbox" ||
    activeFeature?.id === "conversa_groups" ||
    activeFeature?.id === "conversa_favorites" ||
    activeFeature?.id === "terminal" ||
    Boolean(activeFeature?.id?.startsWith("terminal_")) ||
    (activeFeature?.appId === "email" && activeFeature?.id !== "webmail_config");

  const isDevEnv = isDevelopmentEnvironment();
  const canUseDesignMode =
    typeof __SF_DESIGN_MODE__ !== "undefined" &&
    __SF_DESIGN_MODE__ &&
    Boolean(LazyDesignModeRoot) &&
    isDevEnv &&
    Boolean(
      user?.is_superuser ||
        activeWorkspace?.role === "owner" ||
        activeWorkspace?.role === "admin"
    );

  useEffect(() => {
    if (
      typeof __SF_DESIGN_MODE__ === "undefined" ||
      !__SF_DESIGN_MODE__ ||
      !canUseDesignMode
    ) {
      return;
    }
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.altKey && !e.ctrlKey && !e.metaKey && e.key.toLowerCase() === "d") {
        e.preventDefault();
        setHasOpenedDesignMode(true);
        setIsDesignModeOpen((prev) => !prev);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [canUseDesignMode]);
  const devEnvUrl = isDevEnv ? null : resolveDevelopmentEnvironmentUrl();
  const showHomeDevEnvLink =
    !isDevEnv &&
    activeAppId === "home" &&
    activeWorkspace?.role === "owner" &&
    Boolean(devEnvUrl);

  const breadcrumbCrumbs = useMemo(() => {
    const items: Array<{ key: string; label: string; href?: string }> = [];

    if (activeAppId !== "core") {
      const appDefaultPath =
        registeredApps.find((a) => a.id === activeAppId)?.defaultPath ||
        (defaultFeature
          ? getFeatureBasePath(
              defaultFeature,
              defaultFeature.omitDefaultSubNavSlug
                ? undefined
                : defaultFeature.subNav?.[0]?.items?.[0]?.id
            )
          : "/");
      items.push({
        key: `app-${activeAppId}`,
        label: activeAppMeta.label,
        href: appDefaultPath,
      });
    }

    const firstDefaultSubId = currentNav?.omitDefaultSubNavSlug
      ? undefined
      : currentNav?.subNav?.[0]?.items?.[0]?.id;
    const sliceHref = currentNav
      ? getFeatureBasePath(currentNav, firstDefaultSubId)
      : "/";
    const sliceLabel = currentNav?.label || "Geral";
    items.push({
      key: `slice-${currentNav?.id || "root"}`,
      label: sliceLabel,
      href: sliceHref,
    });

    if (activeSubItem) {
      const omitSub =
        Boolean(currentNav?.omitDefaultSubNavSlug) &&
        activeSubItem.id.toLowerCase() ===
          currentNav?.subNav?.[0]?.items?.[0]?.id?.toLowerCase();
      const subHref = currentNav
        ? getFeatureBasePath(currentNav, omitSub ? undefined : activeSubItem.id)
        : undefined;
      if (
        activeSubItem.title.trim().toLowerCase() ===
        sliceLabel.trim().toLowerCase()
      ) {
        items[items.length - 1] = {
          ...items[items.length - 1],
          href: subHref || sliceHref,
        };
      } else {
        items.push({
          key: `sub-${activeSubItem.id}`,
          label: activeSubItem.title,
          href: subHref,
        });
      }
    }

    if (dynamicTrail.length > 0) {
      dynamicTrail.forEach((entry, idx) => {
        if (!entry.label) return;
        if (
          idx === 0 &&
          items.length > 0 &&
          entry.label.trim().toLowerCase() ===
            items[items.length - 1].label.trim().toLowerCase()
        ) {
          items[items.length - 1] = {
            ...items[items.length - 1],
            href: entry.href || items[items.length - 1].href,
          };
          return;
        }
        items.push({
          key: `dyn-${idx}-${entry.label}`,
          label: entry.label,
          href: entry.href,
        });
      });
    } else if (sidebarContribution?.breadcrumbSuffix) {
      items.push({
        key: `sidebar-suffix-${sidebarContribution.breadcrumbSuffix}`,
        label: sidebarContribution.breadcrumbSuffix,
      });
    } else {
      const extraSegments = activeSubItem
        ? routeResolution.subSegment?.toLowerCase() ===
          activeSubItem.id.toLowerCase()
          ? preservedRestSegments.slice(1)
          : preservedRestSegments
        : preservedRestSegments;

      extraSegments.forEach((seg, idx) => {
        const lower = seg.toLowerCase();
        const friendlyLabel =
          lower === "editar"
            ? "Editar"
            : lower === "nova"
              ? "Nova Skill"
              : lower === "novo"
                ? "Novo"
                : lower === "importar"
                  ? "Importar"
                  : lower === "historico"
                    ? "Histórico"
                    : seg;
        items.push({
          key: `seg-${idx}-${seg}`,
          label: friendlyLabel,
        });
      });
    }

    return items;
  }, [
    activeAppId,
    activeAppMeta.label,
    registeredApps,
    defaultFeature,
    currentNav,
    activeSubItem,
    dynamicTrail,
    sidebarContribution?.breadcrumbSuffix,
    routeResolution.subSegment,
    preservedRestSegments,
  ]);

  const defaultDrawerSlug = activeFeature
    ? getFeatureBasePath(activeFeature).replace(/^\//, "")
    : "";

  if (isMobile) {
    return (
      <ShellDrawerProvider
        pathname={pathname}
        hasWorkspace={Boolean(activeWorkspace)}
        workspaceRole={activeWorkspace?.role}
        defaultSliceId={activeFeature?.id}
        defaultSliceLabel={activeFeature?.label}
        defaultSliceSlug={defaultDrawerSlug}
      >
        <MobileShell
          activeAppId={activeAppId}
          activeAppMeta={activeAppMeta}
          activeFeature={activeFeature}
          registeredApps={launcherApps}
          accessibleFeatures={launcherFeatures}
          navigate={navigate}
        >
          {renderActiveView()}
        </MobileShell>
        <ShellDrawerHost />
      </ShellDrawerProvider>
    );
  }

  return (
    <ShellDrawerProvider
      pathname={pathname}
      hasWorkspace={Boolean(activeWorkspace)}
      workspaceRole={activeWorkspace?.role}
      defaultSliceId={activeFeature?.id}
      defaultSliceLabel={activeFeature?.label}
      defaultSliceSlug={defaultDrawerSlug}
    >
    <div
      className={`flex ${
        isFixedViewportApp ? "h-screen overflow-hidden" : "min-h-screen"
      } bg-background text-foreground font-sans`}
    >
      {activeSidebarPlugin && (
        <DynamicSidebarBridge
          key={`${activeSidebarPlugin.appId}:${activeWorkspace?.id || ""}`}
          plugin={activeSidebarPlugin}
          workspaceId={activeWorkspace?.id}
          workspaceRole={activeWorkspace?.role}
          pathname={pathname}
          navigate={navigate}
          onChange={handleSidebarContributionChange}
        />
      )}
      {/* Sidebar Navigation - Exibe exclusivamente os Slices do App ativo */}
      <aside
        aria-label="Navegação principal"
        className={`${
          sidebarCollapsed ? "w-14" : "w-60"
        } sticky top-0 h-screen border-r border-border bg-card flex flex-col justify-between shrink-0 shadow-sm transition-all duration-200 z-30`}
      >
        <div className="flex flex-col min-h-0 flex-1">
          {/* Brand Header Contextual do App Ativo (h-12 / 48px — Ícone + Nome do Módulo, sem subtítulo) */}
          <div
            className={`h-12 border-b flex items-center shrink-0 ${
              sidebarCollapsed ? "justify-center px-1" : "px-3.5"
            } ${
              isDevEnv
                ? "border-orange-300/80 bg-orange-100/95 text-slate-900"
                : "border-border"
            }`}
          >
            <a
              href={defaultFeature ? getFeatureBasePath(defaultFeature) : "/"}
              onClick={(e) => {
                if (!e.metaKey && !e.ctrlKey && !e.shiftKey && e.button === 0) {
                  e.preventDefault();
                  if (defaultFeature) navigate(getFeatureBasePath(defaultFeature));
                }
              }}
              title={brandTitle}
              className={`flex items-center truncate min-w-0 ${
                sidebarCollapsed ? "justify-center" : "gap-2.5 pr-2"
              }`}
            >
              {activeAppId === "core" && activeTheme?.custom_logo_url ? (
                <img
                  src={activeTheme.custom_logo_url}
                  alt="Logo Tenant"
                  className="h-7 w-7 object-contain rounded-md shrink-0"
                />
              ) : activeAppId === "core" ? (
                <div className="h-7 w-7 rounded-md bg-primary text-primary-foreground flex items-center justify-center font-black text-xs shrink-0 shadow-sm">
                  ⚡
                </div>
              ) : (
                <div className="h-7 w-7 rounded-md bg-primary text-primary-foreground flex items-center justify-center shrink-0 shadow-sm">
                  <ActiveAppIcon size={16} stroke={2} />
                </div>
              )}
              {!sidebarCollapsed && (
                <span
                  className={`font-bold text-sm tracking-tight truncate ${
                    isDevEnv ? "text-slate-900" : "text-foreground"
                  }`}
                >
                  {brandTitle}
                </span>
              )}
            </a>
          </div>

          {/* ZONA 1.2: Workspace Switcher - Altura exata 38px (h-[38px]) e fundo #f8fafb (bg-background) alinhado à Barra de Abas (ZONA 2.2) */}
          {!sidebarCollapsed && (
            <div
              className={`${
                isCreatingWs ? "px-2.5 py-2" : "h-[38px] px-2.5 flex items-center"
              } border-b border-border bg-background shrink-0`}
            >
              {isCreatingWs ? (
                <form onSubmit={handleCreateWorkspace} className="w-full space-y-1.5">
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
                <div className="flex w-full items-center gap-1.5">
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
          )}

          {/* Navigation Items - Slices exclusivos do App ativo (agrupados por seção semântica quando aberta) */}
          {sidebarCollapsed ? (
            <nav className="flex-1 overflow-y-auto px-2 py-1.5 space-y-0.5">
              {navItems.map((item) => {
                const Icon = item.icon;
                const isActive = activeTab === item.id;
                const href = getFeatureBasePath(item);
                const collapsedTitle =
                  item.id === "dev_tasks" && devTasksAttentionTooltip
                    ? `${item.label} — ${devTasksAttentionTooltip}`
                    : item.label;

                return (
                  <a
                    key={item.id}
                    href={href}
                    title={collapsedTitle}
                    aria-label={item.label}
                    onClick={(e) => {
                      if (!e.metaKey && !e.ctrlKey && !e.shiftKey && e.button === 0) {
                        e.preventDefault();
                        navigate(href);
                      }
                    }}
                    className={`mx-auto flex h-8 w-8 items-center justify-center rounded-md transition-all ${
                      isActive
                        ? "bg-primary/10 text-primary font-semibold border-l-2 border-primary shadow-2xs"
                        : "text-muted-foreground hover:bg-muted/70 hover:text-foreground"
                    }`}
                  >
                    <Icon
                      size={18}
                      stroke={isActive ? 2 : 1.7}
                      className={`shrink-0 transition-transform ${
                        isActive ? "text-primary" : "text-muted-foreground"
                      }`}
                    />
                  </a>
                );
              })}
              {showHomeDevEnvLink && devEnvUrl && (
                <a
                  href={devEnvUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  data-testid="sidebar-dev-environment-link"
                  title="Abrir Versão de Desenvolvimento em nova aba"
                  aria-label="Desenvolvimento"
                  className="mx-auto flex h-8 w-8 items-center justify-center rounded-md border border-orange-300/80 bg-orange-50/80 text-orange-800 hover:bg-orange-100/90 dark:border-orange-500/35 dark:bg-orange-500/10 dark:text-orange-200 dark:hover:bg-orange-500/20 transition-all"
                >
                  <IconCode size={18} stroke={1.8} className="shrink-0" />
                </a>
              )}
            </nav>
          ) : (
            <nav className="flex-1 overflow-y-auto px-2 py-2 space-y-3.5 [@media(max-height:860px)]:space-y-2.5">
              {navSections.map((section) => (
                <div key={section.id} className="space-y-0.5">
                  {section.label && (
                    <div
                      data-testid="primary-sidebar-section-label"
                      className="px-2.5 pb-0.5 text-[10px] font-bold uppercase tracking-wider text-muted-foreground/85 truncate select-none"
                    >
                      {section.label}
                    </div>
                  )}
                  {section.items.map((item) => {
                    const Icon = item.icon;
                    const itemState = sidebarContribution?.itemsByFeatureId?.[item.id];
                    const href = itemState?.href || getFeatureBasePath(item);
                    const subItems = itemState?.subItems || [];
                    const hasSubItems = subItems.length > 0;
                    const isExpanded =
                      expandedSidebarItems[item.id] ?? (itemState?.defaultExpanded ?? true);
                    const matchedSubItem = subItems.some(
                      (sub) => pathname === sub.href || pathname.startsWith(`${sub.href}/`)
                    );
                    const isActive = activeTab === item.id && !matchedSubItem;
                    const isAgentSidebarItem =
                      item.id === "terminal_hermes" ||
                      item.id === "terminal_agy" ||
                      item.id === "terminal_claude" ||
                      item.id === "terminal_codex" ||
                      item.id === "terminal_opencode";
                    const itemRunningTasks = isAgentSidebarItem
                      ? agentRunningTasksByFeature[item.id as AgentSidebarFeatureId] || []
                      : [];
                    const runningTooltip = formatAgentRunningTasksTooltip(itemRunningTasks);
                    const devTasksTooltip =
                      item.id === "dev_tasks" ? devTasksAttentionTooltip : "";

                    return (
                      <div key={item.id} className="space-y-0.5">
                        <a
                          href={href}
                          title={runningTooltip || devTasksTooltip || undefined}
                          onClick={(e) => {
                            if (!e.metaKey && !e.ctrlKey && !e.shiftKey && e.button === 0) {
                              e.preventDefault();
                              navigate(href);
                            }
                          }}
                          className={`w-full flex items-center justify-between gap-2 px-2.5 py-1.5 [@media(max-height:860px)]:py-1 rounded-md text-sm transition-all text-left group ${
                            isActive
                              ? "bg-primary/10 text-primary font-semibold border-l-2 border-primary shadow-2xs"
                              : activeTab === item.id
                                ? "text-foreground font-medium hover:bg-muted/70"
                                : "text-muted-foreground hover:bg-muted/70 hover:text-foreground"
                          }`}
                        >
                          <span className="flex items-center gap-2.5 min-w-0">
                            <Icon
                              size={18}
                              stroke={isActive ? 2 : 1.7}
                              className={`shrink-0 transition-transform ${
                                isActive ? "text-primary" : "text-muted-foreground group-hover:text-foreground"
                              }`}
                            />
                            <span className="inline-flex items-center gap-1.5 min-w-0">
                              <span className="truncate leading-tight">{item.label}</span>
                              {itemRunningTasks.length > 0 && (
                                <span
                                  data-testid={`sidebar-agent-working-${item.id}`}
                                  title={runningTooltip}
                                  aria-label={runningTooltip}
                                  className="inline-flex shrink-0 items-center text-primary"
                                >
                                  <IconLoader2 size={14} stroke={2} className="animate-spin" />
                                </span>
                              )}
                            </span>
                          </span>
                          <span className="flex items-center gap-1 shrink-0">
                            {item.id === "dev_tasks" && devTasksCounts.attention_total > 0 && (
                              <span
                                data-testid="sidebar-dev-tasks-attention"
                                title={devTasksAttentionTooltip}
                                className="inline-flex h-[18px] min-w-[18px] shrink-0 items-center justify-center rounded bg-primary px-1.5 text-[11px] font-semibold leading-none text-primary-foreground tabular-nums"
                              >
                                {devTasksCounts.attention_total}
                              </span>
                            )}
                            {typeof itemState?.count === "number" && itemState.count > 0 && (
                              <span className="rounded px-1.5 py-0.5 text-[10px] font-bold bg-muted text-foreground leading-none">
                                {itemState.count}
                              </span>
                            )}
                            {hasSubItems && (
                              <button
                                type="button"
                                aria-label={
                                  isExpanded
                                    ? `Recolher contas de ${item.label}`
                                    : `Expandir contas de ${item.label}`
                                }
                                onClick={(e) => {
                                  e.preventDefault();
                                  e.stopPropagation();
                                  setExpandedSidebarItems((prev) => ({
                                    ...prev,
                                    [item.id]: !isExpanded,
                                  }));
                                }}
                                className="flex h-5 w-5 items-center justify-center rounded hover:bg-muted text-muted-foreground hover:text-foreground"
                              >
                                {isExpanded ? (
                                  <IconChevronDown size={13} />
                                ) : (
                                  <IconChevronRight size={13} />
                                )}
                              </button>
                            )}
                          </span>
                        </a>

                        {hasSubItems && isExpanded && (
                          <div className="pl-6 space-y-0.5">
                            {subItems.map((sub) => {
                              const subActive =
                                pathname === sub.href || pathname.startsWith(`${sub.href}/`);
                              return (
                                <a
                                  key={sub.id}
                                  href={sub.href}
                                  title={sub.title || sub.label}
                                  onClick={(e) => {
                                    if (
                                      !e.metaKey &&
                                      !e.ctrlKey &&
                                      !e.shiftKey &&
                                      e.button === 0
                                    ) {
                                      e.preventDefault();
                                      navigate(sub.href);
                                    }
                                  }}
                                  className={`flex w-full items-center justify-between gap-2 rounded-md px-2.5 py-1 text-xs transition-colors ${
                                    subActive
                                      ? "bg-primary/10 text-primary font-semibold"
                                      : "text-muted-foreground hover:bg-muted/70 hover:text-foreground"
                                  }`}
                                >
                                  <span className="truncate">{sub.label}</span>
                                  {typeof sub.count === "number" && sub.count > 0 && (
                                    <span className="shrink-0 rounded px-1.5 py-0.5 text-[10px] font-bold bg-muted text-foreground leading-none">
                                      {sub.count}
                                    </span>
                                  )}
                                </a>
                              );
                            })}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              ))}

              {(sidebarContribution?.extraSections || []).map((extraSec) => {
                const HeaderActionIcon = extraSec.headerAction?.icon;
                return (
                  <div key={extraSec.id} className="space-y-0.5">
                    <div className="flex items-center justify-between px-2.5 pb-0.5">
                      <span
                        data-testid="primary-sidebar-section-label"
                        className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground/85 truncate select-none"
                      >
                        {extraSec.label}
                      </span>
                      {extraSec.headerAction && HeaderActionIcon && (
                        <button
                          type="button"
                          onClick={extraSec.headerAction.onClick}
                          title={extraSec.headerAction.title}
                          aria-label={extraSec.headerAction.ariaLabel}
                          className="flex h-5 w-5 items-center justify-center rounded hover:bg-muted text-muted-foreground hover:text-foreground"
                        >
                          <HeaderActionIcon size={13} />
                        </button>
                      )}
                    </div>

                    {extraSec.items.length === 0 ? (
                      extraSec.emptyMessage && (
                        <div className="px-2.5 py-1 text-[11px] text-muted-foreground">
                          {extraSec.emptyMessage}
                        </div>
                      )
                    ) : (
                      extraSec.items.map((extraItem) => {
                        const ExtraIcon = extraItem.icon;
                        const extraActive =
                          pathname === extraItem.href ||
                          pathname.startsWith(`${extraItem.href}/`);
                        return (
                          <div
                            key={extraItem.id}
                            className={`group flex w-full items-center justify-between gap-1 rounded-md px-2.5 py-1.5 text-sm transition-all ${
                              extraActive
                                ? "bg-primary/10 text-primary font-semibold border-l-2 border-primary shadow-2xs"
                                : "text-muted-foreground hover:bg-muted/70 hover:text-foreground"
                            }`}
                          >
                            <a
                              href={extraItem.href}
                              title={extraItem.title || extraItem.label}
                              onClick={(e) => {
                                if (
                                  !e.metaKey &&
                                  !e.ctrlKey &&
                                  !e.shiftKey &&
                                  e.button === 0
                                ) {
                                  e.preventDefault();
                                  navigate(extraItem.href);
                                }
                              }}
                              className="flex flex-1 items-center gap-2.5 min-w-0 text-left"
                            >
                              <ExtraIcon
                                size={17}
                                stroke={extraActive ? 2 : 1.7}
                                className={`shrink-0 ${
                                  extraActive
                                    ? "text-primary"
                                    : "text-muted-foreground group-hover:text-foreground"
                                }`}
                              />
                              <span className="truncate leading-tight">{extraItem.label}</span>
                            </a>

                            <span className="flex items-center gap-0.5 shrink-0">
                              {typeof extraItem.count === "number" && extraItem.count > 0 && (
                                <span className="rounded px-1.5 py-0.5 text-[10px] font-bold bg-muted text-foreground leading-none">
                                  {extraItem.count}
                                </span>
                              )}
                              {(extraItem.actions || []).length > 0 && (
                                <span className="hidden group-hover:flex items-center gap-0.5">
                                  {extraItem.actions?.map((act) => {
                                    const ActIcon = act.icon;
                                    return (
                                      <button
                                        key={act.id}
                                        type="button"
                                        onClick={(e) => {
                                          e.preventDefault();
                                          e.stopPropagation();
                                          act.onClick();
                                        }}
                                        title={act.title}
                                        aria-label={act.ariaLabel}
                                        className="p-0.5 rounded hover:bg-background text-muted-foreground hover:text-foreground"
                                      >
                                        <ActIcon size={12} />
                                      </button>
                                    );
                                  })}
                                </span>
                              )}
                            </span>
                          </div>
                        );
                      })
                    )}
                  </div>
                );
              })}
              {showHomeDevEnvLink && devEnvUrl && (
                <div className="space-y-0.5">
                  <div
                    data-testid="primary-sidebar-section-label"
                    className="px-2.5 pb-0.5 text-[10px] font-bold uppercase tracking-wider text-muted-foreground/85 truncate select-none"
                  >
                    Ambiente
                  </div>
                  <a
                    href={devEnvUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    data-testid="sidebar-dev-environment-link"
                    title="Abrir Versão de Desenvolvimento em nova aba"
                    className="w-full flex items-center justify-between gap-2 px-2.5 py-1.5 [@media(max-height:860px)]:py-1 rounded-md border border-orange-300/80 bg-orange-50/80 text-sm font-medium text-orange-900 hover:bg-orange-100/90 dark:border-orange-500/35 dark:bg-orange-500/10 dark:text-orange-200 dark:hover:bg-orange-500/20 transition-all text-left group"
                  >
                    <span className="flex items-center gap-2.5 min-w-0">
                      <IconCode
                        size={18}
                        stroke={1.8}
                        className="shrink-0 text-orange-700 dark:text-orange-300"
                      />
                      <span className="truncate leading-tight">Desenvolvimento</span>
                    </span>
                    <IconExternalLink
                      size={14}
                      stroke={1.7}
                      className="shrink-0 text-orange-700/80 group-hover:text-orange-900 dark:text-orange-300/80 dark:group-hover:text-orange-100"
                    />
                  </a>
                </div>
              )}
            </nav>
          )}
        </div>

        {/* Sidebar Footer - Menu Contextual de Perfil do Usuário + Docs + Logout */}
        <div
          className={`border-t border-border bg-muted/20 flex shrink-0 ${
            sidebarCollapsed
              ? "flex-col items-center gap-1.5 px-1 py-2"
              : "items-center justify-between gap-1.5 px-2.5 py-2"
          }`}
        >
          {sidebarCollapsed ? (
            <>
              <a
                href="/conta/perfil"
                onClick={(e) => {
                  if (!e.metaKey && !e.ctrlKey && !e.shiftKey && e.button === 0) {
                    e.preventDefault();
                    openOrFocusAppTab("conta", "/conta/perfil", {
                      currentAppId: activeAppId,
                      onSameTabNavigate: (to) => navigate(to),
                    });
                  }
                }}
                title={`Abrir Minha Conta: ${user?.full_name || "Usuário"}${user?.email ? ` (${user.email})` : ""}`}
                className="h-7 w-7 rounded-full bg-primary/10 text-primary font-bold text-[11px] flex items-center justify-center shrink-0 border border-primary/20 overflow-hidden hover:ring-2 hover:ring-primary/40 transition-all"
              >
                {user?.avatar_url ? (
                  <img
                    src={user.avatar_url}
                    alt={user.full_name}
                    className="h-full w-full object-cover"
                  />
                ) : (
                  <span>{userInitials}</span>
                )}
              </a>

              <ActionMenu
                side="top"
                align="trigger-center"
                title="Menu da conta do usuário"
              >
                <ActionMenuItem
                  icon={<IconUserEdit size={14} />}
                  label="Minha Conta"
                  onClick={() =>
                    openOrFocusAppTab("conta", "/conta/perfil", {
                      currentAppId: activeAppId,
                      navigateToSliceHref: "/conta/perfil",
                      onSameTabNavigate: (to) => navigate(to),
                    })
                  }
                />
                {onOpenDocs && (
                  <ActionMenuItem
                    icon={<IconBook size={14} />}
                    label="Documentação"
                    onClick={onOpenDocs}
                  />
                )}
                <ActionMenuSeparator />
                <ActionMenuItem
                  icon={<IconLogout size={14} />}
                  label="Encerrar Sessão"
                  variant="danger"
                  onClick={logout}
                />
              </ActionMenu>
            </>
          ) : (
            <>
              <a
                href="/conta/perfil"
                onClick={(e) => {
                  if (!e.metaKey && !e.ctrlKey && !e.shiftKey && e.button === 0) {
                    e.preventDefault();
                    openOrFocusAppTab("conta", "/conta/perfil", {
                      currentAppId: activeAppId,
                      onSameTabNavigate: (to) => navigate(to),
                    });
                  }
                }}
                title="Abrir Minha Conta (/conta/perfil)"
                className="flex items-center gap-2 min-w-0 flex-1 rounded-md p-1 -m-1 hover:bg-muted/70 transition-colors group"
              >
                <div className="h-7 w-7 rounded-full bg-primary/10 text-primary font-bold text-[11px] flex items-center justify-center shrink-0 border border-primary/20 overflow-hidden group-hover:border-primary/50 transition-colors">
                  {user?.avatar_url ? (
                    <img
                      src={user.avatar_url}
                      alt={user.full_name}
                      className="h-full w-full object-cover"
                    />
                  ) : (
                    <span>{userInitials}</span>
                  )}
                </div>
                <div className="truncate min-w-0">
                  <p className="text-[11px] font-semibold truncate leading-tight group-hover:text-primary transition-colors">
                    {user?.full_name}
                  </p>
                  <p className="text-[9px] text-muted-foreground truncate leading-tight">
                    {user?.email}
                  </p>
                </div>
              </a>

              <div className="flex items-center gap-1 shrink-0">
                <ActionMenu
                  side="top"
                  align="trigger-center"
                  title="Menu da conta do usuário"
                >
                  <ActionMenuItem
                    icon={<IconUserEdit size={14} />}
                    label="Minha Conta"
                    onClick={() =>
                      openOrFocusAppTab("conta", "/conta/perfil", {
                        currentAppId: activeAppId,
                        navigateToSliceHref: "/conta/perfil",
                        onSameTabNavigate: (to) => navigate(to),
                      })
                    }
                  />
                  {onOpenDocs && (
                    <ActionMenuItem
                      icon={<IconBook size={14} />}
                      label="Documentação"
                      onClick={onOpenDocs}
                    />
                  )}
                  <ActionMenuSeparator />
                  <ActionMenuItem
                    icon={<IconLogout size={14} />}
                    label="Encerrar Sessão"
                    variant="danger"
                    onClick={logout}
                  />
                </ActionMenu>
              </div>
            </>
          )}
        </div>
      </aside>

      {/* Coluna Direita: Topbar existente no topo + [Sub-Sidebar Contextual | Main Content] abaixo da Topbar */}
      <div
        className={`flex-1 flex flex-col min-w-0 ${
          isFixedViewportApp ? "h-screen overflow-hidden" : ""
        }`}
        style={{
          ["--sf-shell-top-offset" as string]: "86px",
        }}
      >
        {/* ZONA 2.1: Topbar - Estilo Tabler (h-12 / 48px alinhado com Brand Header, z-40 acima da Barra de Abas) */}
        <header
          className={`h-12 sticky top-0 z-40 border-b backdrop-blur px-6 flex items-center justify-between gap-4 shrink-0 shadow-2xs ${
            isDevEnv
              ? "border-orange-300/80 bg-orange-100/95 text-slate-900"
              : "border-border bg-card/95"
          }`}
        >
          {/* Botão Colapsar/Expandir Sidebar Principal + Breadcrumb Contextual (App > Slice > Sub-página) */}
          <div className="flex items-center gap-2.5 text-xs min-w-0">
            <button
              type="button"
              onClick={toggleSidebarCollapsed}
              title={
                sidebarCollapsed
                  ? "Expandir barra lateral principal"
                  : "Recolher barra lateral principal"
              }
              aria-label={
                sidebarCollapsed
                  ? "Expandir barra lateral principal"
                  : "Recolher barra lateral principal"
              }
              className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-transparent transition-colors ${
                isDevEnv
                  ? "text-slate-700 hover:bg-orange-200/70 hover:text-slate-950"
                  : "text-muted-foreground hover:bg-muted hover:text-foreground"
              }`}
            >
              {sidebarCollapsed ? (
                <IconLayoutSidebarLeftExpand size={16} stroke={1.8} />
              ) : (
                <IconLayoutSidebarLeftCollapse size={16} stroke={1.8} />
              )}
            </button>

            <div
              className={`h-4 w-px shrink-0 ${
                isDevEnv ? "bg-orange-300/90" : "bg-border"
              }`}
            />

            <nav
              aria-label="Breadcrumb"
              data-testid="topbar-breadcrumb"
              className="flex items-center gap-2 truncate min-w-0"
            >
              {sidebarCollapsed && activeWorkspace && (
                <>
                  <span
                    className={`font-medium truncate ${
                      isDevEnv ? "text-slate-600" : "text-muted-foreground"
                    }`}
                  >
                    {activeWorkspace.name}
                  </span>
                  <IconChevronRight
                    size={14}
                    className={`shrink-0 ${
                      isDevEnv ? "text-slate-500" : "text-muted-foreground"
                    }`}
                    stroke={1.5}
                  />
                </>
              )}
              {breadcrumbCrumbs.map((crumb, idx) => {
                const isLast = idx === breadcrumbCrumbs.length - 1;
                return (
                  <React.Fragment key={crumb.key}>
                    {idx > 0 && (
                      <IconChevronRight
                        size={14}
                        className={`shrink-0 ${
                          isDevEnv ? "text-slate-500" : "text-muted-foreground"
                        }`}
                        stroke={1.5}
                      />
                    )}
                    {!isLast && crumb.href ? (
                      <a
                        href={crumb.href}
                        onClick={(e) => {
                          if (!e.metaKey && !e.ctrlKey && !e.shiftKey && e.button === 0) {
                            e.preventDefault();
                            navigate(crumb.href!);
                          }
                        }}
                        className={`font-medium truncate transition-colors hover:underline ${
                          isDevEnv
                            ? "text-slate-600 hover:text-slate-950"
                            : "text-muted-foreground hover:text-foreground"
                        }`}
                      >
                        {crumb.label}
                      </a>
                    ) : (
                      <span
                        aria-current={isLast ? "page" : undefined}
                        className={`truncate ${
                          isLast
                            ? `font-semibold ${
                                isDevEnv ? "text-slate-900" : "text-foreground"
                              }`
                            : `font-medium ${
                                isDevEnv ? "text-slate-600" : "text-muted-foreground"
                              }`
                        }`}
                      >
                        {crumb.label}
                      </span>
                    )}
                  </React.Fragment>
                );
              })}
            </nav>
          </div>

          {/* Indicador Centralizado de Ambiente de Desenvolvimento (Ativo em dev-* / localhost) */}
          {isDevEnv && (
            <div
              data-testid="dev-environment-indicator"
              className="flex items-center gap-1.5 text-xs font-semibold text-orange-900 select-none shrink-0"
              title="Ambiente de desenvolvimento e homologação (dev-*)"
            >
              <IconCode size={15} stroke={2} className="text-orange-700 shrink-0" />
              <span>Versão de Desenvolvimento</span>
            </div>
          )}

          {/* Menu de Apps (Ladrilho estilo Google + Busca Ctrl+K), Envio Rápido, Alternador de Tema, Idioma e Notificações */}
          <div className="flex items-center gap-2 shrink-0">
            {activeWorkspace && (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                data-testid="topbar-quick-share-btn"
                onClick={() => {
                  setHasOpenedQuickShare(true);
                  setIsQuickShareOpen(true);
                }}
                title="Enviar imagem ou texto e gerar link rápido (Arquivos)"
                aria-label="Enviar imagem ou texto e gerar link"
                className={`h-8 w-8 p-0 bg-transparent ${
                  isDevEnv
                    ? "text-slate-700 hover:bg-orange-200/70 hover:text-slate-950"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                <IconUpload size={17} stroke={1.6} />
              </Button>
            )}

            <AppLauncher
              apps={launcherApps}
              features={launcherFeatures}
              activeAppId={activeAppId}
              activeFeatureId={activeTab}
              onNavigate={(to) => navigate(to)}
              onOpenDocs={onOpenDocs}
              triggerClassName={
                isDevEnv
                  ? "text-slate-700 hover:bg-orange-200/70 hover:text-slate-950"
                  : undefined
              }
            />

            {/* Terminal de Agentes — Drawer TUI Global (apenas Owner / Admin) */}
            {LazyAgentTerminalDrawer &&
              activeWorkspace &&
              (activeWorkspace.role === "owner" || activeWorkspace.role === "admin") && (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  data-testid="topbar-agent-terminal-btn"
                  onClick={() => {
                    setHasOpenedAgentDrawer(true);
                    setIsAgentDrawerOpen((prev) => !prev);
                  }}
                  title="Terminal de Agentes"
                  aria-label="Terminal de Agentes"
                  className={`h-8 w-8 p-0 bg-transparent ${
                    isAgentDrawerOpen
                      ? "text-primary bg-primary/10"
                      : isDevEnv
                        ? "text-slate-700 hover:bg-orange-200/70 hover:text-slate-950"
                        : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  <IconRobotFace size={18} stroke={1.6} />
                </Button>
              )}

            {/* Modo Design Direto na Tela (exclusivo dev-sf, zero bytes em produção) */}
            {typeof __SF_DESIGN_MODE__ !== "undefined" &&
              __SF_DESIGN_MODE__ &&
              canUseDesignMode && (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  data-testid="topbar-design-mode-btn"
                  onClick={() => {
                    setHasOpenedDesignMode(true);
                    setIsDesignModeOpen((prev) => !prev);
                  }}
                  title="Modo Design (Alt + D)"
                  aria-label="Modo Design"
                  className={`h-8 w-8 p-0 bg-transparent ${
                    isDesignModeOpen
                      ? "text-primary bg-primary/15 ring-1 ring-primary/40"
                      : "text-slate-700 hover:bg-orange-200/70 hover:text-slate-950"
                  }`}
                >
                  <IconBrush size={17} stroke={1.7} />
                </Button>
              )}

            {/* Alternador Claro / Escuro */}
            <Button
              variant="ghost"
              size="sm"
              className={`h-8 w-8 p-0 bg-transparent ${
                isDevEnv
                  ? "text-slate-700 hover:bg-orange-200/70 hover:text-slate-950"
                  : "text-muted-foreground hover:text-foreground"
              }`}
              onClick={toggleLightDark}
              title={isDark ? "Alternar para modo claro" : "Alternar para modo escuro"}
            >
              {isDark ? <IconSun size={17} stroke={1.5} /> : <IconMoon size={17} stroke={1.5} />}
            </Button>

            <LanguageSwitcher
              className={
                isDevEnv
                  ? "text-slate-700 hover:bg-orange-200/70 hover:text-slate-950"
                  : ""
              }
            />
            <NotificationBell
              onOpenFullView={() => navigate("/notifs")}
              triggerClassName={
                isDevEnv
                  ? "text-slate-700 hover:bg-orange-200/70 hover:text-slate-950"
                  : ""
              }
            />
          </div>
        </header>

        {/* ZONA 2.2: Barra de Abas Internas estilo menu dinâmico (38px / h-[38px], sempre fixa abaixo da Topbar com botão hambúrguer canônico à direita) */}
        <SessionAppTabBar
          sessionTabs={sessionTabs}
          activeAppId={activeAppId}
          workspaceId={activeWorkspace?.id}
          hasConversaInboxFeature={accessibleFeatures.some((f) => f.id === "conversa_inbox")}
          hasConversaGroupsFeature={accessibleFeatures.some((f) => f.id === "conversa_groups")}
          hasDevTasksFeature={hasDevTasksFeature}
          hasWebmailFeature={accessibleFeatures.some((f) => f.appId === "email")}
          devTasksCounts={devTasksCounts}
          onNavigate={(to) => navigate(to)}
          onCloseTab={handleCloseAppTab}
        />

        {/* Área abaixo da Topbar e Barra de Abas: Sub-Sidebar Contextual + Dynamic Body */}
        <div
          className={`flex-1 flex min-w-0 ${
            isFixedViewportApp ? "min-h-0 overflow-hidden" : ""
          }`}
        >
          {activeFeature?.customShellLayout && activeWorkspace ? (
            <ErrorBoundary
              key={activeFeature.id}
              fallbackTitle="Falha ao carregar visão"
            >
              {renderActiveView()}
            </ErrorBoundary>
          ) : (
            <>
              {activeFeature?.subNav && activeFeature.subNav.length > 0 && activeWorkspace && (
                <SecondarySidebar
                  title={activeFeature.label}
                  featureSlug={getFeatureBasePath(activeFeature).replace(/^\//, "")}
                  icon={activeFeature.icon}
                  groups={activeFeature.subNav}
                  activeSubId={activeSubItem?.id || routeResolution.subSegment || ""}
                  onNavigate={(to) => navigate(to)}
                  searchPlaceholder={
                    activeFeature.subNavSearchPlaceholder || "Filtrar seção..."
                  }
                  itemCounters={
                    activeFeature.id === "dev_tasks" ? devTasksSubNavCounters : undefined
                  }
                  className="top-[86px] h-[calc(100vh-86px)]"
                />
              )}

              <main
                data-fullscreen={isPageFullscreen ? "true" : undefined}
                className={`px-6 pt-4 pb-6 bg-background min-w-0 ${
                  isPageFullscreen
                    ? "fixed inset-0 m-0 z-[45] h-screen w-screen overflow-y-auto"
                    : "relative flex-1"
                }`}
              >
                <div className="w-full max-w-none space-y-6">
                  {!activeWorkspace ? (
                    <Card className="text-center py-16 border-border shadow-sm">
                      <CardHeader>
                        <CardTitle className="text-xl font-bold">
                          Nenhum Workspace Selecionado
                        </CardTitle>
                        <CardDescription>
                          Crie ou selecione um tenant na barra lateral para começar a gerenciar sua
                          aplicação.
                        </CardDescription>
                      </CardHeader>
                      <CardContent>
                        <Button onClick={() => setIsCreatingWs(true)} className="gap-1.5 shadow-sm">
                          <IconPlus size={16} stroke={2} /> Criar Workspace
                        </Button>
                      </CardContent>
                    </Card>
                  ) : (
                    <ErrorBoundary
                      key={activeFeature?.id || "default"}
                      fallbackTitle="Falha ao carregar visão"
                    >
                      {renderActiveView()}
                    </ErrorBoundary>
                  )}
                </div>
              </main>
            </>
          )}
        </div>
      </div>

      {activeWorkspace && (hasOpenedQuickShare || isQuickShareOpen) && (
        <React.Suspense fallback={null}>
          <LazyAttachmentModal
            open={isQuickShareOpen}
            onClose={() => setIsQuickShareOpen(false)}
            workspaceId={activeWorkspace.id}
            quickShareMode={true}
          />
        </React.Suspense>
      )}

      {LazyAgentTerminalDrawer &&
        activeWorkspace &&
        (activeWorkspace.role === "owner" || activeWorkspace.role === "admin") &&
        (hasOpenedAgentDrawer || isAgentDrawerOpen) && (
          <React.Suspense fallback={null}>
            <LazyAgentTerminalDrawer
              open={isAgentDrawerOpen}
              onClose={() => setIsAgentDrawerOpen(false)}
            />
          </React.Suspense>
        )}

      {LazyVoiceCallsGlobalOverlay &&
      activeWorkspace &&
      activeWorkspace.role !== "viewer" &&
      accessibleFeatures.some((f) => f.id === "conversa_inbox") ? (
        <React.Suspense fallback={null}>
          <LazyVoiceCallsGlobalOverlay />
        </React.Suspense>
      ) : null}
      {typeof __SF_DESIGN_MODE__ !== "undefined" &&
        __SF_DESIGN_MODE__ &&
        LazyDesignModeRoot &&
        canUseDesignMode &&
        (hasOpenedDesignMode || isDesignModeOpen) && (
          <React.Suspense fallback={null}>
            <LazyDesignModeRoot
              active={isDesignModeOpen}
              onClose={() => setIsDesignModeOpen(false)}
            />
          </React.Suspense>
        )}

      <ShellDrawerHost />
    </div>
    </ShellDrawerProvider>
  );
};

export const DashboardLayout: React.FC<DashboardLayoutProps> = (props) => (
  <BreadcrumbProvider>
    <PageFullscreenProvider>
      <DashboardLayoutInner {...props} />
    </PageFullscreenProvider>
  </BreadcrumbProvider>
);
