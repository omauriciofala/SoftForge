import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  IconAlertTriangle,
  IconEdit,
  IconFolderPlus,
  IconPlus,
  IconTrash,
  IconUser,
  IconUsersGroup,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { Modal } from "@/components/ui/modal";
import { CONVERSA_UNREAD_CHANGED_EVENT } from "@/features/dashboard/SessionAppTabBar";
import type {
  AppSidebarHook,
  DynamicAppSidebarContribution,
  DynamicSidebarExtraItem,
  RegisteredAppSidebarPlugin,
} from "@/features/sidebar-registry";
import { useOptionalWorkspaces } from "@/features/workspaces/WorkspaceContext";
import {
  CONVERSA_FAVORITES_CHANGED_EVENT,
  type ConversaFavoriteFolder,
  type FavoriteFolderTargetType,
  conversaFavoritesApi,
  conversaFavoritesKeys,
  notifyConversaFavoritesChanged,
  useSafeQueryClient,
} from "./conversaFavoritesApi";

function extractFavoriteApiError(err: unknown, fallback: string): string {
  if (typeof err === "object" && err !== null) {
    const resp = (
      err as {
        response?: {
          data?: {
            detail?: unknown;
            message?: unknown;
            error?: { message?: unknown };
          };
        };
      }
    ).response;
    const raw =
      resp?.data?.error?.message ?? resp?.data?.message ?? resp?.data?.detail;
    if (typeof raw === "string" && raw.trim()) {
      return raw.trim();
    }
  }
  return fallback;
}

