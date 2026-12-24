import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { renderToStaticMarkup } from "react-dom/server";

export interface NavigateOptions {
  replace?: boolean;
}

export interface RouterContextValue {
  pathname: string;
  search: string;
  hash: string;
  segments: string[];
  navigate: (to: string, options?: NavigateOptions) => void;
}

export function normalizePathname(rawPath: string): string {
  if (!rawPath) return "/";
  const clean = rawPath.split("?")[0].split("#")[0].trim();
  if (!clean || clean === "/") return "/";
  const withLeading = clean.startsWith("/") ? clean : `/${clean}`;
  return withLeading.length > 1 && withLeading.endsWith("/")
    ? withLeading.slice(0, -1)
    : withLeading;
}

export function splitPathSegments(pathname: string): string[] {
  const normalized = normalizePathname(pathname);
  if (normalized === "/") return [];
  return normalized
    .slice(1)
    .split("/")
    .map((s) => decodeURIComponent(s.trim().toLowerCase()))
    .filter(Boolean);
}

function formatCssHslVar(raw: string, fallback: string): string {
  const trimmed = raw.trim();
  if (!trimmed) return fallback;
  if (trimmed.startsWith("#") || trimmed.startsWith("rgb") || trimmed.startsWith("hsl")) {
    return trimmed;
  }
  const parts = trimmed.split(/\s+/);
  if (parts.length >= 3) {
    return `hsl(${parts[0]}, ${parts[1]}, ${parts[2]})`;
  }
  return fallback;
}

export function updateDocumentFavicon(
  IconComponent?: React.ComponentType<any>,
  customColor?: string
): void {
  if (typeof document === "undefined") return;

  let bgColor = customColor?.trim() || "";
  let fgColor = "#ffffff";

  if (!bgColor && typeof window !== "undefined") {
    const rootStyle = window.getComputedStyle(document.documentElement);
    bgColor =
      formatCssHslVar(rootStyle.getPropertyValue("--sf-color-primary"), "") ||
      formatCssHslVar(rootStyle.getPropertyValue("--primary"), "#334155");
    fgColor = formatCssHslVar(rootStyle.getPropertyValue("--primary-foreground"), "#ffffff");
  } else if (!bgColor) {
    bgColor = "#334155";
  }

  let innerSvgContent = `<path d="M13 3l0 7l6 0l-8 11l0 -7l-6 0l8 -11" />`;
  if (IconComponent) {
    try {
      const rendered = renderToStaticMarkup(
        React.createElement(IconComponent, {
          size: 20,
          stroke: 2.2,
          color: fgColor,
        })
      );
      const match = rendered.match(/<svg[^>]*>([\s\S]*?)<\/svg>/i);
      if (match && match[1]) {
        innerSvgContent = match[1];
      }
    } catch {
      // Fallback para o ícone padrão (Bolt)
    }
  }

  const svgMarkup =
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" width="32" height="32">` +
    `<rect width="32" height="32" rx="8" fill="${bgColor}"/>` +
    `<svg x="6" y="6" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="${fgColor}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">` +
    innerSvgContent +
    `</svg>` +
    `</svg>`;

  const dataUrl = `data:image/svg+xml,${encodeURIComponent(svgMarkup)}`;

  let link = document.querySelector<HTMLLinkElement>("link[rel*='icon']");
  if (!link) {
    link = document.createElement("link");
    link.rel = "icon";
    document.head.appendChild(link);
  }
  link.type = "image/svg+xml";
  if (link.href !== dataUrl) {
    link.href = dataUrl;
  }
}

export function updateDocumentTitle(sectionTitle?: string, workspaceName?: string): void {
  if (typeof document === "undefined") return;
  const brand = workspaceName ? `${workspaceName} · SoftForge` : "SoftForge";
  document.title = sectionTitle ? `${sectionTitle} — ${brand}` : brand;
}

const SESSION_TABS_STORAGE_KEY = "softforge_session_app_tabs_v2";
const SESSION_TABS_EVENT = "softforge:in-app-tabs-changed";

export interface SessionAppTab {
  app_id: string;
  last_path: string;
}

let inMemorySessionTabs: SessionAppTab[] | null = null;

export function getAppWindowName(appId: string): string {
  const normalized = (appId || "core").trim().toLowerCase();
  return `softforge-app-${normalized}`;
}

const LEGACY_APP_PATH_PREFIXES: Record<string, string> = {
  "/app/terminal": "/ia",
  "/app/agentico": "/ia",
  "/app/conversa": "/crm",
  "/app/email": "/mail",
  "/app/webmail": "/mail",
  "/app/financas": "/fin",
  "/app/pessoas": "/pes",
  "/app/suprimentos": "/sup",
  "/app/tickets": "/tkt",
  "/app/arquivos": "/arq",
  "/app/home": "/home",
  "/app/conta": "/conta",
};

