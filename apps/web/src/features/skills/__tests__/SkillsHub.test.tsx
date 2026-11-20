import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { RouterProvider } from "@/core/router";
import { DashboardLayout } from "@/features/dashboard/DashboardLayout";
import { resolveSliceSettings } from "@/features/settings-registry";
import { FEATURE_META } from "@/features/skills/meta";
import {
  PublicSkillsHubPage,
  isPublicSkillsHost,
  parsePublicSkillSlug,
} from "@/features/skills/PublicSkillsHubPage";
import {
  SkillsView,
  parseSkillsAdminRoute,
  resolveSkillsHubOrigin,
} from "@/features/skills/SkillsView";
import { buildCatalogAgentSnippet } from "@/features/skills/components/CatalogPages";
import { stripSkillFrontmatter } from "@/features/skills/components/SkillPostArticle";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockWs = {
  id: "ws-1",
  name: "SoftForge",
  slug: "softforge",
  owner_id: "user-1",
  role: "owner" as const,
  created_at: "2026-11-19T10:00:00Z",
};

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({
    activeWorkspace: mockWs,
    workspaces: [mockWs],
    setActiveWorkspace: vi.fn(),
    createWorkspace: vi.fn(),
  }),
  useOptionalWorkspaces: () => ({
    activeWorkspace: mockWs,
    workspaces: [mockWs],
    setActiveWorkspace: vi.fn(),
    createWorkspace: vi.fn(),
  }),
}));

vi.mock("@/features/auth/AuthContext", () => ({
  useAuth: () => ({
    user: { id: "user-1", full_name: "Owner Teste", email: "owner@sf.com" },
    logout: vi.fn(),
  }),
}));

vi.mock("@/core/theme", () => ({
  useTheme: () => ({ activeTheme: null }),
}));

vi.mock("@/core/i18n", () => ({
  LanguageSwitcher: () => <div data-testid="mock-lang-switcher" />,
}));

vi.mock("@/features/notifications/NotificationBell", () => ({
  NotificationBell: () => <div data-testid="mock-notif-bell" />,
}));

const SKILL_DETAIL_MOCK = {
  id: "sk-1",
  workspace_id: "ws-1",
  slug: "deploy-docker",
  name: "Deploy Docker Swarm",
  description: "Orquestra stacks Swarm com healthcheck.",
  tags: ["docker"],
  version: "1.0.0",
  content_sha256: "abcdef1234567890",
  is_public: true,
  is_active: true,
  view_count: 6,
  download_count: 2,
  files_count: 1,
  updated_at: "2026-11-19T10:00:00Z",
  created_at: "2026-11-19T10:00:00Z",
  catalogs: [
    {
      id: "cat-pub-1",
      slug: "public",
      name: "Catálogo Público Rede Pronta",
      is_public: true,
      is_default: true,
      is_active: true,
    },
  ],
  skill_md:
    "---\nname: deploy-docker\ndescription: Orquestra Swarm\n---\n\n# Guia de Deploy\nUse `docker stack deploy`.",
  files: [
    {
      id: "f-1",
      skill_id: "sk-1",
      path: "agents/openai.yaml",
      mime_type: "application/yaml",
      size_bytes: 120,
      sha256: "deadbeef1234",
      content_text: 'display_name: "Deploy Docker Swarm"',
      is_binary: false,
    },
  ],
};

