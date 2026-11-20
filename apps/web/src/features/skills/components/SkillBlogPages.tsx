import React, { useEffect, useRef, useState } from "react";
import {
  IconCheck,
  IconCopy,
  IconEdit,
  IconEye,
  IconHash,
  IconLock,
  IconNews,
  IconPin,
  IconWorld,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { EmptyState } from "@/components/ui/data-table-card";
import { MarkdownRenderer } from "@/components/ui/markdown-renderer";
import { Switch } from "@/components/ui/switch";
import { cn } from "@/lib/utils";
import {
  extractApiError,
  type PublicBlogArticleDetail,
  type SkillArticleDetailItem,
} from "./skillsTypes";

export type BlogPostArticleData = PublicBlogArticleDetail | SkillArticleDetailItem;

export interface BlogPostArticleViewProps {
  article: BlogPostArticleData | null;
  loading: boolean;
  notFound: boolean;
  shareUrl: string;
  onBack: () => void;
  onSelectTag?: (tag: string) => void;
  onEdit?: () => void;
  showStatus?: boolean;
}

function formatBlogDatePtBr(iso?: string | null): string {
  if (!iso) return "";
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

export const BlogPostArticleView: React.FC<BlogPostArticleViewProps> = ({
  article,
  loading,
  notFound,
  shareUrl,
  onBack,
  onSelectTag,
  onEdit,
  showStatus = false,
}) => {
  const [copiedLink, setCopiedLink] = useState(false);

  useEffect(() => {
    setCopiedLink(false);
  }, [article?.slug]);

  const copyShareUrl = async () => {
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(shareUrl);
        setCopiedLink(true);
        window.setTimeout(() => setCopiedLink(false), 1800);
      }
    } catch {
      // ignora restrições de área de transferência em ambientes headless
    }
  };

  if (loading && !article) {
    return (
      <div className="mx-auto max-w-3xl space-y-5" data-testid="blog-post-loading">
        <div className="space-y-3 rounded-lg border border-border bg-card p-6">
          <div className="h-7 w-72 animate-pulse rounded bg-muted/50" />
          <div className="h-4 w-full max-w-xl animate-pulse rounded bg-muted/40" />
          <div className="h-4 w-48 animate-pulse rounded bg-muted/40" />
        </div>
        <div className="h-80 animate-pulse rounded-lg border border-border bg-card" />
      </div>
    );
  }

  if (notFound || !article) {
    return (
      <div className="mx-auto max-w-lg py-8" data-testid="blog-post-not-found">
        <Card>
          <CardContent className="pt-6">
            <EmptyState
              title="Artigo não encontrado"
              description="Ele pode não existir, estar em rascunho ou ter sido removido."
              icon={<IconNews size={24} />}
              actionLabel="Voltar"
              onAction={onBack}
            />
          </CardContent>
        </Card>
      </div>
    );
  }

  const isPublished = "is_published" in article ? article.is_published : true;
  const displayDate = formatBlogDatePtBr(article.published_at || article.updated_at);

  return (
    <article className="mx-auto max-w-3xl space-y-5" data-testid="blog-post-page">
      <header className="rounded-lg border border-border bg-card p-5 sm:p-6 space-y-4">
        {showStatus && (
          <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
            <span className="inline-flex items-center gap-1 rounded-md border border-border bg-muted/40 px-2 py-0.5 font-medium text-foreground">
              {isPublished ? <IconWorld size={13} /> : <IconLock size={13} />}
              <span>{isPublished ? "Publicado" : "Rascunho"}</span>
            </span>
            {article.is_featured && (
              <span className="inline-flex items-center gap-1 rounded-md border border-border bg-muted/40 px-2 py-0.5 font-medium text-foreground">
                <IconPin size={13} />
                <span>Destaque</span>
              </span>
            )}
            <span className="font-mono text-primary">@{article.slug}</span>
          </div>
        )}

        <div className="space-y-2">
          <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-foreground">
            {article.title}
          </h1>
          {article.summary && (
            <p className="text-sm text-muted-foreground leading-relaxed">{article.summary}</p>
          )}
        </div>

        {article.tags && article.tags.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {article.tags.map((tag) =>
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

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border/70 pt-3">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
            {displayDate && <span>{displayDate}</span>}
            <span className="inline-flex items-center gap-1">
              <IconEye size={13} />
              <span>{article.view_count} leitura(s)</span>
            </span>
          </div>

          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void copyShareUrl()}
              data-testid="blog-post-copy-link-btn"
              className="gap-1.5 h-8 text-xs"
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
                data-testid="blog-post-edit-btn"
                className="gap-1.5 h-8 text-xs"
              >
                <IconEdit size={14} />
                <span>Editar</span>
              </Button>
            )}
          </div>
        </div>
      </header>

      <div className="rounded-lg border border-border bg-card p-5 sm:p-6">
        <MarkdownRenderer content={article.content_md} size="base" />
      </div>
    </article>
  );
};

export type BlogEditorTab = "editor" | "preview";

