import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconBook2,
  IconCheck,
  IconCopy,
  IconDownload,
  IconFileCode,
  IconPlugConnected,
  IconSearch,
  IconSparkles,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { EmptyState } from "@/components/ui/data-table-card";
import { MarkdownRenderer } from "@/components/ui/markdown-renderer";
import { Modal } from "@/components/ui/modal";
import { cn } from "@/lib/utils";

export function isPublicSkillsHost(hostname: string): boolean {
  const clean = (hostname || "").trim().toLowerCase().split(":")[0];
  return clean.startsWith("skills.") || clean.startsWith("dev-skills.");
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

interface PublicSkillFileItem {
  id: string;
  path: string;
  mime_type: string;
  size_bytes: number;
  content_text?: string | null;
  is_binary: boolean;
}

interface PublicSkillDetail extends PublicSkillItem {
  skill_md: string;
  files: PublicSkillFileItem[];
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

function buildPublicMcpConfig(origin: string, catalogSlug?: string | null): string {
  const path = catalogSlug ? `/mcp/${catalogSlug}` : "/mcp";
  const key = catalogSlug ? `skills-${catalogSlug}` : "skills-hub";
  return JSON.stringify(
    {
      mcpServers: {
        [key]: {
          serverUrl: `${origin}${path}`,
        },
      },
    },
    null,
    2
  );
}

export const PublicSkillsHubPage: React.FC = () => {
  const [search, setSearch] = useState("");
  const [selectedCatalogSlug, setSelectedCatalogSlug] = useState<string>("");
  const [selectedTag, setSelectedTag] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [data, setData] = useState<PublicCatalogResponse | null>(null);

  const [activeSkill, setActiveSkill] = useState<PublicSkillDetail | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [activeFileContent, setActiveFileContent] = useState<{
    path: string;
    content: string;
  } | null>(null);

  const [connectOpen, setConnectOpen] = useState(false);
  const [copied, setCopied] = useState(false);

  const originUrl =
    typeof window !== "undefined" ? window.location.origin : "https://skills.mauriciodelima.com.br";

  const fetchCatalog = useCallback(async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (search.trim()) params.set("q", search.trim());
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
  }, [search, selectedCatalogSlug, selectedTag]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void fetchCatalog();
    }, 150);
    return () => window.clearTimeout(timer);
  }, [fetchCatalog]);

  const openSkillDetail = useCallback(async (slug: string) => {
    setLoadingDetail(true);
    setActiveFileContent(null);
    try {
      const res = await AXIOS_INSTANCE.get<PublicSkillDetail>(
        `/api/v1/skills/public/skills/${encodeURIComponent(slug)}`
      );
      setActiveSkill(res.data);
    } catch (err) {
      console.error("Erro ao carregar detalhes da skill:", err);
    } finally {
      setLoadingDetail(false);
    }
  }, []);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const qSkill = new URLSearchParams(window.location.search).get("skill");
    if (qSkill) {
      void openSkillDetail(qSkill);
    }
  }, [openSkillDetail]);

  const handleLoadAuxFile = async (slug: string, path: string) => {
    try {
      const res = await AXIOS_INSTANCE.get<{
        path: string;
        content_text?: string | null;
        is_binary: boolean;
      }>(`/api/v1/skills/public/skills/${encodeURIComponent(slug)}/file`, {
        params: { path },
      });
      setActiveFileContent({
        path: res.data.path,
        content: res.data.is_binary
          ? "(Arquivo binário — baixe o pacote .zip para visualizar)"
          : res.data.content_text || "",
      });
    } catch (err) {
      console.error("Erro ao carregar arquivo auxiliar:", err);
    }
  };

  const activeCatalogMeta = useMemo(() => {
    if (!data?.catalogs?.length) return null;
    if (selectedCatalogSlug) {
      return data.catalogs.find((c) => c.slug === selectedCatalogSlug) || null;
    }
    return data.catalogs.find((c) => c.is_default) || data.catalogs[0] || null;
  }, [data, selectedCatalogSlug]);

  const mcpSnippet = useMemo(
    () => buildPublicMcpConfig(originUrl, activeCatalogMeta?.slug || null),
    [originUrl, activeCatalogMeta]
  );

  const handleCopySnippet = async () => {
    try {
      await navigator.clipboard.writeText(mcpSnippet);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // ignore
    }
  };

  return (
    <div className="min-h-screen bg-background text-foreground">
      {/* Cabeçalho público enxuto */}
      <header className="sticky top-0 z-20 border-b border-border bg-card/95 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground">
              <IconSparkles size={17} />
            </div>
            <div className="min-w-0">
              <h1 className="text-sm sm:text-base font-bold tracking-tight text-foreground truncate">
                Skills Hub
              </h1>
              <p className="text-[11px] text-muted-foreground truncate">
                Catálogo público via MCP Streamable HTTP
              </p>
            </div>
          </div>

          <Button
            type="button"
            size="sm"
            onClick={() => {
              setCopied(false);
              setConnectOpen(true);
            }}
            data-testid="public-hub-connect-btn"
            className="gap-1.5"
          >
            <IconPlugConnected size={15} />
            <span>Conectar</span>
          </Button>
        </div>
      </header>

      <main className="mx-auto max-w-6xl space-y-5 px-4 py-6 sm:px-6">
        {/* Busca + Seletor de Catálogos Públicos */}
        <div className="space-y-3 rounded-lg border border-border bg-card p-4">
          <div className="flex flex-col sm:flex-row sm:items-center gap-3">
            <ClearableInput
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onClear={() => setSearch("")}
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
                  onClick={() => setSelectedTag("")}
                  className="rounded border border-border px-2 py-0.5 text-[11px] text-primary hover:bg-muted"
                >
                  Limpar
                </button>
              )}
              {data.tags.map((t) => (
                <button
                  key={t}
                  type="button"
                  onClick={() => setSelectedTag(selectedTag === t ? "" : t)}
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
                    <div className="min-w-0">
                      <CardTitle className="text-sm font-bold truncate">{item.name}</CardTitle>
                      <div className="font-mono text-[11px] text-primary truncate">{item.slug}</div>
                    </div>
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
                      onClick={() => void openSkillDetail(item.slug)}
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
      </main>

      {/* Modal Leitura da Skill Pública */}
      <Modal
        open={Boolean(activeSkill) || loadingDetail}
        onClose={() => {
          setActiveSkill(null);
          setActiveFileContent(null);
        }}
        size="xl"
        title={activeSkill?.name || "Carregando..."}
        subtitle={activeSkill ? `${activeSkill.slug} · v${activeSkill.version}` : undefined}
        footer={
          <>
            <span className="font-mono text-[11px] text-muted-foreground">
              {activeSkill ? `SHA-256: ${activeSkill.content_sha256.slice(0, 12)}` : ""}
            </span>
            <div className="flex items-center gap-2">
              {activeSkill && (
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() =>
                    window.open(
                      `/api/v1/skills/public/skills/${encodeURIComponent(activeSkill.slug)}/download`,
                      "_blank",
                      "noopener,noreferrer"
                    )
                  }
                  className="gap-1.5"
                >
                  <IconDownload size={14} />
                  <span>Baixar</span>
                </Button>
              )}
              <Button
                type="button"
                size="sm"
                onClick={() => {
                  setActiveSkill(null);
                  setActiveFileContent(null);
                }}
              >
                Fechar
              </Button>
            </div>
          </>
        }
      >
        {loadingDetail && !activeSkill ? (
          <div className="py-12 text-center text-xs text-muted-foreground">
            Carregando SKILL.md...
          </div>
        ) : activeSkill ? (
          <div className="space-y-4">
            <div className="rounded-lg border border-border bg-card p-4">
              <MarkdownRenderer content={activeSkill.skill_md} />
            </div>

            {activeSkill.files.length > 0 && (
              <div className="space-y-2">
                <h3 className="text-xs font-semibold text-foreground">Arquivos auxiliares</h3>
                <div className="flex flex-wrap gap-1.5">
                  {activeSkill.files.map((f) => (
                    <button
                      key={f.id}
                      type="button"
                      onClick={() => void handleLoadAuxFile(activeSkill.slug, f.path)}
                      className={cn(
                        "inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 font-mono text-xs transition-colors",
                        activeFileContent?.path === f.path
                          ? "border-primary bg-primary/10 text-primary"
                          : "border-border bg-card text-foreground hover:bg-muted"
                      )}
                    >
                      <IconFileCode size={13} />
                      <span>{f.path}</span>
                    </button>
                  ))}
                </div>
                {activeFileContent && (
                  <pre className="rounded-lg border border-border bg-muted/40 p-3 font-mono text-xs text-foreground whitespace-pre-wrap break-words">
                    {activeFileContent.content}
                  </pre>
                )}
              </div>
            )}
          </div>
        ) : null}
      </Modal>

      {/* Modal Conectar MCP Público */}
      <Modal
        open={connectOpen}
        onClose={() => setConnectOpen(false)}
        size="lg"
        title="Conectar"
        subtitle={
          activeCatalogMeta
            ? `${activeCatalogMeta.name} (${activeCatalogMeta.mcp_path})`
            : "/mcp"
        }
        footer={
          <>
            <span className="text-xs text-muted-foreground">
              Streamable HTTP (Protocolo MCP 2025-03-26)
            </span>
            <div className="flex items-center gap-2">
              <Button type="button" variant="outline" size="sm" onClick={() => setConnectOpen(false)}>
                Fechar
              </Button>
              <Button type="button" size="sm" onClick={() => void handleCopySnippet()} className="gap-1.5">
                {copied ? <IconCheck size={14} /> : <IconCopy size={14} />}
                <span>{copied ? "Copiado" : "Copiar"}</span>
              </Button>
            </div>
          </>
        }
      >
        <div className="space-y-3">
          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">
              Endpoint MCP
            </label>
            <div className="rounded-md border border-border bg-muted/40 px-3 py-2 font-mono text-xs text-primary break-all">
              {originUrl}
              {activeCatalogMeta ? activeCatalogMeta.mcp_path : "/mcp"}
            </div>
          </div>
          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">
              mcp_config.json
            </label>
            <pre className="rounded-md border border-border bg-muted/40 p-3 font-mono text-xs text-foreground whitespace-pre-wrap break-words">
              {mcpSnippet}
            </pre>
          </div>
        </div>
      </Modal>
    </div>
  );
};

export default PublicSkillsHubPage;
