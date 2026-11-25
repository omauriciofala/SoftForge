import React, { useEffect, useMemo, useState } from "react";
import {
  IconArrowLeft,
  IconArrowRight,
  IconBook2,
  IconCheck,
  IconCode,
  IconCopy,
  IconDownload,
  IconEdit,
  IconExternalLink,
  IconFileCode,
  IconRobot,
  IconSparkles,
  IconTerminal2,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import {
  docsApi,
  type DocsPageDetail,
  type PublicDevelopersPortal,
  resolveSoftForgeAdminOrigin,
} from "../docsApi";
import { DocsMarkdownContent } from "./DocsMarkdownContent";

export type DevelopersSubRoute =
  | { view: "landing" }
  | { view: "reference" }
  | { view: "agents" }
  | { view: "page"; pageSlug: string };

type AgentSnippetTab = "antigravity" | "claude" | "codex" | "opencode" | "hermes";

function buildMcpConfigSnippet(tab: AgentSnippetTab, apiOrigin: string): string {
  const endpoint = `${apiOrigin.replace(/\/+$/, "")}/api/v1/mcp`;
  if (tab === "claude") {
    return (
      `claude mcp add --transport http softforge ${endpoint} \\\n` +
      `  --header "Authorization: Bearer SEU_TOKEN_OU_SF_LIVE"`
    );
  }
  if (tab === "codex") {
    return (
      `[mcp_servers.softforge]\n` +
      `url = "${endpoint}"\n` +
      `http_headers = { "X-API-Key" = "sf_live_SUA_CHAVE" }`
    );
  }
  if (tab === "opencode") {
    return `opencode mcp add --global --url ${endpoint} softforge`;
  }
  if (tab === "hermes") {
    return (
      `# Em ~/.hermes/config.yaml ou painel Agêntico:\n` +
      `mcp_servers:\n` +
      `  softforge:\n` +
      `    url: "${endpoint}"\n` +
      `    headers:\n` +
      `      X-API-Key: "sf_live_SUA_CHAVE"`
    );
  }
  return JSON.stringify(
    {
      mcpServers: {
        softforge: {
          serverUrl: endpoint,
          headers: {
            "X-API-Key": "sf_live_SUA_CHAVE",
          },
        },
      },
    },
    null,
    2
  );
}

function buildScalarHtml(openApiJsonUrl: string): string {
  const escaped = openApiJsonUrl.replace(/"/g, "&quot;");
  return `<!doctype html>
<html lang="pt-BR">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>Referência da API SoftForge</title>
    <style>
      html, body { margin: 0; padding: 0; min-height: 100%; background: #ffffff; }
    </style>
  </head>
  <body>
    <script id="api-reference" data-url="${escaped}"></script>
    <script src="https://cdn.jsdelivr.net/npm/@scalar/api-reference"></script>
  </body>
</html>`;
}

export interface DevelopersPortalViewProps {
  basePrefix: string;
  subRoute: DevelopersSubRoute;
  authenticated: boolean;
  onNavigate: (path: string) => void;
  onOpenLogin: () => void;
}

export const DevelopersPortalView: React.FC<DevelopersPortalViewProps> = ({
  basePrefix,
  subRoute,
  authenticated,
  onNavigate,
  onOpenLogin,
}) => {
  const [portal, setPortal] = useState<PublicDevelopersPortal | null>(null);
  const [pageDetail, setPageDetail] = useState<DocsPageDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [agentTab, setAgentTab] = useState<AgentSnippetTab>("antigravity");
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const apiOrigin = useMemo(() => {
    if (typeof window === "undefined") return "https://docs.redepronta.com";
    return window.location.origin.replace(/\/+$/, "");
  }, []);
  const adminOrigin = useMemo(() => resolveSoftForgeAdminOrigin(), []);

  const devBase = `${basePrefix}/developers`;

  useEffect(() => {
    let active = true;
    setLoading(true);
    setErrorMsg(null);
    void (async () => {
      try {
        const data = await docsApi.getPublicDevelopers();
        if (!active) return;
        setPortal(data);
        if (subRoute.view === "page") {
          const detail = await docsApi.getPublicDeveloperPage(subRoute.pageSlug);
          if (!active) return;
          setPageDetail(detail);
        } else {
          setPageDetail(null);
        }
      } catch {
        if (!active) return;
        setErrorMsg("Não foi possível carregar este guia do Manual do Desenvolvedor.");
        setPageDetail(null);
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [subRoute, authenticated]);

  const copyText = async (id: string, value: string) => {
    try {
      await navigator.clipboard.writeText(value);
      setCopiedId(id);
      window.setTimeout(() => setCopiedId((prev) => (prev === id ? null : prev)), 1800);
    } catch {
      // ignore clipboard errors
    }
  };

  const quickStartCurl =
    `curl -s "${apiOrigin}/api/v1/workspaces" \\\n` +
    `  -H "X-API-Key: sf_live_SUA_CHAVE"`;

  if (subRoute.view === "reference") {
    const openApiUrl = `${apiOrigin}/developers/openapi.json`;
    const scalarHtml = buildScalarHtml(openApiUrl);
    return (
      <div className="space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 border-b border-border pb-4">
          <div className="flex items-center gap-3">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => onNavigate(devBase)}
              className="h-8 gap-1.5 text-xs"
            >
              <IconArrowLeft size={14} />
              <span>Desenvolvedores</span>
            </Button>
            <div>
              <h1 className="text-lg font-bold text-foreground">Referência Interativa da API</h1>
              <p className="text-xs text-muted-foreground">
                Contrato OpenAPI 3.1 vivo gerado automaticamente pelo FastAPI SoftForge.
              </p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <a
              href="/developers/openapi.json"
              target="_blank"
              rel="noreferrer"
              className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border bg-card px-3 text-xs font-medium text-foreground hover:bg-muted"
            >
              <IconDownload size={14} />
              <span>openapi.json</span>
            </a>
            <a
              href="/developers/openapi.yaml"
              target="_blank"
              rel="noreferrer"
              className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border bg-card px-3 text-xs font-medium text-foreground hover:bg-muted"
            >
              <IconDownload size={14} />
              <span>openapi.yaml</span>
            </a>
          </div>
        </div>
        <div className="rounded-xl border border-border bg-card overflow-hidden shadow-2xs">
          <iframe
            title="Referência Interativa da API SoftForge (Scalar)"
            srcDoc={scalarHtml}
            className="w-full h-[78vh] border-0 bg-white"
          />
        </div>
      </div>
    );
  }

  if (subRoute.view === "agents") {
    const snippet = buildMcpConfigSnippet(agentTab, apiOrigin);
    return (
      <div className="max-w-4xl mx-auto space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-4">
          <div>
            <div className="flex items-center gap-2 text-xs text-muted-foreground mb-1">
              <button
                type="button"
                onClick={() => onNavigate(devBase)}
                className="hover:text-foreground underline-offset-4 hover:underline"
              >
                Desenvolvedores
              </button>
              <span>/</span>
              <span>Guia para Agentes</span>
            </div>
            <h1 className="text-2xl font-bold tracking-tight text-foreground">
              Integração Nativa para Agentes de IA (MCP &amp; LLMs)
            </h1>
            <p className="text-sm text-muted-foreground mt-1">
              Conecte Antigravity, Claude Code, Codex, OpenCode ou Hermes ao barramento MCP e aos arquivos llms.txt.
            </p>
          </div>
        </div>

        <section className="rounded-xl border border-border bg-card p-5 space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
            <div>
              <h2 className="text-base font-bold text-foreground">1. Conectar Servidor MCP SoftForge</h2>
              <p className="text-xs text-muted-foreground">
                Inclui descoberta automática das ferramentas da fatia Docs e de todo o Workspace.
              </p>
            </div>
            <code className="rounded border border-border bg-muted/50 px-2.5 py-1 text-xs font-mono text-primary">
              {apiOrigin}/api/v1/mcp
            </code>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-2.5">
            <div className="flex flex-wrap gap-1.5" role="tablist">
              {(
                [
                  ["antigravity", "Antigravity"],
                  ["claude", "Claude Code"],
                  ["codex", "Codex"],
                  ["opencode", "OpenCode"],
                  ["hermes", "Hermes"],
                ] as const
              ).map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  role="tab"
                  aria-selected={agentTab === id}
                  onClick={() => setAgentTab(id)}
                  className={cn(
                    "rounded-md px-3 py-1.5 text-xs font-medium transition-colors",
                    agentTab === id
                      ? "bg-primary text-primary-foreground"
                      : "bg-muted/50 text-muted-foreground hover:text-foreground"
                  )}
                >
                  {label}
                </button>
              ))}
            </div>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void copyText("agent-mcp", snippet)}
              className="h-8 gap-1.5 text-xs"
            >
              {copiedId === "agent-mcp" ? <IconCheck size={14} className="text-primary" /> : <IconCopy size={14} />}
              <span>{copiedId === "agent-mcp" ? "Copiado" : "Copiar configuração"}</span>
            </Button>
          </div>

          <pre className="rounded-lg border border-border bg-muted/40 p-4 font-mono text-xs leading-relaxed overflow-x-auto text-foreground">
            <code>{snippet}</code>
          </pre>
        </section>

        <section className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <a
            href="/llms.txt"
            target="_blank"
            rel="noreferrer"
            className="rounded-xl border border-border bg-card p-5 space-y-2 hover:border-primary/50 transition-colors"
          >
            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-2 text-sm font-bold text-foreground">
                <IconSparkles size={16} className="text-primary" />
                <span>/llms.txt</span>
              </span>
              <IconExternalLink size={14} className="text-muted-foreground" />
            </div>
            <p className="text-xs text-muted-foreground leading-relaxed">
              Índice estruturado das documentações públicas publicadas, otimizado para descoberta rápida por LLMs.
            </p>
          </a>
          <a
            href="/llms-full.txt"
            target="_blank"
            rel="noreferrer"
            className="rounded-xl border border-border bg-card p-5 space-y-2 hover:border-primary/50 transition-colors"
          >
            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-2 text-sm font-bold text-foreground">
                <IconFileCode size={16} className="text-primary" />
                <span>/llms-full.txt</span>
              </span>
              <IconExternalLink size={14} className="text-muted-foreground" />
            </div>
            <p className="text-xs text-muted-foreground leading-relaxed">
              Corpus Markdown integral das páginas públicas publicadas em uma única resposta pronta para contexto.
            </p>
          </a>
        </section>
      </div>
    );
  }

  if (subRoute.view === "page") {
    if (loading) {
      return <div className="py-16 text-center text-sm text-muted-foreground">Carregando guia...</div>;
    }
    if (errorMsg || !pageDetail) {
      return (
        <div className="max-w-lg mx-auto my-12 rounded-xl border border-border bg-card p-6 text-center space-y-3">
          <h2 className="text-base font-bold text-foreground">Guia indisponível</h2>
          <p className="text-xs text-muted-foreground">
            {errorMsg || "Esta página pode ser interna ou ainda estar em rascunho."}
          </p>
          <div className="flex items-center justify-center gap-2 pt-2">
            <Button type="button" variant="outline" size="sm" onClick={() => onNavigate(devBase)}>
              Voltar ao Manual
            </Button>
            {!authenticated && (
              <Button type="button" size="sm" onClick={onOpenLogin}>
                Entrar com conta SoftForge
              </Button>
            )}
          </div>
        </div>
      );
    }

    const devTree = portal?.book;
    return (
      <div className="grid grid-cols-1 lg:grid-cols-[260px_minmax(0,1fr)_220px] gap-6 items-start">
        <aside className="rounded-xl border border-border bg-card p-4 space-y-4 lg:sticky lg:top-20 max-h-[80vh] overflow-y-auto">
          <button
            type="button"
            onClick={() => onNavigate(devBase)}
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-primary hover:underline"
          >
            <IconArrowLeft size={14} />
            <span>Início /developers</span>
          </button>

          {devTree?.loose_pages && devTree.loose_pages.length > 0 && (
            <div className="space-y-1">
              {devTree.loose_pages.map((pg) => (
                <button
                  key={pg.id}
                  type="button"
                  onClick={() => onNavigate(`${devBase}/${pg.slug}`)}
                  className={cn(
                    "w-full text-left rounded-md px-2.5 py-1.5 text-xs transition-colors",
                    pg.slug === pageDetail.slug
                      ? "bg-primary/10 text-primary font-semibold"
                      : "text-muted-foreground hover:bg-muted hover:text-foreground"
                  )}
                >
                  {pg.title}
                </button>
              ))}
            </div>
          )}

          {devTree?.chapters.map((ch) => (
            <div key={ch.id} className="space-y-1.5">
              <div className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground px-2">
                {ch.name}
              </div>
              <div className="space-y-0.5">
                {ch.pages.map((pg) => (
                  <button
                    key={pg.id}
                    type="button"
                    onClick={() => onNavigate(`${devBase}/${pg.slug}`)}
                    className={cn(
                      "w-full text-left rounded-md px-2.5 py-1.5 text-xs transition-colors",
                      pg.slug === pageDetail.slug
                        ? "bg-primary/10 text-primary font-semibold"
                        : "text-muted-foreground hover:bg-muted hover:text-foreground"
                    )}
                  >
                    {pg.title}
                  </button>
                ))}
              </div>
            </div>
          ))}
        </aside>

        <article className="min-w-0 rounded-xl border border-border bg-card p-6 sm:p-8 space-y-6">
          <div className="border-b border-border pb-4 flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3">
            <div className="space-y-1">
              <div className="text-xs text-muted-foreground flex items-center gap-1.5">
                <span>Desenvolvedores</span>
                {pageDetail.chapter_name && (
                  <>
                    <span>/</span>
                    <span>{pageDetail.chapter_name}</span>
                  </>
                )}
              </div>
              <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-foreground">
                {pageDetail.title}
              </h1>
              {pageDetail.summary && (
                <p className="text-sm text-muted-foreground">{pageDetail.summary}</p>
              )}
            </div>
            {portal?.can_edit_admin && (
              <a
                href={`${adminOrigin}/doc/manual-dev`}
                target="_blank"
                rel="noreferrer"
                className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-border bg-background px-3 text-xs font-medium text-foreground hover:bg-muted"
              >
                <IconEdit size={14} />
                <span>Editar no Admin</span>
              </a>
            )}
          </div>

          <DocsMarkdownContent
            content={pageDetail.content_md}
            onNavigateLink={(href) => {
              if (href.startsWith("/docs/") || href.startsWith("./")) {
                const target = href.replace(/^\/docs\//, "").replace(/^\.\//, "").replace(/\.md$/, "");
                onNavigate(`${devBase}/${target}`);
              } else {
                onNavigate(href);
              }
            }}
          />

          <div className="pt-6 border-t border-border flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3">
            {pageDetail.prev_page ? (
              <button
                type="button"
                onClick={() => onNavigate(`${devBase}/${pageDetail.prev_page!.slug}`)}
                className="flex items-center gap-2 rounded-lg border border-border bg-background px-4 py-2.5 text-left hover:border-primary/50"
              >
                <IconArrowLeft size={16} className="text-muted-foreground shrink-0" />
                <div>
                  <div className="text-[11px] text-muted-foreground">Anterior</div>
                  <div className="text-xs font-semibold text-foreground">{pageDetail.prev_page.title}</div>
                </div>
              </button>
            ) : (
              <span />
            )}

            {pageDetail.next_page && (
              <button
                type="button"
                onClick={() => onNavigate(`${devBase}/${pageDetail.next_page!.slug}`)}
                className="flex items-center justify-end gap-2 rounded-lg border border-border bg-background px-4 py-2.5 text-right hover:border-primary/50"
              >
                <div>
                  <div className="text-[11px] text-muted-foreground">Próximo</div>
                  <div className="text-xs font-semibold text-foreground">{pageDetail.next_page.title}</div>
                </div>
                <IconArrowRight size={16} className="text-muted-foreground shrink-0" />
              </button>
            )}
          </div>
        </article>

        <aside className="hidden lg:block rounded-xl border border-border bg-card p-4 space-y-2.5 sticky top-20">
          <div className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
            Nesta página
          </div>
          {pageDetail.headings.length === 0 ? (
            <p className="text-xs text-muted-foreground">Sem subseções</p>
          ) : (
            <nav className="space-y-1">
              {pageDetail.headings.map((h) => (
                <a
                  key={h.anchor}
                  href={`#${h.anchor}`}
                  className={cn(
                    "block text-xs text-muted-foreground hover:text-primary transition-colors truncate",
                    h.level >= 3 ? "pl-3" : ""
                  )}
                >
                  {h.text}
                </a>
              ))}
            </nav>
          )}
        </aside>
      </div>
    );
  }

  const devBook = portal?.book ?? null;
  const firstGuideSlug =
    devBook?.loose_pages[0]?.slug ||
    devBook?.chapters.find((c) => c.pages.length > 0)?.pages[0]?.slug ||
    "inicio-rapido";

  return (
    <div className="max-w-5xl mx-auto space-y-10">
      {/* Hero estilo Prepari Developers */}
      <section className="rounded-2xl border border-border bg-card p-6 sm:p-10 space-y-5">
        <div className="inline-flex items-center gap-2 rounded-full border border-primary/30 bg-primary/10 px-3 py-1 text-xs font-semibold text-primary">
          <IconCode size={14} />
          <span>SoftForge para Desenvolvedores</span>
        </div>
        <div className="space-y-2 max-w-2xl">
          <h1 className="text-3xl sm:text-4xl font-bold tracking-tight text-foreground">
            Manual do Desenvolvedor &amp; Referência da API
          </h1>
          <p className="text-sm sm:text-base text-muted-foreground leading-relaxed">
            Integre aplicações, agentes autônomos e pipelines de dados ao SoftForge usando API REST OpenAPI 3.1, MCP nativo e guias práticos em PT-BR.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Button
            type="button"
            onClick={() => onNavigate(`${devBase}/${firstGuideSlug}`)}
            className="gap-2"
          >
            <IconBook2 size={16} />
            <span>Começar pelos Guias</span>
          </Button>
          <Button
            type="button"
            variant="outline"
            onClick={() => onNavigate(`${devBase}/referencia`)}
            className="gap-2"
          >
            <IconTerminal2 size={16} />
            <span>Referência da API (Scalar)</span>
          </Button>
          <Button
            type="button"
            variant="outline"
            onClick={() => onNavigate(`${devBase}/agentes`)}
            className="gap-2"
          >
            <IconRobot size={16} />
            <span>Guia para Agentes</span>
          </Button>
        </div>
      </section>

      {/* Seção Guias (2 colunas estilo Prepari) */}
      <section className="space-y-4">
        <div className="flex items-center justify-between border-b border-border pb-2.5">
          <div>
            <h2 className="text-lg font-bold text-foreground">Guias Técnicos</h2>
            <p className="text-xs text-muted-foreground">
              Capítulos do livro Manual do Desenvolvedor gerenciado no App Docs.
            </p>
          </div>
          {portal?.can_edit_admin && (
            <a
              href={`${adminOrigin}/doc/manual-dev`}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline"
            >
              <IconEdit size={14} />
              <span>Editar no Admin</span>
            </a>
          )}
        </div>

        {loading ? (
          <div className="py-10 text-center text-xs text-muted-foreground">Carregando guias...</div>
        ) : !devBook || (devBook.chapters.length === 0 && devBook.loose_pages.length === 0) ? (
          <div className="rounded-xl border border-border bg-card p-6 text-xs text-muted-foreground">
            Nenhum capítulo publicado ainda no Manual do Desenvolvedor.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {devBook.chapters.map((chapter) => (
              <div
                key={chapter.id}
                className="rounded-xl border border-border bg-card p-5 space-y-3"
              >
                <div className="space-y-1">
                  <h3 className="text-base font-bold text-foreground">{chapter.name}</h3>
                  {chapter.description && (
                    <p className="text-xs text-muted-foreground">{chapter.description}</p>
                  )}
                </div>
                <div className="space-y-1 pt-1">
                  {chapter.pages.map((pg) => (
                    <button
                      key={pg.id}
                      type="button"
                      onClick={() => onNavigate(`${devBase}/${pg.slug}`)}
                      className="w-full flex items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-left text-xs font-medium text-foreground hover:bg-muted transition-colors"
                    >
                      <span className="truncate">{pg.title}</span>
                      <IconArrowRight size={13} className="text-muted-foreground shrink-0" />
                    </button>
                  ))}
                </div>
              </div>
            ))}

            {devBook.loose_pages.length > 0 && (
              <div className="rounded-xl border border-border bg-card p-5 space-y-3">
                <h3 className="text-base font-bold text-foreground">Artigos Gerais</h3>
                <div className="space-y-1">
                  {devBook.loose_pages.map((pg) => (
                    <button
                      key={pg.id}
                      type="button"
                      onClick={() => onNavigate(`${devBase}/${pg.slug}`)}
                      className="w-full flex items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-left text-xs font-medium text-foreground hover:bg-muted transition-colors"
                    >
                      <span className="truncate">{pg.title}</span>
                      <IconArrowRight size={13} className="text-muted-foreground shrink-0" />
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </section>

      {/* Seção Recursos estilo Prepari */}
      <section className="space-y-4">
        <div className="border-b border-border pb-2.5">
          <h2 className="text-lg font-bold text-foreground">Recursos</h2>
          <p className="text-xs text-muted-foreground">
            Especificações abertas, console interativo e feeds dedicados para automação e IA.
          </p>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          <button
            type="button"
            onClick={() => onNavigate(`${devBase}/referencia`)}
            className="rounded-xl border border-border bg-card p-5 text-left space-y-2 hover:border-primary/50 transition-colors"
          >
            <div className="flex items-center gap-2 text-sm font-bold text-foreground">
              <IconTerminal2 size={17} className="text-primary" />
              <span>Referência da API (Scalar)</span>
            </div>
            <p className="text-xs text-muted-foreground">
              Explore endpoints, schemas e execute chamadas de teste diretamente no navegador.
            </p>
          </button>

          <a
            href="/developers/openapi.json"
            target="_blank"
            rel="noreferrer"
            className="rounded-xl border border-border bg-card p-5 text-left space-y-2 hover:border-primary/50 transition-colors"
          >
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-2 text-sm font-bold text-foreground">
                <IconFileCode size={17} className="text-primary" />
                <span>OpenAPI Spec (JSON)</span>
              </span>
              <IconExternalLink size={14} className="text-muted-foreground" />
            </div>
            <p className="text-xs text-muted-foreground">
              Contrato OpenAPI 3.1 vivo em formato JSON para SDKs, Insomnia e Postman.
            </p>
          </a>

          <a
            href="/developers/openapi.yaml"
            target="_blank"
            rel="noreferrer"
            className="rounded-xl border border-border bg-card p-5 text-left space-y-2 hover:border-primary/50 transition-colors"
          >
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-2 text-sm font-bold text-foreground">
                <IconDownload size={17} className="text-primary" />
                <span>OpenAPI Spec (YAML)</span>
              </span>
              <IconExternalLink size={14} className="text-muted-foreground" />
            </div>
            <p className="text-xs text-muted-foreground">
              Contrato OpenAPI 3.1 vivo em YAML para revisão e pipelines CI/CD.
            </p>
          </a>

          <button
            type="button"
            onClick={() => onNavigate(`${devBase}/agentes`)}
            className="rounded-xl border border-border bg-card p-5 text-left space-y-2 hover:border-primary/50 transition-colors"
          >
            <div className="flex items-center gap-2 text-sm font-bold text-foreground">
              <IconRobot size={17} className="text-primary" />
              <span>Guia de Integração para Agentes</span>
            </div>
            <p className="text-xs text-muted-foreground">
              Snippets MCP prontos para Antigravity, Claude, Codex, OpenCode e Hermes.
            </p>
          </button>

          <a
            href="/llms.txt"
            target="_blank"
            rel="noreferrer"
            className="rounded-xl border border-border bg-card p-5 text-left space-y-2 hover:border-primary/50 transition-colors"
          >
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-2 text-sm font-bold text-foreground">
                <IconSparkles size={17} className="text-primary" />
                <span>Documentação para LLMs (/llms.txt)</span>
              </span>
              <IconExternalLink size={14} className="text-muted-foreground" />
            </div>
            <p className="text-xs text-muted-foreground">
              Índice dinâmico em texto puro e /llms-full.txt apenas de docs públicos.
            </p>
          </a>
        </div>
      </section>

      {/* Bloco Início Rápido */}
      <section className="rounded-xl border border-border bg-card p-5 space-y-3">
        <div className="flex items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-bold text-foreground">Início Rápido</h2>
            <p className="text-xs text-muted-foreground">
              Autentique suas integrações enviando uma Chave de API no cabeçalho X-API-Key ou Bearer Token.
            </p>
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => void copyText("quick-curl", quickStartCurl)}
            className="h-8 gap-1.5 text-xs"
          >
            {copiedId === "quick-curl" ? <IconCheck size={14} className="text-primary" /> : <IconCopy size={14} />}
            <span>{copiedId === "quick-curl" ? "Copiado" : "Copiar cURL"}</span>
          </Button>
        </div>
        <pre className="rounded-lg border border-border bg-muted/40 p-3.5 font-mono text-xs overflow-x-auto text-foreground">
          <code>{quickStartCurl}</code>
        </pre>
      </section>
    </div>
  );
};
