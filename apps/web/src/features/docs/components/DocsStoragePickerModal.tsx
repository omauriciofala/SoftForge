import React, { useCallback, useEffect, useMemo, useState } from "react";
import { IconFile, IconPhoto, IconSearch, IconUpload } from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { EmptyState } from "@/components/ui/data-table-card";
import { Modal } from "@/components/ui/modal";
import type { StoredFileItem } from "@/features/storage/types";

export interface SelectedDocsStorageFile {
  id: string;
  code: string;
  filename: string;
  contentType: string;
  isImage: boolean;
  downloadUrl: string;
}

export interface DocsStoragePickerModalProps {
  open: boolean;
  workspaceId: string;
  imagesOnly?: boolean;
  defaultPublic?: boolean;
  title?: string;
  onClose: () => void;
  onSelect: (file: SelectedDocsStorageFile) => void;
}

export const DocsStoragePickerModal: React.FC<DocsStoragePickerModalProps> = ({
  open,
  workspaceId,
  imagesOnly = false,
  defaultPublic = false,
  title = "Selecionar Arquivo no Hub Arquivos",
  onClose,
  onSelect,
}) => {
  const [files, setFiles] = useState<StoredFileItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [search, setSearch] = useState("");
  const [isPublicUpload, setIsPublicUpload] = useState(defaultPublic);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    setIsPublicUpload(defaultPublic);
  }, [defaultPublic]);

  const loadFiles = useCallback(async () => {
    if (!open || !workspaceId) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await AXIOS_INSTANCE.get<{ items?: StoredFileItem[] }>(
        `/api/v1/workspaces/${workspaceId}/storage/files`,
        { params: { page: 1, page_size: 50, q: search.trim() || undefined } }
      );
      setFiles(Array.isArray(res.data?.items) ? res.data.items : []);
    } catch {
      setErrorMsg("Não foi possível listar os arquivos do workspace.");
    } finally {
      setLoading(false);
    }
  }, [open, workspaceId, search]);

  useEffect(() => {
    if (open) {
      void loadFiles();
    }
  }, [open, loadFiles]);

  const filteredFiles = useMemo(() => {
    const q = search.trim().toLowerCase();
    return files.filter((f) => {
      const isImg = (f.content_type || "").startsWith("image/");
      if (imagesOnly && !isImg) return false;
      if (!q) return true;
      return (
        f.filename.toLowerCase().includes(q) ||
        (f.code || "").toLowerCase().includes(q)
      );
    });
  }, [files, imagesOnly, search]);

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file || !workspaceId) return;
    setUploading(true);
    setErrorMsg(null);
    try {
      const formData = new FormData();
      formData.append("file", file);
      formData.append("is_public", isPublicUpload ? "true" : "false");
      formData.append("entity_type", "docs");
      formData.append("category", "documentacao");
      const res = await AXIOS_INSTANCE.post<StoredFileItem>(
        `/api/v1/workspaces/${workspaceId}/storage/upload`,
        formData
      );
      const uploaded = res.data;
      const isImg = (uploaded.content_type || "").startsWith("image/");
      onSelect({
        id: uploaded.id,
        code: uploaded.code || uploaded.id.slice(0, 8).toUpperCase(),
        filename: uploaded.filename,
        contentType: uploaded.content_type,
        isImage: isImg,
        downloadUrl: `/api/v1/storage/files/${uploaded.id}/download`,
      });
      onClose();
    } catch {
      setErrorMsg("Falha ao enviar arquivo para o Hub Arquivos.");
    } finally {
      setUploading(false);
      e.target.value = "";
    }
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={title}
      subtitle="Escolha um arquivo existente no Hub Arquivos ou envie um novo anexo."
      icon={<IconPhoto size={18} className="text-primary" />}
      size="lg"
    >
      <div className="space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center gap-3 justify-between">
          <ClearableInput
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            onClear={() => setSearch("")}
            placeholder="Filtrar por nome ou código ARQ-XXXX..."
            className="flex-1"
          />
          <label className="inline-flex items-center gap-2 text-xs text-muted-foreground cursor-pointer select-none">
            <input
              type="checkbox"
              checked={isPublicUpload}
              onChange={(e) => setIsPublicUpload(e.target.checked)}
              className="rounded border-border"
            />
            <span>Público no portal</span>
          </label>
          <label className="inline-flex items-center gap-1.5 rounded-md bg-primary px-3 py-1.5 text-xs font-medium text-primary-foreground cursor-pointer hover:bg-primary/90">
            <IconUpload size={14} />
            <span>{uploading ? "Enviando..." : "Enviar arquivo"}</span>
            <input
              type="file"
              accept={imagesOnly ? "image/*" : undefined}
              disabled={uploading}
              onChange={(e) => void handleUpload(e)}
              className="hidden"
            />
          </label>
        </div>

        {errorMsg && (
          <div className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive">
            {errorMsg}
          </div>
        )}

        {loading ? (
          <div className="py-10 text-center text-xs text-muted-foreground">Carregando arquivos...</div>
        ) : filteredFiles.length === 0 ? (
          <EmptyState
            title="Nenhum arquivo encontrado"
            description="Envie uma imagem ou arquivo acima para vincular ao documento."
            icon={<IconSearch size={22} />}
          />
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 max-h-[55vh] overflow-y-auto pr-1">
            {filteredFiles.map((item) => {
              const isImg = (item.content_type || "").startsWith("image/");
              const downloadUrl = `/api/v1/storage/files/${item.id}/download`;
              const code = item.code || item.id.slice(0, 8).toUpperCase();
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => {
                    onSelect({
                      id: item.id,
                      code,
                      filename: item.filename,
                      contentType: item.content_type,
                      isImage: isImg,
                      downloadUrl,
                    });
                    onClose();
                  }}
                  className="flex items-center gap-3 rounded-lg border border-border bg-card p-2.5 text-left hover:border-primary/50 hover:bg-muted/30 transition-colors"
                >
                  {isImg ? (
                    <img
                      src={`/api/v1/storage/files/${item.id}/download?thumb=true`}
                      alt={item.filename}
                      className="h-12 w-12 rounded-md object-cover border border-border bg-muted shrink-0"
                    />
                  ) : (
                    <div className="h-12 w-12 rounded-md border border-border bg-muted/50 flex items-center justify-center shrink-0 text-muted-foreground">
                      <IconFile size={20} />
                    </div>
                  )}
                  <div className="min-w-0 flex-1">
                    <div className="text-xs font-semibold text-foreground truncate">{item.filename}</div>
                    <div className="text-[11px] font-mono text-muted-foreground mt-0.5">
                      {code} · {item.is_public ? "Público" : "Privado"}
                    </div>
                  </div>
                  <Button type="button" variant="outline" size="sm" className="h-7 px-2 text-[11px] shrink-0">
                    Usar
                  </Button>
                </button>
              );
            })}
          </div>
        )}
      </div>
    </Modal>
  );
};
