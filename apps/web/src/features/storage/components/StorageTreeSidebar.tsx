import React from "react";
import {
  IconBoxMultiple,
  IconBrain,
  IconChevronDown,
  IconChevronRight,
  IconCoins,
  IconDownload,
  IconEdit,
  IconFolder,
  IconFolderOpen,
  IconFolderPlus,
  IconLayoutKanban,
  IconLink,
  IconMessages,
  IconPackages,
  IconPlus,
  IconRefresh,
  IconRobot,
  IconServer,
  IconShieldLock,
  IconTicket,
  IconTrash,
  IconUser,
  IconUsers,
  IconUsersGroup,
} from "@tabler/icons-react";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import {
  type ExplorerSection,
  getFolderIconColor,
  treeNodeToFolderItem,
} from "../storageMimeUtils";
import {
  formatFileSize,
  type StorageExplorerResponse,
  type StorageFolderItem,
  type StorageFolderTreeNode,
  type StorageRepoExplorerResponse,
  type StoredFileItem,
} from "../types";

export interface StorageTreeSidebarProps {
  activeSection: ExplorerSection;
  workspaceId: string;
  subSidebarRef: React.RefObject<HTMLElement>;
  subSidebarWidth: number;
  isResizingSubSidebar: boolean;
  onStartResizeSubSidebar: (e: React.MouseEvent<HTMLDivElement>) => void;
  onResetSubSidebarWidth: () => void;
  folderSearchQuery: string;
  onFolderSearchQueryChange: (query: string) => void;
  explorer: StorageExplorerResponse | null;
  repoExplorer: StorageRepoExplorerResponse | null;
  currentFolderId: string | null;
  onSelectRootFolder: () => void;
  repoPath: string;
  onSelectRootRepo: () => void;
  sharedRootExpanded: boolean;
  onToggleSharedRoot: () => void;
  personalRootExpanded: boolean;
  onTogglePersonalRoot: () => void;
  repoRootExpanded: boolean;
  onToggleRepoRoot: () => void;
  expandedFolderIds: Set<string>;
  onToggleFolderExpanded: (folderId: string) => void;
  expandedRepoPaths: Set<string>;
  onToggleRepoFolderExpanded: (path: string) => void;
  onOpenFolder: (node: StorageFolderTreeNode) => void;
  onOpenRepoFolder: (path: string) => void;
  onOpenCreateFolderModal: (
    parentOverride: string | null,
    scopeOverride?: "shared" | "personal"
  ) => void;
  onOpenEditFolderModal: (folder: StorageFolderItem) => void;
  onOpenAclModal: (folder: StorageFolderItem) => void;
  onOpenCreateShareModal: (opts: { file?: StoredFileItem; folder?: StorageFolderItem }) => void;
  onDownloadFolderZip: (folderId: string, archiveName: string) => void;
  onTrashFolder: (folderId: string) => void;
  onOpenCreateRepoFolderModal: (parentPath: string) => void;
  onOpenRenameRepoItemModal: (item: { path: string; name: string }) => void;
  onDownloadRepoFolderZip: (path: string, archiveName: string) => void;
  onDeleteRepoFolder: (path: string) => void;
  selectedModuleKey?: string | null;
  selectedContextGroup?: string | null;
  selectedContextId?: string | null;
  onSelectModulePath?: (
    moduleKey: string | null,
    contextGroup?: string | null,
    contextId?: string | null
  ) => void;
}

function getModuleSidebarIcon(moduleKey: string): React.ReactNode {
  switch (moduleKey) {
    case "conversa":
      return <IconMessages size={15} className="shrink-0 text-emerald-500" />;
    case "suprimentos":
      return <IconPackages size={15} className="shrink-0 text-amber-500" />;
    case "tickets":
      return <IconTicket size={15} className="shrink-0 text-sky-500" />;
    case "financas":
      return <IconCoins size={15} className="shrink-0 text-teal-500" />;
    case "pessoas":
      return <IconUsers size={15} className="shrink-0 text-indigo-500" />;
    case "agentico":
      return <IconRobot size={15} className="shrink-0 text-violet-500" />;
    case "projects":
      return <IconLayoutKanban size={15} className="shrink-0 text-blue-500" />;
    case "knowledge":
      return <IconBrain size={15} className="shrink-0 text-fuchsia-500" />;
    default:
      return <IconBoxMultiple size={15} className="shrink-0 text-violet-500" />;
  }
}

