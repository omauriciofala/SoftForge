import React, { createContext, useContext, useEffect, useState } from "react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { useAuth } from "@/features/auth/AuthContext";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";

export interface ThemeManifest {
  name: string;
  slug: string;
  version: string;
  engine: string;
  author?: string;
  description?: string;
  tokens: {
    colors?: Record<string, string>;
    typography?: Record<string, string>;
    geometry?: Record<string, string>;
  };
  assets?: {
    stylesheets?: string[];
    scripts?: string[];
  };
}

export interface WorkspaceThemeData {
  workspace_id: string;
  theme_slug: string;
  theme_name: string;
  theme_engine: string;
  custom_logo_url: string | null;
  custom_primary_color: string | null;
  custom_css: string | null;
  tokens: Record<string, any>;
  tokens_override: Record<string, any>;
  css_variables: Record<string, string>;
}

export interface ThemeContextType {
  activeTheme: WorkspaceThemeData | null;
  systemThemes: ThemeManifest[];
  isLoading: boolean;
  isThemeReady: boolean;
  refreshTheme: () => Promise<void>;
  updateTheme: (data: {
    theme_slug?: string;
    custom_logo_url?: string | null;
    custom_primary_color?: string | null;
    custom_css?: string | null;
    tokens_override?: Record<string, any>;
  }) => Promise<void>;
}

const ThemeContext = createContext<ThemeContextType | undefined>(undefined);

function hexToHsl(hex: string): string | null {
  const cleanHex = hex.replace("#", "").trim();
  if (cleanHex.length !== 6 && cleanHex.length !== 3) return null;
  const fullHex =
    cleanHex.length === 3
      ? cleanHex
          .split("")
          .map((c) => c + c)
          .join("")
      : cleanHex;

  const r = parseInt(fullHex.substring(0, 2), 16) / 255;
  const g = parseInt(fullHex.substring(2, 4), 16) / 255;
  const b = parseInt(fullHex.substring(4, 6), 16) / 255;

  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);
  let h = 0;
  let s = 0;
  const l = (max + min) / 2;

  if (max !== min) {
    const d = max - min;
    s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
    switch (max) {
      case r:
        h = (g - b) / d + (g < b ? 6 : 0);
        break;
      case g:
        h = (b - r) / d + 2;
        break;
      case b:
        h = (r - g) / d + 4;
        break;
    }
    h = Math.round(h * 60);
  }

  return `${Math.round(h)} ${(s * 100).toFixed(1)}% ${(l * 100).toFixed(1)}%`;
}

function parseScaleFactorString(rawScale: unknown): string | null {
  if (rawScale === undefined || rawScale === null) return null;
  const str = String(rawScale).trim();
  if (!str) return null;
  let factor = 1;
  if (str.endsWith("%")) {
    const parsed = parseFloat(str.slice(0, -1));
    if (isNaN(parsed)) return null;
    factor = parsed / 100;
  } else {
    const parsed = parseFloat(str);
    if (isNaN(parsed)) return null;
    factor = parsed > 10 ? parsed / 100 : parsed;
  }
  const clamped = Math.min(1.5, Math.max(0.75, Number(factor.toFixed(4))));
  return String(clamped);
}

function applyCssTokensToDom(
  themeData: WorkspaceThemeData | null,
  userPreferredScale?: string | null
) {
  const root = document.documentElement;

  if (!themeData) {
    const userFactor = parseScaleFactorString(userPreferredScale);
    if (userFactor) {
      root.style.setProperty("--sf-font-scale", userFactor);
    }
    return;
  }

  // 1. Injetar todas as variáveis universais (--sf-*)
  if (themeData.css_variables) {
    Object.entries(themeData.css_variables).forEach(([key, value]) => {
      root.style.setProperty(key, value);
    });
  }

  // 2. Mapear para variáveis CSS nativas do Tailwind e Shadcn UI
  const primaryColor =
    themeData.custom_primary_color ||
    themeData.css_variables["--sf-color-primary"] ||
    "#2563eb";

  const hsl = hexToHsl(primaryColor);
  if (hsl) {
    root.style.setProperty("--primary", hsl);
  }

  const sfRadius = themeData.css_variables?.["--sf-radius"];
  if (sfRadius !== undefined && sfRadius !== null && sfRadius !== "") {
    root.style.setProperty("--radius", sfRadius);
  }

  // 2.1 Escala dinâmica de tipografia (--sf-font-scale)
  // Precedência única resolvida antes de exibir o DashboardLayout:
  // Escala Individual do Usuário (/perfil) > Escala Global do Workspace (/temas) > Padrão (1)
  const rawScale =
    (userPreferredScale && userPreferredScale.trim() !== "" ? userPreferredScale : null) ||
    themeData.tokens_override?.typography?.font_scale ||
    themeData.tokens?.typography?.font_scale ||
    themeData.css_variables?.["--sf-font-scale"];

  const resolvedFactor = parseScaleFactorString(rawScale) || "1";
  root.style.setProperty("--sf-font-scale", resolvedFactor);

  // 3. Injetar CSS customizado do tenant se existir
  let styleEl = document.getElementById("sf-workspace-custom-css") as HTMLStyleElement | null;
  if (themeData.custom_css) {
    if (!styleEl) {
      styleEl = document.createElement("style");
      styleEl.id = "sf-workspace-custom-css";
      document.head.appendChild(styleEl);
    }
    styleEl.textContent = themeData.custom_css;
  } else if (styleEl) {
    styleEl.remove();
  }
}

