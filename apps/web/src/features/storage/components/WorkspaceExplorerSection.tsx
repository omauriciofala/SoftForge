import React from "react";
import {
  IconArrowUpRight,
  IconBoxMultiple,
  IconBrain,
  IconBuilding,
  IconCar,
  IconCheck,
  IconChevronRight,
  IconCloud,
  IconCloudCheck,
  IconCode,
  IconCoins,
  IconCopy,
  IconDownload,
  IconEdit,
  IconEye,
  IconFile,
  IconFileCode,
  IconFolder,
  IconFolderOpen,
  IconLayoutKanban,
  IconLink,
  IconMessages,
  IconPackages,
  IconPin,
  IconRefresh,
  IconRestore,
  IconRobot,
  IconTicket,
  IconTrash,
  IconUpload,
  IconUser,
  IconUsers,
} from "@tabler/icons-react";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { DataTableCard } from "@/components/ui/data-table-card";
import {
  type ExplorerSection,
  getFileMimeMeta,
  getFolderIconColor,
} from "../storageMimeUtils";
import {
  type FileAgentReferenceInput,
  type FolderEffectivePermissions,
  formatFileSize,
  getFileCode,
  isImageContentType,
  isoDateToBr,
  type StorageExplorerResponse,
  type StorageFolderItem,
  type StorageFolderTreeNode,
  type StoredFileItem,
  withAuthMediaUrl,
} from "../types";

export interface WorkspaceExplorerSectionProps {
  activeSection: ExplorerSection;
  selectedModuleKey: string | null;
  selectedContextGroup?: string | null;
  selectedContextId?: string | null;
  onSelectModuleKey: (
    moduleKey: string | null,
    contextGroup?: string | null,
    contextId?: string | null
  ) => void;
  onNavigateToModuleRoute?: (targetRoute: string) => void;
  explorer: StorageExplorerResponse | null;
  isExplorerContextLoading: boolean;
  folders: StorageFolderItem[];
  displayedFiles: StoredFileItem[];
  effectivePerms: FolderEffectivePermissions;
  viewMode: "grid" | "table";
  selectedFileIds: Set<string>;
  selectedFolderIds: Set<string>;
  totalSelectedCount: number;
  onToggleFileSelect: (id: string) => void;
  onToggleFolderSelect: (id: string) => void;
  onSelectAllItems: (checked: boolean) => void;
  folderByIdMap: Map<string, StorageFolderTreeNode>;
  copiedCodeFileId: string | null;
  onCopyFileCode: (file: FileAgentReferenceInput, e?: React.MouseEvent) => void;
  onNavigateToFolder: (folder: { id: string; scope?: string }) => void;
  onOpenCreateTextModal: () => void;
  onTriggerUpload: () => void;
  onOpenEditTextModal: (file: StoredFileItem) => void;
  onPreviewStoredFile: (file: StoredFileItem) => void;
  onOpenPersonLinkModal: (file: StoredFileItem, e?: React.MouseEvent) => void;
  onOpenRenameStoredFileModal: (file: StoredFileItem) => void;
  onOpenCreateShareModal: (opts: { file?: StoredFileItem; folder?: StorageFolderItem }) => void;
  onCopyFile: (file: StoredFileItem) => void;
  onOpenMoveSingleFile: (fileId: string) => void;
  onExecuteBatchAction: (
    action: "trash" | "restore" | "delete_permanent" | "move",
    fileIds: string[],
    folderIds: string[],
    targetFolderId?: string | null
  ) => void;
}

function renderModuleCardIcon(moduleKey: string): React.ReactNode {
  switch (moduleKey) {
    case "conversa":
      return <IconMessages size={20} />;
    case "suprimentos":
      return <IconPackages size={20} />;
    case "tickets":
      return <IconTicket size={20} />;
    case "financas":
      return <IconCoins size={20} />;
    case "pessoas":
      return <IconUsers size={20} />;
    case "agentico":
      return <IconRobot size={20} />;
    case "projects":
      return <IconLayoutKanban size={20} />;
    case "knowledge":
      return <IconBrain size={20} />;
    case "carroz":
      return <IconCar size={20} />;
    case "rdo":
      return <IconBuilding size={20} />;
    default:
      return <IconBoxMultiple size={20} />;
  }
}

