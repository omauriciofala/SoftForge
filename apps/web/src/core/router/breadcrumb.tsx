import React, { createContext, useContext, useEffect, useMemo, useState } from "react";

export interface BreadcrumbTrailItem {
  label: string;
  href?: string;
}

interface BreadcrumbContextValue {
  trail: BreadcrumbTrailItem[];
  setTrail: (items: BreadcrumbTrailItem[]) => void;
}

const BreadcrumbContext = createContext<BreadcrumbContextValue | null>(null);

export const BreadcrumbProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [trail, setTrail] = useState<BreadcrumbTrailItem[]>([]);

  const value = useMemo(() => ({ trail, setTrail }), [trail]);

  return (
    <BreadcrumbContext.Provider value={value}>
      {children}
    </BreadcrumbContext.Provider>
  );
};

export function useActiveBreadcrumbTrail(): BreadcrumbTrailItem[] {
  const ctx = useContext(BreadcrumbContext);
  return ctx?.trail ?? [];
}

/**
 * Publica a trilha dinâmica de sub-rotas profundas para o Breadcrumb da Topbar global.
 * Faz no-op silencioso quando a View é montada isoladamente fora de <BreadcrumbProvider>.
 */
export function useBreadcrumbTrail(items: BreadcrumbTrailItem[]): void {
  const ctx = useContext(BreadcrumbContext);
  const setTrail = ctx?.setTrail;
  const serialized = useMemo(
    () =>
      JSON.stringify(
        items.map((item) => ({
          label: item.label,
          href: item.href || undefined,
        }))
      ),
    [items]
  );

  useEffect(() => {
    if (!setTrail) return;
    try {
      const parsed = JSON.parse(serialized) as BreadcrumbTrailItem[];
      setTrail(parsed);
    } catch {
      setTrail([]);
    }
    return () => {
      setTrail([]);
    };
  }, [setTrail, serialized]);
}
