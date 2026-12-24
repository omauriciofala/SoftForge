import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconBook2,
  IconDownload,
  IconEdit,
  IconExternalLink,
  IconEye,
  IconLock,
  IconPin,
  IconPlugConnected,
  IconTrash,
  IconUpload,
  IconWorld,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { KpiCard, KpiGrid } from "@/components/ui/kpi-card";
import { ListingFilters, ListingHeader, PageHeader } from "@/components/ui/page-header";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { useRouter } from "@/core/router";
import { type BreadcrumbTrailItem, useBreadcrumbTrail } from "@/core/router/breadcrumb";
import { parseAppRouteSegments } from "@/features/registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { CatalogEditorPage, CatalogPostPage } from "./components/CatalogPages";
import { BlogEditorPage, BlogPostArticleView } from "./components/SkillBlogPages";
import { SkillEditorPage } from "./components/SkillEditorPage";
import { SkillImportPage } from "./components/SkillImportPage";
import { SkillPostView } from "./components/SkillPostArticle";
import type {
  BootstrapResponse,
  SkillArticleDetailItem,
  SkillArticleSummaryItem,
  SkillCatalogItem,
  SkillDetailItem,
  SkillSummaryItem,
} from "./components/skillsTypes";

export { FEATURE_META } from "./meta";

type VisibilityTab = "all" | "public" | "private";
type ArticleStatusTab = "all" | "published" | "draft";

export type SkillsAdminRoute =
  | { section: "acervo"; mode: "list" }
  | { section: "acervo"; mode: "create" }
  | { section: "acervo"; mode: "import" }
  | { section: "acervo"; mode: "view"; slug: string }
  | { section: "acervo"; mode: "edit"; slug: string }
  | { section: "catalogos"; mode: "list" }
  | { section: "catalogos"; mode: "create" }
  | { section: "catalogos"; mode: "view"; slug: string }
  | { section: "catalogos"; mode: "edit"; slug: string }
  | { section: "blog"; mode: "list" }
  | { section: "blog"; mode: "create" }
  | { section: "blog"; mode: "view"; slug: string }
  | { section: "blog"; mode: "edit"; slug: string };

export function parseSkillsAdminRoute(segments: string[]): SkillsAdminRoute {
  const parsed = parseAppRouteSegments(segments);
  const rest = parsed.restSegments;
  const first = (rest[0] || "").toLowerCase();

  if (first === "catalogos") {
    const second = rest[1] || "";
    const secondLower = second.toLowerCase();
    const thirdLower = (rest[2] || "").toLowerCase();
    if (!second) {
      return { section: "catalogos", mode: "list" };
    }
    if (secondLower === "novo" && !thirdLower) {
      return { section: "catalogos", mode: "create" };
    }
    if (thirdLower === "editar") {
      return { section: "catalogos", mode: "edit", slug: second };
    }
    return { section: "catalogos", mode: "view", slug: second };
  }

  if (first === "blog") {
    const second = rest[1] || "";
    const secondLower = second.toLowerCase();
    const thirdLower = (rest[2] || "").toLowerCase();
    if (!second) {
      return { section: "blog", mode: "list" };
    }
    if (secondLower === "novo" && !thirdLower) {
      return { section: "blog", mode: "create" };
    }
    if (thirdLower === "editar") {
      return { section: "blog", mode: "edit", slug: second };
    }
    return { section: "blog", mode: "view", slug: second };
  }

  const offset = first === "acervo" ? 1 : 0;
  const target = rest[offset] || "";
  const targetLower = target.toLowerCase();
  const actionLower = (rest[offset + 1] || "").toLowerCase();

  if (!target) {
    return { section: "acervo", mode: "list" };
  }
  if (targetLower === "nova" && !actionLower) {
    return { section: "acervo", mode: "create" };
  }
  if (targetLower === "importar" && !actionLower) {
    return { section: "acervo", mode: "import" };
  }
  if (actionLower === "editar") {
    return { section: "acervo", mode: "edit", slug: target };
  }
  return { section: "acervo", mode: "view", slug: target };
}

export function resolveSkillsHubOrigin(hostname: string): string {
  const clean = (hostname || "").trim().toLowerCase().split(":")[0];
  if (
    clean.startsWith("dev2-") ||
    clean.startsWith("dev2.") ||
    clean.startsWith("dev-") ||
    clean.startsWith("dev.") ||
    clean === "localhost" ||
    clean === "127.0.0.1"
  ) {
    return "https://dev2-skills.redepronta.com";
  }
  return "https://skills.redepronta.com";
}

function formatAdminDatePtBr(iso?: string | null): string {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleDateString("pt-BR", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
    });
  } catch {
    return iso;
  }
}