export const WorkspaceExplorerSection: React.FC<WorkspaceExplorerSectionProps> = ({
  activeSection,
  selectedModuleKey,
  selectedContextGroup,
  selectedContextId,
  onSelectModuleKey,
  onNavigateToModuleRoute,
  explorer,
  isExplorerContextLoading,
  folders,
  displayedFiles,
  effectivePerms,
  viewMode,
  selectedFileIds,
  selectedFolderIds,
  totalSelectedCount,
  onToggleFileSelect,
  onToggleFolderSelect,
  onSelectAllItems,
  folderByIdMap,
  copiedCodeFileId,
  onCopyFileCode,
  onNavigateToFolder,
  onOpenCreateTextModal,
  onTriggerUpload,
  onOpenEditTextModal,
  onPreviewStoredFile,
  onOpenPersonLinkModal,
  onOpenRenameStoredFileModal,
  onOpenCreateShareModal,
  onCopyFile,
  onOpenMoveSingleFile,
  onExecuteBatchAction,
}) => {
  const activeBucket = React.useMemo(
    () =>
      selectedModuleKey
        ? (explorer?.module_buckets || []).find((b) => b.module_key === selectedModuleKey) || null
        : null,
    [explorer?.module_buckets, selectedModuleKey]
  );

  const activeContextGroupObj = React.useMemo(
    () =>
      activeBucket && selectedContextGroup
        ? (activeBucket.groups || []).find((g) => g.context_group === selectedContextGroup) || null
        : null,
    [activeBucket, selectedContextGroup]
  );

  const hasModuleSubNavigationCards =
    activeSection === "modulos" &&
    ((!selectedModuleKey && (explorer?.module_buckets?.length || 0) > 0) ||
      (Boolean(selectedModuleKey) &&
        !selectedContextGroup &&
        (activeBucket?.groups?.length || 0) > 0) ||
      (Boolean(selectedModuleKey) &&
        Boolean(selectedContextGroup) &&
        !selectedContextId &&
        (activeContextGroupObj?.items?.length || 0) > 0));

  return (
    <>
      {/* VISÃO 2A: MÓDULOS INSTALADOS NA RAIZ DE /arq/modulos */}
      {activeSection === "modulos" &&
        !selectedModuleKey &&
        (explorer?.module_buckets?.length || 0) > 0 && (
          <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-3">
            {explorer!.module_buckets.map((b) => (
              <Card
                key={b.module_key}
                onClick={() => onSelectModuleKey(b.module_key, null, null)}
                className="cursor-pointer hover:border-primary/60 transition-colors"
              >
                <CardContent className="p-3.5 flex items-center justify-between">
                  <div className="flex items-center gap-3 min-w-0">
                    <div className="h-9 w-9 rounded-lg bg-primary/10 text-primary flex items-center justify-center shrink-0">
                      {renderModuleCardIcon(b.module_key)}
                    </div>
                    <div className="min-w-0">
                      <div className="text-sm font-semibold truncate">{b.module_label}</div>
                      <div className="text-xs text-muted-foreground">
                        {b.files_count} arquivo(s) · {formatFileSize(b.total_bytes)}
                      </div>
                    </div>
                  </div>
                  <IconChevronRight size={16} className="text-muted-foreground shrink-0" />
                </CardContent>
              </Card>
            ))}
          </div>
        )}

      {/* VISÃO 2B: GRUPOS DE CONTEXTO DO MÓDULO (Ex.: Conversa › Conversas 1:1 | Grupos) */}
      {activeSection === "modulos" &&
        selectedModuleKey &&
        !selectedContextGroup &&
        (activeBucket?.groups?.length || 0) > 0 && (
          <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-3">
            {activeBucket!.groups!.map((grp) => (
              <Card
                key={grp.context_group}
                onClick={() =>
                  onSelectModuleKey(selectedModuleKey, grp.context_group, null)
                }
                className="cursor-pointer hover:border-primary/60 transition-colors"
              >
                <CardContent className="p-3.5 flex items-center justify-between">
                  <div className="flex items-center gap-3 min-w-0">
                    <div className="h-9 w-9 rounded-lg bg-violet-500/12 text-violet-600 dark:text-violet-400 flex items-center justify-center shrink-0">
                      <IconFolder size={20} />
                    </div>
                    <div className="min-w-0">
                      <div className="text-sm font-semibold truncate">
                        {grp.context_group_label}
                      </div>
                      <div className="text-xs text-muted-foreground">
                        {grp.items.length} origem(ns) · {grp.files_count} arq ·{" "}
                        {formatFileSize(grp.total_bytes)}
                      </div>
                    </div>
                  </div>
                  <IconChevronRight size={16} className="text-muted-foreground shrink-0" />
                </CardContent>
              </Card>
            ))}
          </div>
        )}

      {/* VISÃO 2C: SUBPASTAS AUTOMÁTICAS DE CONTATOS / GRUPOS / ENTIDADES */}
      {activeSection === "modulos" &&
        selectedModuleKey &&
        selectedContextGroup &&
        !selectedContextId &&
        (activeContextGroupObj?.items?.length || 0) > 0 && (
          <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-3">
            {activeContextGroupObj!.items.map((item) => (
              <Card
                key={item.context_id}
                onClick={() =>
                  onSelectModuleKey(
                    selectedModuleKey,
                    selectedContextGroup,
                    item.context_id
                  )
                }
                className="cursor-pointer hover:border-primary/60 transition-colors"
              >
                <CardContent className="p-3.5 flex items-center justify-between gap-2">
                  <div className="flex items-center gap-3 min-w-0 flex-1">
                    <div className="h-9 w-9 rounded-lg bg-sky-500/12 text-sky-600 dark:text-sky-400 flex items-center justify-center shrink-0">
                      <IconFolderOpen size={19} />
                    </div>
                    <div className="min-w-0">
                      <div className="text-sm font-semibold truncate" title={item.context_label}>
                        {item.context_label}
                      </div>
                      <div className="text-xs text-muted-foreground">
                        {item.files_count} arquivo(s) · {formatFileSize(item.total_bytes)}
                      </div>
                    </div>
                  </div>
                  <div className="flex items-center gap-1 shrink-0">
                    {item.target_route && onNavigateToModuleRoute && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onNavigateToModuleRoute(item.target_route!);
                        }}
                        className="h-7 w-7 rounded-md hover:bg-muted flex items-center justify-center text-muted-foreground hover:text-primary"
                        title="Abrir origem no módulo"
                      >
                        <IconArrowUpRight size={15} />
                      </button>
                    )}
                    <IconChevronRight size={16} className="text-muted-foreground" />
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        )}

      {/* VISÃO 3: LISTA DE ARQUIVOS NA ÁREA DE CONTEÚDO (GRADE OU TABELA) */}
      {isExplorerContextLoading ? (
        <Card className="border-border/60">
          <CardContent className="py-14 flex flex-col items-center justify-center gap-2.5 text-center">
            <IconRefresh size={20} className="animate-spin text-primary" />
            <p className="text-xs font-medium text-muted-foreground">Carregando arquivos...</p>
          </CardContent>
        </Card>
      ) : folders.length === 0 &&
        displayedFiles.length === 0 &&
        !hasModuleSubNavigationCards ? (
        <Card className="border-dashed">
          <CardContent className="py-12 text-center space-y-3">
            <div className="mx-auto h-11 w-11 rounded-full bg-muted flex items-center justify-center text-muted-foreground">
              <IconFile size={22} />
            </div>
            <div className="space-y-1">
              <p className="text-sm font-semibold text-foreground">
                {activeSection === "inicio"
                  ? "Nenhum arquivo encontrado para o filtro selecionado"
                  : "Nenhum arquivo nesta pasta"}
              </p>
              <p className="text-xs text-muted-foreground max-w-md mx-auto">
                Arraste e solte arquivos aqui, cole prints com <strong>Ctrl + V</strong> ou crie um documento Markdown/Texto.
              </p>
            </div>
            {effectivePerms.can_upload && activeSection !== "lixeira" && (
              <div className="flex items-center justify-center gap-2 pt-1">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={onOpenCreateTextModal}
                >
                  <IconFileCode size={15} className="mr-1.5" />
                  Texto
                </Button>
                <Button type="button" size="sm" onClick={onTriggerUpload}>
                  <IconUpload size={15} className="mr-1.5" />
                  Upload
                </Button>
              </div>
            )}
          </CardContent>
        </Card>
      ) : viewMode === "grid" ? (
        <div className="space-y-4">
          {/* Pastas na Lixeira (exibidas apenas em /app/arquivos/lixeira para restauração) */}
          {folders.length > 0 && (
            <div className="space-y-2">
              <div className="text-xs font-semibold text-muted-foreground px-1">
                Pastas na Lixeira ({folders.length})
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-3">
                {folders.map((folder) => {
                  const isSelected = selectedFolderIds.has(folder.id);
                  return (
                    <Card
                      key={folder.id}
                      className={`group transition-all hover:border-primary/60 ${
                        isSelected ? "ring-2 ring-primary border-primary" : ""
                      }`}
                    >
                      <CardContent className="p-3 flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2.5 min-w-0 flex-1">
                          <input
                            type="checkbox"
                            checked={isSelected}
                            onChange={() => onToggleFolderSelect(folder.id)}
                            className="h-3.5 w-3.5 rounded border-border"
                          />
                          <IconFolder
                            size={24}
                            className={`shrink-0 ${getFolderIconColor(folder.color)}`}
                          />
                          <div className="min-w-0 flex-1">
                            <div className="text-xs font-semibold text-foreground truncate">
                              {folder.name}
                            </div>
                            <div className="text-[11px] text-muted-foreground truncate">
                              {folder.files_count} arq · {formatFileSize(folder.total_bytes)}
                            </div>
                          </div>
                        </div>
                        <ActionMenu>
                          <ActionMenuItem
                            icon={<IconRestore size={14} />}
                            onClick={() => onExecuteBatchAction("restore", [], [folder.id])}
                          >
                            Restaurar
                          </ActionMenuItem>
                          <ActionMenuItem
                            variant="danger"
                            icon={<IconTrash size={14} />}
                            onClick={() =>
                              onExecuteBatchAction("delete_permanent", [], [folder.id])
                            }
                          >
                            Excluir
                          </ActionMenuItem>
                        </ActionMenu>
                      </CardContent>
                    </Card>
                  );
                })}
              </div>
            </div>
          )}

          {/* Grade de Arquivos */}
          {displayedFiles.length > 0 && (
            <div className="space-y-2">
              <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 xl:grid-cols-4 gap-3">
                {displayedFiles.map((file) => {
                  const isSelected = selectedFileIds.has(file.id);
                  const isImg = isImageContentType(file.content_type);
                  const thumbSrc = withAuthMediaUrl(file.thumbnail_url || file.download_url);
                  const folderNode = file.folder_id ? folderByIdMap.get(file.folder_id) : null;
                  const isPersonalFile = (file.scope || "shared") === "personal";

                  return (
                    <Card
                      key={file.id}
                      className={`overflow-hidden transition-all hover:border-primary/60 ${
                        isSelected ? "ring-2 ring-primary border-primary" : ""
                      }`}
                    >
                      <div
                        onClick={() => {
                          if (file.is_text_editable) {
                            onOpenEditTextModal(file);
                          } else {
                            onPreviewStoredFile(file);
                          }
                        }}
                        className="relative h-32 bg-muted/50 flex items-center justify-center cursor-pointer overflow-hidden border-b border-border/60"
                      >
                        <div
                          className="absolute top-2 left-2 z-10 bg-background/90 rounded p-0.5 shadow-2xs"
                          onClick={(e) => e.stopPropagation()}
                        >
                          <input
                            type="checkbox"
                            checked={isSelected}
                            onChange={() => onToggleFileSelect(file.id)}
                            className="h-3.5 w-3.5 rounded border-border block"
                          />
                        </div>

                        {isImg ? (
                          <img
                            src={thumbSrc}
                            alt={file.filename}
                            className="h-full w-full object-cover"
                            loading="lazy"
                          />
                        ) : (
                          (() => {
                            const mimeMeta = getFileMimeMeta(file);
                            const MimeIcon = mimeMeta.Icon;
                            return (
                              <div className="flex flex-col items-center gap-1.5">
                                <div
                                  className={`h-14 w-14 rounded-xl border flex items-center justify-center shadow-2xs ${mimeMeta.badgeContainerClass}`}
                                >
                                  <MimeIcon size={32} stroke={1.6} />
                                </div>
                                <span className="text-[10px] font-mono font-semibold uppercase tracking-wider text-muted-foreground">
                                  {mimeMeta.extLabel} · {mimeMeta.categoryLabel}
                                </span>
                              </div>
                            );
                          })()
                        )}
                      </div>

                      <CardContent className="p-2.5 flex items-center justify-between gap-2">
                        <div className="min-w-0 flex-1 space-y-0.5">
                          <div
                            className="text-xs font-semibold text-foreground truncate"
                            title={file.filename}
                          >
                            {file.filename}
                          </div>
                          <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground truncate">
                            <button
                              type="button"
                              onClick={(e) => onCopyFileCode(file, e)}
                              className="inline-flex items-center gap-1 font-mono font-semibold text-primary hover:underline shrink-0"
                              title="Clique para copiar o código deste arquivo e usar com o Agente"
                            >
                              {copiedCodeFileId === file.id ? (
                                <>
                                  <IconCheck size={11} className="text-emerald-500" />
                                  <span>Copiado</span>
                                </>
                              ) : (
                                <>
                                  <span>{getFileCode(file)}</span>
                                  <IconCopy size={11} className="opacity-75" />
                                </>
                              )}
                            </button>
                            <span>·</span>
                            <span>{formatFileSize(file.file_size_bytes)}</span>
                            {(activeSection === "inicio" || activeSection === "acervo") && (
                              <>
                                <span>·</span>
                                {folderNode ? (
                                  <button
                                    type="button"
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      onNavigateToFolder(folderNode);
                                    }}
                                    className="hover:underline text-foreground/85 truncate"
                                    title={`Abrir pasta ${folderNode.name}`}
                                  >
                                    {folderNode.name}
                                  </button>
                                ) : (
                                  <span
                                    className={
                                      isPersonalFile
                                        ? "text-emerald-600 dark:text-emerald-400 font-medium"
                                        : "text-muted-foreground"
                                    }
                                  >
                                    {isPersonalFile
                                      ? "Meus Arquivos"
                                      : file.module_links && file.module_links.length > 0
                                        ? file.module_links[0].module_label
                                        : file.entity_type || "Acervo"}
                                  </span>
                                )}
                              </>
                            )}
                          </div>
                          {!file.is_trashed && (
                            <div className="pt-1 flex items-center gap-1 flex-wrap">
                              {file.storage_tier === "cloud_only" && (
                                <span
                                  className="inline-flex items-center gap-0.5 rounded border border-emerald-500/30 bg-emerald-500/10 px-1.5 py-0.5 text-[10px] font-medium text-emerald-700 dark:text-emerald-300"
                                  title="Original no Google Drive (miniatura local; restaura automaticamente ao abrir)"
                                >
                                  <IconCloud size={10} />
                                  Nuvem
                                </span>
                              )}
                              {file.storage_tier === "synced" && (
                                <span
                                  className="inline-flex items-center gap-0.5 rounded border border-sky-500/30 bg-sky-500/10 px-1.5 py-0.5 text-[10px] font-medium text-sky-700 dark:text-sky-300"
                                  title="Sincronizado no Google Drive e disponível localmente"
                                >
                                  <IconCloudCheck size={10} />
                                  Drive
                                </span>
                              )}
                              {file.pin_local && (
                                <span
                                  className="inline-flex items-center gap-0.5 rounded border border-violet-500/30 bg-violet-500/10 px-1.5 py-0.5 text-[10px] font-medium text-violet-700 dark:text-violet-300"
                                  title="Fixado localmente"
                                >
                                  <IconPin size={10} />
                                </span>
                              )}
                              {(file.module_links?.length || 0) > 0 && (
                                <span
                                  className="inline-flex items-center gap-0.5 rounded border border-border bg-muted/50 px-1.5 py-0.5 text-[10px] text-muted-foreground"
                                  title={file.module_links!
                                    .map((lk) => `${lk.module_label}: ${lk.context_label || lk.context_id}`)
                                    .join(" | ")}
                                >
                                  {file.module_links!.length} uso(s)
                                </span>
                              )}
                              {file.linked_persons && file.linked_persons.length > 0 ? (
                                <button
                                  type="button"
                                  onClick={(e) => onOpenPersonLinkModal(file, e)}
                                  className="inline-flex items-center gap-1 rounded border border-primary/30 bg-primary/8 hover:bg-primary/15 px-1.5 py-0.5 text-[10px] font-medium text-primary max-w-full truncate transition-colors"
                                  title={file.linked_persons
                                    .map(
                                      (lp) =>
                                        `${lp.person_name}${lp.role_label ? ` (${lp.role_label})` : ""}${lp.expires_at ? ` · Val: ${isoDateToBr(lp.expires_at)}` : ""}`
                                    )
                                    .join(" | ")}
                                >
                                  <IconUser size={11} className="shrink-0" />
                                  <span className="truncate">
                                    {file.linked_persons[0].person_name}
                                  </span>
                                  {file.linked_persons.length > 1 && (
                                    <span className="font-bold shrink-0">
                                      +{file.linked_persons.length - 1}
                                    </span>
                                  )}
                                </button>
                              ) : (
                                <button
                                  type="button"
                                  onClick={(e) => onOpenPersonLinkModal(file, e)}
                                  className="inline-flex items-center gap-1 rounded border border-dashed border-border hover:border-primary/50 hover:text-primary px-1.5 py-0.5 text-[10px] text-muted-foreground transition-colors"
                                  title="Vincular este documento a uma ou mais Pessoas"
                                >
                                  <IconUser size={11} className="shrink-0" />
                                  <span>+ Vincular</span>
                                </button>
                              )}
                            </div>
                          )}
                        </div>

                        <ActionMenu>
                          {!file.is_trashed ? (
                            <>
                              <ActionMenuItem
                                icon={<IconUser size={14} />}
                                onClick={() => onOpenPersonLinkModal(file)}
                              >
                                Vincular
                              </ActionMenuItem>
                              <ActionMenuItem
                                icon={<IconCopy size={14} />}
                                onClick={() => onCopyFileCode(file)}
                              >
                                Copiar
                              </ActionMenuItem>
                              {file.is_text_editable && (
                                <ActionMenuItem
                                  icon={<IconCode size={14} />}
                                  onClick={() => onOpenEditTextModal(file)}
                                >
                                  Editar
                                </ActionMenuItem>
                              )}
                              <ActionMenuItem
                                icon={<IconEye size={14} />}
                                onClick={() => onPreviewStoredFile(file)}
                              >
                                Visualizar
                              </ActionMenuItem>
                              <ActionMenuItem
                                icon={<IconEdit size={14} />}
                                onClick={() => onOpenRenameStoredFileModal(file)}
                              >
                                Renomear
                              </ActionMenuItem>
                              <ActionMenuItem
                                icon={<IconDownload size={14} />}
                                onClick={() => {
                                  window.open(withAuthMediaUrl(file.download_url), "_blank");
                                }}
                              >
                                Baixar
                              </ActionMenuItem>
                              <ActionMenuItem
                                icon={<IconLink size={14} />}
                                onClick={() => onOpenCreateShareModal({ file })}
                              >
                                Compartilhar
                              </ActionMenuItem>
                              <ActionMenuItem
                                icon={<IconCopy size={14} />}
                                onClick={() => onCopyFile(file)}
                              >
                                Duplicar
                              </ActionMenuItem>
                              <ActionMenuItem
                                icon={<IconFolderOpen size={14} />}
                                onClick={() => onOpenMoveSingleFile(file.id)}
                              >
                                Mover
                              </ActionMenuItem>
                              <ActionMenuSeparator />
                              <ActionMenuItem
                                variant="danger"
                                icon={<IconTrash size={14} />}
                                onClick={() => onExecuteBatchAction("trash", [file.id], [])}
                              >
                                Lixeira
                              </ActionMenuItem>
                            </>
                          ) : (
                            <>
                              <ActionMenuItem
                                icon={<IconRestore size={14} />}
                                onClick={() => onExecuteBatchAction("restore", [file.id], [])}
                              >
                                Restaurar
                              </ActionMenuItem>
                              <ActionMenuItem
                                variant="danger"
                                icon={<IconTrash size={14} />}
                                onClick={() =>
                                  onExecuteBatchAction("delete_permanent", [file.id], [])
                                }
                              >
                                Excluir
                              </ActionMenuItem>
                            </>
                          )}
                        </ActionMenu>
                      </CardContent>
                    </Card>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      ) : (
        /* Visualização em Tabela (Lista Densa de Arquivos) */
        <DataTableCard>
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="border-b border-border bg-muted/40 text-muted-foreground">
                <th
                  data-col-id="selecao"
                  data-col-label="Seleção"
                  data-col-locked={true}
                  className="py-2.5 px-3 w-8"
                >
                  <input
                    type="checkbox"
                    checked={
                      totalSelectedCount > 0 &&
                      totalSelectedCount === folders.length + displayedFiles.length
                    }
                    onChange={(e) => onSelectAllItems(e.target.checked)}
                    className="h-3.5 w-3.5 rounded border-border"
                  />
                </th>
                <th className="py-2.5 px-3 font-semibold w-28 whitespace-nowrap">Código</th>
                <th className="py-2.5 px-3 font-semibold w-full min-w-[240px]">Arquivo</th>
                <th className="py-2.5 px-3 font-semibold whitespace-nowrap">Pessoas</th>
                <th className="py-2.5 px-3 font-semibold whitespace-nowrap w-px">Tamanho</th>
                <th className="py-2.5 px-3 font-semibold whitespace-nowrap w-px">Atualizado em</th>
                <th className="py-2.5 px-3 font-semibold text-right whitespace-nowrap w-px">Ações</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/60">
              {folders.map((folder) => (
                <tr key={`fl-${folder.id}`} className="hover:bg-muted/40">
                  <td className="py-2 px-3">
                    <input
                      type="checkbox"
                      checked={selectedFolderIds.has(folder.id)}
                      onChange={() => onToggleFolderSelect(folder.id)}
                      className="h-3.5 w-3.5 rounded border-border"
                    />
                  </td>
                  <td className="py-2 px-3 font-mono text-[11px] text-muted-foreground whitespace-nowrap w-px">—</td>
                  <td className="py-2 px-3 w-full max-w-0 font-semibold text-foreground">
                    <div className="flex items-center gap-2 min-w-0">
                      <IconFolder size={17} className={`shrink-0 ${getFolderIconColor(folder.color)}`} />
                      <span className="truncate" title={folder.name}>
                        {folder.name}
                      </span>
                    </div>
                  </td>
                  <td className="py-2 px-3 text-muted-foreground whitespace-nowrap">—</td>
                  <td className="py-2 px-3 text-muted-foreground whitespace-nowrap w-px">
                    {formatFileSize(folder.total_bytes)} ({folder.files_count} arq)
                  </td>
                  <td className="py-2 px-3 text-muted-foreground whitespace-nowrap w-px">
                    {new Date(folder.created_at).toLocaleDateString("pt-BR")}
                  </td>
                  <td className="py-2 px-3 text-right whitespace-nowrap w-px">
                    <ActionMenu>
                      <ActionMenuItem
                        icon={<IconRestore size={14} />}
                        onClick={() => onExecuteBatchAction("restore", [], [folder.id])}
                      >
                        Restaurar
                      </ActionMenuItem>
                      <ActionMenuItem
                        variant="danger"
                        icon={<IconTrash size={14} />}
                        onClick={() =>
                          onExecuteBatchAction("delete_permanent", [], [folder.id])
                        }
                      >
                        Excluir
                      </ActionMenuItem>
                    </ActionMenu>
                  </td>
                </tr>
              ))}

              {displayedFiles.map((file) => {
                const mimeMeta = getFileMimeMeta(file);
                const MimeIcon = mimeMeta.Icon;
                return (
                  <tr key={`fi-${file.id}`} className="hover:bg-muted/40">
                    <td className="py-2 px-3">
                      <input
                        type="checkbox"
                        checked={selectedFileIds.has(file.id)}
                        onChange={() => onToggleFileSelect(file.id)}
                        className="h-3.5 w-3.5 rounded border-border"
                      />
                    </td>
                    <td className="py-2 px-3 whitespace-nowrap w-px">
                      <button
                        type="button"
                        onClick={(e) => onCopyFileCode(file, e)}
                        title="Clique para copiar o código deste arquivo e usar com o Agente"
                        className="inline-flex items-center gap-1 rounded border border-border bg-muted/40 hover:bg-primary/10 hover:border-primary/40 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-primary transition-colors"
                      >
                        {copiedCodeFileId === file.id ? (
                          <>
                            <IconCheck size={12} className="text-emerald-500" />
                            <span>Copiado</span>
                          </>
                        ) : (
                          <>
                            <span>{getFileCode(file)}</span>
                            <IconCopy size={11} className="opacity-70" />
                          </>
                        )}
                      </button>
                    </td>
                    <td
                      className="py-2 px-3 w-full max-w-0 font-medium text-foreground cursor-pointer"
                      onClick={() => {
                        if (file.is_text_editable) {
                          onOpenEditTextModal(file);
                        } else {
                          onPreviewStoredFile(file);
                        }
                      }}
                    >
                      <div className="flex items-center gap-2.5 min-w-0">
                        <span
                          className={`h-7 w-7 rounded-md border flex items-center justify-center shrink-0 ${mimeMeta.badgeContainerClass}`}
                          title={mimeMeta.categoryLabel}
                        >
                          <MimeIcon size={16} stroke={1.75} />
                        </span>
                        <div className="min-w-0 flex-1">
                          <div
                            className="truncate font-semibold text-foreground"
                            title={file.filename}
                          >
                            {file.filename}
                          </div>
                          <div className="flex items-center gap-1.5 text-[10px] text-muted-foreground flex-wrap">
                            <span>{mimeMeta.categoryLabel}</span>
                            {file.storage_tier === "cloud_only" && (
                              <span className="inline-flex items-center gap-0.5 text-emerald-600 dark:text-emerald-400 font-medium">
                                · <IconCloud size={11} /> Nuvem
                              </span>
                            )}
                            {file.storage_tier === "synced" && (
                              <span className="inline-flex items-center gap-0.5 text-sky-600 dark:text-sky-400 font-medium">
                                · <IconCloudCheck size={11} /> Drive
                              </span>
                            )}
                            {file.pin_local && (
                              <span className="inline-flex items-center gap-0.5 text-violet-600 dark:text-violet-400 font-medium">
                                · <IconPin size={11} /> Fixado
                              </span>
                            )}
                            {(file.module_links?.length || 0) > 0 && (
                              <span>· {file.module_links!.length} uso(s)</span>
                            )}
                          </div>
                        </div>
                      </div>
                    </td>
                    <td className="py-2 px-3 whitespace-nowrap">
                      {file.linked_persons && file.linked_persons.length > 0 ? (
                        <button
                          type="button"
                          onClick={(e) => onOpenPersonLinkModal(file, e)}
                          className="inline-flex items-center gap-1 rounded border border-primary/30 bg-primary/8 hover:bg-primary/15 px-2 py-0.5 text-[11px] font-medium text-primary max-w-[200px] truncate transition-colors"
                          title={file.linked_persons
                            .map(
                              (lp) =>
                                `${lp.person_name}${lp.role_label ? ` (${lp.role_label})` : ""}${lp.expires_at ? ` · Val: ${isoDateToBr(lp.expires_at)}` : ""}`
                            )
                            .join(" | ")}
                        >
                          <IconUser size={12} className="shrink-0" />
                          <span className="truncate">
                            {file.linked_persons[0].person_name}
                          </span>
                          {file.linked_persons.length > 1 && (
                            <span className="font-bold shrink-0">
                              +{file.linked_persons.length - 1}
                            </span>
                          )}
                        </button>
                      ) : (
                        <button
                          type="button"
                          onClick={(e) => onOpenPersonLinkModal(file, e)}
                          className="inline-flex items-center gap-1 rounded border border-dashed border-border hover:border-primary/50 hover:text-primary px-2 py-0.5 text-[11px] text-muted-foreground transition-colors"
                        >
                          <IconUser size={12} className="shrink-0" />
                          <span>+ Vincular</span>
                        </button>
                      )}
                    </td>
                    <td className="py-2 px-3 text-muted-foreground whitespace-nowrap w-px">
                      {formatFileSize(file.file_size_bytes)}
                    </td>
                    <td className="py-2 px-3 text-muted-foreground whitespace-nowrap w-px">
                      {new Date(file.updated_at || file.created_at).toLocaleDateString("pt-BR")}
                    </td>
                    <td className="py-2 px-3 text-right whitespace-nowrap w-px">
                      <ActionMenu>
                        <ActionMenuItem
                          icon={<IconUser size={14} />}
                          onClick={() => onOpenPersonLinkModal(file)}
                        >
                          Vincular
                        </ActionMenuItem>
                        <ActionMenuItem
                          icon={<IconCopy size={14} />}
                          onClick={() => onCopyFileCode(file)}
                        >
                          Copiar
                        </ActionMenuItem>
                        {file.is_text_editable && (
                          <ActionMenuItem
                            icon={<IconCode size={14} />}
                            onClick={() => onOpenEditTextModal(file)}
                          >
                            Editar
                          </ActionMenuItem>
                        )}
                        <ActionMenuItem
                          icon={<IconEye size={14} />}
                          onClick={() => onPreviewStoredFile(file)}
                        >
                          Visualizar
                        </ActionMenuItem>
                        <ActionMenuItem
                          icon={<IconEdit size={14} />}
                          onClick={() => onOpenRenameStoredFileModal(file)}
                        >
                          Renomear
                        </ActionMenuItem>
                        <ActionMenuItem
                          icon={<IconDownload size={14} />}
                          onClick={() => {
                            window.open(withAuthMediaUrl(file.download_url), "_blank");
                          }}
                        >
                          Baixar
                        </ActionMenuItem>
                        <ActionMenuItem
                          icon={<IconLink size={14} />}
                          onClick={() => onOpenCreateShareModal({ file })}
                        >
                          Compartilhar
                        </ActionMenuItem>
                        <ActionMenuItem
                          icon={<IconCopy size={14} />}
                          onClick={() => onCopyFile(file)}
                        >
                          Duplicar
                        </ActionMenuItem>
                        <ActionMenuItem
                          icon={<IconFolderOpen size={14} />}
                          onClick={() => onOpenMoveSingleFile(file.id)}
                        >
                          Mover
                        </ActionMenuItem>
                        <ActionMenuSeparator />
                        <ActionMenuItem
                          variant="danger"
                          icon={<IconTrash size={14} />}
                          onClick={() => onExecuteBatchAction("trash", [file.id], [])}
                        >
                          Lixeira
                        </ActionMenuItem>
                      </ActionMenu>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </DataTableCard>
      )}
    </>
  );
};