export const ThemeProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { activeWorkspace, hasInitialized } = useWorkspaces();
  const { user } = useAuth();
  const [activeTheme, setActiveTheme] = useState<WorkspaceThemeData | null>(null);
  const [systemThemes, setSystemThemes] = useState<ThemeManifest[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [loadedWorkspaceId, setLoadedWorkspaceId] = useState<string | null>(null);

  // Carrega catálogo de temas disponíveis no sistema uma vez
  useEffect(() => {
    AXIOS_INSTANCE.get<ThemeManifest[]>("/api/v1/system/themes")
      .then((res) => setSystemThemes(res.data))
      .catch((err) => console.warn("Não foi possível carregar temas do sistema:", err));
  }, []);

  // Reaplica escala quando a preferência individual do usuário muda após o tema já ter sido carregado
  useEffect(() => {
    if (activeTheme) {
      applyCssTokensToDom(activeTheme, user?.preferred_font_scale);
    }
  }, [activeTheme, user?.preferred_font_scale]);

  // Busca e aplica o tema ativo toda vez que o workspace ativo muda
  const fetchWorkspaceTheme = async () => {
    if (!activeWorkspace) {
      setActiveTheme(null);
      setLoadedWorkspaceId(null);
      return;
    }
    const targetWsId = activeWorkspace.id;
    setIsLoading(true);
    try {
      const res = await AXIOS_INSTANCE.get<WorkspaceThemeData>(
        `/api/v1/workspaces/${targetWsId}/theme`
      );
      // Aplica todos os tokens CSS (--sf-font-scale de /perfil ou /temas, --primary, --radius) ANTES de liberar a renderização do DashboardLayout
      applyCssTokensToDom(res.data, user?.preferred_font_scale);
      setActiveTheme(res.data);
    } catch (err) {
      console.warn("Erro ao buscar tema do workspace:", err);
      applyCssTokensToDom(null, user?.preferred_font_scale);
    } finally {
      setLoadedWorkspaceId(targetWsId);
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchWorkspaceTheme();
  }, [activeWorkspace?.id]);

  const updateTheme = async (data: {
    theme_slug?: string;
    custom_logo_url?: string | null;
    custom_primary_color?: string | null;
    custom_css?: string | null;
    tokens_override?: Record<string, any>;
  }) => {
    if (!activeWorkspace) return;
    setIsLoading(true);
    try {
      const res = await AXIOS_INSTANCE.patch<WorkspaceThemeData>(
        `/api/v1/workspaces/${activeWorkspace.id}/theme`,
        data
      );
      applyCssTokensToDom(res.data, user?.preferred_font_scale);
      setActiveTheme(res.data);
    } finally {
      setIsLoading(false);
    }
  };

  const isThemeReady =
    hasInitialized && (!activeWorkspace || loadedWorkspaceId === activeWorkspace.id);

  return (
    <ThemeContext.Provider
      value={{
        activeTheme,
        systemThemes,
        isLoading,
        isThemeReady,
        refreshTheme: fetchWorkspaceTheme,
        updateTheme,
      }}
    >
      {children}
    </ThemeContext.Provider>
  );
};

export const useTheme = (): ThemeContextType => {
  const context = useContext(ThemeContext);
  if (!context) {
    throw new Error("useTheme deve ser utilizado dentro de um ThemeProvider");
  }
  return context;
};