function normalizeLegacySessionTab(rawAppId: string, rawLastPath: string): SessionAppTab | null {
  let appId = rawAppId.trim().toLowerCase();
  let lastPath = rawLastPath.trim();
  if (!appId || !lastPath || appId === "home") return null;

  if (
    appId === "obras" ||
    lastPath === "/obras" ||
    lastPath.startsWith("/obras/") ||
    lastPath === "/app/obras" ||
    lastPath.startsWith("/app/obras/")
  ) {
    return null;
  }

  if (appId === "terminal") {
    appId = "agentico";
  }

  for (const [legacyPrefix, shortPrefix] of Object.entries(LEGACY_APP_PATH_PREFIXES)) {
    if (lastPath === legacyPrefix || lastPath.startsWith(`${legacyPrefix}/`)) {
      lastPath = `${shortPrefix}${lastPath.slice(legacyPrefix.length)}`;
      break;
    }
  }

  if (lastPath === "/perfil" || lastPath.startsWith("/perfil/")) {
    const sub = lastPath.slice("/perfil".length).toLowerCase();
    appId = "conta";
    if (sub.startsWith("/feed")) {
      lastPath = "/conta/feed";
    } else if (sub.startsWith("/endereco") || sub.startsWith("/address")) {
      lastPath = "/conta/endereco";
    } else if (sub.startsWith("/seguranca") || sub.startsWith("/security")) {
      lastPath = "/conta/seguranca";
    } else {
      lastPath = "/conta/perfil";
    }
  } else if (
    lastPath === "/pix" ||
    lastPath === "/billing" ||
    lastPath === "/faturamento"
  ) {
    appId = "conta";
    lastPath = "/conta/pagamentos";
  } else if (
    lastPath === "/empresa" ||
    lastPath.startsWith("/empresa/") ||
    lastPath === "/conta/empresa" ||
    lastPath === "/tenant" ||
    lastPath === "/identidade" ||
    lastPath === "/personalizacao"
  ) {
    appId = "core";
    lastPath = "/empresa";
  }

  if (lastPath === "/crm/canais" || lastPath.startsWith("/crm/canais/")) {
    const suffix = lastPath.slice("/crm/canais".length);
    appId = "conversa";
    lastPath = `/crm/wpp${suffix}`;
  } else if (lastPath === "/canais" || lastPath.startsWith("/canais/")) {
    const suffix = lastPath.slice("/canais".length);
    if (appId === "core") {
      lastPath = "/hooks";
    } else {
      appId = "conversa";
      lastPath = `/crm/wpp${suffix}`;
    }
  }

  if (appId === "agentico" && (lastPath === "/tarefas" || lastPath.startsWith("/tarefas/"))) {
    lastPath = `/ia${lastPath}`;
  } else if (
    appId === "agentico" &&
    (lastPath === "/proj" ||
      lastPath.startsWith("/proj/") ||
      lastPath === "/projetos" ||
      lastPath.startsWith("/projetos/") ||
      lastPath === "/projects" ||
      lastPath.startsWith("/projects/"))
  ) {
    lastPath = "/ia/projetos";
  } else if (
    appId === "agentico" &&
    (lastPath === "/rag" ||
      lastPath.startsWith("/rag/") ||
      lastPath === "/conhecimento" ||
      lastPath.startsWith("/conhecimento/") ||
      lastPath === "/knowledge" ||
      lastPath.startsWith("/knowledge/"))
  ) {
    lastPath = "/ia/rag";
  } else if (
    appId === "agentico" &&
    (lastPath === "/mcp" ||
      lastPath.startsWith("/mcp/") ||
      lastPath === "/servidor-mcp" ||
      lastPath.startsWith("/servidor-mcp/"))
  ) {
    lastPath = "/ia/mcp";
  } else if (
    appId === "agentico" &&
    (lastPath === "/ia/skills/acervo" || lastPath.startsWith("/ia/skills/acervo/"))
  ) {
    const suffix = lastPath.slice("/ia/skills/acervo".length);
    lastPath = `/ia/skills${suffix}`;
  } else if (
    appId === "pessoas" &&
    (lastPath === "/equipe" || lastPath.startsWith("/equipe/"))
  ) {
    const suffix = lastPath.slice("/equipe".length);
    lastPath = `/pes/usuarios${suffix || "/membros"}`;
  } else if (
    appId === "core" &&
    (lastPath === "/tarefas" ||
      lastPath.startsWith("/tarefas/") ||
      lastPath === "/proj" ||
      lastPath.startsWith("/proj/") ||
      lastPath === "/projetos" ||
      lastPath.startsWith("/projetos/") ||
      lastPath === "/projects" ||
      lastPath.startsWith("/projects/") ||
      lastPath === "/rag" ||
      lastPath === "/conhecimento" ||
      lastPath === "/knowledge" ||
      lastPath === "/mcp" ||
      lastPath === "/servidor-mcp" ||
      lastPath === "/equipe" ||
      lastPath.startsWith("/equipe/"))
  ) {
    lastPath = "/hooks";
  }

  return { app_id: appId, last_path: lastPath };
}

