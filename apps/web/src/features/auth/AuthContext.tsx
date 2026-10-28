import React, { createContext, useContext, useEffect, useState } from "react";
import { AXIOS_INSTANCE } from "@/lib/api-client";

export const USER_FONT_SCALE_STORAGE_KEY = "softforge_user_font_scale";

export interface User {
  id: string;
  email: string;
  full_name: string;
  avatar_url?: string | null;
  preferred_font_scale?: string | null;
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

  const syncUserFontScaleCache = (userData: User | null) => {
    if (typeof window === "undefined") return;
    if (userData?.preferred_font_scale && userData.preferred_font_scale.trim() !== "") {
      localStorage.setItem(USER_FONT_SCALE_STORAGE_KEY, userData.preferred_font_scale.trim());
    } else {
      localStorage.removeItem(USER_FONT_SCALE_STORAGE_KEY);
    }
  };

  const fetchCurrentUser = async () => {
    try {
      const res = await AXIOS_INSTANCE.get<User>("/api/v1/auth/me");
      syncUserFontScaleCache(res.data);
      setUser(res.data);
    } catch {
      localStorage.removeItem("softforge_access_token");
      localStorage.removeItem(USER_FONT_SCALE_STORAGE_KEY);
      setUser(null);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchCurrentUser();
  }, []);

  const login = (token: string, userData: User) => {
    localStorage.setItem("softforge_access_token", token);
    syncUserFontScaleCache(userData);
    setUser(userData);
  };

  const logout = async () => {
    try {
      await AXIOS_INSTANCE.post("/api/v1/auth/logout");
    } finally {
      localStorage.removeItem("softforge_access_token");
      localStorage.removeItem(USER_FONT_SCALE_STORAGE_KEY);
      setUser(null);
    }
  };

  const handleUpdateUser = (userData: User) => {
    syncUserFontScaleCache(userData);
    setUser(userData);
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        isLoading,
        login,
        logout,
        refreshUser: fetchCurrentUser,
        updateUser: handleUpdateUser,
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
