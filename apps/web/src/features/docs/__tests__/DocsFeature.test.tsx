import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/core/i18n";
import { RouterProvider } from "@/core/router";
import {
  getRegisteredApps,
  getRegisteredFeatures,
  resolveFeatureBySlug,
} from "@/features/registry";
import { DocsAdminView } from "../DocsAdminView";
import { PublicDocsPortalPage, parsePublicDocsRoute } from "../PublicDocsPortalPage";
import {
  docsApi,
  type DocsBookTree,
  type DocsBootstrap,
  type DocsPageDetail,
  type PublicDevelopersPortal,
  type PublicDocsBootstrap,
  resolveDocsPortalTargetUrl,
} from "../docsApi";
import * as apiClient from "@/lib/api-client";

const mockAuthState: {
  user: { id: string; full_name: string; email: string } | null;
} = {
  user: null,
};

const mockWorkspace = {
  id: "ws-docs-1",
  name: "SoftForge",
  slug: "softforge",
  owner_id: "user-1",
  role: "owner" as const,
  created_at: "2026-11-20T10:00:00Z",
};

vi.mock("@/features/auth/AuthContext", () => ({
  useAuth: () => ({
    user: mockAuthState.user,
    refreshUser: vi.fn(),
    logout: vi.fn(),
  }),
  AuthProvider: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}));

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({
    activeWorkspace: mockWorkspace,
    workspaces: [mockWorkspace],
    setActiveWorkspace: vi.fn(),
    createWorkspace: vi.fn(),
  }),
  useOptionalWorkspaces: () => ({
    activeWorkspace: mockWorkspace,
    workspaces: [mockWorkspace],
    setActiveWorkspace: vi.fn(),
    createWorkspace: vi.fn(),
  }),
}));

const samplePublicBootstrap: PublicDocsBootstrap = {
  authenticated: false,
  can_edit_admin: false,
  user_name: null,
  user_email: null,
  shelves: [
    {
      id: "sh-pub-1",
      workspace_id: "ws-docs-1",
      slug: "softforge",
      name: "SoftForge",
      description: "Documentação oficial da plataforma",
      visibility: "public",
      sort_order: 1,
      tags: ["oficial"],
      is_active: true,
      books_count: 1,
      books: [
        {
          id: "bk-dev-1",
          slug: "manual-do-desenvolvedor",
          name: "Manual do Desenvolvedor",
          description: "Guias da plataforma",
          visibility: "public",
          is_developer_manual: true,
          pages_count: 1,
        },
      ],
      created_at: "2026-11-20T10:00:00Z",
      updated_at: "2026-11-20T10:00:00Z",
    },
  ],
  uncategorized_books: [],
  developer_book: null,
  total_shelves: 1,
  total_books: 1,
  total_pages: 1,
};

const sampleBookTree: DocsBookTree = {
  id: "bk-dev-1",
  workspace_id: "ws-docs-1",
  slug: "manual-do-desenvolvedor",
  name: "Manual do Desenvolvedor",
  description: "Guias técnicos em PT-BR",
  visibility: "public",
  is_developer_manual: true,
  sort_order: 1,
  tags: [],
  is_active: true,
  shelf_ids: ["sh-pub-1"],
  shelf_slugs: ["softforge"],
  chapters_count: 1,
  pages_count: 1,
  chapters: [
    {
      id: "ch-1",
      workspace_id: "ws-docs-1",
      book_id: "bk-dev-1",
      slug: "primeiros-passos",
      name: "Primeiros Passos",
      description: "Fundamentos do SoftForge",
      sort_order: 1,
      tags: [],
      pages: [
        {
          id: "pg-1",
          workspace_id: "ws-docs-1",
          book_id: "bk-dev-1",
          chapter_id: "ch-1",
          slug: "inicio-rapido",
          title: "Início Rápido",
          summary: "Subindo o ambiente local em minutos",
          visibility: "public",
          status: "published",
          sort_order: 1,
          tags: ["setup"],
          current_revision_number: 2,
          view_count: 10,
          created_at: "2026-11-20T10:00:00Z",
          updated_at: "2026-11-20T10:00:00Z",
        },
      ],
      created_at: "2026-11-20T10:00:00Z",
      updated_at: "2026-11-20T10:00:00Z",
    },
  ],
  loose_pages: [],
  created_at: "2026-11-20T10:00:00Z",
  updated_at: "2026-11-20T10:00:00Z",
};