function mockSkillsApis() {
  const createdSkills: Array<typeof SKILL_DETAIL_MOCK> = [];

  const getSpy = vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
    if (url.startsWith("/api/v1/skills/public/catalog")) {
      return {
        data: {
          title: "Skills Hub",
          mode: "catalog",
          total: 1,
          default_catalog_slug: "public",
          tags: ["docker"],
          catalogs: [
            {
              id: "cat-pub-1",
              slug: "public",
              name: "Catálogo Público Rede Pronta",
              description: "Catálogo aberto",
              instructions: "Use search_skills antes de agir.",
              is_default: true,
              skills_count: 1,
              mcp_path: "/mcp",
            },
          ],
          items: [
            {
              id: "sk-1",
              slug: "deploy-docker",
              name: "Deploy Docker Swarm",
              description: "Orquestra stacks Swarm com healthcheck.",
              tags: ["docker"],
              version: "1.0.0",
              content_sha256: "abcdef1234567890",
              view_count: 5,
              download_count: 2,
              files_count: 1,
              updated_at: "2026-11-19T10:00:00Z",
            },
          ],
        },
      } as never;
    }
    if (url.startsWith("/api/v1/skills/public/skills/deploy-docker/file")) {
      return {
        data: {
          path: "agents/openai.yaml",
          content_text: 'display_name: "Deploy Docker Swarm"',
          is_binary: false,
        },
      } as never;
    }
    if (url.startsWith("/api/v1/skills/public/skills/deploy-docker")) {
      return { data: SKILL_DETAIL_MOCK } as never;
    }
    if (url === "/api/v1/workspaces/ws-1/skills/bootstrap") {
      const allSkills = [SKILL_DETAIL_MOCK, ...createdSkills];
      return {
        data: {
          workspace_id: "ws-1",
          total_skills: allSkills.length,
          public_skills: allSkills.filter((s) => s.is_public).length,
          total_catalogs: 2,
          total_downloads: 2,
          skills: allSkills,
          catalogs: [
            {
              id: "cat-pub-1",
              workspace_id: "ws-1",
              slug: "public",
              name: "Catálogo Público Rede Pronta",
              description: "Catálogo aberto de skills",
              instructions: "Use search_skills antes de responder.",
              is_public: true,
              is_default: true,
              is_active: true,
              skills_count: 1,
              skill_ids: ["sk-1"],
              mcp_path: "/mcp",
              created_at: "2026-11-19T10:00:00Z",
              updated_at: "2026-11-19T10:00:00Z",
            },
            {
              id: "cat-priv-1",
              workspace_id: "ws-1",
              slug: "devops",
              name: "DevOps Interno",
              description: "Runbooks privados",
              instructions: "",
              is_public: false,
              is_default: false,
              is_active: true,
              skills_count: 0,
              skill_ids: [],
              mcp_path: "/mcp/devops",
              created_at: "2026-11-19T10:00:00Z",
              updated_at: "2026-11-19T10:00:00Z",
            },
          ],
        },
      } as never;
    }
    if (url === "/api/v1/workspaces/ws-1/skills/sk-1") {
      return { data: SKILL_DETAIL_MOCK } as never;
    }
    if (url === "/api/v1/workspaces/ws-1/slices") {
      return { data: [] } as never;
    }
    if (url === "/api/v1/workspaces/ws-1/session-tabs") {
      return { data: { tabs: [] } } as never;
    }
    const sliceSettingsMatch = url.match(/^\/api\/v1\/workspaces\/ws-1\/slices\/([^/]+)\/settings$/);
    if (sliceSettingsMatch) {
      return {
        data: {
          workspace_id: "ws-1",
          slice_id: sliceSettingsMatch[1],
          is_enabled: true,
          audit_mutations: true,
          emit_webhooks: true,
          custom_params: {},
          role_permissions: [],
        },
      } as never;
    }
    const createdMatch = createdSkills.find(
      (s) => url === `/api/v1/workspaces/ws-1/skills/${s.id}`
    );
    if (createdMatch) {
      return { data: createdMatch } as never;
    }
    throw new Error(`Unexpected GET ${url}`);
  });

  vi.spyOn(AXIOS_INSTANCE, "put").mockResolvedValue({ data: {} } as never);

  return { getSpy, createdSkills };
}

