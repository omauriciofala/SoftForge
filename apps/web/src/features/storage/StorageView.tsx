import React, { useCallback, useEffect, useState } from "react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import {
  ClipboardPaste,
  Crop,
  Download,
  Eye,
  File,
  FileText,
  Filter,
  Grid,
  HardDrive,
  Image as ImageIcon,
  Layers,
  List,
  Search,
  Trash2,
  Upload,
} from "lucide-react";
import { AttachmentModal } from "./AttachmentModal";
import { EntityAttachments } from "./EntityAttachments";
import {
  formatFileSize,
  isImageContentType,
  type StoredFileItem,
  type StoredFileListPayload,
  withAuthMediaUrl,
} from "./types";

export const StorageView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const [files, setFiles] = useState<StoredFileItem[]>([]);
  const [totalBytes, setTotalBytes] = useState<number>(0);
  const [loading, setLoading] = useState<boolean>(false);

  // Filtros e modo de exibição
  const [viewMode, setViewMode] = useState<"grid" | "table">("grid");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [entityTypeFilter, setEntityTypeFilter] = useState<string>("");
  const [mediaGroupFilter, setMediaGroupFilter] = useState<string>("");

  // Estado do Modal Unificado (Upload Ctrl+V / Lightbox / Crop / Edição)
  const [modalOpen, setModalOpen] = useState<boolean>(false);
  const [activeFileForModal, setActiveFileForModal] = useState<StoredFileItem | null>(null);
  const [pastedFileForModal, setPastedFileForModal] = useState<globalThis.File | null>(null);

  const fetchFiles = useCallback(async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    try {
      const params: Record<string, string> = {};
      if (entityTypeFilter) params.entity_type = entityTypeFilter;
      if (mediaGroupFilter) params.media_group = mediaGroupFilter;
      if (searchQuery.trim()) params.search = searchQuery.trim();

      const res = await AXIOS_INSTANCE.get<StoredFileListPayload | StoredFileItem[]>(
        `/api/v1/workspaces/${activeWorkspace.id}/storage/files`,
        { params }
      );
      if (Array.isArray(res.data)) {
        setFiles(res.data);
        setTotalBytes(res.data.reduce((acc, f) => acc + (f.file_size_bytes || 0), 0));
      } else if (res.data && Array.isArray(res.data.items)) {
        setFiles(res.data.items);
        setTotalBytes(
          typeof res.data.total_bytes === "number"
            ? res.data.total_bytes
            : res.data.items.reduce((acc, f) => acc + (f.file_size_bytes || 0), 0)
        );
      } else {
        setFiles([]);
        setTotalBytes(0);
      }
    } catch (err) {
      console.error("Erro ao carregar arquivos:", err);
      setFiles([]);
      setTotalBytes(0);
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, entityTypeFilter, mediaGroupFilter, searchQuery]);

  useEffect(() => {
    fetchFiles();
  }, [fetchFiles]);

  // Atalho Global Ctrl+V direto na tela do Storage para abrir já no modal com a imagem colada
  useEffect(() => {
    const handleGlobalPaste = (e: ClipboardEvent) => {
      if (modalOpen) return;
      const target = e.target as HTMLElement | null;
      if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA")) return;
      const items = e.clipboardData?.items;
      if (!items) return;
      for (let i = 0; i < items.length; i++) {
        const item = items[i];
        if (item.type.startsWith("image/") || item.kind === "file") {
          const blob = item.getAsFile();
          if (blob) {
            e.preventDefault();
            const ext = blob.type.split("/")[1] || "png";
            const ts = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
            const file = new globalThis.File([blob], `clipboard_${ts}.${ext}`, {
              type: blob.type || "image/png",
            });
            setActiveFileForModal(null);
            setPastedFileForModal(file);
            setModalOpen(true);
            break;
          }
        }
      }
    };
    window.addEventListener("paste", handleGlobalPaste);
    return () => window.removeEventListener("paste", handleGlobalPaste);
  }, [modalOpen]);

  const handleDelete = async (fileId: string) => {
    if (!activeWorkspace) return;
    if (!window.confirm("Tem certeza que deseja excluir permanentemente este arquivo?")) return;

    try {
      await AXIOS_INSTANCE.delete(`/api/v1/workspaces/${activeWorkspace.id}/storage/files/${fileId}`);
      fetchFiles();
    } catch (err) {
      console.error(err);
    }
  };

  const getFileIcon = (contentType: string) => {
    if (isImageContentType(contentType)) {
      return <ImageIcon className="h-4 w-4 text-blue-500 shrink-0" />;
    }
    if (contentType.includes("pdf") || contentType.includes("text")) {
      return <FileText className="h-4 w-4 text-orange-500 shrink-0" />;
    }
    return <File className="h-4 w-4 text-muted-foreground shrink-0" />;
  };

  const imageCount = files.filter((f) => isImageContentType(f.content_type)).length;
  const docCount = files.length - imageCount;

  return (
    <div className="space-y-6">
      {/* Cabeçalho Principal */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <HardDrive className="h-6 w-6 text-primary" />
            Hub de Storage, Anexos & Mídias
          </h2>
          <p className="text-sm text-muted-foreground">
            Central multi-módulo de anexos, documentos e imagens com miniaturas WebP, colagem{" "}
            <kbd className="px-1.5 py-0.5 text-[11px] font-mono bg-muted border rounded">Ctrl+V</kbd>{" "}
            e ferramenta de recorte (Crop).
          </p>
        </div>

        <div className="flex items-center gap-2">
          <Button
            type="button"
            onClick={() => {
              setActiveFileForModal(null);
              setPastedFileForModal(null);
              setModalOpen(true);
            }}
            className="gap-2 font-semibold shadow-sm"
          >
            <Upload className="h-4 w-4" />
            Novo Anexo (Ctrl + V)
          </Button>
        </div>
      </div>

      {/* Cards de Indicadores do Storage */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <Card className="bg-card/60">
          <CardContent className="p-4 flex items-center justify-between">
            <div>
              <p className="text-xs text-muted-foreground font-medium">Total de Arquivos</p>
              <p className="text-2xl font-bold mt-1">{files.length}</p>
            </div>
            <div className="h-10 w-10 rounded-lg bg-primary/10 text-primary flex items-center justify-center">
              <HardDrive className="h-5 w-5" />
            </div>
          </CardContent>
        </Card>

        <Card className="bg-card/60">
          <CardContent className="p-4 flex items-center justify-between">
            <div>
              <p className="text-xs text-muted-foreground font-medium">Espaço Utilizado</p>
              <p className="text-2xl font-bold mt-1 font-mono">{formatFileSize(totalBytes)}</p>
            </div>
            <div className="h-10 w-10 rounded-lg bg-emerald-500/10 text-emerald-500 flex items-center justify-center">
              <Layers className="h-5 w-5" />
            </div>
          </CardContent>
        </Card>

        <Card className="bg-card/60">
          <CardContent className="p-4 flex items-center justify-between">
            <div>
              <p className="text-xs text-muted-foreground font-medium">Imagens & Evidências</p>
              <p className="text-2xl font-bold mt-1">{imageCount}</p>
            </div>
            <div className="h-10 w-10 rounded-lg bg-blue-500/10 text-blue-500 flex items-center justify-center">
              <ImageIcon className="h-5 w-5" />
            </div>
          </CardContent>
        </Card>

        <Card className="bg-card/60">
          <CardContent className="p-4 flex items-center justify-between">
            <div>
              <p className="text-xs text-muted-foreground font-medium">Documentos & Outros</p>
              <p className="text-2xl font-bold mt-1">{docCount}</p>
            </div>
            <div className="h-10 w-10 rounded-lg bg-amber-500/10 text-amber-500 flex items-center justify-center">
              <FileText className="h-5 w-5" />
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Barra de Filtros, Busca e Alternância Grade/Tabela */}
      <Card className="border-border/80 bg-card/60 backdrop-blur">
        <CardContent className="p-4 flex flex-col md:flex-row items-stretch md:items-center justify-between gap-3">
          <div className="relative flex-1 max-w-md">
            <Search className="h-4 w-4 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2" />
            <Input
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Buscar por nome, descrição, categoria ou módulo..."
              className="pl-9 h-9 text-xs"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
              <Filter className="h-3.5 w-3.5" />
              <span>Módulo:</span>
            </div>
            <select
              value={entityTypeFilter}
              onChange={(e) => setEntityTypeFilter(e.target.value)}
              className="h-9 rounded-md border border-input bg-background px-2.5 text-xs focus:outline-none focus:ring-1 focus:ring-primary"
            >
              <option value="">Todos os Módulos</option>
              <option value="general">Geral (Workspace)</option>
              <option value="project">Projetos (project)</option>
              <option value="dev_task">DevTasks (dev_task)</option>
              <option value="whatsapp">WhatsApp (whatsapp)</option>
              <option value="knowledge">Knowledge (knowledge)</option>
            </select>

            <select
              value={mediaGroupFilter}
              onChange={(e) => setMediaGroupFilter(e.target.value)}
              className="h-9 rounded-md border border-input bg-background px-2.5 text-xs focus:outline-none focus:ring-1 focus:ring-primary"
            >
              <option value="">Todos os Formatos</option>
              <option value="image">Apenas Imagens</option>
              <option value="document">Documentos (PDF / Texto)</option>
              <option value="video">Vídeos</option>
              <option value="audio">Áudios</option>
            </select>

            <div className="flex items-center rounded-md border border-input p-0.5 bg-background">
              <button
                type="button"
                onClick={() => setViewMode("grid")}
                className={`p-1.5 rounded text-xs flex items-center gap-1 ${
                  viewMode === "grid"
                    ? "bg-primary text-primary-foreground"
                    : "text-muted-foreground hover:text-foreground"
                }`}
                title="Visão em Galeria de Miniaturas"
              >
                <Grid className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                onClick={() => setViewMode("table")}
                className={`p-1.5 rounded text-xs flex items-center gap-1 ${
                  viewMode === "table"
                    ? "bg-primary text-primary-foreground"
                    : "text-muted-foreground hover:text-foreground"
                }`}
                title="Visão em Tabela Técnica"
              >
                <List className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Conteúdo Principal: Galeria em Grade ou Tabela */}
      {loading ? (
        <Card>
          <CardContent className="py-16 text-center">
            <div className="h-7 w-7 animate-spin rounded-full border-2 border-primary border-t-transparent mx-auto" />
            <p className="text-xs text-muted-foreground mt-3">Carregando acervo do workspace...</p>
          </CardContent>
        </Card>
      ) : files.length === 0 ? (
        <Card className="border-dashed">
          <CardContent className="py-14 text-center space-y-3">
            <div className="mx-auto h-12 w-12 rounded-full bg-primary/10 text-primary flex items-center justify-center">
              <ClipboardPaste className="h-6 w-6" />
            </div>
            <div className="space-y-1">
              <h3 className="text-sm font-semibold">Nenhum arquivo encontrado</h3>
              <p className="text-xs text-muted-foreground max-w-md mx-auto">
                Pressione <kbd className="px-1.5 py-0.5 font-mono bg-muted border rounded">Ctrl + V</kbd>{" "}
                em qualquer lugar desta tela para colar uma imagem imediatamente ou clique em{" "}
                <strong>Novo Anexo</strong>.
              </p>
            </div>
            <Button
              type="button"
              size="sm"
              onClick={() => {
                setActiveFileForModal(null);
                setPastedFileForModal(null);
                setModalOpen(true);
              }}
              className="gap-2"
            >
              <Upload className="h-3.5 w-3.5" />
              Enviar Primeiro Anexo
            </Button>
          </CardContent>
        </Card>
      ) : viewMode === "grid" ? (
        /* Visão de Galeria (Grade de Miniaturas WebP) */
        <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-4">
          {files.map((file) => {
            const isImg = isImageContentType(file.content_type);
            const thumbUrl = withAuthMediaUrl(file.thumbnail_url || file.download_url);
            return (
              <Card
                key={file.id}
                onClick={() => {
                  setActiveFileForModal(file);
                  setPastedFileForModal(null);
                  setModalOpen(true);
                }}
                className="group overflow-hidden cursor-pointer border-border hover:border-primary/60 transition-all flex flex-col"
              >
                <div className="relative h-44 bg-zinc-950/90 flex items-center justify-center overflow-hidden">
                  {isImg ? (
                    <img
                      src={thumbUrl}
                      alt={file.filename}
                      className="h-full w-full object-contain group-hover:scale-105 transition-transform duration-200"
                    />
                  ) : (
                    <div className="flex flex-col items-center gap-2 text-zinc-400">
                      <FileText className="h-12 w-12 text-primary/80" />
                      <span className="text-[10px] font-mono uppercase">{file.content_type}</span>
                    </div>
                  )}

                  {/* Badges Superiores */}
                  <div className="absolute top-2 left-2 flex flex-wrap gap-1">
                    {file.entity_type && (
                      <Badge className="bg-black/75 text-white border-white/15 text-[10px] font-mono">
                        {file.entity_type}
                      </Badge>
                    )}
                    {file.category && (
                      <Badge variant="outline" className="bg-black/65 text-zinc-200 border-white/15 text-[10px]">
                        {file.category}
                      </Badge>
                    )}
                  </div>

                  {/* Overlay Rápido de Ações */}
                  <div className="opacity-0 group-hover:opacity-100 transition-opacity absolute inset-0 bg-black/45 flex items-center justify-center gap-2">
                    <Button size="sm" variant="secondary" className="h-8 text-xs gap-1.5">
                      {isImg ? <Crop className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                      {isImg ? "Abrir / Crop" : "Detalhes"}
                    </Button>
                  </div>
                </div>

                <CardContent className="p-3.5 flex-1 flex flex-col justify-between space-y-2">
                  <div>
                    <div className="flex items-center gap-1.5 font-semibold text-xs truncate">
                      {getFileIcon(file.content_type)}
                      <span className="truncate" title={file.filename}>
                        {file.filename}
                      </span>
                    </div>
                    {file.description && (
                      <p className="text-[11px] text-muted-foreground line-clamp-1 mt-1">
                        {file.description}
                      </p>
                    )}
                  </div>

                  <div className="pt-2 border-t border-border/60 flex items-center justify-between text-[11px] text-muted-foreground font-mono">
                    <span>
                      {formatFileSize(file.file_size_bytes)}
                      {file.width && file.height ? ` • ${file.width}×${file.height}` : ""}
                    </span>
                    <div
                      className="flex items-center gap-1"
                      onClick={(e) => e.stopPropagation()}
                    >
                      <a
                        href={withAuthMediaUrl(file.download_url)}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="p-1 text-primary hover:bg-primary/10 rounded"
                        title="Baixar Original"
                      >
                        <Download className="h-3.5 w-3.5" />
                      </a>
                      <button
                        type="button"
                        onClick={() => handleDelete(file.id)}
                        className="p-1 text-destructive hover:bg-destructive/10 rounded"
                        title="Excluir"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                </CardContent>
              </Card>
            );
          })}
        </div>
      ) : (
        /* Visão em Tabela Técnica */
        <Card>
          <CardContent className="p-0">
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="bg-muted/50 border-b text-muted-foreground uppercase font-semibold text-[11px]">
                  <tr>
                    <th className="py-3 px-4">Arquivo</th>
                    <th className="py-3 px-4">Módulo / Vínculo</th>
                    <th className="py-3 px-4">Categoria & Tags</th>
                    <th className="py-3 px-4">Dimensões / Tipo</th>
                    <th className="py-3 px-4">Tamanho</th>
                    <th className="py-3 px-4">Data</th>
                    <th className="py-3 px-4 text-right">Ações</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {files.map((file) => (
                    <tr
                      key={file.id}
                      onClick={() => {
                        setActiveFileForModal(file);
                        setPastedFileForModal(null);
                        setModalOpen(true);
                      }}
                      className="hover:bg-muted/20 transition-colors cursor-pointer"
                    >
                      <td className="py-3 px-4 font-semibold text-foreground flex items-center gap-2">
                        {getFileIcon(file.content_type)}
                        <div className="truncate max-w-xs">
                          <div className="truncate">{file.filename}</div>
                          {file.description && (
                            <div className="text-[11px] text-muted-foreground font-normal truncate">
                              {file.description}
                            </div>
                          )}
                        </div>
                      </td>
                      <td className="py-3 px-4">
                        {file.entity_type ? (
                          <div className="flex flex-col">
                            <span className="font-mono font-semibold text-[11px]">
                              {file.entity_type}
                            </span>
                            {file.entity_id && (
                              <span className="font-mono text-[10px] text-muted-foreground truncate max-w-[140px]">
                                #{file.entity_id}
                              </span>
                            )}
                          </div>
                        ) : (
                          <span className="text-muted-foreground">workspace</span>
                        )}
                      </td>
                      <td className="py-3 px-4">
                        <div className="flex flex-wrap items-center gap-1">
                          {file.category && (
                            <Badge variant="outline" className="text-[10px]">
                              {file.category}
                            </Badge>
                          )}
                          {Array.isArray(file.tags) &&
                            file.tags.slice(0, 2).map((t) => (
                              <Badge key={t} variant="secondary" className="text-[10px]">
                                {t}
                              </Badge>
                            ))}
                        </div>
                      </td>
                      <td className="py-3 px-4 text-muted-foreground font-mono">
                        {file.width && file.height
                          ? `${file.width}×${file.height}px`
                          : file.content_type}
                      </td>
                      <td className="py-3 px-4 font-mono text-muted-foreground">
                        {formatFileSize(file.file_size_bytes)}
                      </td>
                      <td className="py-3 px-4 text-muted-foreground">
                        {new Date(file.created_at).toLocaleDateString()}
                      </td>
                      <td
                        className="py-3 px-4 text-right"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <div className="flex items-center justify-end gap-1.5">
                          <a
                            href={withAuthMediaUrl(file.download_url)}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="p-1 text-primary hover:bg-primary/10 rounded"
                            title="Baixar Arquivo"
                          >
                            <Download className="h-4 w-4" />
                          </a>
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => handleDelete(file.id)}
                            className="h-7 w-7 p-0 text-destructive hover:bg-destructive/10"
                            title="Excluir"
                          >
                            <Trash2 className="h-4 w-4" />
                          </Button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>
      )}

      {/* Vitrine do Componente Reutilizável <EntityAttachments /> para Módulos */}
      {activeWorkspace && (
        <Card className="border-primary/25 bg-card/40">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm flex items-center gap-2">
              <Layers className="h-4 w-4 text-primary" />
              Widget Plugável para Módulos ({"<EntityAttachments />"})
            </CardTitle>
            <CardDescription className="text-xs">
              Qualquer slice do SoftForge (<code>projects</code>, <code>dev_tasks</code>,{" "}
              <code>whatsapp</code>, <code>knowledge</code>) pode embutir este componente em 1 linha
              para gerenciar seus anexos via API.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <EntityAttachments
              entityType="storage_showcase"
              entityId={activeWorkspace.id}
              defaultCategory="evidencia"
              title="Anexos Rápidos do Workspace (Demonstração do Widget)"
              compact={true}
            />
          </CardContent>
        </Card>
      )}

      {/* Modal Unificado de Upload Ctrl+V, Lightbox, Zoom/Rotação e Crop */}
      {activeWorkspace && (
        <AttachmentModal
          open={modalOpen}
          onClose={() => {
            setModalOpen(false);
            setActiveFileForModal(null);
            setPastedFileForModal(null);
          }}
          workspaceId={activeWorkspace.id}
          initialFile={activeFileForModal}
          initialPastedFile={pastedFileForModal}
          defaultEntityType={entityTypeFilter || "general"}
          defaultCategory="evidencia"
          onSaved={() => fetchFiles()}
          onDeleted={() => fetchFiles()}
        />
      )}
    </div>
  );
};
