import React, { useEffect, useMemo, useRef } from "react";
import { IconBolt, IconBook, IconCar } from "@tabler/icons-react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { I18nProvider, LanguageSwitcher } from "./core/i18n";
import { RouterProvider, updateDocumentFavicon, useRouter } from "./core/router";
import {
  applyPrimaryColorToDom,
  readCachedPublicBranding,
  ThemeProvider,
  useTheme,
  writeCachedPublicBranding,
} from "./core/theme";
import { AuthProvider, useAuth } from "./features/auth/AuthContext";
import { AppVersionUpdateBanner } from "./components/AppVersionUpdateBanner";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { useGlobalSaveShortcut } from "./components/ui/button";
import { AuthForms } from "./features/auth/AuthForms";
import { WorkspaceProvider } from "./features/workspaces/WorkspaceContext";

const LazyDashboardLayout = React.lazy(() =>
  import("./features/dashboard/DashboardLayout").then((m) => ({
    default: m.DashboardLayout,
  }))
);
const LazyPessoasPublicAutoCadastroPage = React.lazy(() =>
  import("./features/pessoas_todas/PessoasPublicAutoCadastroPage").then((m) => ({
    default: m.PessoasPublicAutoCadastroPage,
  }))
);
const LazyPublicSkillsHubPage = React.lazy(() =>
  import("./features/skills/PublicSkillsHubPage").then((m) => ({
    default: m.PublicSkillsHubPage,
  }))
);

const EmptyDocsPortal: React.FC = () => null;
const EmptyCarrozComponent: React.FC = () => null;

// Carregamento seguro para Deletion Test (prune_slices.py --minimal remove features/docs e features/carroz)
const publicDocsModules = import.meta.glob<{
  PublicDocsPortalPage: React.ComponentType;
}>("./features/docs/PublicDocsPortalPage.tsx");

const carrozPortalModules = import.meta.glob<{
  PublicCarrozPortalPage: React.ComponentType;
}>("./features/carroz/PublicCarrozPortalPage.tsx");

const carrozAuthModules = import.meta.glob<{
  CarrozAuthPage: React.ComponentType;
}>("./features/carroz/CarrozAuthPage.tsx");

const carrozShellModules = import.meta.glob<{
  CarrozShellLayout: React.ComponentType;
}>("./features/carroz/CarrozShellLayout.tsx");

const LazyPublicCarrozPortalPage = React.lazy(async (): Promise<{ default: React.ComponentType }> => {
  const loader = carrozPortalModules["./features/carroz/PublicCarrozPortalPage.tsx"];
  if (!loader) return { default: EmptyCarrozComponent };
  const mod = await loader();
  return { default: mod.PublicCarrozPortalPage };
});

const LazyCarrozAuthPage = React.lazy(async (): Promise<{ default: React.ComponentType }> => {
  const loader = carrozAuthModules["./features/carroz/CarrozAuthPage.tsx"];
  if (!loader) return { default: EmptyCarrozComponent };
  const mod = await loader();
  return { default: mod.CarrozAuthPage };
});

const LazyCarrozShellLayout = React.lazy(async (): Promise<{ default: React.ComponentType }> => {
  const loader = carrozShellModules["./features/carroz/CarrozShellLayout.tsx"];
  if (!loader) return { default: EmptyCarrozComponent };
  const mod = await loader();
  return { default: mod.CarrozShellLayout };
});

const LazyPublicDocsPortalPage = React.lazy(async (): Promise<{ default: React.ComponentType }> => {
  const loader = publicDocsModules["./features/docs/PublicDocsPortalPage.tsx"];
  if (!loader) {
    return { default: EmptyDocsPortal };
  }
  const mod = await loader();
  return { default: mod.PublicDocsPortalPage };
});

