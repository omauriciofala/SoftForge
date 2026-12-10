import React from "react";
import {
  IconCheck,
  IconCode,
  IconCopy,
  IconDownload,
  IconEdit,
  IconEye,
  IconFileCode,
  IconFolder,
  IconFolderOpen,
  IconFolderPlus,
  IconRefresh,
  IconServer,
  IconTrash,
  IconUpload,
} from "@tabler/icons-react";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { DataTableCard } from "@/components/ui/data-table-card";
import { getFileMimeMeta, repoFileToStoredFileItem } from "../storageMimeUtils";
import {
  type FileAgentReferenceInput,
  formatFileSize,
  isImageContentType,
  type StorageRepoExplorerResponse,
  type StorageRepoFileItem,
  type StoredFileItem,
  withAuthMediaUrl,
} from "../types";

export interface RepoExplorerSectionProps {
  workspaceId: string;
  isRepoContextLoading: boolean;
  repoExplorer: StorageRepoExplorerResponse | null;
  repoPath: string;
  viewMode: "grid" | "table";
  selectedRepoPaths: Set<string>;
  onSetSelectedRepoPaths: React.Dispatch<React.SetStateAction<Set<string>>>;
  onToggleRepoPathSelect: (path: string) => void;
  copiedCodeFileId: string | null;
  onCopyFileCode: (file: FileAgentReferenceInput, e?: React.MouseEvent) => void;
  onOpenRepoFolder: (path: string) => void;
  onOpenCreateRepoFolderModal: (parentPath: string) => void;
  onOpenCreateTextModal: () => void;
  onTriggerUpload: () => void;
  onOpenRenameRepoItemModal: (item: { path: string; name: string }) => void;
  onDownloadRepoZip: (paths: string[], customName?: string) => void;
  onDeleteRepoItems: (paths: string[]) => void;
  onOpenEditRepoTextModal: (rf: StorageRepoFileItem) => void;
  onPreviewRepoFile: (storedEquivalent: StoredFileItem, repoFilePath: string) => void;
}

