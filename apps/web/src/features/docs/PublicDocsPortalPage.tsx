import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconArrowLeft,
  IconArrowRight,
  IconBook2,
  IconBooks,
  IconCode,
  IconEdit,
  IconFileText,
  IconFolder,
  IconLock,
  IconLogin,
  IconLogout,
  IconSearch,
  IconSparkles,
  IconWorld,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { useRouter } from "@/core/router";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { Modal } from "@/components/ui/modal";
import { useAuth } from "@/features/auth/AuthContext";
import { cn } from "@/lib/utils";
import {
  docsApi,
  type DocsBookTree,
  type DocsPageDetail,
  type DocsSearchHit,
  type DocsShelfDetail,
  type PublicDocsBootstrap,
  resolveSoftForgeAdminOrigin,
} from "./docsApi";
import { DevelopersPortalView, type DevelopersSubRoute } from "./components/DevelopersPortalPanel";
import { DocsMarkdownContent } from "./components/DocsMarkdownContent";

export function isPublicDocsHost(hostname: string): boolean {
  const clean = (hostname || "").trim().toLowerCase().split(":")[0];
  return clean.startsWith("docs.") || clean.startsWith("dev2-docs.") || clean.startsWith("dev-docs.");
}

export type PublicDocsRoute =
  | { basePrefix: string; view: "home" }
  | { basePrefix: string; view: "shelf"; shelfSlug: string }
  | { basePrefix: string; view: "book"; bookSlug: string }
  | { basePrefix: string; view: "page"; bookSlug: string; pageSlug: string }
  | { basePrefix: string; view: "developers"; devSub: DevelopersSubRoute };

export function parsePublicDocsRoute(segments: string[]): PublicDocsRoute {
  const clean = segments.filter(Boolean);
  const first = (clean[0] || "").toLowerCase();
  let basePrefix = "";
  let rest = clean;

  if (first === "portal-docs") {
    basePrefix = "/portal-docs";
    rest = clean.slice(1);
  }

  const head = (rest[0] || "").toLowerCase();
  if (!head) {
    return { basePrefix, view: "home" };
  }

  if (head === "developers" || head === "desenvolvedores" || head === "docs" || head === "manual") {
    const sub = rest[1] || "";
    const subLow = sub.toLowerCase();
    if (!sub) {
      return { basePrefix, view: "developers", devSub: { view: "landing" } };
    }
    if (subLow === "referencia" || subLow === "reference") {
      return { basePrefix, view: "developers", devSub: { view: "reference" } };
    }
    if (subLow === "agentes" || subLow === "agents") {
      return { basePrefix, view: "developers", devSub: { view: "agents" } };
    }
    return { basePrefix, view: "developers", devSub: { view: "page", pageSlug: sub } };
  }

  if ((head === "estantes" || head === "shelves") && rest[1]) {
    return { basePrefix, view: "shelf", shelfSlug: rest[1] };
  }

  if ((head === "livros" || head === "books") && rest[1]) {
    if (rest[2]) {
      return { basePrefix, view: "page", bookSlug: rest[1], pageSlug: rest[2] };
    }
    return { basePrefix, view: "book", bookSlug: rest[1] };
  }

  return { basePrefix, view: "home" };
}

