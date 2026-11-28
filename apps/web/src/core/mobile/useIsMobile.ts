import { useEffect, useState } from "react";

export const MOBILE_BREAKPOINT_PX = 768;

export function getIsMobileViewport(): boolean {
  if (typeof window === "undefined") return false;
  if (typeof window.innerWidth === "number" && window.innerWidth > 0) {
    return window.innerWidth < MOBILE_BREAKPOINT_PX;
  }
  if (typeof window.matchMedia === "function") {
    try {
      return window.matchMedia(`(max-width: ${MOBILE_BREAKPOINT_PX - 1}px)`).matches;
    } catch {
      return false;
    }
  }
  return false;
}

export function useIsMobile(): boolean {
  const [isMobile, setIsMobile] = useState<boolean>(() => getIsMobileViewport());

  useEffect(() => {
    if (typeof window === "undefined") return;
    const sync = () => {
      setIsMobile(getIsMobileViewport());
    };
    sync();

    const mql =
      typeof window.matchMedia === "function"
        ? window.matchMedia(`(max-width: ${MOBILE_BREAKPOINT_PX - 1}px)`)
        : null;
    if (mql?.addEventListener) {
      mql.addEventListener("change", sync);
    }
    window.addEventListener("resize", sync);
    return () => {
      if (mql?.removeEventListener) {
        mql.removeEventListener("change", sync);
      }
      window.removeEventListener("resize", sync);
    };
  }, []);

  return isMobile;
}
