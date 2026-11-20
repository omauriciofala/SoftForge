import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  IconArrowLeft,
  IconBook2,
  IconCheck,
  IconCode,
  IconCopy,
  IconDownload,
  IconEdit,
  IconEye,
  IconFileCode,
  IconFiles,
  IconHash,
  IconLock,
  IconPlugConnected,
  IconWorld,
  IconX,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/data-table-card";
import { MarkdownRenderer } from "@/components/ui/markdown-renderer";
import { cn } from "@/lib/utils";

export interface SkillPostCatalogSummary {
  id: string;
  slug: string;
  name: string;
  is_public?: boolean;
  is_default?: boolean;
  is_active?: boolean;
}

export interface SkillPostFileItem {
  id: string;
  path: string;
  mime_type: string;
  size_bytes: number;
  sha256?: string;
  content_text?: string | null;
  is_binary: boolean;
}

export interface SkillPostData {
  id: string;
  slug: string;
  name: string;
  description: string;
  tags: string[];
  version: string;
  content_sha256: string;
  is_public?: boolean;
  view_count: number;
  download_count: number;
  files_count: number;
  updated_at: string;
  skill_md: string;
  files: SkillPostFileItem[];
  catalogs?: SkillPostCatalogSummary[];
}

export interface SkillPostViewProps {
  skill: SkillPostData | null;
  loading: boolean;
  notFound: boolean;
  mcpOriginUrl: string;
  shareUrl: string;
  selectedFileParam: string | null;
  onSelectFileParam: (filePath: string | null) => void;
  onBack: () => void;
  onDownloadZip: () => void;
  onSelectTag?: (tag: string) => void;
  onEdit?: () => void;
  loadFileContent?: (path: string) => Promise<{ content: string; isBinary: boolean }>;
}

const FRONTMATTER_BLOCK_RE = /^\uFEFF?---\r?\n[\s\S]*?\r?\n---(?:\r?\n|$)/;

/** Remove o bloco YAML frontmatter inicial apenas na visualização renderizada da skill. */
export function stripSkillFrontmatter(raw: string): string {
  const source = raw || "";
  return source.replace(FRONTMATTER_BLOCK_RE, "").trimStart();
}

function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatDatePtBr(iso: string): string {
  try {
    return new Date(iso).toLocaleDateString("pt-BR", {
      day: "2-digit",
      month: "short",
      year: "numeric",
    });
  } catch {
    return iso;
  }
}

