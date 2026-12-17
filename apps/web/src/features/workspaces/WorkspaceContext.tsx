import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { useAuth } from "../auth/AuthContext";

const ACTIVE_WORKSPACE_STORAGE_KEY = "softforge_active_workspace_id";

export interface Workspace {
  id: string;
  name: string;
  slug: string;
  owner_id: string;
  role: "owner" | "admin" | "member" | "viewer";
  custom_role_key?: string | null;
  allowed_modules?: string[] | null;
  created_at: string;
}

interface WorkspaceContextType {
  workspaces: Workspace[];
  activeWorkspace: Workspace | null;
  isLoading: boolean;
  hasInitialized: boolean;
  setActiveWorkspace: (ws: Workspace) => void;
  createWorkspace: (name: string) => Promise<Workspace>;
  refreshWorkspaces: () => Promise<void>;
}

const WorkspaceContext = createContext<WorkspaceContextType | undefined>(undefined);

export const WorkspaceProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { user } = useAuth();
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [activeWorkspace, setActiveWorkspaceState] = useState<Workspace | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [initializedForUserId, setInitializedForUserId] = useState<string | null>(null);

  const setActiveWorkspace = useCallback((ws: Workspace) => {
    setActiveWorkspaceState(ws);
    if (typeof window !== "undefined") {
      localStorage.setItem(ACTIVE_WORKSPACE_STORAGE_KEY, ws.id);
    }
  }, []);

  const fetchWorkspaces = async () => {
    if (!user) {
      setWorkspaces([]);
      setActiveWorkspaceState(null);
      setInitializedForUserId(null);
      setIsLoading(false);
      return;
    }
    setIsLoading(true);
    try {
      const res = await AXIOS_INSTANCE.get<Workspace[]>("/api/v1/workspaces");
      const list = res.data;
      setWorkspaces(list);
      if (list.length > 0) {
        const savedId =
          typeof window !== "undefined"
            ? localStorage.getItem(ACTIVE_WORKSPACE_STORAGE_KEY)
            : null;
        const matched =
          (savedId && list.find((w) => w.id === savedId || w.slug === savedId)) ||
          (activeWorkspace && list.find((w) => w.id === activeWorkspace.id)) ||
          list[0];
        setActiveWorkspace(matched);
      } else {
        setActiveWorkspaceState(null);
      }
    } catch (err) {
      console.error("Erro ao carregar workspaces:", err);
    } finally {
      setInitializedForUserId(user.id);
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchWorkspaces();
  }, [user?.id]);

  const createWorkspace = async (name: string): Promise<Workspace> => {
    const res = await AXIOS_INSTANCE.post<Workspace>("/api/v1/workspaces", { name });
    const newWs = res.data;
    setWorkspaces((prev) => [newWs, ...prev]);
    setActiveWorkspace(newWs);
    return newWs;
  };

  const hasInitialized = !user || initializedForUserId === user.id;

  return (
    <WorkspaceContext.Provider
      value={{
        workspaces,
        activeWorkspace,
        isLoading,
        hasInitialized,
        setActiveWorkspace,
        createWorkspace,
        refreshWorkspaces: fetchWorkspaces,
      }}
    >
      {children}
    </WorkspaceContext.Provider>
  );
};

export const useWorkspaces = (): WorkspaceContextType => {
  const context = useContext(WorkspaceContext);
  if (!context) {
    throw new Error("useWorkspaces deve ser utilizado dentro de um WorkspaceProvider");
  }
  return context;
};

export const useOptionalWorkspaces = (): WorkspaceContextType | undefined => {
  return useContext(WorkspaceContext);
};
