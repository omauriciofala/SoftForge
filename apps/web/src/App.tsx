import React, { useEffect, useMemo, useRef } from "react";
import { IconBolt, IconBook, IconCar, IconExternalLink, IconLogout, IconMountain } from "@tabler/icons-react";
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
import { Button, useGlobalSaveShortcut } from "./components/ui/button";
import { AuthForms } from "./features/auth/AuthForms";
import { useWorkspaces, WorkspaceProvider } from "./features/workspaces/WorkspaceContext";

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
const LazyPublicRdoPage = React.lazy(() =>
  import("./features/tickets_chamados/PublicRdoPage").then((m) => ({
    default: m.PublicRdoPage,
  }))
);
const LazyPublicSkillsHubPage = React.lazy(() =>
  import("./features/skills/PublicSkillsHubPage").then((m) => ({
    default: m.PublicSkillsHubPage,
  }))
);

const EmptyDocsPortal: React.FC = () => null;

// Carregamento seguro para Deletion Test (prune_slices.py --minimal remove features/docs)
const publicDocsModules = import.meta.glob<{
  PublicDocsPortalPage: React.ComponentType;
}>("./features/docs/PublicDocsPortalPage.tsx");

const LazyPublicDocsPortalPage = React.lazy(async (): Promise<{ default: React.ComponentType }> => {
  const loader = publicDocsModules["./features/docs/PublicDocsPortalPage.tsx"];
  if (!loader) {
    return { default: EmptyDocsPortal };
  }
  const mod = await loader();
  return { default: mod.PublicDocsPortalPage };
});

const AUTH_SLUGS = new Set(["login", "entrar", "registro", "register", "criar-conta", "cadastro"]);
const DOCS_SLUGS = new Set(["docs", "manual"]);
const PUBLIC_AUTO_CADASTRO_SLUGS = new Set(["c", "auto-cadastro", "cadastro-pessoa"]);
const PUBLIC_RDO_SLUGS = new Set(["rdo"]);
const PUBLIC_SKILLS_SLUGS = new Set(["catalogo-skills"]);
const PUBLIC_DOCS_PREVIEW_SLUGS = new Set(["portal-docs"]);

function isSkillsHostname(): boolean {
  if (typeof window === "undefined") return false;
  const host = (window.location.hostname || "").trim().toLowerCase();
  return (
    host.startsWith("skills.") ||
    host.startsWith("dev2-skills.") ||
    host.startsWith("dev-skills.")
  );
}

function isDocsHostname(): boolean {
  if (typeof window === "undefined") return false;
  const host = (window.location.hostname || "").trim().toLowerCase();
  return (
    host.startsWith("docs.") ||
    host.startsWith("dev2-docs.") ||
    host.startsWith("dev-docs.")
  );
}

function resolveDocsPortalOriginFromWindow(): string | null {
  if (typeof window === "undefined") return null;
  const host = (window.location.hostname || "").trim().toLowerCase();
  const protocol = window.location.protocol || "https:";
  if (!host || host === "localhost" || host === "127.0.0.1") {
    return null;
  }
  if (
    host.startsWith("docs.") ||
    host.startsWith("dev2-docs.") ||
    host.startsWith("dev-docs.")
  ) {
    return window.location.origin;
  }
  if (
    host.startsWith("dev2-sf.") ||
    host.startsWith("dev2-softforge.") ||
    host.startsWith("dev-sf.") ||
    host.startsWith("dev-softforge.")
  ) {
    return `${protocol}//${host.replace(/^dev2?-(?:sf|softforge)\./, "dev2-docs.")}`;
  }
  if (host.startsWith("sf.") || host.startsWith("softforge.")) {
    return `${protocol}//${host.replace(/^(?:sf|softforge)\./, "docs.")}`;
  }
  if (host.startsWith("dev2-")) {
    return `${protocol}//dev2-docs.${host.slice(5)}`;
  }
  if (host.startsWith("dev-")) {
    return `${protocol}//dev2-docs.${host.slice(4)}`;
  }
  return `${protocol}//docs.${host}`;
}

