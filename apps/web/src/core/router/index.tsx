import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";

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

export function updateDocumentTitle(sectionTitle?: string, workspaceName?: string): void {
  if (typeof document === "undefined") return;
  const brand = workspaceName ? `${workspaceName} · SoftForge` : "SoftForge";
  document.title = sectionTitle ? `${sectionTitle} — ${brand}` : brand;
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