export const PublicDocsPortalPage: React.FC = () => {
  const { segments, navigate } = useRouter();
  const { user, refreshUser, logout } = useAuth();
  const route = useMemo(() => parsePublicDocsRoute(segments), [segments]);
  const basePrefix = route.basePrefix;

  const [bootstrap, setBootstrap] = useState<PublicDocsBootstrap | null>(null);
  const [shelfDetail, setShelfDetail] = useState<DocsShelfDetail | null>(null);
  const [bookTree, setBookTree] = useState<DocsBookTree | null>(null);
  const [pageDetail, setPageDetail] = useState<DocsPageDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [restrictedError, setRestrictedError] = useState(false);

  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState<DocsSearchHit[]>([]);
  const [searchOpen, setSearchOpen] = useState(false);

  const [loginOpen, setLoginOpen] = useState(false);
  const [loginEmail, setLoginEmail] = useState("");
  const [loginPassword, setLoginPassword] = useState("");
  const [loginError, setLoginError] = useState<string | null>(null);
  const [loggingIn, setLoggingIn] = useState(false);

  const adminOrigin = useMemo(() => resolveSoftForgeAdminOrigin(), []);

  const loadRouteData = useCallback(async () => {
    setLoading(true);
    setRestrictedError(false);
    try {
      const boot = await docsApi.getPublicBootstrap();
      setBootstrap(boot);

      if (route.view === "shelf") {
        const sh = await docsApi.getPublicShelf(route.shelfSlug);
        setShelfDetail(sh);
        setBookTree(null);
        setPageDetail(null);
      } else if (route.view === "book") {
        const bk = await docsApi.getPublicBook(route.bookSlug);
        setBookTree(bk);
        setShelfDetail(null);
        setPageDetail(null);
      } else if (route.view === "page") {
        const [bk, pg] = await Promise.all([
          docsApi.getPublicBook(route.bookSlug),
          docsApi.getPublicPage(route.bookSlug, route.pageSlug),
        ]);
        setBookTree(bk);
        setPageDetail(pg);
        setShelfDetail(null);
      } else {
        setShelfDetail(null);
        setBookTree(null);
        setPageDetail(null);
      }
    } catch {
      setRestrictedError(true);
    } finally {
      setLoading(false);
    }
  }, [route]);

  useEffect(() => {
    void loadRouteData();
  }, [loadRouteData, user?.id]);

  useEffect(() => {
    const q = searchQuery.trim();
    if (q.length < 2) {
      setSearchResults([]);
      return;
    }
    const timer = window.setTimeout(() => {
      void docsApi
        .searchPublic(q)
        .then((res) => {
          setSearchResults(res.items || []);
          setSearchOpen(true);
        })
        .catch(() => {
          setSearchResults([]);
        });
    }, 220);
    return () => window.clearTimeout(timer);
  }, [searchQuery]);

  const handleLoginSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoggingIn(true);
    setLoginError(null);
    try {
      const res = await AXIOS_INSTANCE.post<{ access_token?: string; refresh_token?: string }>(
        "/api/v1/auth/login",
        { email: loginEmail.trim(), password: loginPassword }
      );
      if (res.data?.access_token && typeof localStorage !== "undefined") {
        localStorage.setItem("softforge_access_token", res.data.access_token);
      }
      if (res.data?.refresh_token && typeof localStorage !== "undefined") {
        localStorage.setItem("softforge_refresh_token", res.data.refresh_token);
      }
      await refreshUser();
      setLoginOpen(false);
      setLoginPassword("");
      await loadRouteData();
    } catch {
      setLoginError("Credenciais inválidas. Utilize sua conta cadastrada no SoftForge.");
    } finally {
      setLoggingIn(false);
    }
  };

  const handleOpenSearchHit = (hit: DocsSearchHit) => {
    setSearchOpen(false);
    setSearchQuery("");
    if (hit.entity_type === "shelf") {
      navigate(`${basePrefix}/estantes/${hit.slug}`);
    } else if (hit.entity_type === "book") {
      navigate(`${basePrefix}/livros/${hit.slug}`);
    } else if (hit.entity_type === "page" && hit.book_slug) {
      navigate(`${basePrefix}/livros/${hit.book_slug}/${hit.slug}`);
    }
  };

  const isAuthenticated = Boolean(bootstrap?.authenticated || user);
  const canEditAdmin = Boolean(bootstrap?.can_edit_admin);
  const displayName = bootstrap?.user_name || user?.full_name || bootstrap?.user_email || user?.email;

  return (
    <div className="min-h-screen bg-background text-foreground flex flex-col">
      {/* Cabeçalho Unificado do Portal Docs */}
      <header className="sticky top-0 z-40 border-b border-border bg-card/95 backdrop-blur">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-4">
          <div className="flex items-center gap-6">
            <button
              type="button"
              onClick={() => navigate(basePrefix || "/")}
              className="flex items-center gap-2.5 text-left"
            >
              <div className="h-9 w-9 rounded-lg bg-primary text-primary-foreground flex items-center justify-center shrink-0">
                <IconBooks size={19} stroke={1.8} />
              </div>
              <div>
                <div className="text-sm font-bold tracking-tight text-foreground">SoftForge Docs</div>
                <div className="text-[11px] text-muted-foreground hidden sm:block">
                  Base de Conhecimento &amp; Desenvolvedores
                </div>
              </div>
            </button>

            <nav className="hidden md:flex items-center gap-1">
              <button
                type="button"
                onClick={() => navigate(basePrefix || "/")}
                className={cn(
                  "rounded-md px-3 py-1.5 text-xs font-medium transition-colors",
                  route.view !== "developers"
                    ? "bg-muted text-foreground"
                    : "text-muted-foreground hover:text-foreground"
                )}
              >
                Estantes
              </button>
              <button
                type="button"
                onClick={() => navigate(`${basePrefix}/developers`)}
                className={cn(
                  "rounded-md px-3 py-1.5 text-xs font-medium transition-colors inline-flex items-center gap-1.5",
                  route.view === "developers"
                    ? "bg-muted text-foreground"
                    : "text-muted-foreground hover:text-foreground"
                )}
              >
                <IconCode size={14} />
                <span>Desenvolvedores</span>
              </button>
              <button
                type="button"
                onClick={() => navigate(`${basePrefix}/developers/referencia`)}
                className="rounded-md px-3 py-1.5 text-xs font-medium text-muted-foreground hover:text-foreground transition-colors"
              >
                Referência API
              </button>
            </nav>
          </div>

          <div className="flex items-center gap-2.5 flex-1 justify-end max-w-lg">
            <div className="relative flex-1 max-w-xs hidden sm:block">
              <ClearableInput
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                onClear={() => {
                  setSearchQuery("");
                  setSearchResults([]);
                  setSearchOpen(false);
                }}
                placeholder="Buscar em estantes, livros e páginas..."
                className="h-9 text-xs"
              />
              {searchOpen && searchResults.length > 0 && (
                <div className="absolute left-0 right-0 top-10 z-50 rounded-xl border border-border bg-card shadow-lg max-h-80 overflow-y-auto p-1.5 space-y-1">
                  {searchResults.map((hit) => (
                    <button
                      key={`${hit.entity_type}-${hit.id}`}
                      type="button"
                      onClick={() => handleOpenSearchHit(hit)}
                      className="w-full text-left rounded-lg px-3 py-2 hover:bg-muted transition-colors space-y-0.5"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-semibold text-foreground truncate">{hit.title}</span>
                        <span className="text-[10px] uppercase tracking-wider text-muted-foreground shrink-0">
                          {hit.entity_type === "shelf"
                            ? "Estante"
                            : hit.entity_type === "book"
                              ? "Livro"
                              : "Página"}
                        </span>
                      </div>
                      {hit.snippet && (
                        <p className="text-[11px] text-muted-foreground truncate">{hit.snippet}</p>
                      )}
                    </button>
                  ))}
                </div>
              )}
            </div>

            {isAuthenticated ? (
              <div className="flex items-center gap-2">
                {canEditAdmin && (
                  <a
                    href={`${adminOrigin}/doc/estantes`}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border bg-background px-3 text-xs font-medium text-foreground hover:bg-muted"
                  >
                    <IconEdit size={14} />
                    <span className="hidden sm:inline">Admin Docs</span>
                  </a>
                )}
                <span className="hidden lg:inline-flex items-center gap-1.5 rounded-md border border-border bg-muted/40 px-2.5 py-1 text-xs text-foreground">
                  <IconLock size={13} className="text-primary" />
                  <span className="max-w-[140px] truncate">{displayName}</span>
                </span>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    void logout().finally(() => {
                      void loadRouteData();
                    });
                  }}
                  className="h-8 gap-1 text-xs"
                  title="Sair"
                >
                  <IconLogout size={14} />
                  <span className="hidden sm:inline">Sair</span>
                </Button>
              </div>
            ) : (
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setLoginOpen(true)}
                className="h-8 gap-1.5 text-xs"
              >
                <IconLogin size={14} />
                <span>Entrar</span>
              </Button>
            )}
          </div>
        </div>
      </header>

      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 py-8">
        {route.view === "developers" ? (
          <DevelopersPortalView
            basePrefix={basePrefix}
            subRoute={route.devSub}
            authenticated={isAuthenticated}
            onNavigate={navigate}
            onOpenLogin={() => setLoginOpen(true)}
          />
        ) : loading ? (
          <div className="py-16 text-center text-sm text-muted-foreground">Carregando acervo...</div>
        ) : restrictedError ? (
          <div className="max-w-lg mx-auto my-12 rounded-xl border border-border bg-card p-6 text-center space-y-3">
            <div className="mx-auto h-11 w-11 rounded-full bg-muted flex items-center justify-center text-muted-foreground">
              <IconLock size={22} />
            </div>
            <h2 className="text-base font-bold text-foreground">Conteúdo restrito ou não encontrado</h2>
            <p className="text-xs text-muted-foreground">
              Este livro ou página pode ser de acesso interno corporativo. Entre com sua conta SoftForge para liberar os acervos do seu workspace.
            </p>
            <div className="flex items-center justify-center gap-2 pt-2">
              <Button type="button" variant="outline" size="sm" onClick={() => navigate(basePrefix || "/")}>
                Ir para Estantes
              </Button>
              {!isAuthenticated && (
                <Button type="button" size="sm" onClick={() => setLoginOpen(true)}>
                  Entrar
                </Button>
              )}
            </div>
          </div>
        ) : route.view === "shelf" && shelfDetail ? (
          <div className="space-y-6">
            <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 border-b border-border pb-4">
              <div className="space-y-1">
                <button
                  type="button"
                  onClick={() => navigate(basePrefix || "/")}
                  className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground"
                >
                  <IconArrowLeft size={13} />
                  <span>Todas as Estantes</span>
                </button>
                <div className="flex items-center gap-2.5">
                  <h1 className="text-2xl font-bold tracking-tight text-foreground">{shelfDetail.name}</h1>
                  <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
                    {shelfDetail.visibility === "public" ? <IconWorld size={14} /> : <IconLock size={14} />}
                    <span>{shelfDetail.visibility === "public" ? "Pública" : "Interna"}</span>
                  </span>
                </div>
                {shelfDetail.description && (
                  <p className="text-sm text-muted-foreground">{shelfDetail.description}</p>
                )}
              </div>
            </div>

            {shelfDetail.books.length === 0 ? (
              <div className="rounded-xl border border-border bg-card p-8 text-center text-xs text-muted-foreground">
                Nenhum livro disponível nesta estante para o seu nível de acesso.
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
                {shelfDetail.books.map((bk) => (
                  <button
                    key={bk.id}
                    type="button"
                    onClick={() => navigate(`${basePrefix}/livros/${bk.slug}`)}
                    className="rounded-xl border border-border bg-card overflow-hidden text-left hover:border-primary/50 transition-colors flex flex-col"
                  >
                    {bk.cover_url ? (
                      <img src={bk.cover_url} alt={bk.name} className="h-36 w-full object-cover border-b border-border bg-muted" />
                    ) : (
                      <div className="h-24 w-full bg-muted/40 border-b border-border flex items-center justify-center text-muted-foreground">
                        <IconBook2 size={28} stroke={1.4} />
                      </div>
                    )}
                    <div className="p-4 space-y-2 flex-1 flex flex-col justify-between">
                      <div className="space-y-1">
                        <div className="flex items-center justify-between gap-2">
                          <h2 className="text-sm font-bold text-foreground">{bk.name}</h2>
                          {bk.visibility === "internal" && <IconLock size={13} className="text-muted-foreground shrink-0" />}
                        </div>
                        {bk.description && (
                          <p className="text-xs text-muted-foreground line-clamp-2">{bk.description}</p>
                        )}
                      </div>
                      <div className="text-[11px] font-mono text-muted-foreground pt-2 border-t border-border/60">
                        {bk.pages_count} página(s)
                      </div>
                    </div>
                  </button>
                ))}
              </div>
            )}
          </div>
        ) : route.view === "book" && bookTree ? (
          <div className="max-w-4xl mx-auto space-y-6">
            <div className="border-b border-border pb-4 flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3">
              <div className="space-y-1">
                <button
                  type="button"
                  onClick={() => navigate(basePrefix || "/")}
                  className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground"
                >
                  <IconArrowLeft size={13} />
                  <span>Voltar ao acervo</span>
                </button>
                <div className="flex items-center gap-2.5">
                  <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-foreground">{bookTree.name}</h1>
                  <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
                    {bookTree.visibility === "public" ? <IconWorld size={14} /> : <IconLock size={14} />}
                    <span>{bookTree.visibility === "public" ? "Público" : "Interno"}</span>
                  </span>
                </div>
                {bookTree.description && <p className="text-sm text-muted-foreground">{bookTree.description}</p>}
              </div>
              {bookTree.is_developer_manual && (
                <Button
                  type="button"
                  size="sm"
                  onClick={() => navigate(`${basePrefix}/developers`)}
                  className="gap-1.5"
                >
                  <IconCode size={15} />
                  <span>Abrir Portal /developers</span>
                </Button>
              )}
            </div>

            <div className="space-y-4">
              {bookTree.loose_pages.length > 0 && (
                <div className="rounded-xl border border-border bg-card p-5 space-y-2">
                  <div className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                    Páginas Diretas
                  </div>
                  <div className="divide-y divide-border/60">
                    {bookTree.loose_pages.map((pg) => (
                      <button
                        key={pg.id}
                        type="button"
                        onClick={() => navigate(`${basePrefix}/livros/${bookTree.slug}/${pg.slug}`)}
                        className="w-full py-2.5 flex items-center justify-between gap-3 text-left hover:text-primary transition-colors"
                      >
                        <div className="flex items-center gap-2.5 min-w-0">
                          <IconFileText size={16} className="text-muted-foreground shrink-0" />
                          <div className="min-w-0">
                            <div className="text-sm font-medium text-foreground truncate">{pg.title}</div>
                            {pg.summary && <div className="text-xs text-muted-foreground truncate">{pg.summary}</div>}
                          </div>
                        </div>
                        <IconArrowRight size={14} className="text-muted-foreground shrink-0" />
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {bookTree.chapters.map((ch) => (
                <div key={ch.id} className="rounded-xl border border-border bg-card p-5 space-y-2">
                  <div className="flex items-center gap-2">
                    <IconFolder size={17} className="text-primary" />
                    <h2 className="text-base font-bold text-foreground">{ch.name}</h2>
                  </div>
                  {ch.description && <p className="text-xs text-muted-foreground">{ch.description}</p>}
                  <div className="divide-y divide-border/60 pt-1">
                    {ch.pages.map((pg) => (
                      <button
                        key={pg.id}
                        type="button"
                        onClick={() => navigate(`${basePrefix}/livros/${bookTree.slug}/${pg.slug}`)}
                        className="w-full py-2.5 flex items-center justify-between gap-3 text-left hover:text-primary transition-colors"
                      >
                        <div className="flex items-center gap-2.5 min-w-0">
                          <IconFileText size={16} className="text-muted-foreground shrink-0" />
                          <div className="min-w-0">
                            <div className="text-sm font-medium text-foreground truncate">{pg.title}</div>
                            {pg.summary && <div className="text-xs text-muted-foreground truncate">{pg.summary}</div>}
                          </div>
                        </div>
                        <IconArrowRight size={14} className="text-muted-foreground shrink-0" />
                      </button>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
        ) : route.view === "page" && pageDetail && bookTree ? (
          <div className="grid grid-cols-1 lg:grid-cols-[260px_minmax(0,1fr)_220px] gap-6 items-start">
            <aside className="rounded-xl border border-border bg-card p-4 space-y-4 lg:sticky lg:top-20 max-h-[80vh] overflow-y-auto">
              <button
                type="button"
                onClick={() => navigate(`${basePrefix}/livros/${bookTree.slug}`)}
                className="inline-flex items-center gap-1.5 text-xs font-bold text-primary hover:underline"
              >
                <IconBook2 size={15} />
                <span className="truncate">{bookTree.name}</span>
              </button>

              {bookTree.loose_pages.length > 0 && (
                <div className="space-y-1">
                  {bookTree.loose_pages.map((pg) => (
                    <button
                      key={pg.id}
                      type="button"
                      onClick={() => navigate(`${basePrefix}/livros/${bookTree.slug}/${pg.slug}`)}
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

              {bookTree.chapters.map((ch) => (
                <div key={ch.id} className="space-y-1.5">
                  <div className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground px-2">
                    {ch.name}
                  </div>
                  <div className="space-y-0.5">
                    {ch.pages.map((pg) => (
                      <button
                        key={pg.id}
                        type="button"
                        onClick={() => navigate(`${basePrefix}/livros/${bookTree.slug}/${pg.slug}`)}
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
                  <div className="text-xs text-muted-foreground flex flex-wrap items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => navigate(`${basePrefix}/livros/${bookTree.slug}`)}
                      className="hover:text-foreground"
                    >
                      {bookTree.name}
                    </button>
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
                  {pageDetail.summary && <p className="text-sm text-muted-foreground">{pageDetail.summary}</p>}
                </div>

                {canEditAdmin && (
                  <a
                    href={`${adminOrigin}/doc/livros`}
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
                onNavigateLink={(href) => navigate(href)}
              />

              <div className="pt-6 border-t border-border flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3">
                {pageDetail.prev_page ? (
                  <button
                    type="button"
                    onClick={() => navigate(`${basePrefix}/livros/${bookTree.slug}/${pageDetail.prev_page!.slug}`)}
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
                    onClick={() => navigate(`${basePrefix}/livros/${bookTree.slug}/${pageDetail.next_page!.slug}`)}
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
        ) : (
          <div className="space-y-8">
            {/* Banner Portal de Desenvolvedores */}
            <section className="rounded-2xl border border-border bg-card p-6 flex flex-col md:flex-row md:items-center justify-between gap-4">
              <div className="space-y-1.5 max-w-2xl">
                <div className="inline-flex items-center gap-1.5 text-xs font-semibold text-primary">
                  <IconSparkles size={14} />
                  <span>API REST, OpenAPI 3.1, Scalar &amp; MCP</span>
                </div>
                <h1 className="text-2xl font-bold tracking-tight text-foreground">
                  Central de Documentação SoftForge
                </h1>
                <p className="text-xs sm:text-sm text-muted-foreground">
                  Navegue pelas estantes públicas e internas do workspace ou acesse diretamente o Manual do Desenvolvedor.
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="button"
                  onClick={() => navigate(`${basePrefix}/developers`)}
                  className="gap-2"
                >
                  <IconCode size={16} />
                  <span>Manual do Desenvolvedor (/developers)</span>
                </Button>
                {!isAuthenticated && (
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => setLoginOpen(true)}
                    className="gap-1.5"
                  >
                    <IconLock size={15} />
                    <span>Acessar acervo interno</span>
                  </Button>
                )}
              </div>
            </section>

            {/* Grid de Estantes Estilo BookStack */}
            <section className="space-y-4">
              <div className="flex items-center justify-between border-b border-border pb-2.5">
                <h2 className="text-lg font-bold text-foreground">
                  Estantes ({bootstrap?.total_shelves ?? 0})
                </h2>
                <span className="text-xs text-muted-foreground">
                  {bootstrap?.total_books ?? 0} livros · {bootstrap?.total_pages ?? 0} páginas
                </span>
              </div>

              {!bootstrap || bootstrap.shelves.length === 0 ? (
                <div className="rounded-xl border border-border bg-card p-8 text-center text-xs text-muted-foreground">
                  Nenhuma estante disponível no momento.
                </div>
              ) : (
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
                  {bootstrap.shelves.map((shelf) => (
                    <div
                      key={shelf.id}
                      className="rounded-xl border border-border bg-card overflow-hidden flex flex-col"
                    >
                      <button
                        type="button"
                        onClick={() => navigate(`${basePrefix}/estantes/${shelf.slug}`)}
                        className="text-left group"
                      >
                        {shelf.cover_url ? (
                          <img
                            src={shelf.cover_url}
                            alt={shelf.name}
                            className="h-36 w-full object-cover border-b border-border bg-muted"
                          />
                        ) : (
                          <div className="h-24 w-full bg-muted/40 border-b border-border flex items-center justify-center text-muted-foreground">
                            <IconBooks size={28} stroke={1.4} />
                          </div>
                        )}
                        <div className="p-4 pb-2 space-y-1">
                          <div className="flex items-center justify-between gap-2">
                            <h3 className="text-base font-bold text-foreground group-hover:text-primary transition-colors">
                              {shelf.name}
                            </h3>
                            <span className="inline-flex items-center gap-1 text-[11px] text-muted-foreground shrink-0">
                              {shelf.visibility === "public" ? (
                                <IconWorld size={13} />
                              ) : (
                                <IconLock size={13} />
                              )}
                              <span>{shelf.visibility === "public" ? "Pública" : "Interna"}</span>
                            </span>
                          </div>
                          {shelf.description && (
                            <p className="text-xs text-muted-foreground line-clamp-2">
                              {shelf.description}
                            </p>
                          )}
                        </div>
                      </button>

                      <div className="px-4 pb-4 pt-2 space-y-1.5 flex-1">
                        {shelf.books.slice(0, 5).map((bk) => (
                          <button
                            key={bk.id}
                            type="button"
                            onClick={() => navigate(`${basePrefix}/livros/${bk.slug}`)}
                            className="w-full flex items-center justify-between gap-2 rounded-md border border-border/60 bg-background px-2.5 py-1.5 text-left text-xs hover:border-primary/40 transition-colors"
                          >
                            <span className="inline-flex items-center gap-1.5 truncate font-medium text-foreground">
                              <IconBook2 size={13} className="text-primary shrink-0" />
                              <span className="truncate">{bk.name}</span>
                            </span>
                            <span className="text-[11px] font-mono text-muted-foreground shrink-0">
                              {bk.pages_count} pág.
                            </span>
                          </button>
                        ))}
                        {shelf.books.length === 0 && (
                          <p className="text-[11px] text-muted-foreground italic">Sem livros visíveis</p>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>

            {/* Livros Soltos (sem Estante) visíveis ao usuário */}
            {bootstrap && bootstrap.uncategorized_books.length > 0 && (
              <section className="space-y-3">
                <div className="border-b border-border pb-2">
                  <h2 className="text-base font-bold text-foreground">Livros fora de estantes</h2>
                </div>
                <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                  {bootstrap.uncategorized_books.map((bk) => (
                    <button
                      key={bk.id}
                      type="button"
                      onClick={() => navigate(`${basePrefix}/livros/${bk.slug}`)}
                      className="rounded-xl border border-border bg-card p-4 text-left hover:border-primary/50 transition-colors space-y-1"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-sm font-bold text-foreground">{bk.name}</span>
                        <IconLock size={13} className="text-muted-foreground shrink-0" />
                      </div>
                      {bk.description && (
                        <p className="text-xs text-muted-foreground line-clamp-2">{bk.description}</p>
                      )}
                      <div className="text-[11px] font-mono text-muted-foreground pt-1">
                        {bk.pages_count} página(s)
                      </div>
                    </button>
                  ))}
                </div>
              </section>
            )}
          </div>
        )}
      </main>

      <Modal
        open={loginOpen}
        onClose={() => setLoginOpen(false)}
        title="Entrar no Portal Docs"
        subtitle="Use sua conta SoftForge para visualizar acervos internos do seu workspace."
        icon={<IconLock size={18} className="text-primary" />}
        size="sm"
      >
        <form onSubmit={(e) => void handleLoginSubmit(e)} className="space-y-4">
          {loginError && (
            <div className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive">
              {loginError}
            </div>
          )}
          <div className="space-y-1.5">
            <label className="text-xs font-medium text-foreground">E-mail</label>
            <input
              type="email"
              required
              value={loginEmail}
              onChange={(e) => setLoginEmail(e.target.value)}
              placeholder="nome@empresa.com.br"
              className="w-full h-9 rounded-md border border-input bg-background px-3 text-xs focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
            />
          </div>
          <div className="space-y-1.5">
            <label className="text-xs font-medium text-foreground">Senha</label>
            <input
              type="password"
              required
              value={loginPassword}
              onChange={(e) => setLoginPassword(e.target.value)}
              placeholder="••••••••"
              className="w-full h-9 rounded-md border border-input bg-background px-3 text-xs focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" size="sm" onClick={() => setLoginOpen(false)}>
              Cancelar
            </Button>
            <Button type="submit" size="sm" disabled={loggingIn} className="gap-1.5">
              <IconSearch size={14} className="hidden" />
              <span>{loggingIn ? "Entrando..." : "Entrar"}</span>
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
};

export default PublicDocsPortalPage;