const AUTH_SLUGS = new Set(["login", "entrar", "registro", "register", "criar-conta", "cadastro"]);
const CARROZ_PANEL_SLUGS = new Set(["painel"]);
const DOCS_SLUGS = new Set(["docs", "manual"]);
const PUBLIC_AUTO_CADASTRO_SLUGS = new Set(["c", "auto-cadastro", "cadastro-pessoa"]);
const PUBLIC_SKILLS_SLUGS = new Set(["catalogo-skills"]);
const PUBLIC_DOCS_PREVIEW_SLUGS = new Set(["portal-docs"]);

function isSkillsHostname(): boolean {
  if (typeof window === "undefined") return false;
  const host = (window.location.hostname || "").trim().toLowerCase();
  return host.startsWith("skills.") || host.startsWith("dev-skills.");
}

function isDocsHostname(): boolean {
  if (typeof window === "undefined") return false;
  const host = (window.location.hostname || "").trim().toLowerCase();
  return host.startsWith("docs.") || host.startsWith("dev-docs.");
}

function isCarrozHostname(): boolean {
  if (typeof window === "undefined") return false;
  const host = (window.location.hostname || "").trim().toLowerCase();
  return host.startsWith("carroz.") || host.startsWith("dev-carroz.");
}

function resolveDocsPortalOriginFromWindow(): string | null {
  if (typeof window === "undefined") return null;
  const host = (window.location.hostname || "").trim().toLowerCase();
  const protocol = window.location.protocol || "https:";
  if (!host || host === "localhost" || host === "127.0.0.1") {
    return null;
  }
  if (host.startsWith("docs.") || host.startsWith("dev-docs.")) {
    return window.location.origin;
  }
  if (host.startsWith("dev-sf.") || host.startsWith("dev-softforge.")) {
    return `${protocol}//${host.replace(/^dev-(?:sf|softforge)\./, "dev-docs.")}`;
  }
  if (host.startsWith("sf.") || host.startsWith("softforge.")) {
    return `${protocol}//${host.replace(/^(?:sf|softforge)\./, "docs.")}`;
  }
  if (host.startsWith("dev-")) {
    return `${protocol}//dev-docs.${host.slice(4)}`;
  }
  return `${protocol}//docs.${host}`;
}
const REDIRECT_STORAGE_KEY = "softforge_redirect_after_login";

function extractAutoCadastroToken(pathname: string, search: string): string | null {
  try {
    const rawSearch =
      search || (typeof window !== "undefined" ? window.location.search : "");
    if (rawSearch) {
      const params = new URLSearchParams(rawSearch);
      const qToken = params.get("auto_cadastro")?.trim();
      if (qToken) return qToken;
    }
  } catch {
    // ignore
  }

  const rawParts = (pathname || "").split("/").filter(Boolean);
  if (
    rawParts.length >= 2 &&
    PUBLIC_AUTO_CADASTRO_SLUGS.has(rawParts[0].toLowerCase())
  ) {
    return decodeURIComponent(rawParts[1].trim());
  }
  return null;
}

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 1000 * 60 * 5, // 5 minutos
      retry: 1,
    },
  },
});

const LoadingScreen: React.FC<{ label?: string }> = ({ label = "Iniciando SoftForge..." }) => (
  <div className="flex h-screen items-center justify-center bg-background">
    <div className="flex flex-col items-center space-y-3">
      <div className="h-10 w-10 animate-spin rounded-full border-4 border-primary border-t-transparent" />
      <p className="text-sm font-medium text-muted-foreground">{label}</p>
    </div>
  </div>
);

const AuthenticatedShell: React.FC<{ onOpenDocs: () => void }> = ({ onOpenDocs }) => {
  const { isThemeReady } = useTheme();
  if (!isThemeReady) {
    return <LoadingScreen />;
  }
  return (
    <React.Suspense fallback={<LoadingScreen />}>
      <LazyDashboardLayout onOpenDocs={onOpenDocs} />
    </React.Suspense>
  );
};