const sampleDevPortal: PublicDevelopersPortal = {
  authenticated: false,
  can_edit_admin: false,
  book: sampleBookTree,
  openapi_json_url: "/developers/openapi.json",
  openapi_yaml_url: "/developers/openapi.yaml",
  llms_txt_url: "/llms.txt",
  llms_full_txt_url: "/llms-full.txt",
  mcp_endpoint_url: "/api/v1/mcp",
};

const samplePageDetail: DocsPageDetail = {
  id: "pg-1",
  workspace_id: "ws-docs-1",
  book_id: "bk-dev-1",
  book_slug: "manual-do-desenvolvedor",
  book_name: "Manual do Desenvolvedor",
  book_visibility: "public",
  chapter_id: "ch-1",
  chapter_name: "Primeiros Passos",
  slug: "inicio-rapido",
  title: "Início Rápido",
  summary: "Subindo o ambiente local em minutos",
  content_md: "## Pré-requisitos\n\nExecute `docker compose up` para iniciar o sandbox.",
  visibility: "public",
  status: "published",
  sort_order: 1,
  tags: ["setup"],
  current_revision_number: 2,
  view_count: 10,
  revisions_count: 2,
  headings: [{ level: 2, text: "Pré-requisitos", anchor: "pr-requisitos" }],
  prev_page: null,
  next_page: null,
  created_at: "2026-11-20T10:00:00Z",
  updated_at: "2026-11-20T10:00:00Z",
};

const sampleAdminBootstrap: DocsBootstrap = {
  workspace_id: "ws-docs-1",
  shelves: [
    {
      id: "sh-int-1",
      workspace_id: "ws-docs-1",
      slug: "operacoes-redepronta",
      name: "Operações Redepronta",
      description: "Procedimentos internos",
      visibility: "internal",
      sort_order: 1,
      tags: ["bookstack"],
      is_active: true,
      books_count: 1,
      books: [
        {
          id: "bk-dev-1",
          slug: "manual-do-desenvolvedor",
          name: "Manual do Desenvolvedor",
          description: "Guias técnicos em PT-BR",
          visibility: "public",
          is_developer_manual: true,
          pages_count: 1,
        },
      ],
      created_at: "2026-11-20T10:00:00Z",
      updated_at: "2026-11-20T10:00:00Z",
    },
  ],
  books: [
    {
      id: "bk-dev-1",
      workspace_id: "ws-docs-1",
      slug: "manual-do-desenvolvedor",
      name: "Manual do Desenvolvedor",
      description: "Guias técnicos em PT-BR",
      visibility: "public",
      is_developer_manual: true,
      sort_order: 1,
      tags: [],
      is_active: true,
      shelf_ids: ["sh-int-1"],
      shelf_slugs: ["operacoes-redepronta"],
      chapters_count: 1,
      pages_count: 1,
      created_at: "2026-11-20T10:00:00Z",
      updated_at: "2026-11-20T10:00:00Z",
    },
  ],
  recent_pages: [],
  stats: {
    total_shelves: 1,
    total_books: 1,
    total_chapters: 1,
    total_pages: 1,
    public_pages: 1,
    internal_pages: 0,
    draft_pages: 0,
  },
};

