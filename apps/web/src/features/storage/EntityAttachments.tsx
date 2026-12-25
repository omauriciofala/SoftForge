import React, { useCallback, useEffect, useMemo, useState } from "react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import {
  IconFileText,
  IconPaperclip,
  IconPhoto,
  IconPlus,
  IconTrash,
} from "@tabler/icons-react";
import { AttachmentModal } from "./AttachmentModal";
import { CloudTierIcon } from "./CloudTierIcon";
import {
  formatFileSize,
  getFileCode,
  isImageContentType,
  type StoredFileItem,
  type StoredFileListPayload,
  withAuthMediaUrl,
} from "./types";

export interface EntityAttachmentsProps {
  entityType: string;
  entityId: string;
  entityLabel?: string;
  contextGroup?: string;
  targetRoute?: string;
  defaultCategory?: string;
  title?: string;
  compact?: boolean;
}

/**
 * Widget plugável de Anexos & Mídias para qualquer módulo do SoftForge (`projects`, `dev_tasks`, `tickets`, `suprimentos`, `financas`, etc.).
 * Persiste no Hub Único de Arquivos (`stored_files` + `storage_file_module_links`) exibindo a subpasta automática em `/arq/modulos`.
 */
export const EntityAttachments: React.FC<EntityAttachmentsProps> = ({
  entityType,
  entityId,
  entityLabel,
  contextGroup,
  targetRoute,
  defaultCategory = "evidencia",
  title = "Anexos & Evidências",
  compact = false,
}) => {
  const { activeWorkspace } = useWorkspaces();
  const [files, setFiles] = useState<StoredFileItem[]>([]);
  const [loading, setLoading] = useState<boolean>(false);
  const [modalOpen, setModalOpen] = useState<boolean>(false);
  const [selectedFile, setSelectedFile] = useState<StoredFileItem | null>(null);

  const defaultMetadataJson = useMemo(() => {
    const meta: Record<string, unknown> = {};
    if (entityLabel) meta.context_label = entityLabel;
    if (contextGroup) meta.context_group = contextGroup;
    if (targetRoute) meta.target_route = targetRoute;
    return meta;
  }, [entityLabel, contextGroup, targetRoute]);

  const fetchEntityFiles = useCallback(async () => {
    if (!activeWorkspace || !entityType || !entityId) return;
    setLoading(true);
    try {
      const res = await AXIOS_INSTANCE.get<StoredFileListPayload>(
        `/api/v1/workspaces/${activeWorkspace.id}/storage/files`,
        {
          params: {
            entity_type: entityType,
            entity_id: entityId,
          },
        }
      );
      setFiles(Array.isArray(res.data?.items) ? res.data.items : []);
    } catch (err) {
      console.error("Erro ao carregar anexos da entidade:", err);
      setFiles([]);
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, entityType, entityId]);

  useEffect(() => {
    void fetchEntityFiles();
  }, [fetchEntityFiles]);

  const handleDelete = async (e: React.MouseEvent, file: StoredFileItem) => {
    e.stopPropagation();
    if (!activeWorkspace) return;
    const originsCount = Array.isArray(file.module_links) ? file.module_links.length : 0;
    const msg =
      originsCount > 1
        ? `Este arquivo (${getFileCode(file)}) é compartilhado entre ${originsCount} origens no Workspace. Deseja removê-lo permanentemente?`
        : "Deseja remover este anexo?";
    if (!window.confirm(msg)) return;
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/storage/files/${file.id}`
      );
      void fetchEntityFiles();
    } catch (err) {
      console.error(err);
    }
  };

  if (!activeWorkspace) return null;

  return (
    <div className="space-y-3 rounded-lg border border-border bg-card/50 p-3.5">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <IconPaperclip className="h-4 w-4 text-primary" />
          <span className="text-xs font-semibold text-foreground">
            {title}
          </span>
          <span className="rounded border border-border bg-muted/50 px-1.5 py-0.5 text-[10px] font-mono text-muted-foreground">
            {files.length}
          </span>
        </div>

        <Button
          type="button"
          size="sm"
          variant="outline"
          onClick={() => {
            setSelectedFile(null);
            setModalOpen(true);
          }}
          className="h-7 text-xs gap-1.5 border-primary/40 text-primary hover:bg-primary/10"
        >
          <IconPlus className="h-3.5 w-3.5" />
          Anexar (Ctrl+V)
        </Button>
      </div>

      {loading ? (
        <div className="py-5 text-center text-xs text-muted-foreground">Carregando anexos...</div>
      ) : files.length === 0 ? (
        <div
          onClick={() => {
            setSelectedFile(null);
            setModalOpen(true);
          }}
          className="cursor-pointer rounded-md border border-dashed border-border hover:border-primary/50 p-3.5 text-center text-xs text-muted-foreground transition-colors"
        >
          Nenhum anexo vinculado. Clique para enviar documento ou colar imagem com{" "}
          <strong>Ctrl + V</strong> (sincronizado em <code className="font-mono">/arq/modulos</code>).
        </div>
      ) : (
        <div
          className={`grid gap-2.5 ${
            compact
              ? "grid-cols-2 sm:grid-cols-3"
              : "grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5"
          }`}
        >
          {files.map((file) => {
            const isImg = isImageContentType(file.content_type);
            const thumbSrc = withAuthMediaUrl(file.thumbnail_url || file.download_url);
            return (
              <div
                key={file.id}
                onClick={() => {
                  setSelectedFile(file);
                  setModalOpen(true);
                }}
                className="group relative flex flex-col rounded-lg border border-border bg-background overflow-hidden cursor-pointer hover:border-primary/60 transition-all"
              >
                <div className="relative h-20 w-full bg-muted/40 flex items-center justify-center overflow-hidden">
                  {isImg ? (
                    <img
                      src={thumbSrc}
                      alt={file.filename}
                      className="h-full w-full object-cover group-hover:scale-105 transition-transform"
                    />
                  ) : (
                    <IconFileText className="h-7 w-7 text-muted-foreground" />
                  )}
                  <button
                    type="button"
                    onClick={(e) => void handleDelete(e, file)}
                    className="opacity-0 group-hover:opacity-100 transition-opacity absolute top-1.5 right-1.5 h-6 w-6 rounded bg-black/70 text-red-400 hover:text-red-300 flex items-center justify-center"
                    title="Excluir anexo"
                  >
                    <IconTrash className="h-3.5 w-3.5" />
                  </button>
                </div>
                <div className="p-2 space-y-0.5">
                  <div className="flex items-center gap-1 text-[11px] font-semibold truncate">
                    {isImg ? (
                      <IconPhoto className="h-3 w-3 text-primary shrink-0" />
                    ) : (
                      <IconFileText className="h-3 w-3 text-orange-500 shrink-0" />
                    )}
                    <span className="truncate">{file.filename}</span>
                    <CloudTierIcon tier={file.storage_tier} />
                  </div>
                  <div className="flex items-center justify-between text-[10px] text-muted-foreground font-mono">
                    <span>{getFileCode(file)}</span>
                    <span>{formatFileSize(file.file_size_bytes)}</span>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      <AttachmentModal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        workspaceId={activeWorkspace.id}
        initialFile={selectedFile}
        defaultEntityType={entityType}
        defaultEntityId={entityId}
        defaultCategory={defaultCategory}
        defaultMetadataJson={defaultMetadataJson}
        lockEntityBinding={true}
        onSaved={() => void fetchEntityFiles()}
        onDeleted={() => void fetchEntityFiles()}
      />
    </div>
  );
};
