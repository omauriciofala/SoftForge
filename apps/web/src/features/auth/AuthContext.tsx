import React, { createContext, useContext, useEffect, useState } from "react";
import {
  clearUserTableColumnsConfig,
  hydrateUserTableColumnsConfig,
  type StoredColumnState,
} from "@/components/ui/column-selector";
import { AXIOS_INSTANCE, refreshAccessTokenSilently } from "@/lib/api-client";

export interface User {
  id: string;
  email: string;
  full_name: string;
  avatar_url?: string | null;
  preferred_font_scale?: string | null;
  table_columns_config?: Record<string, StoredColumnState> | null;
  is_active: boolean;
  is_superuser: boolean;
  created_at: string;
}

interface AuthContextType {
  user: User | null;
  isLoading: boolean;
  login: (token: string, userData: User) => void;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
  updateUser: (userData: User) => void;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<User | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const applyUserSession = (userData: User | null) => {
    setUser(userData);
    if (userData) {
      try {
        sessionStorage.setItem("softforge_cached_user", JSON.stringify(userData));
      } catch {
        // Ignora
      }
      hydrateUserTableColumnsConfig(userData.id, userData.table_columns_config);
    } else {
      try {
        sessionStorage.removeItem("softforge_cached_user");
      } catch {
        // Ignora
      }
      clearUserTableColumnsConfig();
    }
  };

  const fetchCurrentUser = async () => {
    try {
      const res = await AXIOS_INSTANCE.get<User>("/api/v1/auth/me");
      applyUserSession(res.data);
    } catch {
      const isTerminalBusy =
        localStorage.getItem("softforge_terminal_busy_lock") === "1";
      if (isTerminalBusy) {
        const refreshed = await refreshAccessTokenSilently();
        if (refreshed) {
          try {
            const retryRes = await AXIOS_INSTANCE.get<User>("/api/v1/auth/me", {
              headers: { Authorization: `Bearer ${refreshed}` },
            });
            applyUserSession(retryRes.data);
            return;
          } catch {
            // Mantém sessão em cache abaixo enquanto terminal estiver trabalhando/aguardando
          }
        }
        try {
          const cachedRaw = sessionStorage.getItem("softforge_cached_user");
          if (cachedRaw) {
            const cachedUser = JSON.parse(cachedRaw) as User;
            if (cachedUser?.id) {
              setUser((prev) => prev || cachedUser);
              return;
            }
          }
        } catch {
          // Ignora
        }
      }
      localStorage.removeItem("softforge_access_token");
      applyUserSession(null);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchCurrentUser();
  }, []);

  const login = (token: string, userData: User) => {
    localStorage.setItem("softforge_access_token", token);
    applyUserSession(userData);
  };

  const logout = async () => {
    try {
      await AXIOS_INSTANCE.post("/api/v1/auth/logout");
    } finally {
      localStorage.removeItem("softforge_access_token");
      localStorage.removeItem("softforge_refresh_token");
      localStorage.removeItem("softforge_terminal_busy_lock");
      applyUserSession(null);
    }
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        isLoading,
        login,
        logout,
        refreshUser: fetchCurrentUser,
        updateUser: applyUserSession,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = (): AuthContextType => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth deve ser utilizado dentro de um AuthProvider");
  }
  return context;
};
