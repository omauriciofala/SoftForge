import { useCallback, useEffect, useState } from "react";

export type ColorModePreference = "light" | "dark" | "system";
export type ResolvedColorMode = "light" | "dark";

export const COLOR_MODE_STORAGE_KEY = "softforge_color_mode_v1";
export const COLOR_MODE_CHANGE_EVENT = "softforge:color-mode-change";

export function readColorModePreference(): ColorModePreference {
  if (typeof window === "undefined") return "system";
  try {
    const raw = window.localStorage.getItem(COLOR_MODE_STORAGE_KEY);
    if (raw === "light" || raw === "dark" || raw === "system") {
      return raw;
    }
  } catch {
    // ignore storage errors
  }
  return "system";
}

export function resolveColorMode(pref: ColorModePreference): ResolvedColorMode {
  if (pref === "light" || pref === "dark") return pref;
  if (typeof window !== "undefined" && typeof window.matchMedia === "function") {
    try {
      if (window.matchMedia("(prefers-color-scheme: dark)").matches) {
        return "dark";
      }
    } catch {
      // ignore matchMedia failures
    }
  }
  return "light";
}

export function syncThemeColorMeta(
  resolved: ResolvedColorMode,
  primaryColor?: string | null
): void {
  if (typeof document === "undefined") return;
  let meta = document.querySelector<HTMLMetaElement>('meta[name="theme-color"]');
  if (!meta) {
    meta = document.createElement("meta");
    meta.name = "theme-color";
    document.head.appendChild(meta);
  }
  meta.content = resolved === "dark" ? "#182330" : primaryColor?.trim() || "#f8fafc";
}

export function applyColorModeToDom(
  pref: ColorModePreference,
  primaryColor?: string | null
): ResolvedColorMode {
  const resolved = resolveColorMode(pref);
  if (typeof document !== "undefined") {
    const root = document.documentElement;
    root.classList.toggle("dark", resolved === "dark");
    root.setAttribute("data-color-mode", pref);
    root.style.colorScheme = resolved;
  }
  syncThemeColorMeta(resolved, primaryColor);
  if (typeof window !== "undefined") {
    try {
      window.dispatchEvent(
        new CustomEvent(COLOR_MODE_CHANGE_EVENT, { detail: { pref, resolved } })
      );
    } catch {
      // ignore
    }
  }
  return resolved;
}

export function setColorModePreference(
  pref: ColorModePreference,
  primaryColor?: string | null
): ResolvedColorMode {
  if (typeof window !== "undefined") {
    try {
      window.localStorage.setItem(COLOR_MODE_STORAGE_KEY, pref);
    } catch {
      // ignore
    }
  }
  return applyColorModeToDom(pref, primaryColor);
}

export function useColorMode(primaryColor?: string | null) {
  const [preference, setPrefState] = useState<ColorModePreference>(() =>
    readColorModePreference()
  );
  const [resolved, setResolved] = useState<ResolvedColorMode>(() =>
    resolveColorMode(readColorModePreference())
  );

  useEffect(() => {
    const nextResolved = applyColorModeToDom(preference, primaryColor);
    setResolved(nextResolved);
  }, [preference, primaryColor]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const handleCustom = (ev: Event) => {
      const detail = (ev as CustomEvent<{ pref?: ColorModePreference }>).detail;
      if (detail?.pref) {
        setPrefState(detail.pref);
        setResolved(resolveColorMode(detail.pref));
      }
    };
    window.addEventListener(COLOR_MODE_CHANGE_EVENT, handleCustom);

    const mql =
      typeof window.matchMedia === "function"
        ? window.matchMedia("(prefers-color-scheme: dark)")
        : null;
    const handleMedia = () => {
      const curr = readColorModePreference();
      if (curr === "system") {
        setResolved(applyColorModeToDom("system", primaryColor));
      }
    };
    if (mql?.addEventListener) {
      mql.addEventListener("change", handleMedia);
    }
    return () => {
      window.removeEventListener(COLOR_MODE_CHANGE_EVENT, handleCustom);
      if (mql?.removeEventListener) {
        mql.removeEventListener("change", handleMedia);
      }
    };
  }, [primaryColor]);

  const setPreference = useCallback(
    (nextPref: ColorModePreference) => {
      setPrefState(nextPref);
      const nextResolved = setColorModePreference(nextPref, primaryColor);
      setResolved(nextResolved);
    },
    [primaryColor]
  );

  const toggleLightDark = useCallback(() => {
    const nextPref: ColorModePreference = resolved === "dark" ? "light" : "dark";
    setPreference(nextPref);
  }, [resolved, setPreference]);

  return {
    preference,
    resolved,
    isDark: resolved === "dark",
    setPreference,
    toggleLightDark,
  };
}
