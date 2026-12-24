import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconBook2,
  IconCheck,
  IconChevronRight,
  IconCopy,
  IconDownload,
  IconNews,
  IconPlugConnected,
  IconSearch,
  IconSparkles,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { useRouter } from "@/core/router";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { EmptyState } from "@/components/ui/data-table-card";
import { cn } from "@/lib/utils";
import { BlogPostArticleView } from "./components/SkillBlogPages";
import { SkillPostView, type SkillPostData } from "./components/SkillPostArticle";
import type {
  PublicBlogArticleDetail,
  PublicBlogArticleItem,
  PublicBlogListResponse,
} from "./components/skillsTypes";

export function isPublicSkillsHost(hostname: string): boolean {
  const clean = (hostname || "").trim().toLowerCase().split(":")[0];
  return (
    clean.startsWith("skills.") ||
    clean.startsWith("dev2-skills.") ||
    clean.startsWith("dev-skills.")
  );
}

export type PublicHubRoute =
  | { basePrefix: string; view: "home" }
  | { basePrefix: string; view: "skill"; skillSlug: string }
  | { basePrefix: string; view: "blog-list" }
  | { basePrefix: string; view: "blog-post"; articleSlug: string };

export function parsePublicHubRoute(segments: string[]): PublicHubRoute {
  const first = (segments[0] || "").toLowerCase();
  if (first === "catalogo-skills") {
    const second = segments[1] || "";
    const secondLower = second.toLowerCase();
    if (!second) return { basePrefix: "/catalogo-skills", view: "home" };
    if (secondLower === "blog") {
      if (segments[2]) {
        return { basePrefix: "/catalogo-skills", view: "blog-post", articleSlug: segments[2] };
      }
      return { basePrefix: "/catalogo-skills", view: "blog-list" };
    }
    if (secondLower === "skills") {
      return segments[2]
        ? { basePrefix: "/catalogo-skills", view: "skill", skillSlug: segments[2] }
        : { basePrefix: "/catalogo-skills", view: "home" };
    }
    return { basePrefix: "/catalogo-skills", view: "skill", skillSlug: second };
  }

  if (first === "blog") {
    if (segments[1]) {
      return { basePrefix: "", view: "blog-post", articleSlug: segments[1] };
    }
    return { basePrefix: "", view: "blog-list" };
  }

  if (first === "skills" && segments[1]) {
    return { basePrefix: "", view: "skill", skillSlug: segments[1] };
  }
  return { basePrefix: "", view: "home" };
}

export function parsePublicSkillSlug(segments: string[]): {
  basePrefix: string;
  skillSlug: string | null;
} {
  const route = parsePublicHubRoute(segments);
  return {
    basePrefix: route.basePrefix,
    skillSlug: route.view === "skill" ? route.skillSlug : null,
  };
}

interface PublicCatalogSummary {
  id: string;
  slug: string;
  name: string;
  description: string;
  instructions: string;
  is_default: boolean;
  skills_count: number;
  mcp_path: string;
}

interface PublicSkillItem {
  id: string;
  slug: string;
  name: string;
  description: string;
  tags: string[];
  version: string;
  content_sha256: string;
  view_count: number;
  download_count: number;
  files_count: number;
  updated_at: string;
}

interface PublicCatalogResponse {
  title: string;
  mode: string;
  total: number;
  default_catalog_slug?: string | null;
  tags: string[];
  catalogs: PublicCatalogSummary[];
  items: PublicSkillItem[];
  featured_articles?: PublicBlogArticleItem[];
}

type ConnectClientTab = "claude" | "antigravity" | "codex" | "opencode";

function buildAgentConnectSnippet(
  client: ConnectClientTab,
  origin: string,
  catalogSlug?: string | null
): string {
  const cleanOrigin = origin.replace(/\/+$/, "");
  const path = catalogSlug && catalogSlug !== "public" ? `/mcp/${catalogSlug}` : "/mcp";
  const key = catalogSlug && catalogSlug !== "public" ? `skills-${catalogSlug}` : "skills-hub";
  const endpoint = `${cleanOrigin}${path}`;

  if (client === "claude") {
    return `claude mcp add --transport http ${key} ${endpoint}`;
  }
  if (client === "codex") {
    return `[mcp_servers.${key}]\nurl = "${endpoint}"`;
  }
  if (client === "opencode") {
    return `opencode mcp add --global --url ${endpoint} ${key}`;
  }
  return JSON.stringify(
    {
      mcpServers: {
        [key]: {
          serverUrl: endpoint,
        },
      },
    },
    null,
    2
  );
}