export const RepoExplorerSection: React.FC<RepoExplorerSectionProps> = ({
  workspaceId,
  isRepoContextLoading,
  repoExplorer,
  repoPath,
  viewMode,
  selectedRepoPaths,
  onSetSelectedRepoPaths,
  onToggleRepoPathSelect,
  copiedCodeFileId,
  onCopyFileCode,
  onOpenRepoFolder,
  onOpenCreateRepoFolderModal,
  onOpenCreateTextModal,
  onTriggerUpload,
  onOpenRenameRepoItemModal,
  onDownloadRepoZip,
  onDeleteRepoItems,
  onOpenEditRepoTextModal,
  onPreviewRepoFile,
}) => {
  if (isRepoContextLoading) {
    return (
      <Card className="border-border/60">
        <CardContent className="py-14 flex flex-col items-center justify-center gap-2.5 text-center">
          <IconRefresh size={20} className="animate-spin text-amber-500" />
          <p className="text-xs font-medium text-muted-foreground">Carregando arquivos...</p>
        </CardContent>
      </Card>
    );
  }

  if (
    (repoExplorer?.folders?.length || 0) === 0 &&
    (repoExplorer?.files?.length || 0) === 0
  ) {
    return (
      <Card className="border-dashed">
        <CardContent className="py-12 text-center space-y-3">
          <div className="mx-auto h-11 w-11 rounded-full bg-muted flex items-center justify-center text-muted-foreground">
            <IconServer size={22} />
          </div>
          <div className="space-y-1">
            <p className="text-sm font-semibold text-foreground">
              Esta pasta em /var/repo/{repoPath} está vazia
            </p>
            <p className="text-xs text-muted-foreground max-w-md mx-auto">
              Crie subpastas, envie arquivos ou crie documentos de texto/código diretamente no disco do servidor.
            </p>
          </div>
          <div className="flex items-center justify-center gap-2 pt-1">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => onOpenCreateRepoFolderModal(repoPath)}
            >
              <IconFolderPlus size={15} className="mr-1.5" />
              Pasta
            </Button>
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
        </CardContent>
      </Card>
    );
  }

  if (viewMode === "grid") {
    return (
      <div className="space-y-4">
        {/* Subpastas de /var/repo/ */}
        {(repoExplorer?.folders?.length || 0) > 0 && (
          <div className="space-y-2">
            <div className="text-xs font-semibold text-muted-foreground px-1">
              Pastas em /var/repo/{repoPath} ({repoExplorer!.folders.length})
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-3">
              {repoExplorer!.folders.map((folder) => {
                const isSelected = selectedRepoPaths.has(folder.path);
                return (
                  <Card
                    key={folder.path}
                    onClick={() => onOpenRepoFolder(folder.path)}
                    className={`group cursor-pointer transition-all hover:border-primary/60 ${
                      isSelected ? "ring-2 ring-primary border-primary" : ""
                    }`}
                  >
                    <CardContent className="p-3 flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2.5 min-w-0 flex-1">
                        <input
                          type="checkbox"
                          checked={isSelected}
                          onClick={(e) => e.stopPropagation()}
                          onChange={() => onToggleRepoPathSelect(folder.path)}
                          className="h-3.5 w-3.5 rounded border-border"
                        />
                        <IconFolder size={22} className="shrink-0 text-amber-500" />
                        <div className="min-w-0 flex-1">
                          <div
                            className="text-xs font-semibold text-foreground truncate group-hover:text-primary transition-colors"
                            title={folder.name}
                          >
                            {folder.name}
                          </div>
                          <div className="text-[11px] text-muted-foreground truncate">
                            {folder.subfolders_count} pasta(s) · {folder.files_count} arq
                          </div>
                        </div>
                      </div>
                      <div onClick={(e) => e.stopPropagation()}>
                        <ActionMenu>
                          <ActionMenuItem
                            icon={<IconFolderOpen size={14} />}
                            onClick={() => onOpenRepoFolder(folder.path)}
                          >
                            Abrir
                          </ActionMenuItem>
                          <ActionMenuItem
                            icon={<IconFolderPlus size={14} />}
                            onClick={() => onOpenCreateRepoFolderModal(folder.path)}
                          >
                            Subpasta
                          </ActionMenuItem>
                          <ActionMenuItem
                            icon={<IconEdit size={14} />}
                            onClick={() =>
                              onOpenRenameRepoItemModal({
                                path: folder.path,
                                name: folder.name,
                              })
                            }
                          >
                            Renomear
                          </ActionMenuItem>
                          <ActionMenuItem
                            icon={<IconDownload size={14} />}
                            onClick={() =>
                              onDownloadRepoZip([folder.path], `${folder.name}.zip`)
                            }
                          >
                            Baixar
                          </ActionMenuItem>
                          <ActionMenuSeparator />
                          <ActionMenuItem
                            variant="danger"
                            icon={<IconTrash size={14} />}
                            onClick={() => onDeleteRepoItems([folder.path])}
                          >
                            Excluir
                          </ActionMenuItem>
                        </ActionMenu>
                      </div>
                    </CardContent>
                  </Card>
                );
              })}
            </div>
          </div>
        )}

        {/* Arquivos de /var/repo/ em modo Grade */}
        {(repoExplorer?.files?.length || 0) > 0 && (
          <div className="space-y-2">
            {(repoExplorer?.folders?.length || 0) > 0 && (
              <div className="text-xs font-semibold text-muted-foreground px-1">
                Arquivos ({repoExplorer!.files.length})
              </div>
            )}
            <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 xl:grid-cols-4 gap-3">
              {repoExplorer!.files.map((rf) => {
                const isSelected = selectedRepoPaths.has(rf.path);
                const isImg = isImageContentType(rf.content_type);
                const thumbSrc = withAuthMediaUrl(rf.download_url);
                const storedEquivalent = repoFileToStoredFileItem(rf, workspaceId);

                return (
                  <Card
                    key={rf.path}
                    className={`overflow-hidden transition-all hover:border-primary/60 ${
                      isSelected ? "ring-2 ring-primary border-primary" : ""
                    }`}
                  >
                    <div
                      onClick={() => {
                        if (rf.is_text_editable) {
                          onOpenEditRepoTextModal(rf);
                        } else {
                          onPreviewRepoFile(storedEquivalent, rf.path);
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
                          onChange={() => onToggleRepoPathSelect(rf.path)}
                          className="h-3.5 w-3.5 rounded border-border block"
                        />
                      </div>

                      {isImg ? (
                        <img
                          src={thumbSrc}
                          alt={rf.name}
                          className="h-full w-full object-cover"
                          loading="lazy"
                        />
                      ) : (
                        (() => {
                          const mimeMeta = getFileMimeMeta(rf);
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
                          title={rf.name}
                        >
                          {rf.name}
                        </div>
                        <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground truncate">
                          <button
                            type="button"
                            onClick={(e) => onCopyFileCode(storedEquivalent, e)}
                            className="inline-flex items-center gap-1 font-mono font-semibold text-primary hover:underline shrink-0"
                            title="Clique para copiar Código + Link + Caminho no Servidor"
                          >
                            {copiedCodeFileId === rf.path ? (
                              <>
                                <IconCheck size={11} className="text-emerald-500" />
                                <span>Copiado</span>
                              </>
                            ) : (
                              <>
                                <span>{rf.code}</span>
                                <IconCopy size={11} className="opacity-75" />
                              </>
                            )}
                          </button>
                          <span>·</span>
                          <span>{formatFileSize(rf.file_size_bytes)}</span>
                        </div>
                      </div>

                      <ActionMenu>
                        <ActionMenuItem
                          icon={<IconCopy size={14} />}
                          onClick={() => onCopyFileCode(storedEquivalent)}
                        >
                          Copiar
                        </ActionMenuItem>
                        {rf.is_text_editable && (
                          <ActionMenuItem
                            icon={<IconCode size={14} />}
                            onClick={() => onOpenEditRepoTextModal(rf)}
                          >
                            Editar
                          </ActionMenuItem>
                        )}
                        <ActionMenuItem
                          icon={<IconEye size={14} />}
                          onClick={() => onPreviewRepoFile(storedEquivalent, rf.path)}
                        >
                          Visualizar
                        </ActionMenuItem>
                        <ActionMenuItem
                          icon={<IconEdit size={14} />}
                          onClick={() =>
                            onOpenRenameRepoItemModal({
                              path: rf.path,
                              name: rf.name,
                            })
                          }
                        >
                          Renomear
                        </ActionMenuItem>
                        <ActionMenuItem
                          icon={<IconDownload size={14} />}
                          onClick={() => {
                            window.open(withAuthMediaUrl(rf.download_url), "_blank");
                          }}
                        >
                          Baixar
                        </ActionMenuItem>
                        <ActionMenuSeparator />
                        <ActionMenuItem
                          variant="danger"
                          icon={<IconTrash size={14} />}
                          onClick={() => onDeleteRepoItems([rf.path])}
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
      </div>
    );
  }

  return (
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
                  selectedRepoPaths.size > 0 &&
                  selectedRepoPaths.size ===
                    (repoExplorer?.folders?.length || 0) +
                      (repoExplorer?.files?.length || 0)
                }
                onChange={(e) => {
                  if (e.target.checked) {
                    const allPaths = [
                      ...(repoExplorer?.folders || []).map((f) => f.path),
                      ...(repoExplorer?.files || []).map((f) => f.path),
                    ];
                    onSetSelectedRepoPaths(new Set(allPaths));
                  } else {
                    onSetSelectedRepoPaths(new Set());
                  }
                }}
                className="h-3.5 w-3.5 rounded border-border"
              />
            </th>
            <th className="py-2.5 px-3 font-semibold w-28 whitespace-nowrap">Código</th>
            <th className="py-2.5 px-3 font-semibold w-full min-w-[240px]">Arquivo</th>
            <th className="py-2.5 px-3 font-semibold whitespace-nowrap">Caminho (/var/repo)</th>
            <th className="py-2.5 px-3 font-semibold whitespace-nowrap w-px">Tamanho</th>
            <th className="py-2.5 px-3 font-semibold whitespace-nowrap w-px">Atualizado em</th>
            <th className="py-2.5 px-3 font-semibold text-right whitespace-nowrap w-px">Ações</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border/60">
          {(repoExplorer?.folders || []).map((folder) => (
            <tr key={`rfl-${folder.path}`} className="hover:bg-muted/40">
              <td className="py-2 px-3">
                <input
                  type="checkbox"
                  checked={selectedRepoPaths.has(folder.path)}
                  onChange={() => onToggleRepoPathSelect(folder.path)}
                  className="h-3.5 w-3.5 rounded border-border"
                />
              </td>
              <td className="py-2 px-3 font-mono text-[11px] text-muted-foreground whitespace-nowrap w-px">
                —
              </td>
              <td
                className="py-2 px-3 w-full max-w-0 font-semibold text-foreground cursor-pointer"
                onClick={() => onOpenRepoFolder(folder.path)}
              >
                <div className="flex items-center gap-2 min-w-0">
                  <IconFolder size={17} className="text-amber-500 shrink-0" />
                  <span className="truncate" title={folder.name}>
                    {folder.name}
                  </span>
                </div>
              </td>
              <td
                className="py-2 px-3 font-mono text-[11px] text-muted-foreground truncate max-w-[240px] whitespace-nowrap"
                title={`/var/repo/${folder.path}`}
              >
                /var/repo/{folder.path}
              </td>
              <td className="py-2 px-3 text-muted-foreground whitespace-nowrap w-px">
                {folder.subfolders_count} pasta(s) · {folder.files_count} arq
              </td>
              <td className="py-2 px-3 text-muted-foreground whitespace-nowrap w-px">
                {folder.updated_at ? new Date(folder.updated_at).toLocaleDateString("pt-BR") : "—"}
              </td>
              <td className="py-2 px-3 text-right whitespace-nowrap w-px">
                <ActionMenu>
                  <ActionMenuItem
                    icon={<IconFolderOpen size={14} />}
                    onClick={() => onOpenRepoFolder(folder.path)}
                  >
                    Abrir
                  </ActionMenuItem>
                  <ActionMenuItem
                    icon={<IconEdit size={14} />}
                    onClick={() =>
                      onOpenRenameRepoItemModal({
                        path: folder.path,
                        name: folder.name,
                      })
                    }
                  >
                    Renomear
                  </ActionMenuItem>
                  <ActionMenuItem
                    icon={<IconDownload size={14} />}
                    onClick={() => onDownloadRepoZip([folder.path], `${folder.name}.zip`)}
                  >
                    Baixar
                  </ActionMenuItem>
                  <ActionMenuSeparator />
                  <ActionMenuItem
                    variant="danger"
                    icon={<IconTrash size={14} />}
                    onClick={() => onDeleteRepoItems([folder.path])}
                  >
                    Excluir
                  </ActionMenuItem>
                </ActionMenu>
              </td>
            </tr>
          ))}

          {(repoExplorer?.files || []).map((rf) => {
            const storedEquivalent = repoFileToStoredFileItem(rf, workspaceId);
            const mimeMeta = getFileMimeMeta(rf);
            const MimeIcon = mimeMeta.Icon;
            return (
              <tr key={`rfi-${rf.path}`} className="hover:bg-muted/40">
                <td className="py-2 px-3">
                  <input
                    type="checkbox"
                    checked={selectedRepoPaths.has(rf.path)}
                    onChange={() => onToggleRepoPathSelect(rf.path)}
                    className="h-3.5 w-3.5 rounded border-border"
                  />
                </td>
                <td className="py-2 px-3 whitespace-nowrap w-px">
                  <button
                    type="button"
                    onClick={(e) => onCopyFileCode(storedEquivalent, e)}
                    title="Clique para copiar Código + Link + Caminho no Servidor"
                    className="inline-flex items-center gap-1 rounded border border-border bg-muted/40 hover:bg-primary/10 hover:border-primary/40 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-primary transition-colors"
                  >
                    {copiedCodeFileId === rf.path ? (
                      <>
                        <IconCheck size={12} className="text-emerald-500" />
                        <span>Copiado</span>
                      </>
                    ) : (
                      <>
                        <span>{rf.code}</span>
                        <IconCopy size={11} className="opacity-70" />
                      </>
                    )}
                  </button>
                </td>
                <td
                  className="py-2 px-3 w-full max-w-0 font-medium text-foreground cursor-pointer"
                  onClick={() => {
                    if (rf.is_text_editable) {
                      onOpenEditRepoTextModal(rf);
                    } else {
                      onPreviewRepoFile(storedEquivalent, rf.path);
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
                        title={rf.name}
                      >
                        {rf.name}
                      </div>
                      <div className="text-[10px] text-muted-foreground">
                        {mimeMeta.categoryLabel}
                      </div>
                    </div>
                  </div>
                </td>
                <td
                  className="py-2 px-3 font-mono text-[11px] text-muted-foreground truncate max-w-[240px] whitespace-nowrap"
                  title={`/var/repo/${rf.path}`}
                >
                  /var/repo/{rf.path}
                </td>
                <td className="py-2 px-3 text-muted-foreground whitespace-nowrap w-px">
                  {formatFileSize(rf.file_size_bytes)}
                </td>
                <td className="py-2 px-3 text-muted-foreground whitespace-nowrap w-px">
                  {rf.updated_at ? new Date(rf.updated_at).toLocaleDateString("pt-BR") : "—"}
                </td>
                <td className="py-2 px-3 text-right whitespace-nowrap w-px">
                  <ActionMenu>
                    <ActionMenuItem
                      icon={<IconCopy size={14} />}
                      onClick={() => onCopyFileCode({ id: rf.path, code: rf.code })}
                    >
                      Copiar
                    </ActionMenuItem>
                    {rf.is_text_editable && (
                      <ActionMenuItem
                        icon={<IconCode size={14} />}
                        onClick={() => onOpenEditRepoTextModal(rf)}
                      >
                        Editar
                      </ActionMenuItem>
                    )}
                    <ActionMenuItem
                      icon={<IconEye size={14} />}
                      onClick={() => onPreviewRepoFile(storedEquivalent, rf.path)}
                    >
                      Visualizar
                    </ActionMenuItem>
                    <ActionMenuItem
                      icon={<IconEdit size={14} />}
                      onClick={() =>
                        onOpenRenameRepoItemModal({
                          path: rf.path,
                          name: rf.name,
                        })
                      }
                    >
                      Renomear
                    </ActionMenuItem>
                    <ActionMenuItem
                      icon={<IconDownload size={14} />}
                      onClick={() => {
                        window.open(withAuthMediaUrl(rf.download_url), "_blank");
                      }}
                    >
                      Baixar
                    </ActionMenuItem>
                    <ActionMenuSeparator />
                    <ActionMenuItem
                      variant="danger"
                      icon={<IconTrash size={14} />}
                      onClick={() => onDeleteRepoItems([rf.path])}
                    >
                      Excluir
                    </ActionMenuItem>
                  </ActionMenu>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </DataTableCard>
  );
};