export interface BlogEditorPageProps {
  workspaceId: string;
  mode: "create" | "edit";
  initialArticle: SkillArticleDetailItem | null;
  loading: boolean;
  notFound: boolean;
  onSaved: (saved: SkillArticleDetailItem) => Promise<void>;
  onCancel: () => void;
  onViewPost?: (slug: string) => void;
}

const DEFAULT_ARTICLE_TEMPLATE = `# Título do Guia

Explique o objetivo do guia em um parágrafo direto.

## Pré-requisitos

- Antigravity CLI (\`agy\`) instalado

## Passo a passo

\`\`\`bash
agy --help
\`\`\`
`;

export const BlogEditorPage: React.FC<BlogEditorPageProps> = ({
  workspaceId,
  mode,
  initialArticle,
  loading,
  notFound,
  onSaved,
  onCancel,
  onViewPost,
}) => {
  const [activeTab, setActiveTab] = useState<BlogEditorTab>("editor");
  const [formTitle, setFormTitle] = useState("");
  const [formSlug, setFormSlug] = useState("");
  const [formSummary, setFormSummary] = useState("");
  const [formTags, setFormTags] = useState("");
  const [formContentMd, setFormContentMd] = useState(DEFAULT_ARTICLE_TEMPLATE);
  const [formIsPublished, setFormIsPublished] = useState(true);
  const [formIsFeatured, setFormIsFeatured] = useState(false);
  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const syncedKeyRef = useRef<string | null>(null);

  useEffect(() => {
    if (mode === "create") {
      if (syncedKeyRef.current !== "__create__") {
        syncedKeyRef.current = "__create__";
        setActiveTab("editor");
        setFormTitle("");
        setFormSlug("");
        setFormSummary("");
        setFormTags("");
        setFormContentMd(DEFAULT_ARTICLE_TEMPLATE);
        setFormIsPublished(true);
        setFormIsFeatured(false);
        setErrorMsg(null);
      }
      return;
    }

    if (initialArticle && syncedKeyRef.current !== initialArticle.id) {
      syncedKeyRef.current = initialArticle.id;
      setActiveTab("editor");
      setFormTitle(initialArticle.title);
      setFormSlug(initialArticle.slug);
      setFormSummary(initialArticle.summary);
      setFormTags((initialArticle.tags || []).join(", "));
      setFormContentMd(initialArticle.content_md);
      setFormIsPublished(initialArticle.is_published);
      setFormIsFeatured(initialArticle.is_featured);
      setErrorMsg(null);
    }
  }, [mode, initialArticle]);

  if (mode === "edit" && loading && !initialArticle) {
    return (
      <div className="space-y-4" data-testid="blog-editor-loading">
        <div className="h-96 animate-pulse rounded-lg border border-border bg-card" />
      </div>
    );
  }

  if (mode === "edit" && (notFound || !initialArticle)) {
    return (
      <div className="mx-auto max-w-lg py-8" data-testid="blog-editor-not-found">
        <Card>
          <CardContent className="pt-6">
            <EmptyState
              title="Artigo não encontrado"
              description="Ele pode ter sido excluído ou pertencer a outro workspace."
              icon={<IconNews size={24} />}
              actionLabel="Voltar"
              onAction={onCancel}
            />
          </CardContent>
        </Card>
      </div>
    );
  }

  const articleId = mode === "edit" ? initialArticle?.id ?? null : null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setErrorMsg(null);
    const parsedTags = formTags
      .split(",")
      .map((t) => t.trim())
      .filter(Boolean);

    try {
      const payload = {
        slug: formSlug.trim() || undefined,
        title: formTitle.trim(),
        summary: formSummary.trim(),
        content_md: formContentMd,
        tags: parsedTags,
        is_published: formIsPublished,
        is_featured: formIsFeatured,
      };
      const res = articleId
        ? await AXIOS_INSTANCE.put<SkillArticleDetailItem>(
            `/api/v1/workspaces/${workspaceId}/skills/articles/${articleId}`,
            payload
          )
        : await AXIOS_INSTANCE.post<SkillArticleDetailItem>(
            `/api/v1/workspaces/${workspaceId}/skills/articles`,
            payload
          );
      syncedKeyRef.current = res.data.id;
      await onSaved(res.data);
    } catch (err: unknown) {
      setErrorMsg(extractApiError(err, "Não foi possível salvar o artigo."));
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="space-y-4" data-testid="blog-editor-page">
      <form id="blog-editor-form" onSubmit={(e) => void handleSubmit(e)}>
        <Card>
          <CardHeader className="border-b border-border pb-4">
            <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
              <div className="min-w-0">
                <CardTitle className="text-lg sm:text-xl font-bold tracking-tight truncate">
                  {mode === "edit" && initialArticle
                    ? `Editar: ${initialArticle.title}`
                    : "Novo Artigo"}
                </CardTitle>
                <CardDescription className="text-xs">
                  Redija guias e tutoriais em Markdown para o Blog da vitrine.
                </CardDescription>
              </div>
              <div className="flex flex-wrap items-center gap-2 shrink-0">
                {mode === "edit" && initialArticle && onViewPost && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => onViewPost(initialArticle.slug)}
                    className="h-8 text-xs gap-1.5"
                  >
                    <IconEye size={14} />
                    <span>Visualizar</span>
                  </Button>
                )}
                <div className="flex items-center gap-2 rounded-md border border-border bg-muted/30 px-3 py-1.5 text-xs text-muted-foreground">
                  <span>Destaque</span>
                  <Switch checked={formIsFeatured} onCheckedChange={setFormIsFeatured} />
                </div>
                <div className="flex items-center gap-2 rounded-md border border-border bg-muted/30 px-3 py-1.5 text-xs text-muted-foreground">
                  <span>Publicado</span>
                  <Switch checked={formIsPublished} onCheckedChange={setFormIsPublished} />
                </div>
              </div>
            </div>

            <div className="pt-3">
              <div
                role="tablist"
                className="inline-flex flex-wrap items-center gap-1 rounded-md bg-muted/60 p-0.5 border border-border/60"
              >
                {(
                  [
                    { id: "editor", label: "Editor" },
                    { id: "preview", label: "Preview" },
                  ] as Array<{ id: BlogEditorTab; label: string }>
                ).map((tab) => (
                  <button
                    key={tab.id}
                    type="button"
                    role="tab"
                    aria-selected={activeTab === tab.id}
                    onClick={() => setActiveTab(tab.id)}
                    className={cn(
                      "rounded px-3 py-1 text-xs font-medium transition-colors",
                      activeTab === tab.id
                        ? "bg-background text-primary shadow-2xs border border-border"
                        : "text-muted-foreground hover:text-foreground"
                    )}
                  >
                    {tab.label}
                  </button>
                ))}
              </div>
            </div>
          </CardHeader>

          <CardContent className="pt-5 space-y-4">
            {errorMsg && (
              <div
                role="alert"
                className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
              >
                {errorMsg}
              </div>
            )}

            {activeTab === "editor" ? (
              <div className="space-y-4">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div className="space-y-1">
                    <label
                      htmlFor="blog-title-input"
                      className="text-xs font-normal text-muted-foreground"
                    >
                      Título *
                    </label>
                    <ClearableInput
                      id="blog-title-input"
                      value={formTitle}
                      onChange={(e) => setFormTitle(e.target.value)}
                      onClear={() => setFormTitle("")}
                      placeholder="Ex: Como configurar MCP no Antigravity CLI"
                      required
                    />
                  </div>
                  <div className="space-y-1">
                    <label
                      htmlFor="blog-slug-input"
                      className="text-xs font-normal text-muted-foreground"
                    >
                      Slug
                    </label>
                    <ClearableInput
                      id="blog-slug-input"
                      value={formSlug}
                      onChange={(e) => setFormSlug(e.target.value)}
                      onClear={() => setFormSlug("")}
                      placeholder="como-configurar-mcp-antigravity-cli"
                      className="font-mono"
                    />
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div className="space-y-1">
                    <label
                      htmlFor="blog-summary-input"
                      className="text-xs font-normal text-muted-foreground"
                    >
                      Resumo
                    </label>
                    <ClearableInput
                      id="blog-summary-input"
                      value={formSummary}
                      onChange={(e) => setFormSummary(e.target.value)}
                      onClear={() => setFormSummary("")}
                      placeholder="Descrição curta exibida nos cards da vitrine..."
                    />
                  </div>
                  <div className="space-y-1">
                    <label
                      htmlFor="blog-tags-input"
                      className="text-xs font-normal text-muted-foreground"
                    >
                      Tags (separadas por vírgula)
                    </label>
                    <ClearableInput
                      id="blog-tags-input"
                      value={formTags}
                      onChange={(e) => setFormTags(e.target.value)}
                      onClear={() => setFormTags("")}
                      placeholder="antigravity-cli, mcp, configuracao"
                    />
                  </div>
                </div>

                <div className="space-y-1">
                  <label
                    htmlFor="blog-content-input"
                    className="text-xs font-normal text-muted-foreground"
                  >
                    Conteúdo Markdown *
                  </label>
                  <textarea
                    id="blog-content-input"
                    value={formContentMd}
                    onChange={(e) => setFormContentMd(e.target.value)}
                    rows={18}
                    required
                    className="w-full rounded-md border border-input bg-background px-3 py-2 font-mono text-xs text-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
                  />
                </div>
              </div>
            ) : (
              <div className="mx-auto max-w-3xl rounded-lg border border-border bg-background p-5">
                <MarkdownRenderer content={formContentMd} size="base" />
              </div>
            )}
          </CardContent>

          <div className="border-t border-border bg-muted/20 px-5 py-3 flex flex-wrap items-center justify-between gap-3 rounded-b-lg">
            <span className="text-xs text-muted-foreground">Publicado na rota /blog/&lt;slug&gt;</span>
            <div className="flex items-center gap-2">
              <Button type="button" variant="outline" size="sm" onClick={onCancel}>
                Cancelar
              </Button>
              <Button
                type="submit"
                size="sm"
                disabled={saving || !formTitle.trim() || !formContentMd.trim()}
              >
                {saving ? "Salvando..." : "Salvar"}
              </Button>
            </div>
          </div>
        </Card>
      </form>
    </section>
  );
};
