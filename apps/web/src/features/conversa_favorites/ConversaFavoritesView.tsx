import React, { useEffect, useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { IconFolderOff } from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/data-table-card";
import { useRouter } from "@/core/router";
import { ConversaGroupsView } from "@/features/conversa_groups/ConversaGroupsView";
import { ConversaInboxView } from "@/features/conversa_inbox/ConversaInboxView";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import {
  CONVERSA_FAVORITES_CHANGED_EVENT,
  conversaFavoritesApi,
  conversaFavoritesKeys,
  useSafeQueryClient,
} from "./conversaFavoritesApi";

export { FEATURE_META } from "./meta";

function extractFolderIdFromPath(pathname: string): string | null {
  const segments = pathname
    .split("/")
    .map((s) => s.trim())
    .filter(Boolean);
  if (
    segments[0]?.toLowerCase() === "crm" &&
    (segments[1]?.toLowerCase() === "favoritos" ||
      segments[1]?.toLowerCase() === "conversa_favorites") &&
    segments[2]
  ) {
    return decodeURIComponent(segments[2]);
  }
  if (
    segments[0]?.toLowerCase() === "app" &&
    segments[1]?.toLowerCase() === "conversa" &&
    segments[2]?.toLowerCase() === "favoritos" &&
    segments[3]
  ) {
    return decodeURIComponent(segments[3]);
  }
  return null;
}

export const ConversaFavoritesView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const { pathname, search, navigate } = useRouter();
  const queryClient = useSafeQueryClient();

  const workspaceId = activeWorkspace?.id;
  const folderId = useMemo(() => extractFolderIdFromPath(pathname), [pathname]);

  const foldersQuery = useQuery(
    {
      queryKey: conversaFavoritesKeys.folders(workspaceId || ""),
      queryFn: () => conversaFavoritesApi.listFolders(workspaceId!),
      enabled: Boolean(workspaceId),
      staleTime: 10000,
    },
    queryClient
  );

  useEffect(() => {
    if (!workspaceId || typeof window === "undefined") {
      return;
    }
    const handleChanged = (event: Event) => {
      const detail = (event as CustomEvent<{ workspaceId?: string }>).detail;
      if (detail?.workspaceId && detail.workspaceId !== workspaceId) return;
      void queryClient.invalidateQueries({
        queryKey: conversaFavoritesKeys.folders(workspaceId),
      });
    };
    window.addEventListener(CONVERSA_FAVORITES_CHANGED_EVENT, handleChanged);
    return () => {
      window.removeEventListener(CONVERSA_FAVORITES_CHANGED_EVENT, handleChanged);
    };
  }, [workspaceId, queryClient]);

  const folder = useMemo(() => {
    const cleanRef = folderId?.trim().toLowerCase();
    if (!cleanRef) return null;
    return (
      (foldersQuery.data || []).find(
        (f) =>
          f.id.toLowerCase() === cleanRef ||
          Boolean(f.slug && f.slug.toLowerCase() === cleanRef)
      ) || null
    );
  }, [foldersQuery.data, folderId]);

  useEffect(() => {
    if (!folder?.slug || !folderId) return;
    if (folderId === folder.slug) return;
    navigate(
      `/crm/favoritos/${encodeURIComponent(folder.slug)}${search || ""}`,
      { replace: true }
    );
  }, [folder, folderId, search, navigate]);

  if (!workspaceId) {
    return (
      <div className="p-8 text-center text-sm text-muted-foreground">
        Selecione um workspace para acessar os Favoritos do CRM.
      </div>
    );
  }

  if (foldersQuery.isLoading && !folder) {
    return (
      <div
        role="status"
        aria-live="polite"
        className="flex flex-1 min-h-[240px] items-center justify-center py-12"
      >
        <div className="flex items-center gap-2.5 text-xs font-medium text-muted-foreground">
          <span className="h-4 w-4 animate-spin rounded-full border-2 border-primary border-t-transparent" />
          <span>Carregando pasta de favoritos...</span>
        </div>
      </div>
    );
  }

  if (!folder) {
    return (
      <div className="flex flex-1 items-center justify-center p-8">
        <EmptyState
          icon={<IconFolderOff className="h-6 w-6" />}
          title="Pasta de favoritos não encontrada"
          description="A pasta solicitada foi removida ou não pertence a este workspace."
          action={
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => navigate("/crm/inbox")}
            >
              Voltar para Caixa de Entrada
            </Button>
          }
        />
      </div>
    );
  }

  if (folder.target_type === "group") {
    return <ConversaGroupsView key={`fav-group-${folder.id}`} favoriteFolder={folder} />;
  }

  return <ConversaInboxView key={`fav-contact-${folder.id}`} favoriteFolder={folder} />;
};

export default ConversaFavoritesView;
