import React, { useEffect, useRef } from "react";
import { IconBolt, IconBook } from "@tabler/icons-react";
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
import { ErrorBoundary } from "./components/ErrorBoundary";
import { useGlobalSaveShortcut } from "./components/ui/button";
import { AuthForms } from "./features/auth/AuthForms";
import { WorkspaceProvider } from "./features/workspaces/WorkspaceContext";

const LazyDashboardLayout = React.lazy(() =>
  import("./features/dashboard/DashboardLayout").then((m) => ({
    default: m.DashboardLayout,
  }))
);
const LazyDocsViewer = React.lazy(() =>
  import("./features/docs/DocsViewer").then((m) => ({
    default: m.DocsViewer,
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

const AUTH_SLUGS = new Set(["login", "entrar", "registro", "register", "criar-conta"]);
const DOCS_SLUGS = new Set(["docs", "manual"]);
const PUBLIC_AUTO_CADASTRO_SLUGS = new Set(["auto-cadastro", "cadastro-pessoa"]);
const PUBLIC_SKILLS_SLUGS = new Set(["catalogo-skills"]);

function isSkillsHostname(): boolean {
  if (typeof window === "undefined") return false;
  const host = (window.location.hostname || "").trim().toLowerCase();
  return host.startsWith("skills.") || host.startsWith("dev-skills.");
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

const LoadingScreen: React.FC = () => (
  <div className="flex h-screen items-center justify-center bg-background">
    <div className="flex flex-col items-center space-y-3">
      <div className="h-10 w-10 animate-spin rounded-full border-4 border-primary border-t-transparent" />
      <p className="text-sm font-medium text-muted-foreground">Iniciando SoftForge...</p>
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
  const previousAppPathRef = useRef<string>("/");

  useEffect(() => {
    if (isPublicAutoCadastro || isPublicSkills) return;
    if (!isDocsRoute && !isAuthRoute && pathname !== "/") {
      previousAppPathRef.current = pathname;
    }
    const cachedColor = readCachedPublicBranding()?.primary_color;
    if (isDocsRoute) {
      updateDocumentFavicon(IconBook, cachedColor);
    } else if (isAuthRoute || !user) {
      updateDocumentFavicon(IconBolt, cachedColor);
    }
  }, [pathname, isDocsRoute, isAuthRoute, isPublicAutoCadastro, isPublicSkills, user]);

  // Garante que rotas públicas (/docs, /auto-cadastro, /login) também apliquem a cor primária do tenant
  useEffect(() => {
    const cached = readCachedPublicBranding();
    if (cached?.primary_color) {
      applyPrimaryColorToDom(cached.primary_color, cached.border_radius, cached.font_scale);
    }
    if ((!user || isDocsRoute || isPublicAutoCadastro) && typeof window !== "undefined" && typeof window.fetch === "function") {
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
          if (isDocsRoute) {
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
  }, [user, isDocsRoute, isAuthRoute, isPublicAutoCadastro]);

  useEffect(() => {
    if (isLoading || isDocsRoute || isPublicAutoCadastro || isPublicSkills) return;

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
  }, [user, isLoading, isDocsRoute, isAuthRoute, isPublicAutoCadastro, isPublicSkills, pathname, navigate]);

  const openDocs = () => {
    navigate("/docs/inicio-rapido");
  };

  const closeDocs = () => {
    if (!user) {
      navigate("/login");
      return;
    }
    const backTarget =
      previousAppPathRef.current && previousAppPathRef.current !== "/"
        ? previousAppPathRef.current
        : "/home/inicio";
    navigate(backTarget);
  };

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

  if (isDocsRoute) {
    return (
      <React.Suspense fallback={<LoadingScreen />}>
        <LazyDocsViewer onClose={closeDocs} />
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