export const SkillPostView: React.FC<SkillPostViewProps> = ({
  skill,
  loading,
  notFound,
  mcpOriginUrl,
  shareUrl,
  selectedFileParam,
  onSelectFileParam,
  onBack,
  onDownloadZip,
  onSelectTag,
  onEdit,
  loadFileContent,
}) => {
  const [copiedLink, setCopiedLink] = useState(false);
  const [copiedDoc, setCopiedDoc] = useState(false);
  const [copiedMcpKey, setCopiedMcpKey] = useState<string | null>(null);
  const requestedPathsRef = useRef<Set<string>>(new Set());
  const [loadedFiles, setLoadedFiles] = useState<
    Record<string, { content: string; isBinary: boolean; loading?: boolean; error?: string }>
  >({});

  useEffect(() => {
    requestedPathsRef.current.clear();
    setLoadedFiles({});
    setCopiedLink(false);
    setCopiedDoc(false);
  }, [skill?.slug]);

  useEffect(() => {
    setCopiedDoc(false);
  }, [selectedFileParam]);

  const sortedFiles = useMemo(() => {
    if (!skill?.files) return [];
    return [...skill.files].sort((a, b) => a.path.localeCompare(b.path));
  }, [skill?.files]);

  const activeAuxFile = useMemo(() => {
    if (!selectedFileParam || selectedFileParam.toLowerCase() === "skill.md") {
      return null;
    }
    return sortedFiles.find((f) => f.path === selectedFileParam) || null;
  }, [selectedFileParam, sortedFiles]);

  const docViewKind: "render" | "source" | "file" = useMemo(() => {
    if (!selectedFileParam) return "render";
    if (selectedFileParam.toLowerCase() === "skill.md") return "source";
    if (activeAuxFile) return "file";
    return "render";
  }, [selectedFileParam, activeAuxFile]);

  // Carrega conteúdo de arquivo auxiliar sob demanda quando ainda não estiver embutido
  useEffect(() => {
    if (!activeAuxFile || docViewKind !== "file") return;
    if (activeAuxFile.content_text !== undefined && activeAuxFile.content_text !== null) return;
    if (activeAuxFile.is_binary) return;
    if (requestedPathsRef.current.has(activeAuxFile.path)) return;
    if (!loadFileContent) return;

    const targetPath = activeAuxFile.path;
    requestedPathsRef.current.add(targetPath);
    let cancelled = false;
    setLoadedFiles((prev) => ({
      ...prev,
      [targetPath]: { content: "", isBinary: false, loading: true },
    }));

    void loadFileContent(targetPath)
      .then((res) => {
        if (cancelled) return;
        setLoadedFiles((prev) => ({
          ...prev,
          [targetPath]: { content: res.content, isBinary: res.isBinary, loading: false },
        }));
      })
      .catch(() => {
        if (cancelled) return;
        requestedPathsRef.current.delete(targetPath);
        setLoadedFiles((prev) => ({
          ...prev,
          [targetPath]: {
            content: "",
            isBinary: false,
            loading: false,
            error: "Não foi possível carregar o arquivo auxiliar.",
          },
        }));
      });

    return () => {
      cancelled = true;
    };
  }, [activeAuxFile, docViewKind, loadFileContent]);

  const copyText = async (value: string, onSuccess: () => void) => {
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(value);
        onSuccess();
      }
    } catch {
      // ignora restrições de área de transferência em ambientes headless
    }
  };

  if (loading && !skill) {
    return (
      <div className="space-y-5" data-testid="skill-post-loading">
        <div className="h-5 w-24 animate-pulse rounded bg-muted/50" />
        <div className="space-y-3 rounded-lg border border-border bg-card p-6">
          <div className="h-7 w-72 animate-pulse rounded bg-muted/50" />
          <div className="h-4 w-full max-w-xl animate-pulse rounded bg-muted/40" />
          <div className="h-4 w-64 animate-pulse rounded bg-muted/40" />
        </div>
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-[minmax(0,1fr)_300px]">
          <div className="h-80 animate-pulse rounded-lg border border-border bg-card" />
          <div className="h-60 animate-pulse rounded-lg border border-border bg-card" />
        </div>
      </div>
    );
  }

  if (notFound || !skill) {
    return (
      <div className="mx-auto max-w-lg py-8" data-testid="skill-post-not-found">
        <Card>
          <CardContent className="pt-6">
            <EmptyState
              title="Skill não encontrada"
              description="Ela pode não existir, ser privada ou estar desativada."
              icon={<IconBook2 size={24} />}
              actionLabel="Voltar"
              onAction={onBack}
            />
          </CardContent>
        </Card>
      </div>
    );
  }

  const cleanBodyMd = stripSkillFrontmatter(skill.skill_md);
  const skillMdBytes = new TextEncoder().encode(skill.skill_md || "").byteLength;
  const skillMdLines = (skill.skill_md || "").split(/\r?\n/).length;

  const activeFileCached = activeAuxFile ? loadedFiles[activeAuxFile.path] : undefined;
  const activeFileText = activeAuxFile
    ? activeAuxFile.content_text ?? activeFileCached?.content ?? null
    : null;
  const activeFileIsBinary = activeAuxFile
    ? Boolean(activeAuxFile.is_binary || activeFileCached?.isBinary)
    : false;
  const rawCopyValue =
    docViewKind === "source"
      ? skill.skill_md
      : docViewKind === "file"
        ? activeFileText
        : null;

  const mcpCatalogEntries = (() => {
    const cleanOrigin = mcpOriginUrl.replace(/\/+$/, "");
    const activeCats = (skill.catalogs || []).filter((c) => c.is_active !== false);
    if (activeCats.length > 0) {
      return activeCats.map((cat) => ({
        key: cat.id,
        name: cat.name,
        isDefault: Boolean(cat.is_default),
        isPublic: cat.is_public !== false,
        url: cat.is_default ? `${cleanOrigin}/mcp` : `${cleanOrigin}/mcp/${cat.slug}`,
      }));
    }
    return [
      {
        key: "default",
        name: skill.is_public !== false ? "Catálogo público padrão" : "Workspace MCP",
        isDefault: true,
        isPublic: skill.is_public !== false,
        url: `${cleanOrigin}/mcp`,
      },
    ];
  })();

  const isPublicFlag = skill.is_public !== false;

  return (
    <article className="space-y-5" data-testid="skill-post-page">
      {/* Navegação superior */}
      <div>
        <button
          type="button"
          onClick={onBack}
          data-testid="skill-post-back-btn"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-muted-foreground hover:text-foreground transition-colors"
        >
          <IconArrowLeft size={14} />
          <span>Skills</span>
        </button>
      </div>

      {/* Cabeçalho estilo Post */}
      <header className="rounded-lg border border-border bg-card p-5 sm:p-6 space-y-4">
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <span className="inline-flex items-center gap-1 rounded-md border border-border bg-muted/40 px-2 py-0.5 font-medium text-foreground">
            {isPublicFlag ? <IconWorld size={13} /> : <IconLock size={13} />}
            <span>{isPublicFlag ? "Skill pública" : "Skill privada"}</span>
          </span>
          <span className="font-mono text-primary">@{skill.slug}</span>
          <span>·</span>
          <span className="font-mono">v{skill.version}</span>
        </div>

        <div className="space-y-1.5">
          <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-foreground">
            {skill.name}
          </h1>
          {skill.description && (
            <p className="text-sm text-muted-foreground leading-relaxed">{skill.description}</p>
          )}
        </div>

        {skill.tags && skill.tags.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {skill.tags.map((tag) =>
              onSelectTag ? (
                <button
                  key={tag}
                  type="button"
                  onClick={() => onSelectTag(tag)}
                  className="inline-flex items-center gap-1 rounded border border-border bg-muted/40 px-2 py-0.5 font-mono text-[11px] text-muted-foreground hover:border-primary/40 hover:text-foreground transition-colors"
                >
                  <IconHash size={11} />
                  <span>{tag}</span>
                </button>
              ) : (
                <span
                  key={tag}
                  className="inline-flex items-center gap-1 rounded border border-border bg-muted/40 px-2 py-0.5 font-mono text-[11px] text-muted-foreground"
                >
                  <IconHash size={11} />
                  <span>{tag}</span>
                </span>
              )
            )}
          </div>
        )}

        <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 border-t border-border/70 pt-3 text-xs text-muted-foreground">
          <span className="inline-flex items-center gap-1">
            <IconEye size={13} />
            <span>{skill.view_count} acesso(s)</span>
          </span>
          <span className="inline-flex items-center gap-1">
            <IconDownload size={13} />
            <span>{skill.download_count} download(s)</span>
          </span>
          <span className="inline-flex items-center gap-1">
            <IconFiles size={13} />
            <span>{1 + sortedFiles.length} arquivo(s)</span>
          </span>
          <span>Atualizada em {formatDatePtBr(skill.updated_at)}</span>
          <span className="font-mono text-[11px]">
            SHA-256: {skill.content_sha256.slice(0, 12)}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2 pt-1">
          <Button
            type="button"
            size="sm"
            onClick={onDownloadZip}
            data-testid="skill-post-download-btn"
            className="gap-1.5"
          >
            <IconDownload size={14} />
            <span>Baixar</span>
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() =>
              void copyText(shareUrl, () => {
                setCopiedLink(true);
                window.setTimeout(() => setCopiedLink(false), 1800);
              })
            }
            data-testid="skill-post-copy-link-btn"
            className="gap-1.5"
          >
            {copiedLink ? <IconCheck size={14} /> : <IconCopy size={14} />}
            <span>{copiedLink ? "Copiado" : "Copiar"}</span>
          </Button>
          {onEdit && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={onEdit}
              data-testid="skill-post-edit-btn"
              className="gap-1.5"
            >
              <IconEdit size={14} />
              <span>Editar</span>
            </Button>
          )}
        </div>
      </header>

      {/* Corpo: Artigo + Coluna lateral (Arquivos e Via MCP) */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[minmax(0,1fr)_310px] items-start">
        <div className="min-w-0 rounded-lg border border-border bg-card overflow-hidden">
          {/* Abas do documento */}
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-muted/30 px-3 py-2">
            <div className="flex flex-wrap items-center gap-1" role="tablist">
              <button
                type="button"
                role="tab"
                aria-selected={docViewKind === "render"}
                onClick={() => onSelectFileParam(null)}
                className={cn(
                  "rounded-md px-2.5 py-1 text-xs font-medium transition-colors",
                  docViewKind === "render"
                    ? "bg-card text-foreground shadow-2xs border border-border"
                    : "text-muted-foreground hover:text-foreground"
                )}
              >
                Skill
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={docViewKind === "source"}
                onClick={() => onSelectFileParam("SKILL.md")}
                className={cn(
                  "inline-flex items-center gap-1 rounded-md px-2.5 py-1 font-mono text-xs font-medium transition-colors",
                  docViewKind === "source"
                    ? "bg-card text-foreground shadow-2xs border border-border"
                    : "text-muted-foreground hover:text-foreground"
                )}
              >
                <IconCode size={13} />
                <span>SKILL.md</span>
              </button>
              {activeAuxFile && (
                <div className="inline-flex items-center rounded-md border border-border bg-card shadow-2xs">
                  <button
                    type="button"
                    role="tab"
                    aria-selected="true"
                    className="inline-flex items-center gap-1 px-2.5 py-1 font-mono text-xs font-medium text-foreground"
                  >
                    <IconFileCode size={13} />
                    <span className="max-w-[180px] truncate">{activeAuxFile.path}</span>
                  </button>
                  <button
                    type="button"
                    aria-label="Fechar arquivo"
                    onClick={() => onSelectFileParam(null)}
                    className="pr-1.5 text-muted-foreground hover:text-foreground"
                  >
                    <IconX size={12} />
                  </button>
                </div>
              )}
            </div>

            {rawCopyValue !== null && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() =>
                  void copyText(rawCopyValue, () => {
                    setCopiedDoc(true);
                    window.setTimeout(() => setCopiedDoc(false), 1800);
                  })
                }
                className="h-7 px-2 text-xs gap-1"
              >
                {copiedDoc ? <IconCheck size={13} /> : <IconCopy size={13} />}
                <span>{copiedDoc ? "Copiado" : "Copiar"}</span>
              </Button>
            )}
          </div>

          {/* Conteúdo ativo */}
          {docViewKind === "render" ? (
            <div className="p-5 sm:p-6">
              <MarkdownRenderer content={cleanBodyMd || skill.skill_md} size="base" />
            </div>
          ) : docViewKind === "source" ? (
            <div>
              <pre className="p-4 font-mono text-xs leading-relaxed text-foreground whitespace-pre-wrap break-words bg-muted/20">
                {skill.skill_md}
              </pre>
              <div className="flex items-center justify-between border-t border-border/70 px-4 py-2 font-mono text-[11px] text-muted-foreground">
                <span>SKILL.md</span>
                <span>
                  {skillMdLines} linha(s) · {formatBytes(skillMdBytes)}
                </span>
              </div>
            </div>
          ) : activeAuxFile ? (
            <div>
              {activeFileCached?.loading ? (
                <div className="p-6 text-center text-xs text-muted-foreground">
                  Carregando arquivo {activeAuxFile.path}...
                </div>
              ) : activeFileCached?.error ? (
                <div className="p-6 text-center text-xs text-destructive">
                  {activeFileCached.error}
                </div>
              ) : activeFileIsBinary ? (
                <div className="p-6 text-center space-y-2">
                  <p className="text-xs text-muted-foreground">
                    Arquivo binário ({formatBytes(activeAuxFile.size_bytes)}) — baixe o pacote .zip
                    para abrir localmente.
                  </p>
                  <Button type="button" size="sm" onClick={onDownloadZip} className="gap-1.5">
                    <IconDownload size={14} />
                    <span>Baixar</span>
                  </Button>
                </div>
              ) : (
                <>
                  <pre className="p-4 font-mono text-xs leading-relaxed text-foreground whitespace-pre-wrap break-words bg-muted/20">
                    {activeFileText ?? ""}
                  </pre>
                  <div className="flex items-center justify-between border-t border-border/70 px-4 py-2 font-mono text-[11px] text-muted-foreground">
                    <span>{activeAuxFile.path}</span>
                    <span>
                      {activeAuxFile.mime_type} · {formatBytes(activeAuxFile.size_bytes)}
                    </span>
                  </div>
                </>
              )}
            </div>
          ) : null}
        </div>

        {/* Barra lateral direita: Arquivos + Via MCP */}
        <aside className="space-y-4">
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-1.5 text-sm font-bold">
                <IconFiles size={15} />
                <span>Arquivos</span>
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-1.5">
              <button
                type="button"
                onClick={() => onSelectFileParam("SKILL.md")}
                className={cn(
                  "flex w-full items-center justify-between gap-2 rounded-md border px-2.5 py-1.5 text-left font-mono text-xs transition-colors",
                  docViewKind === "source"
                    ? "border-primary bg-primary/10 text-primary"
                    : "border-border bg-background text-foreground hover:bg-muted/50"
                )}
              >
                <span className="truncate">SKILL.md</span>
                <span className="text-[11px] text-muted-foreground shrink-0">
                  {formatBytes(skillMdBytes)}
                </span>
              </button>

              {sortedFiles.map((f) => {
                const isSelected = docViewKind === "file" && activeAuxFile?.path === f.path;
                return (
                  <button
                    key={f.id}
                    type="button"
                    onClick={() => onSelectFileParam(f.path)}
                    className={cn(
                      "flex w-full items-center justify-between gap-2 rounded-md border px-2.5 py-1.5 text-left font-mono text-xs transition-colors",
                      isSelected
                        ? "border-primary bg-primary/10 text-primary"
                        : "border-border bg-background text-foreground hover:bg-muted/50"
                    )}
                  >
                    <span className="truncate">{f.path}</span>
                    <span className="text-[11px] text-muted-foreground shrink-0">
                      {formatBytes(f.size_bytes)}
                    </span>
                  </button>
                );
              })}

              <p className="pt-1 text-[11px] text-muted-foreground">
                Clique em um arquivo para inspecionar o pacote .zip.
              </p>
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-1.5 text-sm font-bold">
                <IconPlugConnected size={15} />
                <span>Via MCP</span>
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="space-y-1.5">
                <div className="rounded-md border border-border bg-muted/40 px-2.5 py-1.5 font-mono text-[11px] text-foreground break-all">
                  get_skill(&quot;{skill.slug}&quot;)
                </div>
                <div className="rounded-md border border-border bg-muted/40 px-2.5 py-1.5 font-mono text-[11px] text-muted-foreground break-all">
                  skill://{skill.slug}/SKILL.md
                </div>
              </div>

              <div className="space-y-2">
                {mcpCatalogEntries.map((entry) => (
                  <div
                    key={entry.key}
                    className="rounded-md border border-border bg-background p-2.5 space-y-1.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-foreground truncate">
                        {entry.name}
                        {entry.isDefault ? " (padrão)" : ""}
                      </span>
                      {!entry.isPublic && (
                        <span className="inline-flex items-center gap-1 text-[11px] text-muted-foreground shrink-0">
                          <IconLock size={11} />
                          <span>X-API-Key</span>
                        </span>
                      )}
                    </div>
                    <div className="font-mono text-[11px] text-primary break-all">{entry.url}</div>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() =>
                        void copyText(entry.url, () => {
                          setCopiedMcpKey(entry.key);
                          window.setTimeout(() => setCopiedMcpKey(null), 1800);
                        })
                      }
                      className="h-7 px-2 text-xs gap-1"
                    >
                      {copiedMcpKey === entry.key ? (
                        <IconCheck size={12} />
                      ) : (
                        <IconCopy size={12} />
                      )}
                      <span>{copiedMcpKey === entry.key ? "Copiado" : "Copiar"}</span>
                    </Button>
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>
        </aside>
      </div>
    </article>
  );
};