const AppContent: React.FC = () => {
  useGlobalSaveShortcut();
  const { user, isLoading } = useAuth();
  const { pathname, search, segments, navigate } = useRouter();
  const firstSegment = segments[0] || "";
  const isDocsRoute = DOCS_SLUGS.has(firstSegment);
  const isAuthRoute = AUTH_SLUGS.has(firstSegment);
  const autoCadastroToken = extractAutoCadastroToken(pathname, search);
  const isPublicAutoCadastro = Boolean(autoCadastroToken);
  const isPublicSkills = isSkillsHostname() || PUBLIC_SKILLS_SLUGS.has(firstSegment);
  const isPublicDocs = isDocsHostname() || PUBLIC_DOCS_PREVIEW_SLUGS.has(firstSegment);
  const isCarrozHost = isCarrozHostname();
  const isCarrozPanelRoute = isCarrozHost && CARROZ_PANEL_SLUGS.has(firstSegment);
  const previousAppPathRef = useRef<string>("/");

  const docsRedirectTarget = useMemo(() => {
    if (!isDocsRoute || isPublicDocs) return null;
    const origin = resolveDocsPortalOriginFromWindow();
    if (!origin) return null;
    const subSlug = segments.slice(1).join("/");
    return subSlug ? `${origin}/developers/${subSlug}` : `${origin}/developers`;
  }, [isDocsRoute, isPublicDocs, segments]);

  useEffect(() => {
    if (docsRedirectTarget && typeof window !== "undefined") {
      window.location.replace(docsRedirectTarget);
    }
  }, [docsRedirectTarget]);

  useEffect(() => {
    if (isCarrozHost) {
      updateDocumentFavicon(IconCar, "#09090b");
      return;
    }
    if (isPublicAutoCadastro || isPublicSkills) return;
    if (!isDocsRoute && !isPublicDocs && !isAuthRoute && pathname !== "/") {
      previousAppPathRef.current = pathname;
    }
    const cachedColor = readCachedPublicBranding()?.primary_color;
    if (isDocsRoute || isPublicDocs) {
      updateDocumentFavicon(IconBook, cachedColor);
    } else if (isAuthRoute || !user) {
      updateDocumentFavicon(IconBolt, cachedColor);
    }
  }, [pathname, isDocsRoute, isPublicDocs, isAuthRoute, isPublicAutoCadastro, isPublicSkills, user]);

  // Garante que rotas públicas (/docs, docs.redepronta.com, /auto-cadastro, /login) também apliquem a cor primária do tenant
  useEffect(() => {
    if (isCarrozHost) return;
    const cached = readCachedPublicBranding();
    if (cached?.primary_color) {
      applyPrimaryColorToDom(cached.primary_color, cached.border_radius, cached.font_scale);
    }
    if ((!user || isDocsRoute || isPublicDocs || isPublicAutoCadastro) && typeof window !== "undefined" && typeof window.fetch === "function") {
      let active = true;
      Promise.resolve(
        window.fetch("/api/v1/system/public-branding", {
          headers: { Accept: "application/json" },
        })
      )
        .then((res) => (res && res.ok ? res.json() : null))
        .then((data) => {
          if (!active || !data || typeof data !== "object" || !data.primary_color) return;
          writeCachedPublicBranding(data);
          if (isDocsRoute || isPublicDocs) {
            updateDocumentFavicon(IconBook, data.primary_color);
          } else if (isAuthRoute || isPublicAutoCadastro || !user) {
            updateDocumentFavicon(IconBolt, data.primary_color);
          }
        })
        .catch(() => {
          // ignore
        });
      return () => {
        active = false;
      };
    }
  }, [user, isDocsRoute, isPublicDocs, isAuthRoute, isPublicAutoCadastro]);

  useEffect(() => {
    if (isCarrozHost) {
      if (isLoading) return;
      if (isCarrozPanelRoute && !user) {
        navigate("/entrar", { replace: true });
      } else if (isAuthRoute && user) {
        navigate("/painel", { replace: true });
      }
      return;
    }

    if (isLoading || isDocsRoute || isPublicDocs || isPublicAutoCadastro || isPublicSkills) return;

    if (!user) {
      if (!isAuthRoute) {
        if (pathname !== "/" && typeof window !== "undefined") {
          sessionStorage.setItem(REDIRECT_STORAGE_KEY, pathname);
        }
        navigate("/login", { replace: true });
      }
      return;
    }

    // Usuário autenticado que está em /login ou /registro -> redireciona para a rota pretendida ou raiz
    if (isAuthRoute) {
      let target = "/";
      if (typeof window !== "undefined") {
        const saved = sessionStorage.getItem(REDIRECT_STORAGE_KEY);
        if (saved && !AUTH_SLUGS.has(saved.replace(/^\//, "").split("/")[0])) {
          target = saved;
        }
        sessionStorage.removeItem(REDIRECT_STORAGE_KEY);
      }
      navigate(target, { replace: true });
    }
  }, [user, isLoading, isDocsRoute, isPublicDocs, isAuthRoute, isPublicAutoCadastro, isPublicSkills, pathname, navigate]);

  const openDocs = () => {
    const origin = resolveDocsPortalOriginFromWindow();
    if (origin && typeof window !== "undefined") {
      window.open(`${origin}/developers`, "_blank", "noopener,noreferrer");
      return;
    }
    navigate("/portal-docs/developers");
  };

  if (isCarrozHost) {
    if (isAuthRoute) {
      return (
        <React.Suspense fallback={<LoadingScreen label="Carregando Carroz..." />}>
          <LazyCarrozAuthPage />
        </React.Suspense>
      );
    }
    if (isCarrozPanelRoute) {
      if (isLoading || !user) {
        return <LoadingScreen label="Carregando Carroz..." />;
      }
      return (
        <WorkspaceProvider>
          <React.Suspense fallback={<LoadingScreen label="Carregando Carroz..." />}>
            <LazyCarrozShellLayout />
          </React.Suspense>
        </WorkspaceProvider>
      );
    }
    return (
      <React.Suspense fallback={<LoadingScreen label="Carregando Carroz..." />}>
        <LazyPublicCarrozPortalPage />
      </React.Suspense>
    );
  }

  if (autoCadastroToken) {
    return (
      <React.Suspense fallback={<LoadingScreen />}>
        <LazyPessoasPublicAutoCadastroPage token={autoCadastroToken} />
      </React.Suspense>
    );
  }

  if (isPublicSkills) {
    return (
      <React.Suspense fallback={<LoadingScreen />}>
        <LazyPublicSkillsHubPage />
      </React.Suspense>
    );
  }

  if (docsRedirectTarget) {
    return <LoadingScreen />;
  }

  if (isPublicDocs || isDocsRoute) {
    return (
      <React.Suspense fallback={<LoadingScreen />}>
        <LazyPublicDocsPortalPage />
      </React.Suspense>
    );
  }

  if (isLoading) {
    return <LoadingScreen />;
  }

  if (!user) {
    return (
      <div className="relative min-h-screen">
        <div className="fixed top-4 right-4 z-50">
          <LanguageSwitcher />
        </div>
        <AuthForms onOpenDocs={openDocs} />
      </div>
    );
  }

  return (
    <WorkspaceProvider>
      <ThemeProvider>
        <AuthenticatedShell onOpenDocs={openDocs} />
        <AppVersionUpdateBanner />
      </ThemeProvider>
    </WorkspaceProvider>
  );
};

export const App: React.FC = () => {
  return (
    <QueryClientProvider client={queryClient}>
      <I18nProvider>
        <RouterProvider>
          <AuthProvider>
            <ErrorBoundary fallbackTitle="Falha ao carregar interface">
              <AppContent />
            </ErrorBoundary>
          </AuthProvider>
        </RouterProvider>
      </I18nProvider>
    </QueryClientProvider>
  );
};

export default App;