export function readSessionAppTabs(): SessionAppTab[] {
  if (typeof window === "undefined") return [];
  if (inMemorySessionTabs) return inMemorySessionTabs;
  try {
    const raw = window.localStorage.getItem(SESSION_TABS_STORAGE_KEY);
    if (!raw) {
      inMemorySessionTabs = [];
      return [];
    }
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) {
      inMemorySessionTabs = [];
      return [];
    }
    const seen = new Set<string>();
    const valid: SessionAppTab[] = [];
    for (const item of parsed) {
      if (!item || typeof item !== "object") continue;
      const normalized = normalizeLegacySessionTab(
        String(item.app_id || ""),
        String(item.last_path || "")
      );
      if (normalized && !seen.has(normalized.app_id)) {
        seen.add(normalized.app_id);
        valid.push(normalized);
      }
    }
    inMemorySessionTabs = valid;
    return valid;
  } catch {
    inMemorySessionTabs = [];
    return [];
  }
}

export function writeSessionAppTabs(
  tabs: SessionAppTab[],
  emitEvent = true
): SessionAppTab[] {
  if (typeof window === "undefined") return [];
  const seen = new Set<string>();
  const deduped: SessionAppTab[] = [];
  for (const item of tabs) {
    const normalized = normalizeLegacySessionTab(
      String(item.app_id || ""),
      String(item.last_path || "")
    );
    if (normalized && !seen.has(normalized.app_id)) {
      seen.add(normalized.app_id);
      deduped.push(normalized);
    }
  }
  inMemorySessionTabs = deduped;
  try {
    window.localStorage.setItem(SESSION_TABS_STORAGE_KEY, JSON.stringify(deduped));
  } catch {
    // Fallback silencioso
  }
  if (emitEvent) {
    window.dispatchEvent(new CustomEvent(SESSION_TABS_EVENT, { detail: deduped }));
  }
  return deduped;
}

export function upsertSessionAppTab(
  appId: string,
  lastPath: string
): SessionAppTab[] {
  const normalizedAppId = (appId || "").trim().toLowerCase();
  if (!normalizedAppId || normalizedAppId === "home" || !lastPath) {
    return readSessionAppTabs();
  }
  const current = readSessionAppTabs();
  const idx = current.findIndex((t) => t.app_id === normalizedAppId);
  if (idx >= 0) {
    if (current[idx].last_path === lastPath) {
      return current;
    }
    const next = [...current];
    next[idx] = { app_id: normalizedAppId, last_path: lastPath };
    return writeSessionAppTabs(next);
  }
  return writeSessionAppTabs([
    ...current,
    { app_id: normalizedAppId, last_path: lastPath },
  ]);
}

export function closeSessionAppTab(appId: string): SessionAppTab[] {
  const normalizedAppId = (appId || "").trim().toLowerCase();
  const current = readSessionAppTabs();
  const next = current.filter((t) => t.app_id !== normalizedAppId);
  return writeSessionAppTabs(next);
}

export function getOpenAppIds(): Set<string> {
  return new Set(readSessionAppTabs().map((t) => t.app_id));
}

export function useSessionAppTabs(): SessionAppTab[] {
  const [tabs, setTabs] = useState<SessionAppTab[]>(() => readSessionAppTabs());

  useEffect(() => {
    if (typeof window === "undefined") return;
    setTabs(readSessionAppTabs());

    const handleCustom = () => {
      setTabs([...readSessionAppTabs()]);
    };
    const handleStorage = (e: StorageEvent) => {
      if (e.key === SESSION_TABS_STORAGE_KEY) {
        inMemorySessionTabs = null;
        setTabs([...readSessionAppTabs()]);
      }
    };

    window.addEventListener(SESSION_TABS_EVENT, handleCustom);
    window.addEventListener("storage", handleStorage);
    return () => {
      window.removeEventListener(SESSION_TABS_EVENT, handleCustom);
      window.removeEventListener("storage", handleStorage);
    };
  }, []);

  return tabs;
}

export function useRegisterActiveAppTab(
  activeAppId: string,
  pathname: string,
  _navigate: (to: string, options?: NavigateOptions) => void
): void {
  useEffect(() => {
    if (typeof window === "undefined") return;
    const normalizedAppId = (activeAppId || "core").toLowerCase();
    if (normalizedAppId !== "home" && pathname && pathname !== "/") {
      upsertSessionAppTab(normalizedAppId, pathname);
    }
  }, [activeAppId, pathname]);
}

