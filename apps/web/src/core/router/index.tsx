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
    bgColor = formatCssHslVar(rootStyle.getPropertyValue("--primary"), "#066fd1");
    fgColor = formatCssHslVar(rootStyle.getPropertyValue("--primary-foreground"), "#ffffff");
  } else if (!bgColor) {
    bgColor = "#066fd1";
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

const APP_TABS_STORAGE_KEY = "softforge_open_app_tabs_v1";
const APP_TABS_CHANNEL_NAME = "softforge_app_tabs_v1";
const APP_TAB_TTL_MS = 15000;

interface OpenAppTabEntry {
  tabId: string;
  appId: string;
  pathname: string;
  updatedAt: number;
}

let currentSessionTabId: string | null = null;
function getSessionTabId(): string {
  if (!currentSessionTabId) {
    currentSessionTabId = `tab_${Math.random().toString(36).slice(2, 10)}_${Date.now().toString(36)}`;
  }
  return currentSessionTabId;
}

export function getAppWindowName(appId: string): string {
  const normalized = (appId || "core").trim().toLowerCase();
  return `softforge-app-${normalized}`;
}

function readOpenAppTabsMap(): Record<string, OpenAppTabEntry> {
  if (typeof window === "undefined") return {};
  try {
    const raw = window.localStorage.getItem(APP_TABS_STORAGE_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw) as Record<string, OpenAppTabEntry>;
    const now = Date.now();
    const valid: Record<string, OpenAppTabEntry> = {};
    for (const [k, entry] of Object.entries(parsed)) {
      if (entry && typeof entry.updatedAt === "number" && now - entry.updatedAt < APP_TAB_TTL_MS) {
        valid[k] = entry;
      }
    }
    return valid;
  } catch {
    return {};
  }
}

function writeOpenAppTabEntry(appId: string, pathname: string): void {
  if (typeof window === "undefined") return;
  try {
    const tabId = getSessionTabId();
    const map = readOpenAppTabsMap();
    map[tabId] = {
      tabId,
      appId: (appId || "core").toLowerCase(),
      pathname,
      updatedAt: Date.now(),
    };
    window.localStorage.setItem(APP_TABS_STORAGE_KEY, JSON.stringify(map));
  } catch {
    // Fallback silencioso
  }
}

function removeOpenAppTabEntry(): void {
  if (typeof window === "undefined") return;
  try {
    const tabId = getSessionTabId();
    const map = readOpenAppTabsMap();
    if (map[tabId]) {
      delete map[tabId];
      window.localStorage.setItem(APP_TABS_STORAGE_KEY, JSON.stringify(map));
    }
  } catch {
    // Fallback silencioso
  }
}

export function getOpenAppIds(): Set<string> {
  const map = readOpenAppTabsMap();
  const ids = new Set<string>();
  for (const entry of Object.values(map)) {
    if (entry.appId) {
      ids.add(entry.appId);
    }
  }
  return ids;
}

export function useRegisterActiveAppTab(
  activeAppId: string,
  pathname: string,
  navigate: (to: string, options?: NavigateOptions) => void
): void {
  useEffect(() => {
    if (typeof window === "undefined") return;
    const normalizedAppId = (activeAppId || "core").toLowerCase();

    // Nomeia a aba atual para que `window.open("", "softforge-app-<appId>")` possa focá-la sem recarregar
    window.name = getAppWindowName(normalizedAppId);
    writeOpenAppTabEntry(normalizedAppId, pathname);

    let channel: BroadcastChannel | null = null;
    if (typeof BroadcastChannel !== "undefined") {
      try {
        channel = new BroadcastChannel(APP_TABS_CHANNEL_NAME);
        channel.postMessage({
          type: "TAB_HEARTBEAT",
          tabId: getSessionTabId(),
          appId: normalizedAppId,
          pathname,
        });

        channel.onmessage = (event) => {
          const msg = event.data;
          if (!msg || typeof msg !== "object") return;
          if (msg.type === "NAVIGATE_APP" && msg.appId === normalizedAppId && msg.targetHref) {
            navigate(msg.targetHref);
            window.focus();
          } else if (msg.type === "QUERY_TABS") {
            writeOpenAppTabEntry(normalizedAppId, pathname);
            channel?.postMessage({
              type: "TAB_HEARTBEAT",
              tabId: getSessionTabId(),
              appId: normalizedAppId,
              pathname,
            });
          }
        };
      } catch {
        channel = null;
      }
    }

    const heartbeatTimer = window.setInterval(() => {
      writeOpenAppTabEntry(normalizedAppId, pathname);
    }, 4000);

    const handleVisibilityOrFocus = () => {
      if (document.visibilityState === "visible") {
        window.name = getAppWindowName(normalizedAppId);
        writeOpenAppTabEntry(normalizedAppId, pathname);
      }
    };

    const handleUnload = () => {
      removeOpenAppTabEntry();
      try {
        channel?.postMessage({
          type: "TAB_CLOSED",
          tabId: getSessionTabId(),
          appId: normalizedAppId,
        });
      } catch {
        // Ignora
      }
    };

    window.addEventListener("focus", handleVisibilityOrFocus);
    document.addEventListener("visibilitychange", handleVisibilityOrFocus);
    window.addEventListener("beforeunload", handleUnload);
    window.addEventListener("pagehide", handleUnload);

    return () => {
      window.clearInterval(heartbeatTimer);
      window.removeEventListener("focus", handleVisibilityOrFocus);
      document.removeEventListener("visibilitychange", handleVisibilityOrFocus);
      window.removeEventListener("beforeunload", handleUnload);
      window.removeEventListener("pagehide", handleUnload);
      try {
        channel?.close();
      } catch {
        // Ignora
      }
    };
  }, [activeAppId, pathname, navigate]);
}

export function useOpenAppTabs(trigger?: boolean): Set<string> {
  const [openApps, setOpenApps] = useState<Set<string>>(() => getOpenAppIds());

  useEffect(() => {
    if (typeof window === "undefined") return;
    setOpenApps(getOpenAppIds());

    let channel: BroadcastChannel | null = null;
    if (typeof BroadcastChannel !== "undefined") {
      try {
        channel = new BroadcastChannel(APP_TABS_CHANNEL_NAME);
        if (trigger) {
          channel.postMessage({ type: "QUERY_TABS" });
        }
        channel.onmessage = () => {
          setOpenApps(getOpenAppIds());
        };
      } catch {
        channel = null;
      }
    }

    const handleStorage = (e: StorageEvent) => {
      if (e.key === APP_TABS_STORAGE_KEY) {
        setOpenApps(getOpenAppIds());
      }
    };
    window.addEventListener("storage", handleStorage);

    return () => {
      window.removeEventListener("storage", handleStorage);
      try {
        channel?.close();
      } catch {
        // Ignora
      }
    };
  }, [trigger]);

  return openApps;
}

export interface OpenOrFocusAppTabOptions {
  currentAppId?: string;
  /** Quando o operador seleciona uma sub-tela específica via busca Ctrl+K */
  navigateToSliceHref?: string;
  onSameTabNavigate?: (href: string) => void;
}

/**
 * Abre um App do Sistema ou leva o operador diretamente para a aba onde esse App já está aberto:
 * 1. Se o App clicado já é o App ativo da aba atual (`appId === currentAppId`), não abre nova aba:
 *    mantém a tela atual (ou navega via SPA caso tenha selecionado uma fatia específica via Ctrl+K).
 * 2. Se o App clicado está aberto em outra aba nomeada (`softforge-app-<appId>`), reutiliza e foca
 *    a aba existente preservando seu estado/rota atual (e caso `navigateToSliceHref` seja informado,
 *    envia comando via `BroadcastChannel` para navegar via SPA dentro daquela aba sem reload).
 * 3. Caso ainda não exista uma aba aberta para esse App, abre e nomeia a aba (`softforge-app-<appId>`).
 */
export function openOrFocusAppTab(
  appId: string,
  defaultHref: string,
  options?: OpenOrFocusAppTabOptions
): void {
  if (typeof window === "undefined") return;
  const normalizedTargetAppId = (appId || "core").toLowerCase();
  const normalizedCurrentAppId = (options?.currentAppId || "").toLowerCase();

  // Caso 1: O App já está aberto na própria aba atual
  if (normalizedCurrentAppId && normalizedTargetAppId === normalizedCurrentAppId) {
    if (options?.navigateToSliceHref && options?.onSameTabNavigate) {
      options.onSameTabNavigate(options.navigateToSliceHref);
    }
    return;
  }

  const targetWindowName = getAppWindowName(normalizedTargetAppId);
  const targetUrl = options?.navigateToSliceHref || defaultHref;

  // Se o operador escolheu uma sub-tela específica via Ctrl+K e a aba já existe, avisa via BroadcastChannel
  if (options?.navigateToSliceHref && typeof BroadcastChannel !== "undefined") {
    try {
      const ch = new BroadcastChannel(APP_TABS_CHANNEL_NAME);
      ch.postMessage({
        type: "NAVIGATE_APP",
        appId: normalizedTargetAppId,
        targetHref: options.navigateToSliceHref,
      });
      ch.close();
    } catch {
      // Ignora
    }
  }

  // Tenta localizar/focar a aba nomeada existente sem recarregá-la (`url = ""`)
  const win = window.open("", targetWindowName);
  if (win) {
    try {
      const existingHref = win.location.href;
      const isBlankOrNew = !existingHref || existingHref === "about:blank";
      if (isBlankOrNew) {
        // Aba acabou de ser criada porque ainda não estava aberta -> carrega a rota inicial do App
        win.location.replace(targetUrl);
      }
    } catch {
      // Caso o navegador restrinja leitura de location, garante carregamento da URL
      win.location.href = targetUrl;
    }
    win.focus();
    return;
  }

  // Fallback caso `window.open("", targetWindowName)` retorne null
  window.open(targetUrl, targetWindowName);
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