describe("Hub de Skills, Meta, Vitrine Pública e Painel Admin Sem Modais", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.history.replaceState(null, "", "/");
  });

  it("identifica hostnames, parseia rotas públicas/admin e remove frontmatter na renderização", () => {
    expect(isPublicSkillsHost("skills.redepronta.com")).toBe(true);
    expect(isPublicSkillsHost("dev-skills.redepronta.com")).toBe(true);
    expect(isPublicSkillsHost("dev-skills.agy1.redepronta.com:443")).toBe(true);
    expect(isPublicSkillsHost("softforge.redepronta.com")).toBe(false);
    expect(isPublicSkillsHost("localhost")).toBe(false);

    expect(resolveSkillsHubOrigin("softforge.redepronta.com")).toBe("https://skills.redepronta.com");
    expect(resolveSkillsHubOrigin("dev-softforge.redepronta.com")).toBe(
      "https://dev-skills.redepronta.com"
    );
    expect(resolveSkillsHubOrigin("localhost:5173")).toBe("https://dev-skills.redepronta.com");

    expect(parsePublicSkillSlug(["skills", "super-grill-me-pt-br"])).toEqual({
      basePrefix: "",
      skillSlug: "super-grill-me-pt-br",
    });
    expect(parsePublicSkillSlug(["catalogo-skills", "skills", "super-grill-me-pt-br"])).toEqual({
      basePrefix: "/catalogo-skills",
      skillSlug: "super-grill-me-pt-br",
    });

    // 9 combinações de rotas administrativas em /ia/skills (canônicas e aliases /acervo)
    expect(parseSkillsAdminRoute(["ia", "skills"])).toEqual({
      section: "acervo",
      mode: "list",
    });
    expect(parseSkillsAdminRoute(["ia", "skills", "nova"])).toEqual({
      section: "acervo",
      mode: "create",
    });
    expect(parseSkillsAdminRoute(["ia", "skills", "importar"])).toEqual({
      section: "acervo",
      mode: "import",
    });
    expect(parseSkillsAdminRoute(["ia", "skills", "super-grill-me-pt-br"])).toEqual({
      section: "acervo",
      mode: "view",
      slug: "super-grill-me-pt-br",
    });
    expect(parseSkillsAdminRoute(["ia", "skills", "super-grill-me-pt-br", "editar"])).toEqual({
      section: "acervo",
      mode: "edit",
      slug: "super-grill-me-pt-br",
    });
    expect(parseSkillsAdminRoute(["ia", "skills", "acervo"])).toEqual({
      section: "acervo",
      mode: "list",
    });
    expect(parseSkillsAdminRoute(["ia", "skills", "acervo", "nova"])).toEqual({
      section: "acervo",
      mode: "create",
    });
    expect(parseSkillsAdminRoute(["ia", "skills", "acervo", "importar"])).toEqual({
      section: "acervo",
      mode: "import",
    });
    expect(parseSkillsAdminRoute(["ia", "skills", "acervo", "super-grill-me-pt-br"])).toEqual({
      section: "acervo",
      mode: "view",
      slug: "super-grill-me-pt-br",
    });
    expect(
      parseSkillsAdminRoute(["ia", "skills", "acervo", "super-grill-me-pt-br", "editar"])
    ).toEqual({
      section: "acervo",
      mode: "edit",
      slug: "super-grill-me-pt-br",
    });
    expect(parseSkillsAdminRoute(["ia", "skills", "catalogos"])).toEqual({
      section: "catalogos",
      mode: "list",
    });
    expect(parseSkillsAdminRoute(["ia", "skills", "catalogos", "novo"])).toEqual({
      section: "catalogos",
      mode: "create",
    });
    expect(parseSkillsAdminRoute(["ia", "skills", "catalogos", "public"])).toEqual({
      section: "catalogos",
      mode: "view",
      slug: "public",
    });
    expect(parseSkillsAdminRoute(["ia", "skills", "catalogos", "public", "editar"])).toEqual({
      section: "catalogos",
      mode: "edit",
      slug: "public",
    });

    const stripped = stripSkillFrontmatter("---\nname: test\n---\n\n# Título\nCorpo");
    expect(stripped).toBe("# Título\nCorpo");
  });

  it("gera snippets MCP para Claude Code, Antigravity e Codex com e sem X-API-Key", () => {
    const publicCat = {
      slug: "public",
      mcp_path: "/mcp",
      is_public: true,
      is_default: true,
    };
    const privateCat = {
      slug: "devops",
      mcp_path: "/mcp/devops",
      is_public: false,
      is_default: false,
    };

    expect(buildCatalogAgentSnippet("claude", publicCat, "https://skills.redepronta.com")).toBe(
      "claude mcp add --transport http skills-hub https://skills.redepronta.com/mcp"
    );
    expect(buildCatalogAgentSnippet("claude", privateCat, "https://skills.redepronta.com")).toBe(
      'claude mcp add --transport http --header "X-API-Key: SUA_CHAVE_API_SOFTFORGE" skills-devops https://skills.redepronta.com/mcp/devops'
    );
    expect(
      buildCatalogAgentSnippet("antigravity", privateCat, "https://skills.redepronta.com")
    ).toContain('"X-API-Key": "SUA_CHAVE_API_SOFTFORGE"');
    expect(buildCatalogAgentSnippet("codex", publicCat, "https://skills.redepronta.com")).toBe(
      '[mcp_servers.skills-hub]\nurl = "https://skills.redepronta.com/mcp"'
    );
    expect(buildCatalogAgentSnippet("codex", privateCat, "https://skills.redepronta.com")).toContain(
      'http_headers = { "X-API-Key" = "SUA_CHAVE_API_SOFTFORGE" }'
    );
  });

  it("expõe metadados sem sub-sidebar e registra Catálogos + Chaves de API no Drawer", () => {
    expect(FEATURE_META.id).toBe("skills");
    expect(FEATURE_META.appId).toBe("agentico");
    expect(FEATURE_META.subNav).toBeUndefined();

    const skillsSettings = resolveSliceSettings("skills");
    expect(skillsSettings.auxiliaryRoutes.map((r) => ({ id: r.id, href: r.href }))).toEqual([
      { id: "skills_catalogos", href: "/ia/skills/catalogos" },
    ]);
    expect(skillsSettings.relatedLinks.map((l) => l.href)).toEqual(["/chaves"]);

    const catalogsSettings = resolveSliceSettings("skills_catalogos");
    expect(catalogsSettings.auxiliaryRoutes.map((r) => r.href)).toEqual(["/ia/skills/catalogos"]);
    expect(catalogsSettings.relatedLinks.map((l) => l.href)).toEqual(["/ia/skills", "/chaves"]);
  });

  it("renderiza seção #conectar inline sem modal e navega para /skills/<slug> estilo post", async () => {
    const { getSpy } = mockSkillsApis();
    const user = userEvent.setup();

    render(
      <RouterProvider>
        <PublicSkillsHubPage />
      </RouterProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Deploy Docker Swarm")).toBeInTheDocument();
      expect(screen.getByTestId("public-hub-connect-section")).toBeInTheDocument();
    });

    expect(screen.getByRole("tab", { name: "Claude Code" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Antigravity" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "OpenAI Codex" })).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Visualizar" }));

    await waitFor(() => {
      expect(screen.getByTestId("skill-post-page")).toBeInTheDocument();
      expect(screen.getByText("Guia de Deploy")).toBeInTheDocument();
      expect(screen.getByText(/get_skill\("deploy-docker"\)/)).toBeInTheDocument();
    });

    expect(window.location.pathname).toBe("/skills/deploy-docker");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.queryByTestId("skill-post-back-btn")).not.toBeInTheDocument();

    const publicCrumb = screen.getByTestId("public-hub-breadcrumb");
    expect(within(publicCrumb).getByRole("link", { name: "Skills Hub" })).toHaveAttribute(
      "href",
      "/"
    );
    expect(within(publicCrumb).getByText("Deploy Docker Swarm")).toHaveAttribute(
      "aria-current",
      "page"
    );

    await user.click(screen.getByRole("tab", { name: "SKILL.md" }));
    await waitFor(() => {
      expect(screen.getByText(/name: deploy-docker/)).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /agents\/openai\.yaml/ }));
    await waitFor(() => {
      expect(screen.getByText(/display_name: "Deploy Docker Swarm"/)).toBeInTheDocument();
    });

    await user.click(within(publicCrumb).getByRole("link", { name: "Skills Hub" }));
    await waitFor(() => {
      expect(window.location.pathname).toBe("/");
      expect(screen.getByTestId("public-hub-connect-section")).toBeInTheDocument();
    });

    expect(getSpy).toHaveBeenCalled();
  });

  it("redireciona /ia/skills/acervo para /ia/skills e navega por Criar, Importar, Post e Editar sem nenhum modal", async () => {
    const { createdSkills } = mockSkillsApis();
    const createdSkillRecord = {
      ...SKILL_DETAIL_MOCK,
      id: "sk-new",
      slug: "nova-skill-teste",
      name: "Nova Skill Teste",
    };
    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockImplementation(async () => {
      createdSkills.push(createdSkillRecord);
      return { data: createdSkillRecord } as never;
    });

    const user = userEvent.setup();
    window.history.replaceState(null, "", "/ia/skills/acervo");

    render(
      <RouterProvider>
        <SkillsView />
      </RouterProvider>
    );

    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/skills");
      expect(screen.getByText("Deploy Docker Swarm")).toBeInTheDocument();
    });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    // 1. Criar Skill -> rota dedicada /ia/skills/nova
    await user.click(screen.getByRole("button", { name: "Criar" }));
    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/skills/nova");
      expect(screen.getByTestId("skill-editor-page")).toBeInTheDocument();
    });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.queryByTestId("skill-editor-back-btn")).not.toBeInTheDocument();

    await user.type(screen.getByLabelText("Nome *"), "Nova Skill Teste");
    await user.click(screen.getByRole("button", { name: "Salvar" }));
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/skills",
        expect.objectContaining({ name: "Nova Skill Teste" })
      );
      expect(window.location.pathname).toBe("/ia/skills/nova-skill-teste");
    });
    expect(screen.queryByTestId("skill-post-back-btn")).not.toBeInTheDocument();

    // 2. Retornar à listagem (via roteamento global) e abrir Importar -> /ia/skills/importar
    act(() => {
      window.history.pushState(null, "", "/ia/skills");
      window.dispatchEvent(new PopStateEvent("popstate"));
    });
    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/skills");
    });

    await user.click(screen.getByRole("button", { name: "Importar" }));
    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/skills/importar");
      expect(screen.getByTestId("skill-import-page")).toBeInTheDocument();
    });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.queryByTestId("skill-import-back-btn")).not.toBeInTheDocument();

    // 3. Cancelar importação para voltar à listagem, abrir Post da Skill e clicar em Editar
    await user.click(screen.getByRole("button", { name: "Cancelar" }));
    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/skills");
      expect(screen.getByText("Deploy Docker Swarm")).toBeInTheDocument();
    });

    await user.click(screen.getByText("Deploy Docker Swarm"));
    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/skills/deploy-docker");
      expect(screen.getByTestId("skill-post-page")).toBeInTheDocument();
    });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.queryByTestId("skill-post-back-btn")).not.toBeInTheDocument();

    await user.click(screen.getByTestId("skill-post-edit-btn"));
    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/skills/deploy-docker/editar");
      expect(screen.getByTestId("skill-editor-page")).toBeInTheDocument();
      expect(screen.getByDisplayValue("Deploy Docker Swarm")).toBeInTheDocument();
    });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.queryByTestId("skill-editor-back-btn")).not.toBeInTheDocument();
  });

  it("navega por /ia/skills/catalogos (Página MCP, Editar e Criar) sem nenhum modal e sem botão Voltar no conteúdo", async () => {
    mockSkillsApis();
    const user = userEvent.setup();
    window.history.replaceState(null, "", "/ia/skills/catalogos");

    render(
      <RouterProvider>
        <SkillsView />
      </RouterProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Catálogo Público Rede Pronta")).toBeInTheDocument();
    });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    // 1. Abrir página dedicada do catálogo (/ia/skills/catalogos/public)
    await user.click(screen.getByText("Catálogo Público Rede Pronta"));
    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/skills/catalogos/public");
      expect(screen.getByTestId("catalog-post-page")).toBeInTheDocument();
      expect(screen.getByTestId("catalog-connect-section")).toBeInTheDocument();
    });
    expect(screen.queryByTestId("catalog-post-back-btn")).not.toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Claude Code" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Antigravity" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "OpenAI Codex" })).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    // 2. Abrir edição do catálogo (/ia/skills/catalogos/public/editar)
    await user.click(screen.getByTestId("catalog-post-edit-btn"));
    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/skills/catalogos/public/editar");
      expect(screen.getByTestId("catalog-editor-page")).toBeInTheDocument();
      expect(screen.getByDisplayValue("Catálogo Público Rede Pronta")).toBeInTheDocument();
    });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.queryByTestId("catalog-editor-back-btn")).not.toBeInTheDocument();

    // 3. Cancelar edição retorna ao Post do catálogo; navegar para listagem e abrir Criar catálogo
    await user.click(screen.getByRole("button", { name: "Cancelar" }));
    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/skills/catalogos/public");
    });

    act(() => {
      window.history.pushState(null, "", "/ia/skills/catalogos");
      window.dispatchEvent(new PopStateEvent("popstate"));
    });
    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/skills/catalogos");
    });

    await user.click(screen.getByRole("button", { name: "Criar" }));
    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/skills/catalogos/novo");
      expect(screen.getByTestId("catalog-editor-page")).toBeInTheDocument();
    });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.queryByTestId("catalog-editor-back-btn")).not.toBeInTheDocument();
  });

  it("exibe Breadcrumb canônico clicável na Topbar sem Sub-Sidebar e permite navegar para níveis ancestrais", async () => {
    mockSkillsApis();
    const user = userEvent.setup();
    window.history.replaceState(null, "", "/ia/skills/acervo/deploy-docker");

    render(
      <RouterProvider>
        <DashboardLayout />
      </RouterProvider>
    );

    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/skills/deploy-docker");
      expect(screen.getByTestId("skill-post-page")).toBeInTheDocument();
      const breadcrumb = screen.getByTestId("topbar-breadcrumb");
      expect(within(breadcrumb).getByText("Deploy Docker Swarm")).toBeInTheDocument();
    });

    expect(screen.queryByPlaceholderText("Filtrar seção...")).not.toBeInTheDocument();

    const breadcrumb = screen.getByTestId("topbar-breadcrumb");
    expect(within(breadcrumb).getAllByText("Skills")).toHaveLength(1);
    expect(within(breadcrumb).getByRole("link", { name: "Agêntico" })).toHaveAttribute(
      "href",
      "/ia/tarefas/todas"
    );
    expect(within(breadcrumb).getByRole("link", { name: "Skills" })).toHaveAttribute(
      "href",
      "/ia/skills"
    );
    expect(within(breadcrumb).getByText("Deploy Docker Swarm")).toHaveAttribute(
      "aria-current",
      "page"
    );
    expect(screen.queryByTestId("skill-post-back-btn")).not.toBeInTheDocument();

    // Ir para Editar -> Breadcrumb exibe Agêntico › Skills › Deploy Docker Swarm › Editar
    await user.click(screen.getByTestId("skill-post-edit-btn"));
    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/skills/deploy-docker/editar");
      expect(screen.getByTestId("skill-editor-page")).toBeInTheDocument();
      expect(within(breadcrumb).getByText("Editar")).toHaveAttribute("aria-current", "page");
    });

    const skillLink = within(breadcrumb).getByRole("link", { name: "Deploy Docker Swarm" });
    expect(skillLink).toHaveAttribute("href", "/ia/skills/deploy-docker");

    // Clicar em "Deploy Docker Swarm" no Breadcrumb retorna ao post da skill
    await user.click(skillLink);
    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/skills/deploy-docker");
      expect(screen.getByTestId("skill-post-page")).toBeInTheDocument();
    });

    // Clicar em "Skills" no Breadcrumb retorna à listagem /ia/skills
    await user.click(within(breadcrumb).getByRole("link", { name: "Skills" }));
    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/skills");
      expect(within(breadcrumb).getByText("Skills")).toHaveAttribute("aria-current", "page");
    });

    // Navegar para Catálogos -> Público -> Editar e validar trilha completa
    act(() => {
      window.history.pushState(null, "", "/ia/skills/catalogos/public/editar");
      window.dispatchEvent(new PopStateEvent("popstate"));
    });
    await waitFor(() => {
      expect(screen.getByTestId("catalog-editor-page")).toBeInTheDocument();
      expect(
        within(breadcrumb).getByRole("link", { name: "Catálogo Público Rede Pronta" })
      ).toHaveAttribute("href", "/ia/skills/catalogos/public");
    });

    const catalogsLink = within(breadcrumb).getByRole("link", { name: "Catálogos" });
    expect(catalogsLink).toHaveAttribute("href", "/ia/skills/catalogos");
    expect(within(breadcrumb).getByText("Editar")).toHaveAttribute("aria-current", "page");

    await user.click(catalogsLink);
    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/skills/catalogos");
      expect(within(breadcrumb).getByText("Catálogos")).toHaveAttribute("aria-current", "page");
    });
  });

  it("exibe engrenagem e Drawer com Catálogos + Chaves de API nas listagens /ia/skills e /ia/skills/catalogos sem botão Voltar no conteúdo", async () => {
    mockSkillsApis();
    const user = userEvent.setup();
    window.history.replaceState(null, "", "/ia/skills");

    render(
      <RouterProvider>
        <SkillsView />
      </RouterProvider>
    );

    await screen.findByText("Deploy Docker Swarm");

    const skillsGear = screen.getByRole("button", { name: /Configurações do Slice Skills/i });
    await user.click(skillsGear);

    const drawer = await screen.findByRole("dialog", { name: /Painel de Operações de Skills/i });
    expect(within(drawer).getByText("Cadastros Auxiliares")).toBeInTheDocument();
    expect(within(drawer).getByText("Chaves de API")).toBeInTheDocument();

    await user.click(
      within(drawer).getByRole("button", { name: /^Catálogos Endpoints MCP/i })
    );

    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/skills/catalogos");
      expect(screen.getByText("Catálogo Público Rede Pronta")).toBeInTheDocument();
    });
    expect(screen.queryByTestId("catalogos-back-skills-btn")).not.toBeInTheDocument();

    const catalogsGear = screen.getByRole("button", {
      name: /Configurações do Slice Catálogos/i,
    });
    await user.click(catalogsGear);

    const catalogsDrawer = await screen.findByRole("dialog", {
      name: /Painel de Operações de Catálogos/i,
    });
    expect(within(catalogsDrawer).getByText("Chaves de API")).toBeInTheDocument();

    await user.click(
      within(catalogsDrawer).getByRole("button", {
        name: /Skills.*Voltar para a listagem inicial/i,
      })
    );
    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/skills");
      expect(screen.getByText("Deploy Docker Swarm")).toBeInTheDocument();
    });
  });

  it("oculta botão de engrenagem (Configurações do Slice) e Drawer nas subpáginas internas mesmo para Owner", async () => {
    const routesToCheck = [
      { path: "/ia/skills/deploy-docker", readyTestId: "skill-post-page" },
      { path: "/ia/skills/deploy-docker/editar", readyTestId: "skill-editor-page" },
      { path: "/ia/skills/nova", readyTestId: "skill-editor-page" },
      { path: "/ia/skills/importar", readyTestId: "skill-import-page" },
      { path: "/ia/skills/catalogos/public", readyTestId: "catalog-post-page" },
      { path: "/ia/skills/catalogos/novo", readyTestId: "catalog-editor-page" },
    ];

    for (const entry of routesToCheck) {
      mockSkillsApis();
      window.history.replaceState(null, "", entry.path);
      const { unmount } = render(
        <RouterProvider>
          <SkillsView />
        </RouterProvider>
      );

      await screen.findByTestId(entry.readyTestId);

      expect(screen.queryByRole("button", { name: /Configurações do Slice/i })).toBeNull();
      unmount();
    }
  });
});