export function useOpenAppTabs(_trigger?: boolean): Set<string> {
  const tabs = useSessionAppTabs();
  return useMemo(() => new Set(tabs.map((t) => t.app_id)), [tabs]);
}

export interface OpenOrFocusAppTabOptions {
  currentAppId?: string;
  /** Quando o operador seleciona uma sub-tela específica via busca Ctrl+K ou Startpage */
  navigateToSliceHref?: string;
  onSameTabNavigate?: (href: string) => void;
}

/**
 * Abre ou alterna para a aba interna do Aplicativo dentro do próprio sistema (SPA):
 * - Memoriza a última rota interna visitada em cada App (`last_path`).
 * - Se o App já estiver aberto na barra de abas internas e nenhuma sub-rota explícita
 *   tiver sido solicitada (`navigateToSliceHref`), restaura a última tela visitada (`last_path`).
 */
export function openOrFocusAppTab(
  appId: string,
  defaultHref: string,
  options?: OpenOrFocusAppTabOptions
): void {
  if (typeof window === "undefined") return;
  const normalizedTargetAppId = (appId || "core").toLowerCase();
  const existingTab = readSessionAppTabs().find(
    (t) => t.app_id === normalizedTargetAppId
  );

  const targetUrl =
    options?.navigateToSliceHref || existingTab?.last_path || defaultHref;

  if (normalizedTargetAppId !== "home") {
    upsertSessionAppTab(normalizedTargetAppId, targetUrl);
  }

  if (options?.onSameTabNavigate) {
    options.onSameTabNavigate(targetUrl);
    return;
  }

  window.history.pushState(null, "", targetUrl);
  window.dispatchEvent(new PopStateEvent("popstate"));
}

const RouterContext = createContext<RouterContextValue | undefined>(undefined);

function readWindowLocation() {
  if (typeof window === "undefined") {
    return { pathname: "/", search: "", hash: "" };
  }
  // Compatibilidade retroativa: se alguém acessar /#docs, converte para /docs
  if (window.location.hash === "#docs" && !window.location.pathname.startsWith("/docs")) {
    window.history.replaceState(null, "", "/docs");
  }
  return {
    pathname: normalizePathname(window.location.pathname),
    search: window.location.search || "",
    hash: window.location.hash || "",
  };
}

export const RouterProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [locationState, setLocationState] = useState(readWindowLocation);

  useEffect(() => {
    const syncFromWindow = () => {
      setLocationState(readWindowLocation());
    };
    window.addEventListener("popstate", syncFromWindow);
    window.addEventListener("hashchange", syncFromWindow);
    return () => {
      window.removeEventListener("popstate", syncFromWindow);
      window.removeEventListener("hashchange", syncFromWindow);
    };
  }, []);

  const navigate = useCallback((to: string, options?: NavigateOptions) => {
    if (typeof window === "undefined") return;
    const url = new URL(to, window.location.origin);
    const nextPathname = normalizePathname(url.pathname);
    const nextSearch = url.search || "";
    const nextHash = url.hash || "";
    const fullTarget = `${nextPathname}${nextSearch}${nextHash}`;
    const currentFull = `${normalizePathname(window.location.pathname)}${window.location.search}${window.location.hash}`;

    if (fullTarget !== currentFull) {
      if (options?.replace) {
        window.history.replaceState(null, "", fullTarget);
      } else {
        window.history.pushState(null, "", fullTarget);
      }
    }

    setLocationState({
      pathname: nextPathname,
      search: nextSearch,
      hash: nextHash,
    });
  }, []);

  const segments = useMemo(
    () => splitPathSegments(locationState.pathname),
    [locationState.pathname]
  );

  const value = useMemo<RouterContextValue>(
    () => ({
      pathname: locationState.pathname,
      search: locationState.search,
      hash: locationState.hash,
      segments,
      navigate,
    }),
    [locationState.pathname, locationState.search, locationState.hash, segments, navigate]
  );

  return <RouterContext.Provider value={value}>{children}</RouterContext.Provider>;
};

export function useRouter(): RouterContextValue {
  const ctx = useContext(RouterContext);
  if (!ctx) {
    // Fallback seguro caso algum componente seja renderizado isoladamente em testes
    const loc = readWindowLocation();
    return {
      ...loc,
      segments: splitPathSegments(loc.pathname),
      navigate: (to: string, options?: NavigateOptions) => {
        if (typeof window !== "undefined") {
          if (options?.replace) {
            window.history.replaceState(null, "", to);
          } else {
            window.history.pushState(null, "", to);
          }
          window.dispatchEvent(new PopStateEvent("popstate"));
        }
      },
    };
  }
  return ctx;
}