function resolveActiveFavoriteFolderId(pathname: string): string | null {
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

function matchesFavoriteFolderRef(
  folder: Pick<ConversaFavoriteFolder, "id" | "slug">,
  ref: string | null | undefined
): boolean {
  const clean = ref?.trim().toLowerCase();
  if (!clean) return false;
  return (
    folder.id.toLowerCase() === clean ||
    Boolean(folder.slug && folder.slug.toLowerCase() === clean)
  );
}

export const useConversaSidebarContribution: AppSidebarHook = ({
  workspaceId,
  workspaceRole,
  pathname,
  navigate,
}) => {
  const navigateRef = useRef(navigate);
  navigateRef.current = navigate;
  const queryClient = useSafeQueryClient();
  const workspacesCtx = useOptionalWorkspaces();
  const effectiveRole = workspaceRole ?? workspacesCtx?.activeWorkspace?.role;
  const canManageFolders = effectiveRole === "owner" || effectiveRole === "admin";

  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [createName, setCreateName] = useState("");
  const [createType, setCreateType] = useState<FavoriteFolderTargetType>("group");
  const [createError, setCreateError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);

  const [renameTarget, setRenameTarget] = useState<ConversaFavoriteFolder | null>(
    null
  );
  const [renameName, setRenameName] = useState("");
  const [renameError, setRenameError] = useState<string | null>(null);
  const [renaming, setRenaming] = useState(false);

  const [deleteTarget, setDeleteTarget] = useState<ConversaFavoriteFolder | null>(
    null
  );
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);

  const summaryQuery = useQuery(
    {
      queryKey: conversaFavoritesKeys.sidebarSummary(workspaceId || ""),
      queryFn: () => conversaFavoritesApi.getSidebarSummary(workspaceId!),
      enabled: Boolean(workspaceId),
      refetchInterval: 10000,
      staleTime: 4000,
    },
    queryClient
  );

  useEffect(() => {
    if (!workspaceId || typeof window === "undefined") {
      return;
    }

    const handleRefresh = (event: Event) => {
      const detail = (event as CustomEvent<{ workspaceId?: string }>).detail;
      if (detail?.workspaceId && detail.workspaceId !== workspaceId) {
        return;
      }
      void queryClient.invalidateQueries({
        queryKey: conversaFavoritesKeys.workspace(workspaceId),
      });
    };

    window.addEventListener(CONVERSA_FAVORITES_CHANGED_EVENT, handleRefresh);
    window.addEventListener(CONVERSA_UNREAD_CHANGED_EVENT, handleRefresh);
    return () => {
      window.removeEventListener(CONVERSA_FAVORITES_CHANGED_EVENT, handleRefresh);
      window.removeEventListener(CONVERSA_UNREAD_CHANGED_EVENT, handleRefresh);
    };
  }, [workspaceId, queryClient]);

  const openCreateModal = useCallback(() => {
    setCreateName("");
    setCreateType("group");
    setCreateError(null);
    setIsCreateOpen(true);
  }, []);

  const openRenameModal = useCallback((folder: ConversaFavoriteFolder) => {
    setRenameTarget(folder);
    setRenameName(folder.name);
    setRenameError(null);
  }, []);

  const openDeleteModal = useCallback((folder: ConversaFavoriteFolder) => {
    setDeleteTarget(folder);
    setDeleteError(null);
  }, []);

  const handleCreateSubmit = useCallback(
    async (e: React.FormEvent) => {
      e.preventDefault();
      if (!workspaceId || !createName.trim() || creating) return;
      setCreating(true);
      setCreateError(null);
      try {
        const created = await conversaFavoritesApi.createFolder(workspaceId, {
          name: createName.trim(),
          target_type: createType,
        });
        await queryClient.invalidateQueries({
          queryKey: conversaFavoritesKeys.workspace(workspaceId),
        });
        notifyConversaFavoritesChanged(workspaceId);
        setIsCreateOpen(false);
        setCreateName("");
        navigateRef.current(
          `/crm/favoritos/${encodeURIComponent(created.slug || created.id)}`
        );
      } catch (err) {
        setCreateError(
          extractFavoriteApiError(err, "Não foi possível criar a pasta.")
        );
      } finally {
        setCreating(false);
      }
    },
    [workspaceId, createName, createType, creating, queryClient]
  );

  const handleRenameSubmit = useCallback(
    async (e: React.FormEvent) => {
      e.preventDefault();
      if (!workspaceId || !renameTarget || !renameName.trim() || renaming) return;
      setRenaming(true);
      setRenameError(null);
      try {
        const updated = await conversaFavoritesApi.updateFolder(
          workspaceId,
          renameTarget.id,
          {
            name: renameName.trim(),
          }
        );
        await queryClient.invalidateQueries({
          queryKey: conversaFavoritesKeys.workspace(workspaceId),
        });
        notifyConversaFavoritesChanged(workspaceId);
        const currentFolderRef = resolveActiveFavoriteFolderId(pathname);
        if (
          currentFolderRef &&
          matchesFavoriteFolderRef(renameTarget, currentFolderRef) &&
          updated?.slug
        ) {
          const curSearch =
            typeof window !== "undefined" ? window.location.search : "";
          navigateRef.current(
            `/crm/favoritos/${encodeURIComponent(updated.slug)}${curSearch}`,
            { replace: true }
          );
        }
        setRenameTarget(null);
      } catch (err) {
        setRenameError(
          extractFavoriteApiError(err, "Não foi possível renomear a pasta.")
        );
      } finally {
        setRenaming(false);
      }
    },
    [workspaceId, renameTarget, renameName, renaming, queryClient]
  );

  const handleDeleteConfirm = useCallback(async () => {
    if (!workspaceId || !deleteTarget || deleting) return;
    setDeleting(true);
    setDeleteError(null);
    const target = deleteTarget;
    try {
      await conversaFavoritesApi.deleteFolder(workspaceId, target.id);
      await queryClient.invalidateQueries({
        queryKey: conversaFavoritesKeys.workspace(workspaceId),
      });
      notifyConversaFavoritesChanged(workspaceId);
      setDeleteTarget(null);
      const currentFolderRef = resolveActiveFavoriteFolderId(pathname);
      if (matchesFavoriteFolderRef(target, currentFolderRef)) {
        navigateRef.current(
          target.target_type === "group" ? "/crm/grupos" : "/crm/inbox"
        );
      }
    } catch (err) {
      setDeleteError(
        extractFavoriteApiError(err, "Não foi possível excluir a pasta.")
      );
    } finally {
      setDeleting(false);
    }
  }, [workspaceId, deleteTarget, deleting, queryClient, pathname]);

  return useMemo<DynamicAppSidebarContribution>(() => {
    const summary = summaryQuery.data;
    const inboxUnread = summary?.inbox_unread_count ?? 0;
    const groupsUnread = summary?.groups_unread_count ?? 0;
    const folders = summary?.folders ?? [];

    const activeFolderRef = resolveActiveFavoriteFolderId(pathname);
    const activeFolder = activeFolderRef
      ? folders.find((f) => matchesFavoriteFolderRef(f, activeFolderRef))
      : undefined;

    const extraItems: DynamicSidebarExtraItem[] = folders.map((folder) => ({
      id: `favorite-folder-${folder.id}`,
      label: folder.name,
      href: `/crm/favoritos/${encodeURIComponent(folder.slug || folder.id)}`,
      icon: folder.target_type === "group" ? IconUsersGroup : IconUser,
      count: folder.unread_count > 0 ? folder.unread_count : undefined,
      title: `${folder.name} (${
        folder.target_type === "group" ? "Grupos" : "Contatos"
      })`,
      actions: canManageFolders
        ? [
            {
              id: `rename-favorite-${folder.id}`,
              title: "Renomear pasta",
              ariaLabel: `Renomear ${folder.name}`,
              icon: IconEdit,
              onClick: () => openRenameModal(folder),
            },
            {
              id: `delete-favorite-${folder.id}`,
              title: "Excluir pasta",
              ariaLabel: `Excluir ${folder.name}`,
              icon: IconTrash,
              onClick: () => openDeleteModal(folder),
            },
          ]
        : undefined,
    }));

    const modalsNode = (
      <>
        <Modal
          open={isCreateOpen}
          onClose={() => {
            if (!creating) setIsCreateOpen(false);
          }}
          title="Nova Pasta de Favoritos"
          subtitle="Agrupe grupos ou contatos em pastas fixas na sidebar."
          icon={<IconFolderPlus size={18} />}
          size="sm"
          footer={
            <div className="flex w-full items-center justify-end gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setIsCreateOpen(false)}
                disabled={creating}
              >
                Cancelar
              </Button>
              <Button
                type="submit"
                form="conversa-create-favorite-folder-form"
                size="sm"
                data-testid="favorite-folder-create-submit"
                disabled={creating || !createName.trim()}
              >
                {creating ? "Criando..." : "Criar"}
              </Button>
            </div>
          }
        >
          <form
            id="conversa-create-favorite-folder-form"
            onSubmit={(e) => void handleCreateSubmit(e)}
            className="space-y-4"
          >
            {createError && (
              <div
                role="alert"
                className="flex items-center gap-2 rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
              >
                <IconAlertTriangle size={14} className="shrink-0" />
                <span>{createError}</span>
              </div>
            )}

            <div className="space-y-1.5">
              <label
                htmlFor="favorite-folder-name-input"
                className="text-xs font-normal text-muted-foreground"
              >
                Nome da Pasta *
              </label>
              <ClearableInput
                id="favorite-folder-name-input"
                data-testid="favorite-folder-name-input"
                placeholder="Ex: Diretoria, Suporte VIP..."
                value={createName}
                onChange={(e) => setCreateName(e.target.value)}
                onClear={() => setCreateName("")}
                maxLength={120}
                disabled={creating}
                required
                autoFocus
              />
            </div>

            <div className="space-y-1.5">
              <span className="text-xs font-normal text-muted-foreground">
                Tipo da Pasta *
              </span>
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  data-testid="favorite-folder-type-group"
                  onClick={() => setCreateType("group")}
                  disabled={creating}
                  className={`flex items-center justify-center gap-2 rounded-lg border px-3 py-2.5 text-xs font-medium transition-colors ${
                    createType === "group"
                      ? "border-primary bg-primary/10 text-primary font-semibold"
                      : "border-border bg-background text-muted-foreground hover:text-foreground"
                  }`}
                >
                  <IconUsersGroup size={16} />
                  <span>Grupos</span>
                </button>
                <button
                  type="button"
                  data-testid="favorite-folder-type-contact"
                  onClick={() => setCreateType("contact")}
                  disabled={creating}
                  className={`flex items-center justify-center gap-2 rounded-lg border px-3 py-2.5 text-xs font-medium transition-colors ${
                    createType === "contact"
                      ? "border-primary bg-primary/10 text-primary font-semibold"
                      : "border-border bg-background text-muted-foreground hover:text-foreground"
                  }`}
                >
                  <IconUser size={16} />
                  <span>Contatos</span>
                </button>
              </div>
              <p className="text-[11px] text-muted-foreground">
                O tipo da pasta não pode ser alterado após a criação.
              </p>
            </div>
          </form>
        </Modal>

        <Modal
          open={Boolean(renameTarget)}
          onClose={() => {
            if (!renaming) setRenameTarget(null);
          }}
          title="Renomear Pasta de Favoritos"
          subtitle="Atualize o nome exibido na sidebar do CRM."
          icon={<IconEdit size={18} />}
          size="sm"
          footer={
            <div className="flex w-full items-center justify-end gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setRenameTarget(null)}
                disabled={renaming}
              >
                Cancelar
              </Button>
              <Button
                type="submit"
                form="conversa-rename-favorite-folder-form"
                size="sm"
                data-testid="favorite-folder-rename-submit"
                disabled={renaming || !renameName.trim()}
              >
                {renaming ? "Salvando..." : "Salvar"}
              </Button>
            </div>
          }
        >
          <form
            id="conversa-rename-favorite-folder-form"
            onSubmit={(e) => void handleRenameSubmit(e)}
            className="space-y-3"
          >
            {renameError && (
              <div
                role="alert"
                className="flex items-center gap-2 rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
              >
                <IconAlertTriangle size={14} className="shrink-0" />
                <span>{renameError}</span>
              </div>
            )}

            <div className="space-y-1.5">
              <label
                htmlFor="favorite-folder-rename-input"
                className="text-xs font-normal text-muted-foreground"
              >
                Nome da Pasta *
              </label>
              <ClearableInput
                id="favorite-folder-rename-input"
                data-testid="favorite-folder-rename-input"
                placeholder="Nome da pasta..."
                value={renameName}
                onChange={(e) => setRenameName(e.target.value)}
                onClear={() => setRenameName("")}
                maxLength={120}
                disabled={renaming}
                required
                autoFocus
              />
            </div>
          </form>
        </Modal>

        <Modal
          open={Boolean(deleteTarget)}
          onClose={() => {
            if (!deleting) setDeleteTarget(null);
          }}
          title="Excluir Pasta de Favoritos"
          subtitle="Nenhuma conversa ou mensagem será apagada."
          icon={<IconTrash size={18} />}
          size="sm"
          footer={
            <div className="flex w-full items-center justify-end gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setDeleteTarget(null)}
                disabled={deleting}
              >
                Cancelar
              </Button>
              <Button
                type="button"
                variant="destructive"
                size="sm"
                data-testid="favorite-folder-delete-confirm"
                onClick={() => void handleDeleteConfirm()}
                disabled={deleting}
              >
                {deleting ? "Excluindo..." : "Excluir"}
              </Button>
            </div>
          }
        >
          <div className="space-y-3">
            {deleteError && (
              <div
                role="alert"
                className="flex items-center gap-2 rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
              >
                <IconAlertTriangle size={14} className="shrink-0" />
                <span>{deleteError}</span>
              </div>
            )}

            <p className="text-xs text-foreground leading-relaxed">
              Deseja excluir a pasta{" "}
              <strong className="font-semibold">{deleteTarget?.name}</strong>?
            </p>
            <p className="text-xs text-muted-foreground leading-relaxed">
              {deleteTarget?.target_type === "group"
                ? "Os grupos vinculados não são apagados e voltarão automaticamente para o menu Grupos."
                : "Os contatos vinculados e seus históricos permanecem intactos na Caixa de Entrada e em Contatos."}
            </p>
          </div>
        </Modal>
      </>
    );

    return {
      itemsByFeatureId: {
        conversa_inbox: {
          count: inboxUnread > 0 ? inboxUnread : undefined,
        },
        conversa_groups: {
          count: groupsUnread > 0 ? groupsUnread : undefined,
        },
      },
      extraSections: [
        {
          id: "conversa-favorite-folders",
          label: "Favoritos",
          headerAction: canManageFolders
            ? {
                id: "create-favorite-folder",
                title: "Criar Pasta de Favoritos",
                ariaLabel: "Criar Pasta de Favoritos",
                icon: IconPlus,
                onClick: openCreateModal,
              }
            : undefined,
          items: extraItems,
          emptyMessage: canManageFolders
            ? "Clique em + para criar uma pasta"
            : "Nenhuma pasta criada",
        },
      ],
      breadcrumbSuffix: activeFolder ? activeFolder.name : null,
      modals: modalsNode,
    };
  }, [
    summaryQuery.data,
    pathname,
    canManageFolders,
    openCreateModal,
    openRenameModal,
    openDeleteModal,
    isCreateOpen,
    creating,
    createError,
    createName,
    createType,
    handleCreateSubmit,
    renameTarget,
    renaming,
    renameError,
    renameName,
    handleRenameSubmit,
    deleteTarget,
    deleting,
    deleteError,
    handleDeleteConfirm,
  ]);
};

export const APP_SIDEBAR_PLUGIN: RegisteredAppSidebarPlugin = {
  appId: "conversa",
  useAppSidebarContribution: useConversaSidebarContribution,
};

export default APP_SIDEBAR_PLUGIN;