function formatPublicDate(iso?: string | null): string {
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

export const PublicSkillsHubPage: React.FC = () => {
  const { search, hash, segments, navigate } = useRouter();
  const route = useMemo(() => parsePublicHubRoute(segments), [segments]);
  const basePrefix = route.basePrefix;
  const skillSlug = route.view === "skill" ? route.skillSlug : null;
  const articleSlug = route.view === "blog-post" ? route.articleSlug : null;

  const urlParams = useMemo(() => new URLSearchParams(search), [search]);
  const selectedFileParam = urlParams.get("file");
  const urlTagParam = urlParams.get("tag") || "";
  const legacySkillQuery = urlParams.get("skill");

  // Estado da Home (Catálogo de Skills)
  const [searchText, setSearchText] = useState("");
  const [selectedCatalogSlug, setSelectedCatalogSlug] = useState<string>("");
  const [selectedTag, setSelectedTag] = useState<string>(urlTagParam);
  const [loading, setLoading] = useState(true);
  const [data, setData] = useState<PublicCatalogResponse | null>(null);

  // Estado da página dedicada estilo post (/skills/<slug>)
  const [activeSkill, setActiveSkill] = useState<SkillPostData | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [notFoundDetail, setNotFoundDetail] = useState(false);

  // Estado do Blog (/blog e /blog/<slug>)
  const [blogSearchText, setBlogSearchText] = useState("");
  const [selectedBlogTag, setSelectedBlogTag] = useState<string>(urlTagParam);
  const [blogLoading, setBlogLoading] = useState(false);
  const [blogData, setBlogData] = useState<PublicBlogListResponse | null>(null);
  const [activeArticle, setActiveArticle] = useState<PublicBlogArticleDetail | null>(null);
  const [loadingArticle, setLoadingArticle] = useState(false);
  const [notFoundArticle, setNotFoundArticle] = useState(false);

  // Estado da seção inline #conectar
  const [connectTab, setConnectTab] = useState<ConnectClientTab>("claude");
  const [copiedConnect, setCopiedConnect] = useState(false);

  const originUrl =
    typeof window !== "undefined" ? window.location.origin : "https://skills.redepronta.com";

  // Mantém ?tag= sincronizado com o filtro ativo na Home ou no Blog
  useEffect(() => {
    if (route.view === "home" && urlTagParam !== selectedTag) {
      setSelectedTag(urlTagParam);
    }
    if (route.view === "blog-list" && urlTagParam !== selectedBlogTag) {
      setSelectedBlogTag(urlTagParam);
    }
  }, [route.view, urlTagParam, selectedTag, selectedBlogTag]);

  // Redireciona URL legada ?skill=<slug> para a rota estilo post /skills/<slug>
  useEffect(() => {
    if (route.view === "home" && legacySkillQuery) {
      navigate(`${basePrefix}/skills/${encodeURIComponent(legacySkillQuery)}`, { replace: true });
    }
  }, [route.view, legacySkillQuery, basePrefix, navigate]);

  const fetchCatalog = useCallback(async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (searchText.trim()) params.set("q", searchText.trim());
      if (selectedCatalogSlug) params.set("catalog", selectedCatalogSlug);
      if (selectedTag) params.set("tag", selectedTag);
      const res = await AXIOS_INSTANCE.get<PublicCatalogResponse>(
        `/api/v1/skills/public/catalog?${params.toString()}`
      );
      setData(res.data);
    } catch (err) {
      console.error("Erro ao carregar vitrine pública de skills:", err);
    } finally {
      setLoading(false);
    }
  }, [searchText, selectedCatalogSlug, selectedTag]);

  useEffect(() => {
    if (route.view !== "home") return;
    const timer = window.setTimeout(() => {
      void fetchCatalog();
    }, 150);
    return () => window.clearTimeout(timer);
  }, [route.view, fetchCatalog]);

  const fetchBlogArticles = useCallback(async () => {
    setBlogLoading(true);
    try {
      const params = new URLSearchParams();
      if (blogSearchText.trim()) params.set("q", blogSearchText.trim());
      if (selectedBlogTag) params.set("tag", selectedBlogTag);
      const res = await AXIOS_INSTANCE.get<PublicBlogListResponse>(
        `/api/v1/skills/public/articles?${params.toString()}`
      );
      setBlogData(res.data);
    } catch (err) {
      console.error("Erro ao carregar artigos do blog de skills:", err);
    } finally {
      setBlogLoading(false);
    }
  }, [blogSearchText, selectedBlogTag]);

  useEffect(() => {
    if (route.view !== "blog-list") return;
    const timer = window.setTimeout(() => {
      void fetchBlogArticles();
    }, 150);
    return () => window.clearTimeout(timer);
  }, [route.view, fetchBlogArticles]);

  // Atualiza título da página nas rotas de listagem
  useEffect(() => {
    if (typeof document === "undefined") return;
    if (route.view === "home") {
      document.title = "Skills Hub — SoftForge";
    } else if (route.view === "blog-list") {
      document.title = "Blog — Skills Hub";
    }
  }, [route.view]);

  // Carrega detalhe da skill quando em rota /skills/<slug>
  useEffect(() => {
    if (!skillSlug) {
      setActiveSkill(null);
      setNotFoundDetail(false);
      return;
    }

    let cancelled = false;
    setLoadingDetail(true);
    setNotFoundDetail(false);
    setActiveSkill(null);
    if (typeof window !== "undefined") {
      window.scrollTo({ top: 0 });
    }

    void AXIOS_INSTANCE.get<SkillPostData>(
      `/api/v1/skills/public/skills/${encodeURIComponent(skillSlug)}`
    )
      .then((res) => {
        if (cancelled) return;
        const cleanSkill: SkillPostData = {
          ...res.data,
          is_public: true,
          catalogs: (res.data.catalogs || []).filter((c) => c.is_public !== false),
        };
        setActiveSkill(cleanSkill);
        if (typeof document !== "undefined") {
          document.title = `${cleanSkill.name} — Skills Hub`;
        }
      })
      .catch(() => {
        if (cancelled) return;
        setNotFoundDetail(true);
      })
      .finally(() => {
        if (!cancelled) setLoadingDetail(false);
      });

    return () => {
      cancelled = true;
    };
  }, [skillSlug]);

  // Carrega detalhe do artigo quando em rota /blog/<slug>
  useEffect(() => {
    if (!articleSlug) {
      setActiveArticle(null);
      setNotFoundArticle(false);
      return;
    }

    let cancelled = false;
    setLoadingArticle(true);
    setNotFoundArticle(false);
    setActiveArticle(null);
    if (typeof window !== "undefined") {
      window.scrollTo({ top: 0 });
    }

    void AXIOS_INSTANCE.get<PublicBlogArticleDetail>(
      `/api/v1/skills/public/articles/${encodeURIComponent(articleSlug)}`
    )
      .then((res) => {
        if (cancelled) return;
        setActiveArticle(res.data);
        if (typeof document !== "undefined") {
          document.title = `${res.data.title} — Blog — Skills Hub`;
        }
      })
      .catch(() => {
        if (cancelled) return;
        setNotFoundArticle(true);
      })
      .finally(() => {
        if (!cancelled) setLoadingArticle(false);
      });

    return () => {
      cancelled = true;
    };
  }, [articleSlug]);

  // Rola até #conectar quando a âncora estiver presente na home
  useEffect(() => {
    if (route.view !== "home" || hash !== "#conectar" || typeof document === "undefined") return;
    const timer = window.setTimeout(() => {
      document.getElementById("conectar")?.scrollIntoView({ behavior: "smooth" });
    }, 120);
    return () => window.clearTimeout(timer);
  }, [route.view, hash]);

  const loadAuxFileContent = useCallback(async (slug: string, path: string) => {
    const res = await AXIOS_INSTANCE.get<{
      path: string;
      content_text?: string | null;
      is_binary: boolean;
    }>(`/api/v1/skills/public/skills/${encodeURIComponent(slug)}/file`, {
      params: { path },
    });
    return {
      content: res.data.content_text || "",
      isBinary: res.data.is_binary,
    };
  }, []);

  const activeCatalogMeta = useMemo(() => {
    if (!data?.catalogs?.length) return null;
    if (selectedCatalogSlug) {
      return data.catalogs.find((c) => c.slug === selectedCatalogSlug) || null;
    }
    return data.catalogs.find((c) => c.is_default) || data.catalogs[0] || null;
  }, [data, selectedCatalogSlug]);

  const connectEndpointPath = useMemo(() => {
    if (!activeCatalogMeta) return "/mcp";
    if (activeCatalogMeta.is_default || activeCatalogMeta.slug === "public") return "/mcp";
    return activeCatalogMeta.mcp_path || `/mcp/${activeCatalogMeta.slug}`;
  }, [activeCatalogMeta]);

  const connectSnippet = useMemo(
    () =>
      buildAgentConnectSnippet(
        connectTab,
        originUrl,
        activeCatalogMeta?.is_default ? null : activeCatalogMeta?.slug || null
      ),
    [connectTab, originUrl, activeCatalogMeta]
  );

  const handleCopyConnect = async () => {
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(connectSnippet);
        setCopiedConnect(true);
        window.setTimeout(() => setCopiedConnect(false), 1800);
      }
    } catch {
      // ignora restrições em headless
    }
  };

  const handleOpenSkillPost = (slug: string) => {
    navigate(`${basePrefix}/skills/${encodeURIComponent(slug)}`);
  };

  const handleOpenBlogPost = (slug: string) => {
    navigate(`${basePrefix}/blog/${encodeURIComponent(slug)}`);
  };

  const handleGoConnectSection = () => {
    if (route.view !== "home") {
      navigate(`${basePrefix || "/"}#conectar`);
      return;
    }
    if (typeof document !== "undefined") {
      document.getElementById("conectar")?.scrollIntoView({ behavior: "smooth" });
    }
  };

  const handleSelectTagFilter = (tag: string) => {
    const nextTag = selectedTag === tag ? "" : tag;
    setSelectedTag(nextTag);
    const qs = nextTag ? `?tag=${encodeURIComponent(nextTag)}` : "";
    navigate(`${basePrefix || "/"}${qs}`, { replace: true });
  };

  const handleSelectBlogTagFilter = (tag: string) => {
    const nextTag = selectedBlogTag === tag ? "" : tag;
    setSelectedBlogTag(nextTag);
    const qs = nextTag ? `?tag=${encodeURIComponent(nextTag)}` : "";
    navigate(`${basePrefix}/blog${qs}`, { replace: true });
  };

  const renderSpaLink = (
    href: string,
    label: string,
    className: string,
    children?: React.ReactNode
  ) => (
    <a
      href={href}
      onClick={(e) => {
        if (!e.metaKey && !e.ctrlKey && !e.shiftKey && e.button === 0) {
          e.preventDefault();
          navigate(href);
        }
      }}
      className={className}
    >
      {children || label}
    </a>
  );

  const featuredArticles = data?.featured_articles || [];
  const isSkillsTabActive = route.view === "home" || route.view === "skill";
  const isBlogTabActive = route.view === "blog-list" || route.view === "blog-post";

  return (
    <div className="min-h-screen bg-background text-foreground">
      {/* Cabeçalho público enxuto */}
      <header className="sticky top-0 z-20 border-b border-border bg-card/95 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 py-3 sm:px-6">
          {route.view === "home" ? (
            <button
              type="button"
              onClick={() => navigate(basePrefix || "/")}
              className="flex items-center gap-2.5 min-w-0 text-left"
            >
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground">
                <IconSparkles size={17} />
              </div>
              <div className="min-w-0">
                <span className="block text-sm sm:text-base font-bold tracking-tight text-foreground truncate">
                  Skills Hub
                </span>
                <span className="block text-[11px] text-muted-foreground truncate">
                  Catálogo público via MCP Streamable HTTP
                </span>
              </div>
            </button>
          ) : (
            <nav
              aria-label="Breadcrumb"
              data-testid="public-hub-breadcrumb"
              className="flex items-center gap-2 min-w-0 text-xs sm:text-sm"
            >
              {renderSpaLink(
                basePrefix || "/",
                "Skills Hub",
                "flex items-center gap-2 shrink-0 text-muted-foreground hover:text-foreground transition-colors group",
                <>
                  <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground">
                    <IconSparkles size={17} />
                  </div>
                  <span className="font-medium group-hover:underline">Skills Hub</span>
                </>
              )}

              {route.view === "skill" && (
                <>
                  <IconChevronRight size={14} className="text-muted-foreground shrink-0" />
                  <span aria-current="page" className="font-semibold text-foreground truncate">
                    {activeSkill?.name || route.skillSlug}
                  </span>
                </>
              )}

              {route.view === "blog-list" && (
                <>
                  <IconChevronRight size={14} className="text-muted-foreground shrink-0" />
                  <span aria-current="page" className="font-semibold text-foreground truncate">
                    Blog
                  </span>
                </>
              )}

              {route.view === "blog-post" && (
                <>
                  <IconChevronRight size={14} className="text-muted-foreground shrink-0" />
                  {renderSpaLink(
                    `${basePrefix}/blog`,
                    "Blog",
                    "shrink-0 font-medium text-muted-foreground hover:text-foreground hover:underline transition-colors"
                  )}
                  <IconChevronRight size={14} className="text-muted-foreground shrink-0" />
                  <span aria-current="page" className="font-semibold text-foreground truncate">
                    {activeArticle?.title || route.articleSlug}
                  </span>
                </>
              )}
            </nav>
          )}

          <div className="flex items-center gap-2 shrink-0">
            <nav
              aria-label="Navegação da vitrine"
              className="flex items-center gap-1 rounded-md border border-border bg-muted/40 p-0.5"
            >
              {renderSpaLink(
                basePrefix || "/",
                "Skills",
                cn(
                  "rounded px-2.5 py-1 text-xs font-medium transition-colors",
                  isSkillsTabActive
                    ? "bg-background text-primary shadow-2xs border border-border"
                    : "text-muted-foreground hover:text-foreground"
                )
              )}
              {renderSpaLink(
                `${basePrefix}/blog`,
                "Blog",
                cn(
                  "rounded px-2.5 py-1 text-xs font-medium transition-colors",
                  isBlogTabActive
                    ? "bg-background text-primary shadow-2xs border border-border"
                    : "text-muted-foreground hover:text-foreground"
                )
              )}
            </nav>

            <Button
              type="button"
              size="sm"
              onClick={handleGoConnectSection}
              data-testid="public-hub-connect-btn"
              className="gap-1.5"
            >
              <IconPlugConnected size={15} />
              <span>Conectar</span>
            </Button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl space-y-6 px-4 py-6 sm:px-6">
        {route.view === "skill" && skillSlug ? (
          <SkillPostView
            skill={activeSkill}
            loading={loadingDetail}
            notFound={notFoundDetail}
            mcpOriginUrl={originUrl}
            shareUrl={`${originUrl}${basePrefix}/skills/${encodeURIComponent(skillSlug)}`}
            selectedFileParam={selectedFileParam}
            onSelectFileParam={(filePath) => {
              const nextParams = new URLSearchParams(search);
              if (filePath) nextParams.set("file", filePath);
              else nextParams.delete("file");
              const qs = nextParams.toString();
              navigate(
                `${basePrefix}/skills/${encodeURIComponent(skillSlug)}${qs ? `?${qs}` : ""}`,
                { replace: true }
              );
            }}
            onBack={() => navigate(basePrefix || "/")}
            onDownloadZip={() =>
              window.open(
                `/api/v1/skills/public/skills/${encodeURIComponent(skillSlug)}/download`,
                "_blank",
                "noopener,noreferrer"
              )
            }
            onSelectTag={(tag) =>
              navigate(`${basePrefix || "/"}?tag=${encodeURIComponent(tag)}`)
            }
            loadFileContent={(path) => loadAuxFileContent(skillSlug, path)}
          />
        ) : route.view === "blog-post" && articleSlug ? (
          <BlogPostArticleView
            article={activeArticle}
            loading={loadingArticle}
            notFound={notFoundArticle}
            shareUrl={`${originUrl}${basePrefix}/blog/${encodeURIComponent(articleSlug)}`}
            onBack={() => navigate(`${basePrefix}/blog`)}
            onSelectTag={(tag) =>
              navigate(`${basePrefix}/blog?tag=${encodeURIComponent(tag)}`)
            }
          />
        ) : route.view === "blog-list" ? (
          <div className="space-y-5" data-testid="public-blog-list-page">
            <div className="border-b border-border pb-4 space-y-1">
              <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-foreground">
                Blog &amp; Documentação
              </h1>
              <p className="text-xs sm:text-sm text-muted-foreground">
                Guias práticos para configurar e utilizar skills no Antigravity CLI.
              </p>
            </div>

            <div className="space-y-3 rounded-lg border border-border bg-card p-4">
              <div className="flex flex-col sm:flex-row sm:items-center gap-3">
                <ClearableInput
                  value={blogSearchText}
                  onChange={(e) => setBlogSearchText(e.target.value)}
                  onClear={() => setBlogSearchText("")}
                  placeholder="Buscar artigos por título, assunto ou tag..."
                  leftIcon={<IconSearch size={15} />}
                  containerClassName="flex-1"
                  className="h-9 text-xs"
                />
                <span className="font-mono text-xs text-muted-foreground shrink-0">
                  {blogData ? `${blogData.total} artigo(s)` : "..."}
                </span>
              </div>

              {blogData && blogData.tags.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5 pt-1 border-t border-border/60">
                  {selectedBlogTag && (
                    <button
                      type="button"
                      onClick={() => handleSelectBlogTagFilter(selectedBlogTag)}
                      className="rounded border border-border px-2 py-0.5 text-[11px] text-primary hover:bg-muted"
                    >
                      Limpar
                    </button>
                  )}
                  {blogData.tags.map((t) => (
                    <button
                      key={t}
                      type="button"
                      onClick={() => handleSelectBlogTagFilter(t)}
                      className={cn(
                        "rounded border px-2 py-0.5 font-mono text-[11px] transition-colors",
                        selectedBlogTag === t
                          ? "border-primary bg-primary/10 text-primary"
                          : "border-border bg-muted/40 text-muted-foreground hover:text-foreground"
                      )}
                    >
                      #{t}
                    </button>
                  ))}
                </div>
              )}
            </div>

            {blogLoading && !blogData ? (
              <div className="py-16 text-center text-xs text-muted-foreground">
                Carregando artigos...
              </div>
            ) : !blogData || blogData.items.length === 0 ? (
              <Card>
                <CardContent className="pt-6">
                  <EmptyState
                    title="Nenhum artigo publicado"
                    description="Ajuste a busca ou aguarde novos guias de configuração."
                    icon={<IconNews size={24} />}
                  />
                </CardContent>
              </Card>
            ) : (
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                {blogData.items.map((art) => (
                  <Card
                    key={art.id}
                    className="flex flex-col justify-between transition-colors hover:border-primary/40"
                  >
                    <CardHeader className="pb-2">
                      <button
                        type="button"
                        onClick={() => handleOpenBlogPost(art.slug)}
                        className="text-left group space-y-1"
                      >
                        <CardTitle className="text-base font-bold group-hover:text-primary transition-colors">
                          {art.title}
                        </CardTitle>
                        <CardDescription className="text-xs line-clamp-3">
                          {art.summary}
                        </CardDescription>
                      </button>
                      {art.tags.length > 0 && (
                        <div className="flex flex-wrap gap-1 pt-2">
                          {art.tags.map((t) => (
                            <button
                              key={t}
                              type="button"
                              onClick={() => handleSelectBlogTagFilter(t)}
                              className="rounded border border-border bg-muted/40 px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground hover:text-foreground"
                            >
                              #{t}
                            </button>
                          ))}
                        </div>
                      )}
                    </CardHeader>
                    <CardContent className="pt-2 flex items-center justify-between gap-2 border-t border-border/60">
                      <span className="text-[11px] text-muted-foreground font-mono">
                        {formatPublicDate(art.published_at || art.updated_at)} · {art.view_count}{" "}
                        leitura(s)
                      </span>
                      <Button
                        type="button"
                        size="sm"
                        onClick={() => handleOpenBlogPost(art.slug)}
                        className="h-7 px-2.5 text-xs"
                      >
                        Ler
                      </Button>
                    </CardContent>
                  </Card>
                ))}
              </div>
            )}
          </div>
        ) : (
          <>
            {/* Busca + Seletor de Catálogos Públicos */}
            <div className="space-y-3 rounded-lg border border-border bg-card p-4">
              <div className="flex flex-col sm:flex-row sm:items-center gap-3">
                <ClearableInput
                  value={searchText}
                  onChange={(e) => setSearchText(e.target.value)}
                  onClear={() => setSearchText("")}
                  placeholder="Buscar skills por finalidade, comando ou palavra-chave..."
                  leftIcon={<IconSearch size={15} />}
                  containerClassName="flex-1"
                  className="h-9 text-xs"
                />
                <span className="font-mono text-xs text-muted-foreground shrink-0">
                  {data ? `${data.total} skill(s)` : "..."}
                </span>
              </div>

              {data && data.catalogs.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => setSelectedCatalogSlug("")}
                    className={cn(
                      "rounded-md border px-2.5 py-1 text-xs font-medium transition-colors",
                      !selectedCatalogSlug
                        ? "border-primary bg-primary text-primary-foreground"
                        : "border-border bg-background text-muted-foreground hover:text-foreground"
                    )}
                  >
                    Todos
                  </button>
                  {data.catalogs.map((cat) => (
                    <button
                      key={cat.id}
                      type="button"
                      onClick={() => setSelectedCatalogSlug(cat.slug)}
                      className={cn(
                        "rounded-md border px-2.5 py-1 text-xs font-medium transition-colors",
                        selectedCatalogSlug === cat.slug
                          ? "border-primary bg-primary text-primary-foreground"
                          : "border-border bg-background text-muted-foreground hover:text-foreground"
                      )}
                    >
                      {cat.name} ({cat.skills_count})
                    </button>
                  ))}
                </div>
              )}

              {data && data.tags.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5 pt-1 border-t border-border/60">
                  {selectedTag && (
                    <button
                      type="button"
                      onClick={() => handleSelectTagFilter(selectedTag)}
                      className="rounded border border-border px-2 py-0.5 text-[11px] text-primary hover:bg-muted"
                    >
                      Limpar
                    </button>
                  )}
                  {data.tags.map((t) => (
                    <button
                      key={t}
                      type="button"
                      onClick={() => handleSelectTagFilter(t)}
                      className={cn(
                        "rounded border px-2 py-0.5 font-mono text-[11px] transition-colors",
                        selectedTag === t
                          ? "border-primary bg-primary/10 text-primary"
                          : "border-border bg-muted/40 text-muted-foreground hover:text-foreground"
                      )}
                    >
                      #{t}
                    </button>
                  ))}
                </div>
              )}
            </div>

            {/* Grade de Skills Públicas */}
            {loading && !data ? (
              <div className="py-16 text-center text-xs text-muted-foreground">
                Carregando catálogo de skills...
              </div>
            ) : !data || data.items.length === 0 ? (
              <Card>
                <CardContent className="pt-6">
                  <EmptyState
                    title="Nenhuma skill pública disponível"
                    description="Ajuste a busca ou aguarde a publicação de novos catálogos."
                    icon={<IconBook2 size={24} />}
                  />
                </CardContent>
              </Card>
            ) : (
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-3">
                {data.items.map((item) => (
                  <Card
                    key={item.id}
                    className="flex flex-col justify-between transition-colors hover:border-primary/40"
                  >
                    <CardHeader className="pb-2">
                      <div className="flex items-start justify-between gap-2">
                        <button
                          type="button"
                          onClick={() => handleOpenSkillPost(item.slug)}
                          className="min-w-0 text-left group"
                        >
                          <CardTitle className="text-sm font-bold truncate group-hover:text-primary transition-colors">
                            {item.name}
                          </CardTitle>
                          <div className="font-mono text-[11px] text-primary truncate">
                            {item.slug}
                          </div>
                        </button>
                        <span className="font-mono text-[11px] text-muted-foreground shrink-0">
                          v{item.version}
                        </span>
                      </div>
                      <CardDescription className="text-xs line-clamp-2 pt-1">
                        {item.description}
                      </CardDescription>
                    </CardHeader>
                    <CardContent className="pt-2 flex items-center justify-between gap-2 border-t border-border/60">
                      <span className="text-[11px] text-muted-foreground font-mono">
                        {item.files_count} anexo(s) · {item.download_count} dl
                      </span>
                      <div className="flex items-center gap-1.5">
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() =>
                            window.open(
                              `/api/v1/skills/public/skills/${encodeURIComponent(item.slug)}/download`,
                              "_blank",
                              "noopener,noreferrer"
                            )
                          }
                          className="h-7 px-2 text-xs gap-1"
                        >
                          <IconDownload size={13} />
                          <span>Baixar</span>
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          onClick={() => handleOpenSkillPost(item.slug)}
                          className="h-7 px-2.5 text-xs"
                        >
                          Visualizar
                        </Button>
                      </div>
                    </CardContent>
                  </Card>
                ))}
              </div>
            )}

            {/* Seção de Destaque do Blog & Documentação (entre Skills e #conectar) */}
            {featuredArticles.length > 0 && (
              <section
                data-testid="public-hub-featured-blog"
                className="rounded-lg border border-border bg-card p-5 space-y-4"
              >
                <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
                  <div>
                    <h2 className="text-sm font-bold text-foreground">
                      Blog &amp; Documentação
                    </h2>
                    <p className="text-xs text-muted-foreground">
                      Guias de configuração e uso de skills no Antigravity CLI.
                    </p>
                  </div>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => navigate(`${basePrefix}/blog`)}
                    className="h-8 px-3 text-xs gap-1.5 self-start sm:self-auto"
                  >
                    <IconNews size={14} />
                    <span>Blog</span>
                  </Button>
                </div>

                <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                  {featuredArticles.slice(0, 3).map((art) => (
                    <button
                      key={art.id}
                      type="button"
                      onClick={() => handleOpenBlogPost(art.slug)}
                      className="rounded-lg border border-border bg-background p-4 text-left flex flex-col justify-between gap-3 transition-colors hover:border-primary/40 group"
                    >
                      <div className="space-y-1.5">
                        <div className="text-sm font-bold text-foreground group-hover:text-primary transition-colors line-clamp-2">
                          {art.title}
                        </div>
                        {art.summary && (
                          <p className="text-xs text-muted-foreground line-clamp-2">
                            {art.summary}
                          </p>
                        )}
                      </div>
                      <div className="flex items-center justify-between gap-2 text-[11px] font-mono text-muted-foreground pt-2 border-t border-border/60">
                        <span>{formatPublicDate(art.published_at || art.updated_at)}</span>
                        <span className="text-primary">Ler</span>
                      </div>
                    </button>
                  ))}
                </div>
              </section>
            )}

            {/* Seção inline #conectar (sem modal) */}
            <section
              id="conectar"
              data-testid="public-hub-connect-section"
              className="rounded-lg border border-border bg-card p-5 space-y-4 scroll-mt-16"
            >
              <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
                <div>
                  <h2 className="text-sm font-bold text-foreground">
                    Conectar via MCP (Streamable HTTP)
                  </h2>
                  <p className="text-xs text-muted-foreground">
                    Adicione o endpoint ao seu agente para descobrir com search_skills e ler SKILL.md automaticamente.
                  </p>
                </div>
                <span className="rounded-md border border-border bg-muted/40 px-2.5 py-1 font-mono text-xs text-primary break-all">
                  {originUrl}
                  {connectEndpointPath}
                </span>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-2">
                <div className="flex items-center gap-1" role="tablist">
                  {(
                    [
                      ["claude", "Claude Code"],
                      ["antigravity", "Antigravity"],
                      ["codex", "OpenAI Codex"],
                      ["opencode", "OpenCode"],
                    ] as const
                  ).map(([id, title]) => (
                    <button
                      key={id}
                      type="button"
                      role="tab"
                      aria-selected={connectTab === id}
                      onClick={() => {
                        setConnectTab(id);
                        setCopiedConnect(false);
                      }}
                      className={cn(
                        "rounded-md px-3 py-1 text-xs font-medium transition-colors",
                        connectTab === id
                          ? "bg-primary text-primary-foreground"
                          : "bg-muted/40 text-muted-foreground hover:text-foreground"
                      )}
                    >
                      {title}
                    </button>
                  ))}
                </div>

                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => void handleCopyConnect()}
                  className="h-7 px-2.5 text-xs gap-1.5"
                >
                  {copiedConnect ? <IconCheck size={13} /> : <IconCopy size={13} />}
                  <span>{copiedConnect ? "Copiado" : "Copiar"}</span>
                </Button>
              </div>

              <pre className="rounded-md border border-border bg-muted/30 p-3 font-mono text-xs text-foreground whitespace-pre-wrap break-words">
                {connectSnippet}
              </pre>

              <p className="text-[11px] text-muted-foreground">
                Superfícies expostas: tools (search_skills, get_skill, get_skill_file, download_skill), resources (skill://&lt;slug&gt;/SKILL.md) e prompts (/&lt;slug&gt;).
              </p>
            </section>
          </>
        )}
      </main>
    </div>
  );
};

export default PublicSkillsHubPage;