export const StorageTreeSidebar: React.FC<StorageTreeSidebarProps> = ({
  activeSection,
  workspaceId,
  subSidebarRef,
  subSidebarWidth,
  isResizingSubSidebar,
  onStartResizeSubSidebar,
  onResetSubSidebarWidth,
  folderSearchQuery,
  onFolderSearchQueryChange,
  explorer,
  repoExplorer,
  currentFolderId,
  onSelectRootFolder,
  repoPath,
  onSelectRootRepo,
  sharedRootExpanded,
  onToggleSharedRoot,
  personalRootExpanded,
  onTogglePersonalRoot,
  repoRootExpanded,
  onToggleRepoRoot,
  expandedFolderIds,
  onToggleFolderExpanded,
  expandedRepoPaths,
  onToggleRepoFolderExpanded,
  onOpenFolder,
  onOpenRepoFolder,
  onOpenCreateFolderModal,
  onOpenEditFolderModal,
  onOpenAclModal,
  onOpenCreateShareModal,
  onDownloadFolderZip,
  onTrashFolder,
  onOpenCreateRepoFolderModal,
  onOpenRenameRepoItemModal,
  onDownloadRepoFolderZip,
  onDeleteRepoFolder,
  selectedModuleKey,
  selectedContextGroup,
  selectedContextId,
  onSelectModulePath,
}) => {
  const allTreeNodes = explorer?.folder_tree || [];
  const repoTreeNodes = repoExplorer?.folder_tree || [];
  const moduleBuckets = explorer?.module_buckets || [];
  const [modulesRootExpanded, setModulesRootExpanded] = React.useState<boolean>(true);
  const [expandedModuleNodes, setExpandedModuleNodes] = React.useState<Set<string>>(
    () => new Set(["conversa", "conversa:direct", "conversa:groups"])
  );

  React.useEffect(() => {
    if (selectedModuleKey) {
      setExpandedModuleNodes((prev) => {
        const next = new Set(prev);
        next.add(selectedModuleKey);
        if (selectedContextGroup) {
          next.add(`${selectedModuleKey}:${selectedContextGroup}`);
        }
        return next;
      });
    }
  }, [selectedModuleKey, selectedContextGroup]);

  const toggleModuleNodeExpanded = (nodeKey: string) => {
    setExpandedModuleNodes((prev) => {
      const next = new Set(prev);
      if (next.has(nodeKey)) next.delete(nodeKey);
      else next.add(nodeKey);
      return next;
    });
  };

  const renderFolderTreeNodes = (
    parentId: string | null,
    scope: "shared" | "personal",
    depth: number = 0
  ): React.ReactNode => {
    const q = folderSearchQuery.trim().toLowerCase();
    const nodes = allTreeNodes.filter((n) => {
      if (n.scope !== scope) return false;
      if (q) {
        return depth === 0 && n.name.toLowerCase().includes(q);
      }
      return (n.parent_id || null) === parentId;
    });

    if (nodes.length === 0) {
      if (depth === 0) {
        if (!explorer) {
          return (
            <div className="px-3 py-1.5 flex items-center gap-1.5 text-[11px] text-muted-foreground">
              <IconRefresh size={12} className="animate-spin text-primary shrink-0" />
              <span>Carregando pastas...</span>
            </div>
          );
        }
        return (
          <div className="px-3 py-1.5 text-[11px] text-muted-foreground italic">
            {q ? "Nenhuma pasta encontrada." : "Nenhuma pasta criada."}
          </div>
        );
      }
      return null;
    }

    return (
      <div className="space-y-0.5">
        {nodes.map((node) => {
          const childrenCount = allTreeNodes.filter(
            (c) => c.scope === scope && c.parent_id === node.id
          ).length;
          const isExpanded = expandedFolderIds.has(node.id) || Boolean(q);
          const isSelected = currentFolderId === node.id;
          const hasCustomAcl =
            node.acl_rules?.roles && Object.keys(node.acl_rules.roles).length > 0;
          const folderItem = treeNodeToFolderItem(node, workspaceId);

          return (
            <div key={node.id}>
              <div
                style={{ paddingLeft: `${depth * 12 + 6}px` }}
                className={`group flex items-center justify-between gap-1 pr-1.5 py-1 rounded-md text-xs transition-colors ${
                  isSelected
                    ? "bg-primary/15 text-primary font-semibold"
                    : "text-muted-foreground hover:bg-muted/70 hover:text-foreground"
                }`}
              >
                <div className="flex items-center gap-1 min-w-0 flex-1">
                  {childrenCount > 0 && !q ? (
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        onToggleFolderExpanded(node.id);
                      }}
                      className="h-4 w-4 flex items-center justify-center rounded hover:bg-muted text-muted-foreground shrink-0"
                      title={isExpanded ? "Recolher subpastas" : "Expandir subpastas"}
                    >
                      {isExpanded ? <IconChevronDown size={12} /> : <IconChevronRight size={12} />}
                    </button>
                  ) : (
                    <span className="w-4 shrink-0" />
                  )}

                  <button
                    type="button"
                    onClick={() => onOpenFolder(node)}
                    className="flex items-center gap-1.5 min-w-0 flex-1 text-left"
                    title={node.name}
                  >
                    {isSelected || isExpanded ? (
                      <IconFolderOpen
                        size={15}
                        className={`shrink-0 ${getFolderIconColor(node.color)}`}
                      />
                    ) : (
                      <IconFolder
                        size={15}
                        className={`shrink-0 ${getFolderIconColor(node.color)}`}
                      />
                    )}
                    <span className="truncate">{node.name}</span>
                    {hasCustomAcl && (
                      <IconShieldLock
                        size={11}
                        className="text-amber-500 shrink-0"
                        title="Possui regras de ACL personalizadas"
                      />
                    )}
                  </button>
                </div>

                <div className="flex items-center gap-0.5 shrink-0">
                  {node.files_count > 0 && (
                    <span className="text-[10px] text-muted-foreground px-1 group-hover:hidden">
                      {node.files_count}
                    </span>
                  )}
                  <div
                    onClick={(e) => e.stopPropagation()}
                    className="opacity-0 group-hover:opacity-100 focus-within:opacity-100 transition-opacity"
                  >
                    <ActionMenu>
                      <ActionMenuItem
                        icon={<IconFolderPlus size={14} />}
                        onClick={() =>
                          onOpenCreateFolderModal(
                            node.id,
                            node.scope === "personal" ? "personal" : "shared"
                          )
                        }
                      >
                        Subpasta
                      </ActionMenuItem>
                      <ActionMenuItem
                        icon={<IconEdit size={14} />}
                        onClick={() => onOpenEditFolderModal(folderItem)}
                      >
                        Editar
                      </ActionMenuItem>
                      {folderItem.effective_permissions.can_manage_acl && (
                        <ActionMenuItem
                          icon={<IconShieldLock size={14} />}
                          onClick={() => onOpenAclModal(folderItem)}
                        >
                          Permissões
                        </ActionMenuItem>
                      )}
                      <ActionMenuItem
                        icon={<IconLink size={14} />}
                        onClick={() => onOpenCreateShareModal({ folder: folderItem })}
                      >
                        Compartilhar
                      </ActionMenuItem>
                      <ActionMenuItem
                        icon={<IconDownload size={14} />}
                        onClick={() => onDownloadFolderZip(node.id, `${node.name}.zip`)}
                      >
                        Baixar
                      </ActionMenuItem>
                      <ActionMenuSeparator />
                      <ActionMenuItem
                        variant="danger"
                        icon={<IconTrash size={14} />}
                        onClick={() => onTrashFolder(node.id)}
                      >
                        Lixeira
                      </ActionMenuItem>
                    </ActionMenu>
                  </div>
                </div>
              </div>

              {childrenCount > 0 && isExpanded && !q && (
                <div>{renderFolderTreeNodes(node.id, scope, depth + 1)}</div>
              )}
            </div>
          );
        })}
      </div>
    );
  };

  const renderRepoTreeNodes = (
    parentPath: string | null,
    depth: number = 0
  ): React.ReactNode => {
    const q = folderSearchQuery.trim().toLowerCase();
    const nodes = repoTreeNodes.filter((n) => {
      if (q) {
        return depth === 0 && n.name.toLowerCase().includes(q);
      }
      return (n.parent_path || null) === parentPath;
    });

    if (nodes.length === 0) {
      if (depth === 0) {
        if (!repoExplorer) {
          return (
            <div className="px-3 py-1.5 flex items-center gap-1.5 text-[11px] text-muted-foreground">
              <IconRefresh size={12} className="animate-spin text-amber-500 shrink-0" />
              <span>Carregando pastas...</span>
            </div>
          );
        }
        return (
          <div className="px-3 py-1.5 text-[11px] text-muted-foreground italic">
            {q ? "Nenhuma pasta encontrada." : "Nenhuma subpasta em /var/repo/."}
          </div>
        );
      }
      return null;
    }

    return (
      <div className="space-y-0.5">
        {nodes.map((node) => {
          const childrenCount = repoTreeNodes.filter(
            (c) => (c.parent_path || null) === node.path
          ).length;
          const isExpanded = expandedRepoPaths.has(node.path) || Boolean(q);
          const isSelected = repoPath === node.path;

          return (
            <div key={node.path}>
              <div
                style={{ paddingLeft: `${depth * 12 + 6}px` }}
                className={`group flex items-center justify-between gap-1 pr-1.5 py-1 rounded-md text-xs transition-colors ${
                  isSelected
                    ? "bg-primary/15 text-primary font-semibold"
                    : "text-muted-foreground hover:bg-muted/70 hover:text-foreground"
                }`}
              >
                <div className="flex items-center gap-1 min-w-0 flex-1">
                  {childrenCount > 0 && !q ? (
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        onToggleRepoFolderExpanded(node.path);
                      }}
                      className="h-4 w-4 flex items-center justify-center rounded hover:bg-muted text-muted-foreground shrink-0"
                      title={isExpanded ? "Recolher subpastas" : "Expandir subpastas"}
                    >
                      {isExpanded ? <IconChevronDown size={12} /> : <IconChevronRight size={12} />}
                    </button>
                  ) : (
                    <span className="w-4 shrink-0" />
                  )}

                  <button
                    type="button"
                    onClick={() => onOpenRepoFolder(node.path)}
                    className="flex items-center gap-1.5 min-w-0 flex-1 text-left"
                    title={`/var/repo/${node.path}`}
                  >
                    {isSelected || isExpanded ? (
                      <IconFolderOpen size={15} className="shrink-0 text-amber-500" />
                    ) : (
                      <IconFolder size={15} className="shrink-0 text-amber-500" />
                    )}
                    <span className="truncate">{node.name}</span>
                  </button>
                </div>

                <div className="flex items-center gap-0.5 shrink-0">
                  {node.files_count > 0 && (
                    <span className="text-[10px] text-muted-foreground px-1 group-hover:hidden">
                      {node.files_count}
                    </span>
                  )}
                  <div
                    onClick={(e) => e.stopPropagation()}
                    className="opacity-0 group-hover:opacity-100 focus-within:opacity-100 transition-opacity"
                  >
                    <ActionMenu>
                      <ActionMenuItem
                        icon={<IconFolderPlus size={14} />}
                        onClick={() => onOpenCreateRepoFolderModal(node.path)}
                      >
                        Subpasta
                      </ActionMenuItem>
                      <ActionMenuItem
                        icon={<IconEdit size={14} />}
                        onClick={() =>
                          onOpenRenameRepoItemModal({ path: node.path, name: node.name })
                        }
                      >
                        Renomear
                      </ActionMenuItem>
                      <ActionMenuItem
                        icon={<IconDownload size={14} />}
                        onClick={() => onDownloadRepoFolderZip(node.path, `${node.name}.zip`)}
                      >
                        Baixar
                      </ActionMenuItem>
                      <ActionMenuSeparator />
                      <ActionMenuItem
                        variant="danger"
                        icon={<IconTrash size={14} />}
                        onClick={() => onDeleteRepoFolder(node.path)}
                      >
                        Excluir
                      </ActionMenuItem>
                    </ActionMenu>
                  </div>
                </div>
              </div>

              {childrenCount > 0 && isExpanded && !q && (
                <div>{renderRepoTreeNodes(node.path, depth + 1)}</div>
              )}
            </div>
          );
        })}
      </div>
    );
  };

  return (
    <aside
      ref={subSidebarRef}
      style={{ width: `${subSidebarWidth}px` }}
      className="relative sticky top-[var(--sf-shell-top-offset,56px)] h-[calc(100vh-var(--sf-shell-top-offset,56px))] border-r border-border bg-muted/20 dark:bg-card/40 flex flex-col shrink-0 z-10"
    >
      {/* Topo da Sub-Sidebar: Filtro rápido de pastas + Botão Nova Pasta */}
      <div className="h-11 px-2.5 flex items-center gap-1.5 border-b border-border bg-card/40 shrink-0">
        <div className="flex-1 min-w-0">
          <ClearableInput
            placeholder={
              activeSection === "modulos"
                ? "Filtrar módulos ou origens..."
                : "Filtrar pastas..."
            }
            value={folderSearchQuery}
            onChange={(e) => onFolderSearchQueryChange(e.target.value)}
            onClear={() => onFolderSearchQueryChange("")}
            className="h-7 text-xs bg-background/80"
          />
        </div>
        {activeSection !== "modulos" && (
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="h-7 px-2 text-xs shrink-0"
            onClick={() => {
              if (activeSection === "repo") {
                onOpenCreateRepoFolderModal(repoPath);
              } else {
                onOpenCreateFolderModal(
                  currentFolderId,
                  activeSection === "meus-arquivos" ? "personal" : "shared"
                );
              }
            }}
            title={
              activeSection === "repo"
                ? "Criar Subpasta em /var/repo/"
                : currentFolderId
                  ? "Criar Subpasta na pasta selecionada"
                  : "Criar Nova Pasta Raiz"
            }
          >
            <IconFolderPlus size={14} className="mr-1" />
            Pasta
          </Button>
        )}
      </div>

      {/* Árvore Hierárquica de Pastas e Subpastas do Menu Selecionado */}
      <nav className="flex-1 overflow-y-auto px-2 py-2.5 space-y-2">
        {activeSection === "repo" ? (
          <div className="space-y-1">
            <div
              className={`flex items-center justify-between px-1.5 py-1 rounded-md text-xs transition-colors ${
                !repoPath
                  ? "bg-primary/15 text-primary font-semibold"
                  : "text-foreground/85 hover:bg-muted/70 font-medium"
              }`}
            >
              <div className="flex items-center gap-1 min-w-0 flex-1">
                <button
                  type="button"
                  onClick={onToggleRepoRoot}
                  className="h-4 w-4 flex items-center justify-center rounded hover:bg-muted text-muted-foreground shrink-0"
                >
                  {repoRootExpanded ? (
                    <IconChevronDown size={12} />
                  ) : (
                    <IconChevronRight size={12} />
                  )}
                </button>
                <button
                  type="button"
                  onClick={onSelectRootRepo}
                  className="flex items-center gap-1.5 min-w-0 flex-1 text-left"
                >
                  <IconServer size={14} className="text-amber-500 shrink-0" />
                  <span className="truncate">Servidor (/var/repo)</span>
                </button>
              </div>
              <button
                type="button"
                onClick={() => onOpenCreateRepoFolderModal("")}
                className="h-5 w-5 flex items-center justify-center rounded hover:bg-muted text-muted-foreground hover:text-foreground shrink-0"
                title="Nova pasta na raiz de /var/repo/"
              >
                <IconPlus size={13} />
              </button>
            </div>

            {repoRootExpanded && renderRepoTreeNodes(null, 0)}
          </div>
        ) : activeSection === "modulos" ? (
          <div className="space-y-1">
            <div
              className={`flex items-center justify-between px-1.5 py-1 rounded-md text-xs transition-colors ${
                !selectedModuleKey
                  ? "bg-primary/15 text-primary font-semibold"
                  : "text-foreground/85 hover:bg-muted/70 font-medium"
              }`}
            >
              <div className="flex items-center gap-1 min-w-0 flex-1">
                <button
                  type="button"
                  onClick={() => setModulesRootExpanded((p) => !p)}
                  className="h-4 w-4 flex items-center justify-center rounded hover:bg-muted text-muted-foreground shrink-0"
                >
                  {modulesRootExpanded ? (
                    <IconChevronDown size={12} />
                  ) : (
                    <IconChevronRight size={12} />
                  )}
                </button>
                <button
                  type="button"
                  onClick={() => onSelectModulePath?.(null, null, null)}
                  className="flex items-center gap-1.5 min-w-0 flex-1 text-left"
                >
                  <IconBoxMultiple size={14} className="text-violet-500 shrink-0" />
                  <span className="truncate">Anexos de Módulos</span>
                </button>
              </div>
            </div>

            {modulesRootExpanded && (
              <div className="space-y-0.5">
                {moduleBuckets
                  .filter((b) => {
                    const q = folderSearchQuery.trim().toLowerCase();
                    if (!q) return true;
                    if (b.module_label.toLowerCase().includes(q)) return true;
                    return (b.groups || []).some(
                      (g) =>
                        g.context_group_label.toLowerCase().includes(q) ||
                        g.items.some((it) => it.context_label.toLowerCase().includes(q))
                    );
                  })
                  .map((b) => {
                    const q = folderSearchQuery.trim().toLowerCase();
                    const groups = b.groups || [];
                    const hasGroups = groups.length > 0;
                    const modExpanded = expandedModuleNodes.has(b.module_key) || Boolean(q);
                    const isModSelected =
                      selectedModuleKey === b.module_key &&
                      !selectedContextGroup &&
                      !selectedContextId;

                    return (
                      <div key={b.module_key}>
                        <div
                          style={{ paddingLeft: "6px" }}
                          className={`flex items-center justify-between gap-1 pr-1.5 py-1 rounded-md text-xs transition-colors ${
                            isModSelected
                              ? "bg-primary/15 text-primary font-semibold"
                              : "text-muted-foreground hover:bg-muted/70 hover:text-foreground"
                          }`}
                        >
                          <div className="flex items-center gap-1 min-w-0 flex-1">
                            {hasGroups ? (
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  toggleModuleNodeExpanded(b.module_key);
                                }}
                                className="h-4 w-4 flex items-center justify-center rounded hover:bg-muted text-muted-foreground shrink-0"
                              >
                                {modExpanded ? (
                                  <IconChevronDown size={12} />
                                ) : (
                                  <IconChevronRight size={12} />
                                )}
                              </button>
                            ) : (
                              <span className="w-4 shrink-0" />
                            )}
                            <button
                              type="button"
                              onClick={() => onSelectModulePath?.(b.module_key, null, null)}
                              className="flex items-center gap-1.5 min-w-0 flex-1 text-left"
                              title={b.module_label}
                            >
                              {getModuleSidebarIcon(b.module_key)}
                              <span className="truncate">{b.module_label}</span>
                            </button>
                          </div>
                          <span className="text-[10px] text-muted-foreground px-1">
                            {b.files_count}
                          </span>
                        </div>

                        {hasGroups && modExpanded && (
                          <div className="space-y-0.5">
                            {groups.map((grp) => {
                              const grpKey = `${b.module_key}:${grp.context_group}`;
                              const filteredItems = q
                                ? grp.items.filter(
                                    (it) =>
                                      it.context_label.toLowerCase().includes(q) ||
                                      grp.context_group_label.toLowerCase().includes(q) ||
                                      b.module_label.toLowerCase().includes(q)
                                  )
                                : grp.items;
                              const grpExpanded =
                                expandedModuleNodes.has(grpKey) || Boolean(q);
                              const isGrpSelected =
                                selectedModuleKey === b.module_key &&
                                selectedContextGroup === grp.context_group &&
                                !selectedContextId;

                              return (
                                <div key={grpKey}>
                                  <div
                                    style={{ paddingLeft: "18px" }}
                                    className={`flex items-center justify-between gap-1 pr-1.5 py-1 rounded-md text-xs transition-colors ${
                                      isGrpSelected
                                        ? "bg-primary/15 text-primary font-semibold"
                                        : "text-muted-foreground hover:bg-muted/70 hover:text-foreground"
                                    }`}
                                  >
                                    <div className="flex items-center gap-1 min-w-0 flex-1">
                                      {filteredItems.length > 0 ? (
                                        <button
                                          type="button"
                                          onClick={(e) => {
                                            e.stopPropagation();
                                            toggleModuleNodeExpanded(grpKey);
                                          }}
                                          className="h-4 w-4 flex items-center justify-center rounded hover:bg-muted text-muted-foreground shrink-0"
                                        >
                                          {grpExpanded ? (
                                            <IconChevronDown size={12} />
                                          ) : (
                                            <IconChevronRight size={12} />
                                          )}
                                        </button>
                                      ) : (
                                        <span className="w-4 shrink-0" />
                                      )}
                                      <button
                                        type="button"
                                        onClick={() =>
                                          onSelectModulePath?.(
                                            b.module_key,
                                            grp.context_group,
                                            null
                                          )
                                        }
                                        className="flex items-center gap-1.5 min-w-0 flex-1 text-left"
                                        title={grp.context_group_label}
                                      >
                                        {isGrpSelected || grpExpanded ? (
                                          <IconFolderOpen
                                            size={14}
                                            className="shrink-0 text-violet-500"
                                          />
                                        ) : (
                                          <IconFolder
                                            size={14}
                                            className="shrink-0 text-violet-500"
                                          />
                                        )}
                                        <span className="truncate">
                                          {grp.context_group_label}
                                        </span>
                                      </button>
                                    </div>
                                    <span className="text-[10px] text-muted-foreground px-1">
                                      {grp.files_count}
                                    </span>
                                  </div>

                                  {filteredItems.length > 0 && grpExpanded && (
                                    <div className="space-y-0.5">
                                      {filteredItems.map((it) => {
                                        const isItemSelected =
                                          selectedModuleKey === b.module_key &&
                                          selectedContextGroup === grp.context_group &&
                                          selectedContextId === it.context_id;
                                        return (
                                          <button
                                            key={`${grpKey}:${it.context_id}`}
                                            type="button"
                                            style={{ paddingLeft: "36px" }}
                                            onClick={() =>
                                              onSelectModulePath?.(
                                                b.module_key,
                                                grp.context_group,
                                                it.context_id
                                              )
                                            }
                                            className={`w-full flex items-center justify-between gap-1 pr-1.5 py-1 rounded-md text-xs transition-colors text-left ${
                                              isItemSelected
                                                ? "bg-primary/15 text-primary font-semibold"
                                                : "text-muted-foreground hover:bg-muted/70 hover:text-foreground"
                                            }`}
                                            title={it.context_label}
                                          >
                                            <span className="flex items-center gap-1.5 min-w-0 flex-1">
                                              <IconFolder
                                                size={13}
                                                className="shrink-0 text-sky-500"
                                              />
                                              <span className="truncate">
                                                {it.context_label}
                                              </span>
                                            </span>
                                            <span className="text-[10px] text-muted-foreground px-1 shrink-0">
                                              {it.files_count}
                                            </span>
                                          </button>
                                        );
                                      })}
                                    </div>
                                  )}
                                </div>
                              );
                            })}
                          </div>
                        )}
                      </div>
                    );
                  })}
              </div>
            )}
          </div>
        ) : activeSection === "compartilhados" ? (
          <div className="space-y-1">
            <div
              className={`flex items-center justify-between px-1.5 py-1 rounded-md text-xs transition-colors ${
                !currentFolderId
                  ? "bg-primary/15 text-primary font-semibold"
                  : "text-foreground/85 hover:bg-muted/70 font-medium"
              }`}
            >
              <div className="flex items-center gap-1 min-w-0 flex-1">
                <button
                  type="button"
                  onClick={onToggleSharedRoot}
                  className="h-4 w-4 flex items-center justify-center rounded hover:bg-muted text-muted-foreground shrink-0"
                >
                  {sharedRootExpanded ? (
                    <IconChevronDown size={12} />
                  ) : (
                    <IconChevronRight size={12} />
                  )}
                </button>
                <button
                  type="button"
                  onClick={onSelectRootFolder}
                  className="flex items-center gap-1.5 min-w-0 flex-1 text-left"
                >
                  <IconUsersGroup size={14} className="text-sky-500 shrink-0" />
                  <span className="truncate">Compartilhados (Raiz)</span>
                </button>
              </div>
              <button
                type="button"
                onClick={() => onOpenCreateFolderModal(null, "shared")}
                className="h-5 w-5 flex items-center justify-center rounded hover:bg-muted text-muted-foreground hover:text-foreground shrink-0"
                title="Nova pasta compartilhada na raiz"
              >
                <IconPlus size={13} />
              </button>
            </div>

            {sharedRootExpanded && renderFolderTreeNodes(null, "shared", 0)}
          </div>
        ) : (
          <div className="space-y-1">
            <div
              className={`flex items-center justify-between px-1.5 py-1 rounded-md text-xs transition-colors ${
                !currentFolderId
                  ? "bg-primary/15 text-primary font-semibold"
                  : "text-foreground/85 hover:bg-muted/70 font-medium"
              }`}
            >
              <div className="flex items-center gap-1 min-w-0 flex-1">
                <button
                  type="button"
                  onClick={onTogglePersonalRoot}
                  className="h-4 w-4 flex items-center justify-center rounded hover:bg-muted text-muted-foreground shrink-0"
                >
                  {personalRootExpanded ? (
                    <IconChevronDown size={12} />
                  ) : (
                    <IconChevronRight size={12} />
                  )}
                </button>
                <button
                  type="button"
                  onClick={onSelectRootFolder}
                  className="flex items-center gap-1.5 min-w-0 flex-1 text-left"
                >
                  <IconUser size={14} className="text-emerald-500 shrink-0" />
                  <span className="truncate">Meus Arquivos (Raiz)</span>
                </button>
              </div>
              <button
                type="button"
                onClick={() => onOpenCreateFolderModal(null, "personal")}
                className="h-5 w-5 flex items-center justify-center rounded hover:bg-muted text-muted-foreground hover:text-foreground shrink-0"
                title="Nova pasta pessoal na raiz"
              >
                <IconPlus size={13} />
              </button>
            </div>

            {personalRootExpanded && renderFolderTreeNodes(null, "personal", 0)}
          </div>
        )}
      </nav>

      {/* Rodapé da Sub-Sidebar: Resumo de Uso de Armazenamento */}
      {activeSection === "repo" && repoExplorer?.stats ? (
        <div className="border-t border-border p-2.5 bg-card/30 text-[11px] text-muted-foreground space-y-1 shrink-0">
          <div className="flex items-center justify-between">
            <span>Diretórios (/var/repo)</span>
            <span className="font-semibold text-amber-500">
              {repoExplorer.stats.top_folders_count}
            </span>
          </div>
          <div className="flex items-center justify-between pt-1 border-t border-border/50">
            <span>Nesta Pasta</span>
            <span className="font-medium text-foreground">
              {formatFileSize(repoExplorer.stats.current_total_bytes)}
            </span>
          </div>
        </div>
      ) : (
        explorer?.stats && (
          <div className="border-t border-border p-2.5 bg-card/30 text-[11px] text-muted-foreground space-y-1 shrink-0">
            {activeSection === "compartilhados" ? (
              <div className="flex items-center justify-between">
                <span>Compartilhados</span>
                <span className="font-semibold text-primary">
                  {formatFileSize(explorer.stats.shared_bytes)}
                </span>
              </div>
            ) : activeSection === "modulos" ? (
              <div className="flex items-center justify-between">
                <span>Anexos de Módulos</span>
                <span className="font-semibold text-primary">
                  {formatFileSize(explorer.stats.module_bytes)}
                </span>
              </div>
            ) : (
              <div className="flex items-center justify-between">
                <span>Meus Arquivos</span>
                <span className="font-semibold text-primary">
                  {formatFileSize(explorer.stats.personal_bytes)}
                </span>
              </div>
            )}
            <div className="flex items-center justify-between pt-1 border-t border-border/50">
              <span>Total no Workspace</span>
              <span className="font-medium text-foreground">
                {formatFileSize(
                  explorer.stats.shared_bytes +
                    explorer.stats.personal_bytes +
                    explorer.stats.module_bytes
                )}
              </span>
            </div>
          </div>
        )
      )}

      {/* Alça de Redimensionamento na Borda Direita (Drag Handle) */}
      <div
        role="separator"
        aria-orientation="vertical"
        aria-label="Arraste para redimensionar a largura da sub-sidebar (duplo clique para restaurar)"
        title="Arraste para ajustar a largura da barra de pastas (duplo clique para restaurar)"
        onMouseDown={onStartResizeSubSidebar}
        onDoubleClick={onResetSubSidebarWidth}
        className={`absolute top-0 -right-1 bottom-0 w-2 cursor-col-resize z-30 group flex items-center justify-center transition-colors ${
          isResizingSubSidebar ? "bg-primary/25" : "hover:bg-primary/15"
        }`}
      >
        <div
          className={`h-full w-[2px] transition-colors ${
            isResizingSubSidebar ? "bg-primary" : "bg-transparent group-hover:bg-primary/70"
          }`}
        />
      </div>
    </aside>
  );
};
