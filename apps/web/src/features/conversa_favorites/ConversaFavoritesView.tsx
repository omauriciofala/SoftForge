import React, { useEffect, useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { IconFolder, IconFolderOff, IconMessageCircle, IconUsersGroup } from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/data-table-card";
import { useIsMobile } from "@/core/mobile/useIsMobile";
import { useRouter } from "@/core/router";
import { ConversaGroupsView } from "@/features/conversa_groups/ConversaGroupsView";
import { ConversaInboxView } from "@/features/conversa_inbox/ConversaInboxView";
import { useMobileViewport } from "@/features/dashboard/MobileShell";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { cn } from "@/lib/utils";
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
  const isMobile = useIsMobile();
  const { isMobileFullscreen } = useMobileViewport();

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

  const folders = foldersQuery.data || [];

  if (!folder) {
    if (isMobile && folders.length > 0) {
      return (
        <div
          data-testid="mobile-favorites-folders"
          className="flex-1 overflow-y-auto px-3 py-4 space-y-3 bg-background"
        >
          <div className="space-y-0.5 px-1">
            <h2 className="text-sm font-semibold text-foreground">Pastas de Favoritos</h2>
            <p className="text-xs text-muted-foreground">
              Escolha uma pasta para visualizar os contatos ou grupos salvos.
            </p>
          </div>
          <div className="space-y-2">
            {folders.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() =>
                  navigate(
                    `/crm/favoritos/${encodeURIComponent(item.slug || item.id)}${search || ""}`
                  )
                }
                className="w-full min-h-14 flex items-center gap-3 rounded-xl border border-border bg-card px-3.5 py-3 text-left hover:border-primary/40 active:bg-muted/60 transition-colors"
              >
                <div className="h-9 w-9 rounded-lg bg-primary/10 text-primary flex items-center justify-center shrink-0">
                  {item.target_type === "group" ? (
                    <IconUsersGroup className="h-4 w-4" />
                  ) : (
                    <IconMessageCircle className="h-4 w-4" />
                  )}
                </div>
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-semibold text-foreground truncate">{item.name}</p>
                  <p className="text-xs text-muted-foreground">
                    {item.target_type === "group" ? "Grupos WhatsApp" : "Conversas 1:1"}
                  </p>
                </div>
              </button>
            ))}
          </div>
        </div>
      );
    }

    return (
      <div className="flex flex-1 items-center justify-center p-8">
        <EmptyState
          icon={<IconFolderOff className="h-6 w-6" />}
          title={
            folderId
              ? "Pasta de favoritos não encontrada"
              : "Nenhuma pasta de favoritos cadastrada"
          }
          description={
            folderId
              ? "A pasta solicitada foi removida ou não pertence a este workspace."
              : "Crie uma pasta de favoritos na Caixa de Entrada ou Grupos para organizar seus atendimentos."
          }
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

  const content =
    folder.target_type === "group" ? (
      <ConversaGroupsView key={`fav-group-${folder.id}`} favoriteFolder={folder} />
    ) : (
      <ConversaInboxView key={`fav-contact-${folder.id}`} favoriteFolder={folder} />
    );

  if (isMobile && folders.length > 0 && !isMobileFullscreen) {
    return (
      <div className="flex-1 flex flex-col min-h-0 h-full overflow-hidden bg-background">
        <div
          data-testid="mobile-favorites-folder-bar"
          className="flex items-center gap-2 overflow-x-auto px-3 py-2 border-b border-border bg-card/60 shrink-0"
        >
          <IconFolder className="h-4 w-4 text-primary shrink-0" />
          {folders.map((item) => {
            const active = item.id === folder.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() =>
                  navigate(
                    `/crm/favoritos/${encodeURIComponent(item.slug || item.id)}${search || ""}`
                  )
                }
                aria-current={active ? "page" : undefined}
                className={cn(
                  "h-8 px-3 rounded-full text-xs font-medium whitespace-nowrap border transition-colors shrink-0",
                  active
                    ? "bg-primary text-primary-foreground border-primary"
                    : "bg-background text-foreground border-border hover:border-primary/40"
                )}
              >
                {item.name}
              </button>
            );
          })}
        </div>
        <div className="flex-1 min-h-0 flex">{content}</div>
      </div>
    );
  }

  return content;
};

export default ConversaFavoritesView;
