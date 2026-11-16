import React, { useEffect, useState } from "react";
import {
  IconCheck,
  IconFolders,
  IconRefresh,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { ClearableInput } from "@/components/ui/clearable-input";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { getFileMimeMeta } from "./storageMimeUtils";
import {
  formatFileSize,
  getFileCode,
  isImageContentType,
  type StorageExplorerResponse,
  type StoredFileItem,
  withAuthMediaUrl,
} from "./types";

export interface StorageFilePickerModalProps {
  open: boolean;
  workspaceId: string;
  onClose: () => void;
  onSelectFile: (file: StoredFileItem) => void;
}

export const StorageFilePickerModal: React.FC<StorageFilePickerModalProps> = ({
  open,
  workspaceId,
  onClose,
  onSelectFile,
}) => {
  const [files, setFiles] = useState<StoredFileItem[]>([]);
  const [loading, setLoading] = useState<boolean>(false);
  const [search, setSearch] = useState<string>("");
  const [debouncedSearch, setDebouncedSearch] = useState<string>("");
  const [mediaGroup, setMediaGroup] = useState<string>("");

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(search.trim());
    }, 260);
    return () => window.clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    if (!open || !workspaceId) return;
    const controller = new AbortController();
    setLoading(true);

    const params: Record<string, string> = { scope: "home" };
    if (debouncedSearch) params.search = debouncedSearch;
    if (mediaGroup) params.media_group = mediaGroup;

    AXIOS_INSTANCE.get<StorageExplorerResponse>(
      `/api/v1/workspaces/${workspaceId}/storage/explorer`,
      { params, signal: controller.signal }
    )
      .then((res) => {
        if (!controller.signal.aborted) {
          setFiles(Array.isArray(res.data?.files) ? res.data.files : []);
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setFiles([]);
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      });

    return () => controller.abort();
  }, [open, workspaceId, debouncedSearch, mediaGroup]);

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="lg"
      closeOnBackdrop
      icon={<IconFolders size={18} className="text-primary" />}
      title="Escolher de Arquivos"
      subtitle="Selecione qualquer documento, imagem ou mídia visível para você no Workspace (código ARQ-XXXX)"
      subHeader={
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex-1 min-w-[200px]">
            <ClearableInput
              placeholder="Buscar por código ARQ-XXXX, nome ou descrição..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onClear={() => setSearch("")}
            />
          </div>
          <div className="w-48">
            <SearchableSelect
              value={mediaGroup}
              onChange={setMediaGroup}
              placeholder="Todos os formatos"
              options={[
                { value: "", label: "Todos os formatos" },
                { value: "image", label: "Imagens" },
                { value: "document", label: "Documentos & Planilhas" },
                { value: "audio", label: "Áudios" },
                { value: "video", label: "Vídeos" },
              ]}
            />
          </div>
        </div>
      }
      bodyClassName="space-y-1.5"
    >
      {loading ? (
        <div className="py-12 flex flex-col items-center justify-center gap-2 text-xs text-muted-foreground">
          <IconRefresh size={18} className="animate-spin text-primary" />
          <span>Carregando acervo de Arquivos...</span>
        </div>
      ) : files.length === 0 ? (
        <div className="py-12 text-center text-xs text-muted-foreground">
          Nenhum arquivo encontrado para o filtro informado.
        </div>
      ) : (
        files.map((f) => {
          const mimeMeta = getFileMimeMeta(f);
          const MimeIcon = mimeMeta.Icon;
          const isImg = isImageContentType(f.content_type);
          const thumbSrc = withAuthMediaUrl(f.thumbnail_url || f.download_url);

          return (
            <button
              key={f.id}
              type="button"
              onClick={() => {
                onSelectFile(f);
                onClose();
              }}
              className="w-full flex items-center justify-between gap-3 rounded-lg border border-border/70 bg-card hover:border-primary/60 hover:bg-muted/40 p-2.5 text-left transition-colors"
            >
              <div className="flex items-center gap-3 min-w-0 flex-1">
                {isImg && thumbSrc ? (
                  <img
                    src={thumbSrc}
                    alt={f.filename}
                    className="h-10 w-10 rounded-md object-cover border border-border shrink-0"
                  />
                ) : (
                  <div
                    className={`h-10 w-10 rounded-md border flex items-center justify-center shrink-0 ${mimeMeta.badgeContainerClass}`}
                  >
                    <MimeIcon size={18} />
                  </div>
                )}
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-[10px] font-semibold text-primary">
                      {getFileCode(f)}
                    </span>
                    <span className="text-xs font-semibold text-foreground truncate">
                      {f.filename}
                    </span>
                  </div>
                  <div className="text-[11px] text-muted-foreground truncate">
                    {formatFileSize(f.file_size_bytes)} · {mimeMeta.extLabel}
                    {f.description ? ` · ${f.description}` : ""}
                  </div>
                </div>
              </div>
              <span className="inline-flex items-center gap-1 text-xs font-medium text-primary shrink-0">
                <IconCheck size={14} />
                Selecionar
              </span>
            </button>
          );
        })
      )}
    </Modal>
  );
};
