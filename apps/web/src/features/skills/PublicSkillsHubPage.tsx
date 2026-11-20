import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconBook2,
  IconCheck,
  IconChevronRight,
  IconCopy,
  IconDownload,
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
import { SkillPostView, type SkillPostData } from "./components/SkillPostArticle";

export function isPublicSkillsHost(hostname: string): boolean {
  const clean = (hostname || "").trim().toLowerCase().split(":")[0];
  return clean.startsWith("skills.") || clean.startsWith("dev-skills.");
}

export function parsePublicSkillSlug(segments: string[]): {
  basePrefix: string;
  skillSlug: string | null;
} {
  const first = (segments[0] || "").toLowerCase();
  if (first === "catalogo-skills") {
    const second = segments[1] || "";
    if (!second) return { basePrefix: "/catalogo-skills", skillSlug: null };
    if (second.toLowerCase() === "skills") {
      return { basePrefix: "/catalogo-skills", skillSlug: segments[2] || null };
    }
    return { basePrefix: "/catalogo-skills", skillSlug: second };
  }
  if (first === "skills" && segments[1]) {
    return { basePrefix: "", skillSlug: segments[1] };
  }
  return { basePrefix: "", skillSlug: null };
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
}

type ConnectClientTab = "claude" | "antigravity" | "codex";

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

export const PublicSkillsHubPage: React.FC = () => {
  const { search, hash, segments, navigate } = useRouter();
  const { basePrefix, skillSlug } = useMemo(() => parsePublicSkillSlug(segments), [segments]);

  const urlParams = useMemo(() => new URLSearchParams(search), [search]);
  const selectedFileParam = urlParams.get("file");
  const urlTagParam = urlParams.get("tag") || "";
  const legacySkillQuery = urlParams.get("skill");

  const [searchText, setSearchText] = useState("");
  const [selectedCatalogSlug, setSelectedCatalogSlug] = useState<string>("");
  const [selectedTag, setSelectedTag] = useState<string>(urlTagParam);
  const [loading, setLoading] = useState(true);
  const [data, setData] = useState<PublicCatalogResponse | null>(null);

  // Estado da página dedicada estilo post (/skills/<slug>)
  const [activeSkill, setActiveSkill] = useState<SkillPostData | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [notFoundDetail, setNotFoundDetail] = useState(false);

  // Estado da seção inline #conectar
  const [connectTab, setConnectTab] = useState<ConnectClientTab>("claude");
  const [copiedConnect, setCopiedConnect] = useState(false);

  const originUrl =
    typeof window !== "undefined" ? window.location.origin : "https://skills.redepronta.com";

  // Mantém ?tag= sincronizado com o estado de filtro na listagem
  useEffect(() => {
    if (!skillSlug && urlTagParam !== selectedTag) {
      setSelectedTag(urlTagParam);
    }
  }, [skillSlug, urlTagParam, selectedTag]);

  // Redireciona URL legada ?skill=<slug> para a rota estilo post /skills/<slug>
  useEffect(() => {
    if (!skillSlug && legacySkillQuery) {
      navigate(`${basePrefix}/skills/${encodeURIComponent(legacySkillQuery)}`, { replace: true });
    }
  }, [skillSlug, legacySkillQuery, basePrefix, navigate]);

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
    if (skillSlug) return;
    const timer = window.setTimeout(() => {
      void fetchCatalog();
    }, 150);
    return () => window.clearTimeout(timer);
  }, [skillSlug, fetchCatalog]);

  // Carrega detalhe da skill quando em rota /skills/<slug>
  useEffect(() => {
    if (!skillSlug) {
      setActiveSkill(null);
      setNotFoundDetail(false);
      if (typeof document !== "undefined") {
        document.title = "Skills Hub — SoftForge";
      }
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

  // Rola até #conectar quando a âncora estiver presente na home
  useEffect(() => {
    if (skillSlug || hash !== "#conectar" || typeof document === "undefined") return;
    const timer = window.setTimeout(() => {
      document.getElementById("conectar")?.scrollIntoView({ behavior: "smooth" });
    }, 120);
    return () => window.clearTimeout(timer);
  }, [skillSlug, hash]);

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

  const handleGoConnectSection = () => {
    if (skillSlug) {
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

  return (
    <div className="min-h-screen bg-background text-foreground">
      {/* Cabeçalho público enxuto */}
      <header className="sticky top-0 z-20 border-b border-border bg-card/95 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 py-3 sm:px-6">
          {skillSlug ? (
            <nav
              aria-label="Breadcrumb"
              data-testid="public-hub-breadcrumb"
              className="flex items-center gap-2 min-w-0 text-xs sm:text-sm"
            >
              <a
                href={basePrefix || "/"}
                onClick={(e) => {
                  if (!e.metaKey && !e.ctrlKey && !e.shiftKey && e.button === 0) {
                    e.preventDefault();
                    navigate(basePrefix || "/");
                  }
                }}
                className="flex items-center gap-2 shrink-0 text-muted-foreground hover:text-foreground transition-colors group"
              >
                <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground">
                  <IconSparkles size={17} />
                </div>
                <span className="font-medium group-hover:underline">Skills Hub</span>
              </a>
              <IconChevronRight size={14} className="text-muted-foreground shrink-0" />
              <span aria-current="page" className="font-semibold text-foreground truncate">
                {activeSkill?.name || skillSlug}
              </span>
            </nav>
          ) : (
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
          )}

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
      </header>

      <main className="mx-auto max-w-6xl space-y-6 px-4 py-6 sm:px-6">
        {skillSlug ? (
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