describe("App Docs — Registry, Portal Público & Admin", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockAuthState.user = null;
    window.history.replaceState(null, "", "/");
  });

  afterEach(() => {
    cleanup();
  });

  it("registra o App Docs (/doc/estantes, /doc/livros, /doc/manual-dev, /doc/busca) no registry.tsx", () => {
    const features = getRegisteredFeatures();
    const apps = getRegisteredApps(features);
    const docsApp = apps.find((a) => a.id === "docs");
    expect(docsApp).toBeDefined();
    expect(docsApp?.slug).toBe("doc");
    expect(docsApp?.features.map((f) => f.id)).toEqual([
      "docs",
      "docs_livros",
      "docs_busca",
      "docs_manual_dev",
    ]);
    expect(resolveFeatureBySlug("estantes", features, "docs")?.id).toBe("docs");
    expect(resolveFeatureBySlug("manual-dev", features, "docs")?.id).toBe("docs_manual_dev");
  });

  it("interpreta corretamente todas as rotas do portal público BookStack e /developers", () => {
    expect(parsePublicDocsRoute([])).toEqual({ basePrefix: "", view: "home" });
    expect(parsePublicDocsRoute(["estantes", "softforge"])).toEqual({
      basePrefix: "",
      view: "shelf",
      shelfSlug: "softforge",
    });
    expect(parsePublicDocsRoute(["livros", "manual-do-desenvolvedor"])).toEqual({
      basePrefix: "",
      view: "book",
      bookSlug: "manual-do-desenvolvedor",
    });
    expect(
      parsePublicDocsRoute(["livros", "manual-do-desenvolvedor", "inicio-rapido"])
    ).toEqual({
      basePrefix: "",
      view: "page",
      bookSlug: "manual-do-desenvolvedor",
      pageSlug: "inicio-rapido",
    });
    expect(parsePublicDocsRoute(["developers"])).toEqual({
      basePrefix: "",
      view: "developers",
      devSub: { view: "landing" },
    });
    expect(parsePublicDocsRoute(["desenvolvedores", "referencia"])).toEqual({
      basePrefix: "",
      view: "developers",
      devSub: { view: "reference" },
    });
    expect(parsePublicDocsRoute(["portal-docs", "developers", "agentes"])).toEqual({
      basePrefix: "/portal-docs",
      view: "developers",
      devSub: { view: "agents" },
    });
    expect(parsePublicDocsRoute(["developers", "inicio-rapido"])).toEqual({
      basePrefix: "",
      view: "developers",
      devSub: { view: "page", pageSlug: "inicio-rapido" },
    });
  });

  it("renderiza home anônima do portal Docs, /developers estilo Prepari e abas dos 5 agentes MCP", async () => {
    vi.spyOn(docsApi, "getPublicBootstrap").mockResolvedValue(samplePublicBootstrap);
    vi.spyOn(docsApi, "getPublicDevelopers").mockResolvedValue(sampleDevPortal);

    render(
      <I18nProvider>
        <RouterProvider>
          <PublicDocsPortalPage />
        </RouterProvider>
      </I18nProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Central de Documentação SoftForge")).toBeInTheDocument();
    });
    expect(screen.getByText("SoftForge")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Entrar/i })).toBeInTheDocument();

    // Navega para /developers estilo Prepari
    fireEvent.click(screen.getByRole("button", { name: /Manual do Desenvolvedor \(\/developers\)/i }));
    await waitFor(() => {
      expect(
        screen.getByText("Manual do Desenvolvedor & Referência da API")
      ).toBeInTheDocument();
    });
    expect(screen.getByText("Guias Técnicos")).toBeInTheDocument();
    expect(screen.getByText("Recursos")).toBeInTheDocument();
    expect(screen.getByText("OpenAPI Spec (JSON)")).toBeInTheDocument();
    expect(screen.getByText("Documentação para LLMs (/llms.txt)")).toBeInTheDocument();

    // Abre /developers/agentes e valida os 5 agentes MCP
    fireEvent.click(screen.getByRole("button", { name: /Guia de Integração para Agentes/i }));
    await waitFor(() => {
      expect(
        screen.getByText("Integração Nativa para Agentes de IA (MCP & LLMs)")
      ).toBeInTheDocument();
    });
    for (const agentName of ["Antigravity", "Claude Code", "Codex", "OpenCode", "Hermes"]) {
      expect(screen.getByRole("tab", { name: agentName })).toBeInTheDocument();
    }
    fireEvent.click(screen.getByRole("tab", { name: "Claude Code" }));
    expect(screen.getByText(/claude mcp add --transport http softforge/i)).toBeInTheDocument();
  });

  it("desbloqueia link Admin Docs e estante interna quando autenticado no portal", async () => {
    mockAuthState.user = {
      id: "user-1",
      full_name: "Operador SoftForge",
      email: "op@redepronta.com",
    };
    vi.spyOn(docsApi, "getPublicBootstrap").mockResolvedValue({
      ...samplePublicBootstrap,
      authenticated: true,
      can_edit_admin: true,
      user_name: "Operador SoftForge",
      shelves: [
        ...samplePublicBootstrap.shelves,
        {
          ...samplePublicBootstrap.shelves[0],
          id: "sh-int-1",
          slug: "infra-interna",
          name: "Infraestrutura Interna",
          visibility: "internal",
        },
      ],
      total_shelves: 2,
    });

    render(
      <I18nProvider>
        <RouterProvider>
          <PublicDocsPortalPage />
        </RouterProvider>
      </I18nProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Infraestrutura Interna")).toBeInTheDocument();
    });
    expect(screen.getByText("Admin Docs")).toBeInTheDocument();
  });

  it("renderiza DocsAdminView sem barra redundante, alterna Grade/Lista, faz drill-down em estante e abre editor Split-View", async () => {
    window.localStorage.clear();
    window.history.replaceState(null, "", "/doc/estantes");
    vi.spyOn(docsApi, "getBootstrap").mockResolvedValue(sampleAdminBootstrap);
    vi.spyOn(docsApi, "getBookTree").mockResolvedValue(sampleBookTree);
    vi.spyOn(docsApi, "getPageDetail").mockResolvedValue(samplePageDetail);

    const { unmount } = render(
      <I18nProvider>
        <RouterProvider>
          <DocsAdminView />
        </RouterProvider>
      </I18nProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Operações Redepronta")).toBeInTheDocument();
    });

    // Topo enxuto: sem barra redundante com a sidebar e sem botão Voltar
    expect(screen.queryByRole("button", { name: /^Livros$/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /^Manual Dev$/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /^Busca$/i })).toBeNull();
    expect(screen.queryByText(/Voltar para lista/i)).toBeNull();

    // Inicia em modo Grade (oculta seletor de colunas)
    const gridBtn = screen.getByRole("button", { name: "Grade" });
    const listBtn = screen.getByRole("button", { name: "Lista" });
    expect(gridBtn).toHaveAttribute("aria-pressed", "true");
    expect(screen.queryByRole("button", { name: "Selecionar colunas da grade" })).toBeNull();

    // Alterna para modo Lista (exibe tabela canônica e seletor de colunas) e persiste no localStorage
    fireEvent.click(listBtn);
    expect(listBtn).toHaveAttribute("aria-pressed", "true");
    expect(window.localStorage.getItem("softforge_docs_shelves_view_mode")).toBe("list");
    expect(
      screen.getByRole("button", { name: "Selecionar colunas da grade" })
    ).toBeInTheDocument();

    // Volta para Grade
    fireEvent.click(gridBtn);
    expect(gridBtn).toHaveAttribute("aria-pressed", "true");
    expect(window.localStorage.getItem("softforge_docs_shelves_view_mode")).toBe("grid");

    // Abre modal de criação de estante
    fireEvent.click(screen.getByRole("button", { name: /Nova Estante/i }));
    await waitFor(() => {
      expect(screen.getByText("Livros vinculados (M:N)")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: /Cancelar/i }));

    // Clica na estante -> drill-down em /doc/estantes/operacoes-redepronta exibindo os livros dela
    fireEvent.click(screen.getByText("Operações Redepronta"));
    await waitFor(() => {
      expect(window.location.pathname).toBe("/doc/estantes/operacoes-redepronta");
      expect(screen.getByText("Manual do Desenvolvedor")).toBeInTheDocument();
    });

    // + Novo Livro dentro da estante já pré-marca a estante no modal
    fireEvent.click(screen.getByRole("button", { name: /Novo Livro/i }));
    await waitFor(() => {
      expect(screen.getByText("Estantes associadas")).toBeInTheDocument();
    });
    const shelfCheckbox = screen.getByRole("checkbox", { name: /Operações Redepronta/i });
    expect(shelfCheckbox).toBeChecked();
    fireEvent.click(screen.getByRole("button", { name: /Cancelar/i }));

    // Clica no livro da estante -> abre árvore do livro e editor Split-View
    fireEvent.click(screen.getByText("Manual do Desenvolvedor"));
    await waitFor(() => {
      expect(window.location.pathname).toBe(
        "/doc/estantes/operacoes-redepronta/manual-do-desenvolvedor"
      );
      expect(screen.getByText("Primeiros Passos")).toBeInTheDocument();
    });
    expect(screen.queryByText(/Voltar para lista/i)).toBeNull();

    fireEvent.click(screen.getByText("Início Rápido"));
    await waitFor(() => {
      expect(screen.getByText(/Editando: Início Rápido/i)).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: /Split-View/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Inserir do Arquivos/i })).toBeInTheDocument();

    unmount();

    // Em /doc/livros também inicia em Grade por padrão e alterna para Lista
    window.history.replaceState(null, "", "/doc/livros");
    render(
      <I18nProvider>
        <RouterProvider>
          <DocsAdminView />
        </RouterProvider>
      </I18nProvider>
    );
    await waitFor(() => {
      expect(screen.getByText("Manual do Desenvolvedor")).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: "Grade" })).toHaveAttribute("aria-pressed", "true");
  });

  it("resolve URL contextual e sincroniza sessão silenciosamente ao abrir Portal Docs", async () => {
    expect(
      resolveDocsPortalTargetUrl("https://docs.redepronta.com", { section: "estantes" })
    ).toBe("https://docs.redepronta.com/");
    expect(
      resolveDocsPortalTargetUrl("https://docs.redepronta.com/", {
        section: "estantes",
        shelfSlug: "operacoes-redepronta",
      })
    ).toBe("https://docs.redepronta.com/estantes/operacoes-redepronta");
    expect(
      resolveDocsPortalTargetUrl("https://docs.redepronta.com", {
        section: "livros",
        bookSlug: "manual-do-desenvolvedor",
      })
    ).toBe("https://docs.redepronta.com/livros/manual-do-desenvolvedor");
    expect(
      resolveDocsPortalTargetUrl("https://docs.redepronta.com", {
        section: "manual-dev",
      })
    ).toBe("https://docs.redepronta.com/developers");

    window.localStorage.clear();
    window.history.replaceState(null, "", "/doc/estantes/operacoes-redepronta");
    vi.spyOn(docsApi, "getBootstrap").mockResolvedValue(sampleAdminBootstrap);
    const refreshSpy = vi
      .spyOn(apiClient, "refreshAccessTokenSilently")
      .mockResolvedValue("fresh-token");
    const mockPopup = { closed: false, location: { href: "" } } as unknown as Window;
    const openSpy = vi.spyOn(window, "open").mockReturnValue(mockPopup);

    render(
      <I18nProvider>
        <RouterProvider>
          <DocsAdminView />
        </RouterProvider>
      </I18nProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Manual do Desenvolvedor")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Abrir Portal Docs/i }));

    await waitFor(() => {
      expect(refreshSpy).toHaveBeenCalledTimes(1);
      expect(mockPopup.location.href).toMatch(/\/estantes\/operacoes-redepronta$/);
    });
    expect(openSpy).toHaveBeenCalledWith("about:blank", "_blank");
  });
});