export function resolveCarrozOriginFromWindow(): string {
  if (typeof window === "undefined") return "http://localhost:5175";
  const host = (window.location.hostname || "").trim().toLowerCase();
  const protocol = window.location.protocol || "https:";
  if (!host || host === "localhost" || host === "127.0.0.1") {
    return "http://localhost:5175";
  }
  if (
    host.startsWith("dev2-sf.") ||
    host.startsWith("dev2-softforge.") ||
    host.startsWith("dev-sf.") ||
    host.startsWith("dev-softforge.")
  ) {
    return `${protocol}//${host.replace(/^dev2?-(?:sf|softforge)\./, "dev2-carroz.")}`;
  }
  if (host.startsWith("sf.") || host.startsWith("softforge.")) {
    return `${protocol}//${host.replace(/^(?:sf|softforge)\./, "carroz.")}`;
  }
  if (host.startsWith("dev2-")) {
    return `${protocol}//dev2-carroz.${host.slice(5)}`;
  }
  if (host.startsWith("dev-")) {
    return `${protocol}//dev2-carroz.${host.slice(4)}`;
  }
  return `${protocol}//carroz.${host}`;
}

export function resolveLegendariosOriginFromWindow(): string {
  if (typeof window === "undefined") return "http://localhost:5173/dashboard";
  const host = (window.location.hostname || "").trim().toLowerCase();
  const protocol = window.location.protocol || "https:";
  if (!host || host === "localhost" || host === "127.0.0.1") {
    return "http://localhost:5173/dashboard";
  }
  if (
    host.startsWith("dev2-sf.") ||
    host.startsWith("dev2-softforge.") ||
    host.startsWith("dev2-") ||
    host.startsWith("dev-sf.") ||
    host.startsWith("dev-softforge.") ||
    host.startsWith("dev-")
  ) {
    return "https://dev2-valedasmesas.agy1.redepronta.com/dashboard";
  }
  return `${protocol}//valedasmesas.com/dashboard`;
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

function extractRdoAccessCode(pathname: string): string | null {
  const rawParts = (pathname || "").split("/").filter(Boolean);
  if (rawParts.length >= 2 && PUBLIC_RDO_SLUGS.has(rawParts[0].toLowerCase())) {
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

export const AuthenticatedShell: React.FC<{ onOpenDocs: () => void }> = ({ onOpenDocs }) => {
  const { user, logout } = useAuth();
  const { workspaces, hasInitialized, isLoading } = useWorkspaces();
  const { isThemeReady } = useTheme();

  if (!hasInitialized || (isLoading && workspaces.length === 0)) {
    return <LoadingScreen />;
  }

  const isRestrictedToAllowedModules = Boolean(
    user &&
      !user.is_superuser &&
      workspaces.length > 0 &&
      workspaces.every(
        (ws) =>
          ws.role !== "owner" &&
          Array.isArray(ws.allowed_modules) &&
          ws.allowed_modules.length > 0
      )
  );

  const isLegendariosOnlyRestricted = Boolean(
    isRestrictedToAllowedModules &&
      workspaces.every(
        (ws) =>
          ws.allowed_modules?.includes("legendarios") &&
          !ws.allowed_modules?.includes("carroz")
      )
  );

  if (isLegendariosOnlyRestricted) {
    const legendariosOrigin = resolveLegendariosOriginFromWindow();
    return (
      <div className="flex min-h-screen items-center justify-center bg-background p-6">
        <div className="w-full max-w-md rounded-lg border border-border bg-card p-6 shadow-xs space-y-5">
          <div className="flex items-start gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-md bg-primary/10 text-primary">
              <IconMountain size={20} stroke={1.75} />
            </div>
            <div className="space-y-1">
              <h1 className="text-lg font-bold tracking-tight text-foreground">
                Acesso restrito à Plataforma Bora Legendário
              </h1>
              <p className="text-xs leading-relaxed text-muted-foreground">
                Esta conta possui acesso exclusivo à Plataforma Bora Legendário e não tem permissão
                para acessar o painel geral do SoftForge.
              </p>
            </div>
          </div>

          <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5 pt-1">
            <Button
              type="button"
              size="sm"
              className="gap-1.5"
              onClick={() => {
                window.location.href = legendariosOrigin;
              }}
            >
              <IconExternalLink size={15} stroke={1.75} />
              <span>Abrir Bora Legendário</span>
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="gap-1.5"
              onClick={() => {
                void logout();
              }}
            >
              <IconLogout size={15} stroke={1.75} />
              <span>Sair / Trocar conta</span>
            </Button>
          </div>
        </div>
      </div>
    );
  }

  const isCarrozOnlyRestricted = isRestrictedToAllowedModules;

  if (isCarrozOnlyRestricted) {
    const carrozOrigin = resolveCarrozOriginFromWindow();
    return (
      <div className="flex min-h-screen items-center justify-center bg-background p-6">
        <div className="w-full max-w-md rounded-lg border border-border bg-card p-6 shadow-xs space-y-5">
          <div className="flex items-start gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-md bg-primary/10 text-primary">
              <IconCar size={20} stroke={1.75} />
            </div>
            <div className="space-y-1">
              <h1 className="text-lg font-bold tracking-tight text-foreground">
                Acesso restrito ao módulo Carroz
              </h1>
              <p className="text-xs leading-relaxed text-muted-foreground">
                Esta conta possui acesso exclusivo ao Carroz e não tem permissão para acessar o
                painel geral do SoftForge.
              </p>
            </div>
          </div>

          <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5 pt-1">
            <Button
              type="button"
              size="sm"
              className="gap-1.5"
              onClick={() => {
                window.location.href = carrozOrigin;
              }}
            >
              <IconExternalLink size={15} stroke={1.75} />
              <span>Abrir Carroz</span>
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="gap-1.5"
              onClick={() => {
                void logout();
              }}
            >
              <IconLogout size={15} stroke={1.75} />
              <span>Sair / Trocar conta</span>
            </Button>
          </div>
        </div>
      </div>
    );
  }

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
  const rdoAccessCode = extractRdoAccessCode(pathname);
  const isPublicRdo = Boolean(rdoAccessCode);
  const isPublicSkills = isSkillsHostname() || PUBLIC_SKILLS_SLUGS.has(firstSegment);
  const isPublicDocs = isDocsHostname() || PUBLIC_DOCS_PREVIEW_SLUGS.has(firstSegment);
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
    if (isPublicAutoCadastro || isPublicRdo || isPublicSkills) return;
    if (!isDocsRoute && !isPublicDocs && !isAuthRoute && pathname !== "/") {
      previousAppPathRef.current = pathname;
    }
    const cachedColor = readCachedPublicBranding()?.primary_color;
    if (isDocsRoute || isPublicDocs) {
      updateDocumentFavicon(IconBook, cachedColor);
    } else if (isAuthRoute || !user) {
      updateDocumentFavicon(IconBolt, cachedColor);
    }
  }, [pathname, isDocsRoute, isPublicDocs, isAuthRoute, isPublicAutoCadastro, isPublicRdo, isPublicSkills, user]);

  // Garante que rotas públicas (/docs, docs.redepronta.com, /auto-cadastro, /rdo, /login) também apliquem a cor primária do tenant
  useEffect(() => {
    const cached = readCachedPublicBranding();
    if (cached?.primary_color) {
      applyPrimaryColorToDom(cached.primary_color, cached.border_radius, cached.font_scale);
    }
    if ((!user || isDocsRoute || isPublicDocs || isPublicAutoCadastro || isPublicRdo) && typeof window !== "undefined" && typeof window.fetch === "function") {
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
          } else if (isAuthRoute || isPublicAutoCadastro || isPublicRdo || !user) {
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
  }, [user, isDocsRoute, isPublicDocs, isAuthRoute, isPublicAutoCadastro, isPublicRdo]);

  useEffect(() => {
    if (isLoading || isDocsRoute || isPublicDocs || isPublicAutoCadastro || isPublicRdo || isPublicSkills) return;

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

  if (autoCadastroToken) {
    return (
      <React.Suspense fallback={<LoadingScreen />}>
        <LazyPessoasPublicAutoCadastroPage token={autoCadastroToken} />
      </React.Suspense>
    );
  }

  if (rdoAccessCode) {
    return (
      <React.Suspense fallback={<LoadingScreen />}>
        <LazyPublicRdoPage accessCode={rdoAccessCode} />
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