export const SkillsView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const { pathname, search, segments, navigate } = useRouter();
  const adminRoute = useMemo(() => parseSkillsAdminRoute(segments), [segments]);
  const selectedFileParam = useMemo(() => new URLSearchParams(search).get("file"), [search]);

  useEffect(() => {
    const rawParts = pathname.split("/").filter(Boolean);
    const lowerParts = rawParts.map((p) => p.toLowerCase());
    const skillsIdx = lowerParts.indexOf("skills");
    if (skillsIdx >= 0 && lowerParts[skillsIdx + 1] === "acervo") {
      const nextParts = [
        ...rawParts.slice(0, skillsIdx + 1),
        ...rawParts.slice(skillsIdx + 2),
      ];
      const nextPath = `/${nextParts.join("/")}`;
      navigate(`${nextPath}${search}`, { replace: true });
    }
  }, [pathname, search, navigate]);

  const [loading, setLoading] = useState(false);
  const [bootstrapLoaded, setBootstrapLoaded] = useState(false);
  const [skills, setSkills] = useState<SkillSummaryItem[]>([]);
  const [catalogs, setCatalogs] = useState<SkillCatalogItem[]>([]);
  const [articles, setArticles] = useState<SkillArticleSummaryItem[]>([]);
  const [kpis, setKpis] = useState({
    total_skills: 0,
    public_skills: 0,
    total_catalogs: 0,
    total_downloads: 0,
  });

  // Filtros das listagens
  const [visibilityTab, setVisibilityTab] = useState<VisibilityTab>("all");
  const [articleStatusTab, setArticleStatusTab] = useState<ArticleStatusTab>("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [catalogFilter, setCatalogFilter] = useState("ALL");

  // Detalhe da skill ativa em /ia/skills/<slug> e /ia/skills/<slug>/editar
  const [detailSkill, setDetailSkill] = useState<SkillDetailItem | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [detailNotFound, setDetailNotFound] = useState(false);

  // Detalhe do artigo ativo em /ia/skills/blog/<slug> e /ia/skills/blog/<slug>/editar
  const [detailArticle, setDetailArticle] = useState<SkillArticleDetailItem | null>(null);
  const [loadingArticleDetail, setLoadingArticleDetail] = useState(false);
  const [articleDetailNotFound, setArticleDetailNotFound] = useState(false);

  const loadBootstrap = useCallback(async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    try {
      const res = await AXIOS_INSTANCE.get<BootstrapResponse>(
        `/api/v1/workspaces/${activeWorkspace.id}/skills/bootstrap`
      );
      setSkills(res.data.skills || []);
      setCatalogs(res.data.catalogs || []);
      setArticles(res.data.articles || []);
      setKpis({
        total_skills: res.data.total_skills || 0,
        public_skills: res.data.public_skills || 0,
        total_catalogs: res.data.total_catalogs || 0,
        total_downloads: res.data.total_downloads || 0,
      });
    } catch (err) {
      console.error("Erro ao carregar Hub de Skills:", err);
    } finally {
      setLoading(false);
      setBootstrapLoaded(true);
    }
  }, [activeWorkspace]);

  useEffect(() => {
    void loadBootstrap();
  }, [loadBootstrap]);

  const activeSkillSlug =
    adminRoute.section === "acervo" && (adminRoute.mode === "view" || adminRoute.mode === "edit")
      ? adminRoute.slug
      : null;

  const matchedSummarySkill = useMemo(() => {
    if (!activeSkillSlug) return null;
    return skills.find((s) => s.slug.toLowerCase() === activeSkillSlug.toLowerCase()) || null;
  }, [activeSkillSlug, skills]);

  useEffect(() => {
    if (!activeSkillSlug || !activeWorkspace) {
      setDetailSkill(null);
      setDetailNotFound(false);
      setLoadingDetail(false);
      return;
    }

    const matched = skills.find((s) => s.slug.toLowerCase() === activeSkillSlug.toLowerCase());
    if (!matched) {
      if (bootstrapLoaded) {
        setDetailSkill(null);
        setDetailNotFound(true);
        setLoadingDetail(false);
      } else {
        setLoadingDetail(true);
      }
      return;
    }

    let cancelled = false;
    setLoadingDetail(true);
    setDetailNotFound(false);

    void AXIOS_INSTANCE.get<SkillDetailItem>(
      `/api/v1/workspaces/${activeWorkspace.id}/skills/${matched.id}`
    )
      .then((res) => {
        if (!cancelled) {
          setDetailSkill(res.data);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setDetailNotFound(true);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoadingDetail(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [activeSkillSlug, activeWorkspace, skills, bootstrapLoaded]);

  const activeArticleSlug =
    adminRoute.section === "blog" && (adminRoute.mode === "view" || adminRoute.mode === "edit")
      ? adminRoute.slug
      : null;

  const matchedSummaryArticle = useMemo(() => {
    if (!activeArticleSlug) return null;
    return articles.find((a) => a.slug.toLowerCase() === activeArticleSlug.toLowerCase()) || null;
  }, [activeArticleSlug, articles]);

  useEffect(() => {
    if (!activeArticleSlug || !activeWorkspace) {
      setDetailArticle(null);
      setArticleDetailNotFound(false);
      setLoadingArticleDetail(false);
      return;
    }

    const matched = articles.find((a) => a.slug.toLowerCase() === activeArticleSlug.toLowerCase());
    if (!matched) {
      if (bootstrapLoaded) {
        setDetailArticle(null);
        setArticleDetailNotFound(true);
        setLoadingArticleDetail(false);
      } else {
        setLoadingArticleDetail(true);
      }
      return;
    }

    let cancelled = false;
    setLoadingArticleDetail(true);
    setArticleDetailNotFound(false);

    void AXIOS_INSTANCE.get<SkillArticleDetailItem>(
      `/api/v1/workspaces/${activeWorkspace.id}/skills/articles/${matched.id}`
    )
      .then((res) => {
        if (!cancelled) {
          setDetailArticle(res.data);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setArticleDetailNotFound(true);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoadingArticleDetail(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [activeArticleSlug, activeWorkspace, articles, bootstrapLoaded]);

  const catalogOptions: SearchableOption[] = useMemo(
    () => [
      { value: "ALL", label: "Todos os catálogos" },
      ...catalogs.map((c) => ({
        value: c.id,
        label: c.name,
        subtitle: c.mcp_path,
      })),
    ],
    [catalogs]
  );

  const filteredSkills = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return skills.filter((s) => {
      if (visibilityTab === "public" && !s.is_public) return false;
      if (visibilityTab === "private" && s.is_public) return false;
      if (catalogFilter !== "ALL" && !s.catalogs.some((c) => c.id === catalogFilter)) {
        return false;
      }
      if (!q) return true;
      return (
        s.name.toLowerCase().includes(q) ||
        s.slug.toLowerCase().includes(q) ||
        s.description.toLowerCase().includes(q) ||
        s.tags.some((t) => t.toLowerCase().includes(q))
      );
    });
  }, [skills, visibilityTab, catalogFilter, searchQuery]);

  const filteredCatalogs = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return catalogs;
    return catalogs.filter(
      (c) =>
        c.name.toLowerCase().includes(q) ||
        c.slug.toLowerCase().includes(q) ||
        c.description.toLowerCase().includes(q)
    );
  }, [catalogs, searchQuery]);

  const filteredArticles = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return articles.filter((a) => {
      if (articleStatusTab === "published" && !a.is_published) return false;
      if (articleStatusTab === "draft" && a.is_published) return false;
      if (!q) return true;
      return (
        a.title.toLowerCase().includes(q) ||
        a.slug.toLowerCase().includes(q) ||
        a.summary.toLowerCase().includes(q) ||
        a.tags.some((t) => t.toLowerCase().includes(q))
      );
    });
  }, [articles, articleStatusTab, searchQuery]);

  const activeCatalogSlug =
    adminRoute.section === "catalogos" &&
    (adminRoute.mode === "view" || adminRoute.mode === "edit")
      ? adminRoute.slug
      : null;

  const matchedCatalog = useMemo(() => {
    if (!activeCatalogSlug) return null;
    return catalogs.find((c) => c.slug.toLowerCase() === activeCatalogSlug.toLowerCase()) || null;
  }, [activeCatalogSlug, catalogs]);

  const handleDeleteSkill = async (skill: SkillSummaryItem) => {
    if (!activeWorkspace || !window.confirm(`Excluir a skill "${skill.name}"?`)) return;
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/skills/${skill.id}`
      );
      await loadBootstrap();
    } catch (err) {
      console.error("Erro ao excluir skill:", err);
    }
  };

  const handleDownloadSkill = (skill: SkillSummaryItem) => {
    if (!activeWorkspace) return;
    window.open(
      `/api/v1/workspaces/${activeWorkspace.id}/skills/${skill.id}/download`,
      "_blank",
      "noopener,noreferrer"
    );
  };

  const handleDeleteCatalog = async (cat: SkillCatalogItem) => {
    if (!activeWorkspace || !window.confirm(`Excluir o catálogo "${cat.name}"?`)) return;
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/skills/catalogs/${cat.id}`
      );
      await loadBootstrap();
    } catch (err) {
      console.error("Erro ao excluir catálogo:", err);
    }
  };

  const handleDeleteArticle = async (article: SkillArticleSummaryItem) => {
    if (!activeWorkspace || !window.confirm(`Excluir o artigo "${article.title}"?`)) return;
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/skills/articles/${article.id}`
      );
      await loadBootstrap();
    } catch (err) {
      console.error("Erro ao excluir artigo:", err);
    }
  };

  const handleSkillSaved = async (savedSkill: SkillDetailItem) => {
    setDetailSkill(savedSkill);
    await loadBootstrap();
    navigate(`/ia/skills/${encodeURIComponent(savedSkill.slug)}`);
  };

  const handleSkillImported = async (importedSkill: SkillDetailItem) => {
    setDetailSkill(importedSkill);
    await loadBootstrap();
    navigate(`/ia/skills/${encodeURIComponent(importedSkill.slug)}`);
  };

  const handleCatalogSaved = async (savedCatalog: SkillCatalogItem) => {
    await loadBootstrap();
    navigate(`/ia/skills/catalogos/${encodeURIComponent(savedCatalog.slug)}`);
  };

  const handleArticleSaved = async (savedArticle: SkillArticleDetailItem) => {
    setDetailArticle(savedArticle);
    await loadBootstrap();
    navigate(`/ia/skills/blog/${encodeURIComponent(savedArticle.slug)}`);
  };

  const originUrl = resolveSkillsHubOrigin(
    typeof window !== "undefined" ? window.location.hostname : ""
  );

  const breadcrumbItems = useMemo<BreadcrumbTrailItem[]>(() => {
    if (adminRoute.section === "acervo") {
      if (adminRoute.mode === "create") return [{ label: "Nova Skill" }];
      if (adminRoute.mode === "import") return [{ label: "Importar" }];
      if (adminRoute.mode === "view") {
        return [{ label: detailSkill?.name || matchedSummarySkill?.name || adminRoute.slug }];
      }
      if (adminRoute.mode === "edit") {
        const skillTitle = detailSkill?.name || matchedSummarySkill?.name || adminRoute.slug;
        const skillSlug = detailSkill?.slug || matchedSummarySkill?.slug || adminRoute.slug;
        return [
          {
            label: skillTitle,
            href: `/ia/skills/${encodeURIComponent(skillSlug)}`,
          },
          { label: "Editar" },
        ];
      }
      return [];
    }

    if (adminRoute.section === "blog") {
      if (adminRoute.mode === "list") {
        return [{ label: "Blog" }];
      }
      if (adminRoute.mode === "create") {
        return [{ label: "Blog", href: "/ia/skills/blog" }, { label: "Novo Artigo" }];
      }
      if (adminRoute.mode === "view") {
        return [
          { label: "Blog", href: "/ia/skills/blog" },
          { label: detailArticle?.title || matchedSummaryArticle?.title || adminRoute.slug },
        ];
      }
      if (adminRoute.mode === "edit") {
        const artTitle = detailArticle?.title || matchedSummaryArticle?.title || adminRoute.slug;
        const artSlug = detailArticle?.slug || matchedSummaryArticle?.slug || adminRoute.slug;
        return [
          { label: "Blog", href: "/ia/skills/blog" },
          {
            label: artTitle,
            href: `/ia/skills/blog/${encodeURIComponent(artSlug)}`,
          },
          { label: "Editar" },
        ];
      }
      return [];
    }

    if (adminRoute.mode === "list") {
      return [{ label: "Catálogos" }];
    }
    if (adminRoute.mode === "create") {
      return [{ label: "Catálogos", href: "/ia/skills/catalogos" }, { label: "Novo Catálogo" }];
    }
    if (adminRoute.mode === "view") {
      return [
        { label: "Catálogos", href: "/ia/skills/catalogos" },
        { label: matchedCatalog?.name || adminRoute.slug },
      ];
    }
    if (adminRoute.mode === "edit") {
      const catTitle = matchedCatalog?.name || adminRoute.slug;
      const catSlug = matchedCatalog?.slug || adminRoute.slug;
      return [
        { label: "Catálogos", href: "/ia/skills/catalogos" },
        {
          label: catTitle,
          href: `/ia/skills/catalogos/${encodeURIComponent(catSlug)}`,
        },
        { label: "Editar" },
      ];
    }
    return [];
  }, [
    adminRoute,
    detailSkill,
    matchedSummarySkill,
    matchedCatalog,
    detailArticle,
    matchedSummaryArticle,
  ]);

  useBreadcrumbTrail(breadcrumbItems);

  if (!activeWorkspace) return null;

  if (adminRoute.section === "acervo" && adminRoute.mode !== "list") {
    return (
      <div>
        <PageHeader
          title="Skills"
          subtitle="Pacotes SKILL.md e catálogos MCP virtuais"
          hideSliceSettings
        />

        {adminRoute.mode === "create" ? (
          <SkillEditorPage
            workspaceId={activeWorkspace.id}
            mode="create"
            initialSkill={null}
            loading={false}
            notFound={false}
            catalogs={catalogs}
            onSaved={handleSkillSaved}
            onCancel={() => navigate("/ia/skills")}
            onGoImport={() => navigate("/ia/skills/importar")}
          />
        ) : adminRoute.mode === "import" ? (
          <SkillImportPage
            workspaceId={activeWorkspace.id}
            catalogs={catalogs}
            onImported={handleSkillImported}
            onCancel={() => navigate("/ia/skills")}
          />
        ) : adminRoute.mode === "edit" ? (
          <SkillEditorPage
            workspaceId={activeWorkspace.id}
            mode="edit"
            initialSkill={detailSkill}
            loading={loadingDetail}
            notFound={detailNotFound}
            catalogs={catalogs}
            onSaved={handleSkillSaved}
            onCancel={() =>
              navigate(`/ia/skills/${encodeURIComponent(adminRoute.slug)}`)
            }
            onViewPost={(slug) => navigate(`/ia/skills/${encodeURIComponent(slug)}`)}
            onGoImport={() => navigate("/ia/skills/importar")}
            onFilesChanged={loadBootstrap}
          />
        ) : (
          <SkillPostView
            skill={detailSkill}
            loading={loadingDetail}
            notFound={detailNotFound}
            mcpOriginUrl={originUrl}
            shareUrl={
              detailSkill?.is_public
                ? `${originUrl}/skills/${encodeURIComponent(detailSkill.slug)}`
                : typeof window !== "undefined"
                  ? window.location.href
                  : `/ia/skills/${encodeURIComponent(adminRoute.slug)}`
            }
            selectedFileParam={selectedFileParam}
            onSelectFileParam={(filePath) => {
              const nextParams = new URLSearchParams(search);
              if (filePath) nextParams.set("file", filePath);
              else nextParams.delete("file");
              const qs = nextParams.toString();
              navigate(
                `/ia/skills/${encodeURIComponent(adminRoute.slug)}${qs ? `?${qs}` : ""}`,
                { replace: true }
              );
            }}
            onBack={() => navigate("/ia/skills")}
            onDownloadZip={() => {
              if (detailSkill) handleDownloadSkill(detailSkill);
            }}
            onSelectTag={(tag) => {
              setSearchQuery(tag);
              navigate("/ia/skills");
            }}
            onEdit={() =>
              navigate(
                `/ia/skills/${encodeURIComponent(
                  detailSkill?.slug || adminRoute.slug
                )}/editar`
              )
            }
          />
        )}
      </div>
    );
  }

  if (adminRoute.section === "catalogos" && adminRoute.mode !== "list") {
    const loadingCatalog = !bootstrapLoaded && !matchedCatalog;
    const notFoundCatalog = bootstrapLoaded && !matchedCatalog;

    return (
      <div>
        <PageHeader
          title="Catálogos"
          subtitle="Endpoints MCP virtuais e chaves de acesso"
          hideSliceSettings
        />

        {adminRoute.mode === "create" ? (
          <CatalogEditorPage
            workspaceId={activeWorkspace.id}
            mode="create"
            initialCatalog={null}
            skills={skills}
            loading={false}
            notFound={false}
            onSaved={handleCatalogSaved}
            onCancel={() => navigate("/ia/skills/catalogos")}
          />
        ) : adminRoute.mode === "edit" ? (
          <CatalogEditorPage
            workspaceId={activeWorkspace.id}
            mode="edit"
            initialCatalog={matchedCatalog}
            skills={skills}
            loading={loadingCatalog}
            notFound={notFoundCatalog}
            onSaved={handleCatalogSaved}
            onCancel={() =>
              navigate(`/ia/skills/catalogos/${encodeURIComponent(adminRoute.slug)}`)
            }
          />
        ) : (
          <CatalogPostPage
            catalog={matchedCatalog}
            skills={skills}
            loading={loadingCatalog}
            notFound={notFoundCatalog}
            mcpOriginUrl={originUrl}
            onBack={() => navigate("/ia/skills/catalogos")}
            onEdit={() =>
              navigate(
                `/ia/skills/catalogos/${encodeURIComponent(
                  matchedCatalog?.slug || adminRoute.slug
                )}/editar`
              )
            }
            onSelectSkill={(slug) =>
              navigate(`/ia/skills/${encodeURIComponent(slug)}`)
            }
          />
        )}
      </div>
    );
  }

  if (adminRoute.section === "blog" && adminRoute.mode !== "list") {
    return (
      <div>
        <PageHeader
          title="Blog"
          subtitle="Artigos e documentação publicados na vitrine"
          hideSliceSettings
        />

        {adminRoute.mode === "create" ? (
          <BlogEditorPage
            workspaceId={activeWorkspace.id}
            mode="create"
            initialArticle={null}
            loading={false}
            notFound={false}
            onSaved={handleArticleSaved}
            onCancel={() => navigate("/ia/skills/blog")}
          />
        ) : adminRoute.mode === "edit" ? (
          <BlogEditorPage
            workspaceId={activeWorkspace.id}
            mode="edit"
            initialArticle={detailArticle}
            loading={loadingArticleDetail}
            notFound={articleDetailNotFound}
            onSaved={handleArticleSaved}
            onCancel={() =>
              navigate(`/ia/skills/blog/${encodeURIComponent(adminRoute.slug)}`)
            }
            onViewPost={(slug) => navigate(`/ia/skills/blog/${encodeURIComponent(slug)}`)}
          />
        ) : (
          <BlogPostArticleView
            article={detailArticle}
            loading={loadingArticleDetail}
            notFound={articleDetailNotFound}
            showStatus
            shareUrl={
              detailArticle?.is_published
                ? `${originUrl}/blog/${encodeURIComponent(detailArticle.slug)}`
                : typeof window !== "undefined"
                  ? window.location.href
                  : `/ia/skills/blog/${encodeURIComponent(adminRoute.slug)}`
            }
            onBack={() => navigate("/ia/skills/blog")}
            onSelectTag={(tag) => {
              setSearchQuery(tag);
              navigate("/ia/skills/blog");
            }}
            onEdit={() =>
              navigate(
                `/ia/skills/blog/${encodeURIComponent(
                  detailArticle?.slug || adminRoute.slug
                )}/editar`
              )
            }
          />
        )}
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {adminRoute.section === "acervo" ? (
        <>
          <ListingHeader
            title="Skills"
            subtitle="Pacotes SKILL.md e arquivos auxiliares para agentes"
            primaryActionLabel="Criar"
            onPrimaryAction={() => navigate("/ia/skills/nova")}
            actions={
              <>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => window.open(originUrl, "_blank", "noopener,noreferrer")}
                  className="gap-1.5 h-8 text-xs"
                >
                  <IconExternalLink size={14} />
                  <span>Vitrine</span>
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => navigate("/ia/skills/importar")}
                  className="gap-1.5 h-8 text-xs"
                >
                  <IconUpload size={14} />
                  <span>Importar</span>
                </Button>
              </>
            }
          />

          <KpiGrid cols={4}>
            <KpiCard
              label="Total"
              value={kpis.total_skills}
              icon={<IconBook2 size={18} />}
            />
            <KpiCard
              label="Públicas"
              value={kpis.public_skills}
              variant="info"
              icon={<IconWorld size={18} />}
            />
            <KpiCard
              label="Catálogos"
              value={kpis.total_catalogs}
              variant="success"
              icon={<IconPlugConnected size={18} />}
            />
            <KpiCard
              label="Downloads"
              value={kpis.total_downloads}
              icon={<IconDownload size={18} />}
            />
          </KpiGrid>

          <ListingFilters
            tableKey="skills-acervo"
            tabs={[
              { id: "all", label: "Todas", count: skills.length },
              {
                id: "public",
                label: "Públicas",
                count: skills.filter((s) => s.is_public).length,
              },
              {
                id: "private",
                label: "Privadas",
                count: skills.filter((s) => !s.is_public).length,
              },
            ]}
            activeTab={visibilityTab}
            onTabChange={(id) => setVisibilityTab(id as VisibilityTab)}
            searchValue={searchQuery}
            onSearchChange={setSearchQuery}
            searchPlaceholder="Buscar por nome, slug ou tag..."
            rightSlot={
              <div className="w-56">
                <SearchableSelect
                  options={catalogOptions}
                  value={catalogFilter}
                  onChange={(v) => setCatalogFilter(v || "ALL")}
                  placeholder="Filtrar catálogo..."
                />
              </div>
            }
          />

          <DataTableCard tableKey="skills-acervo">
            {loading && skills.length === 0 ? (
              <div className="py-12 text-center text-xs text-muted-foreground">
                Carregando skills...
              </div>
            ) : filteredSkills.length === 0 ? (
              <EmptyState
                title="Nenhuma skill encontrada"
                description="Crie sua primeira skill ou importe um pacote .zip no padrão agentskills.io."
                actionLabel="Criar"
                onAction={() => navigate("/ia/skills/nova")}
              />
            ) : (
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-border bg-muted/40 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                    <th className="py-2.5 px-3 w-12">Ações</th>
                    <th className="py-2.5 px-3">Skill</th>
                    <th className="py-2.5 px-3">Descrição</th>
                    <th className="py-2.5 px-3">Catálogos</th>
                    <th className="py-2.5 px-3">Acesso</th>
                    <th className="py-2.5 px-3">Versão</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/70">
                  {filteredSkills.map((skill) => (
                    <tr key={skill.id} className="hover:bg-muted/25 transition-colors">
                      <td className="py-2 px-3 align-middle">
                        <ActionMenu align="left">
                          <ActionMenuItem
                            icon={<IconEye size={14} />}
                            label="Visualizar"
                            onClick={() =>
                              navigate(`/ia/skills/${encodeURIComponent(skill.slug)}`)
                            }
                          />
                          <ActionMenuItem
                            icon={<IconEdit size={14} />}
                            label="Editar"
                            onClick={() =>
                              navigate(`/ia/skills/${encodeURIComponent(skill.slug)}/editar`)
                            }
                          />
                          <ActionMenuItem
                            icon={<IconDownload size={14} />}
                            label="Baixar"
                            onClick={() => handleDownloadSkill(skill)}
                          />
                          <ActionMenuSeparator />
                          <ActionMenuItem
                            icon={<IconTrash size={14} />}
                            label="Excluir"
                            variant="danger"
                            onClick={() => void handleDeleteSkill(skill)}
                          />
                        </ActionMenu>
                      </td>
                      <td className="py-2 px-3 align-middle">
                        <button
                          type="button"
                          onClick={() =>
                            navigate(`/ia/skills/${encodeURIComponent(skill.slug)}`)
                          }
                          className="text-left group"
                        >
                          <div className="text-xs font-semibold text-foreground group-hover:text-primary transition-colors">
                            {skill.name}
                          </div>
                          <div className="font-mono text-[11px] text-primary">{skill.slug}</div>
                        </button>
                      </td>
                      <td className="py-2 px-3 align-middle max-w-md">
                        <p className="text-xs text-muted-foreground truncate" title={skill.description}>
                          {skill.description}
                        </p>
                      </td>
                      <td className="py-2 px-3 align-middle">
                        <span className="text-xs text-foreground">
                          {skill.catalogs.length > 0
                            ? skill.catalogs.map((c) => c.slug).join(", ")
                            : "—"}
                        </span>
                      </td>
                      <td className="py-2 px-3 align-middle">
                        <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
                          {skill.is_public ? <IconWorld size={13} /> : <IconLock size={13} />}
                          <span>{skill.is_public ? "Pública" : "Privada"}</span>
                        </span>
                      </td>
                      <td className="py-2 px-3 align-middle font-mono text-xs text-foreground">
                        {skill.version}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </DataTableCard>
        </>
      ) : adminRoute.section === "blog" ? (
        <>
          <ListingHeader
            title="Blog"
            subtitle="Artigos e documentação publicados na vitrine"
            sliceId="skills_blog"
            sliceLabel="Blog"
            sliceSlug="ia/skills/blog"
            primaryActionLabel="Criar"
            onPrimaryAction={() => navigate("/ia/skills/blog/novo")}
            actions={
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => window.open(`${originUrl}/blog`, "_blank", "noopener,noreferrer")}
                className="gap-1.5 h-8 text-xs"
              >
                <IconExternalLink size={14} />
                <span>Vitrine</span>
              </Button>
            }
          />

          <ListingFilters
            tableKey="skills-blog"
            tabs={[
              { id: "all", label: "Todos", count: articles.length },
              {
                id: "published",
                label: "Publicados",
                count: articles.filter((a) => a.is_published).length,
              },
              {
                id: "draft",
                label: "Rascunhos",
                count: articles.filter((a) => !a.is_published).length,
              },
            ]}
            activeTab={articleStatusTab}
            onTabChange={(id) => setArticleStatusTab(id as ArticleStatusTab)}
            searchValue={searchQuery}
            onSearchChange={setSearchQuery}
            searchPlaceholder="Buscar artigo por título, slug ou tag..."
          />

          <DataTableCard tableKey="skills-blog">
            {loading && articles.length === 0 ? (
              <div className="py-12 text-center text-xs text-muted-foreground">
                Carregando artigos...
              </div>
            ) : filteredArticles.length === 0 ? (
              <EmptyState
                title="Nenhum artigo criado"
                description="Crie um artigo ou guia de documentação para publicar no Blog da vitrine."
                actionLabel="Criar"
                onAction={() => navigate("/ia/skills/blog/novo")}
              />
            ) : (
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-border bg-muted/40 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                    <th className="py-2.5 px-3 w-12">Ações</th>
                    <th className="py-2.5 px-3">Artigo</th>
                    <th className="py-2.5 px-3">Resumo</th>
                    <th className="py-2.5 px-3">Destaque</th>
                    <th className="py-2.5 px-3">Status</th>
                    <th className="py-2.5 px-3">Leituras</th>
                    <th className="py-2.5 px-3">Publicado</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/70">
                  {filteredArticles.map((art) => (
                    <tr key={art.id} className="hover:bg-muted/25 transition-colors">
                      <td className="py-2 px-3 align-middle">
                        <ActionMenu align="left">
                          <ActionMenuItem
                            icon={<IconEye size={14} />}
                            label="Visualizar"
                            onClick={() =>
                              navigate(`/ia/skills/blog/${encodeURIComponent(art.slug)}`)
                            }
                          />
                          <ActionMenuItem
                            icon={<IconEdit size={14} />}
                            label="Editar"
                            onClick={() =>
                              navigate(`/ia/skills/blog/${encodeURIComponent(art.slug)}/editar`)
                            }
                          />
                          <ActionMenuSeparator />
                          <ActionMenuItem
                            icon={<IconTrash size={14} />}
                            label="Excluir"
                            variant="danger"
                            onClick={() => void handleDeleteArticle(art)}
                          />
                        </ActionMenu>
                      </td>
                      <td className="py-2 px-3 align-middle">
                        <button
                          type="button"
                          onClick={() =>
                            navigate(`/ia/skills/blog/${encodeURIComponent(art.slug)}`)
                          }
                          className="text-left group"
                        >
                          <div className="text-xs font-semibold text-foreground group-hover:text-primary transition-colors">
                            {art.title}
                          </div>
                          <div className="font-mono text-[11px] text-primary">{art.slug}</div>
                        </button>
                      </td>
                      <td className="py-2 px-3 align-middle max-w-md">
                        <p className="text-xs text-muted-foreground truncate" title={art.summary}>
                          {art.summary || "—"}
                        </p>
                      </td>
                      <td className="py-2 px-3 align-middle">
                        <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
                          {art.is_featured ? (
                            <>
                              <IconPin size={13} className="text-primary" />
                              <span>Sim</span>
                            </>
                          ) : (
                            "—"
                          )}
                        </span>
                      </td>
                      <td className="py-2 px-3 align-middle">
                        <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
                          {art.is_published ? <IconWorld size={13} /> : <IconLock size={13} />}
                          <span>{art.is_published ? "Publicado" : "Rascunho"}</span>
                        </span>
                      </td>
                      <td className="py-2 px-3 align-middle font-mono text-xs text-foreground">
                        {art.view_count}
                      </td>
                      <td className="py-2 px-3 align-middle font-mono text-xs text-muted-foreground">
                        {formatAdminDatePtBr(art.published_at || art.updated_at)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </DataTableCard>
        </>
      ) : (
        <>
          <ListingHeader
            title="Catálogos"
            subtitle="Endpoints MCP virtuais isolados por tema ou equipe"
            sliceId="skills_catalogos"
            sliceLabel="Catálogos"
            sliceSlug="ia/skills/catalogos"
            primaryActionLabel="Criar"
            onPrimaryAction={() => navigate("/ia/skills/catalogos/novo")}
          />

          <ListingFilters
            tableKey="skills-catalogos"
            searchValue={searchQuery}
            onSearchChange={setSearchQuery}
            searchPlaceholder="Buscar catálogo..."
          />

          <DataTableCard tableKey="skills-catalogos">
            {filteredCatalogs.length === 0 ? (
              <EmptyState
                title="Nenhum catálogo MCP criado"
                description="Crie um catálogo para publicar um endpoint /mcp/<slug> com suas skills."
                actionLabel="Criar"
                onAction={() => navigate("/ia/skills/catalogos/novo")}
              />
            ) : (
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-border bg-muted/40 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                    <th className="py-2.5 px-3 w-12">Ações</th>
                    <th className="py-2.5 px-3">Catálogo</th>
                    <th className="py-2.5 px-3">Endpoint</th>
                    <th className="py-2.5 px-3">Skills</th>
                    <th className="py-2.5 px-3">Acesso</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/70">
                  {filteredCatalogs.map((cat) => (
                    <tr key={cat.id} className="hover:bg-muted/25 transition-colors">
                      <td className="py-2 px-3 align-middle">
                        <ActionMenu align="left">
                          <ActionMenuItem
                            icon={<IconPlugConnected size={14} />}
                            label="Conectar"
                            onClick={() =>
                              navigate(`/ia/skills/catalogos/${encodeURIComponent(cat.slug)}`)
                            }
                          />
                          <ActionMenuItem
                            icon={<IconEdit size={14} />}
                            label="Editar"
                            onClick={() =>
                              navigate(
                                `/ia/skills/catalogos/${encodeURIComponent(cat.slug)}/editar`
                              )
                            }
                          />
                          <ActionMenuSeparator />
                          <ActionMenuItem
                            icon={<IconTrash size={14} />}
                            label="Excluir"
                            variant="danger"
                            onClick={() => void handleDeleteCatalog(cat)}
                          />
                        </ActionMenu>
                      </td>
                      <td className="py-2 px-3 align-middle">
                        <button
                          type="button"
                          onClick={() =>
                            navigate(`/ia/skills/catalogos/${encodeURIComponent(cat.slug)}`)
                          }
                          className="text-left group"
                        >
                          <div className="text-xs font-semibold text-foreground group-hover:text-primary transition-colors">
                            {cat.name}
                          </div>
                          <div className="text-[11px] text-muted-foreground truncate max-w-sm">
                            {cat.description || "Sem descrição"}
                          </div>
                        </button>
                      </td>
                      <td className="py-2 px-3 align-middle font-mono text-xs text-primary">
                        {cat.mcp_path}
                      </td>
                      <td className="py-2 px-3 align-middle font-mono text-xs text-foreground">
                        {cat.skills_count}
                      </td>
                      <td className="py-2 px-3 align-middle">
                        <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
                          {cat.is_public ? <IconWorld size={13} /> : <IconLock size={13} />}
                          <span>{cat.is_public ? "Público" : "Privado"}</span>
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </DataTableCard>
        </>
      )}
    </div>
  );
};

export default SkillsView;
