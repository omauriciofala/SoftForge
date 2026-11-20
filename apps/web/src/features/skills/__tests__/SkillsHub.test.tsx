import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { RouterProvider } from "@/core/router";
import { FEATURE_META, SKILLS_SUB_NAV } from "@/features/skills/meta";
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
  }),
  useOptionalWorkspaces: () => ({
    activeWorkspace: mockWs,
    workspaces: [mockWs],
  }),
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
    const createdMatch = createdSkills.find(
      (s) => url === `/api/v1/workspaces/ws-1/skills/${s.id}`
    );
    if (createdMatch) {
      return { data: createdMatch } as never;
    }
    throw new Error(`Unexpected GET ${url}`);
  });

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

    // 9 combinações de rotas administrativas em /ia/skills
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

  it("expõe metadados e sub-navegação Agêntico > Skills e Catálogos", () => {
    expect(FEATURE_META.id).toBe("skills");
    expect(FEATURE_META.appId).toBe("agentico");
    const items = SKILLS_SUB_NAV[0]?.items || [];
    expect(items.some((item) => item.id === "acervo" && item.title === "Skills")).toBe(true);
    expect(items.some((item) => item.id === "catalogos" && item.title === "Catálogos")).toBe(true);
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

    await user.click(screen.getByRole("tab", { name: "SKILL.md" }));
    await waitFor(() => {
      expect(screen.getByText(/name: deploy-docker/)).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /agents\/openai\.yaml/ }));
    await waitFor(() => {
      expect(screen.getByText(/display_name: "Deploy Docker Swarm"/)).toBeInTheDocument();
    });

    expect(getSpy).toHaveBeenCalled();
  });

  it("navega por /ia/skills/acervo (Criar, Importar, Post e Editar) sem nenhum modal", async () => {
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
      expect(screen.getByText("Deploy Docker Swarm")).toBeInTheDocument();
    });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    // 1. Criar Skill -> rota dedicada /ia/skills/acervo/nova
    await user.click(screen.getByRole("button", { name: "Criar" }));
    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/skills/acervo/nova");
      expect(screen.getByTestId("skill-editor-page")).toBeInTheDocument();
    });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    await user.type(screen.getByLabelText("Nome *"), "Nova Skill Teste");
    await user.click(screen.getByRole("button", { name: "Salvar" }));
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/skills",
        expect.objectContaining({ name: "Nova Skill Teste" })
      );
      expect(window.location.pathname).toBe("/ia/skills/acervo/nova-skill-teste");
    });

    // 2. Voltar para listagem e abrir Importar -> /ia/skills/acervo/importar
    await user.click(screen.getByTestId("skill-post-back-btn"));
    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/skills/acervo");
    });

    await user.click(screen.getByRole("button", { name: "Importar" }));
    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/skills/acervo/importar");
      expect(screen.getByTestId("skill-import-page")).toBeInTheDocument();
    });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    // 3. Voltar, abrir Post da Skill e clicar em Editar -> /ia/skills/acervo/deploy-docker/editar
    await user.click(screen.getByTestId("skill-import-back-btn"));
    await waitFor(() => {
      expect(screen.getByText("Deploy Docker Swarm")).toBeInTheDocument();
    });

    await user.click(screen.getByText("Deploy Docker Swarm"));
    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/skills/acervo/deploy-docker");
      expect(screen.getByTestId("skill-post-page")).toBeInTheDocument();
    });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    await user.click(screen.getByTestId("skill-post-edit-btn"));
    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/skills/acervo/deploy-docker/editar");
      expect(screen.getByTestId("skill-editor-page")).toBeInTheDocument();
      expect(screen.getByDisplayValue("Deploy Docker Swarm")).toBeInTheDocument();
    });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("navega por /ia/skills/catalogos (Página MCP, Editar e Criar) sem nenhum modal", async () => {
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

    // 3. Voltar à listagem e abrir Criar catálogo (/ia/skills/catalogos/novo)
    await user.click(screen.getByTestId("catalog-editor-back-btn"));
    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/skills/catalogos/public");
    });
    await user.click(screen.getByTestId("catalog-post-back-btn"));
    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/skills/catalogos");
    });

    await user.click(screen.getByRole("button", { name: "Criar" }));
    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/skills/catalogos/novo");
      expect(screen.getByTestId("catalog-editor-page")).toBeInTheDocument();
    });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("oculta botão de engrenagem (Configurações do Slice) e Drawer em todas as listagens e páginas internas mesmo para Owner", async () => {
    const routesToCheck = [
      { path: "/ia/skills/acervo", readyText: "Deploy Docker Swarm" },
      { path: "/ia/skills/acervo/deploy-docker", readyTestId: "skill-post-page" },
      { path: "/ia/skills/acervo/deploy-docker/editar", readyTestId: "skill-editor-page" },
      { path: "/ia/skills/acervo/nova", readyTestId: "skill-editor-page" },
      { path: "/ia/skills/acervo/importar", readyTestId: "skill-import-page" },
      { path: "/ia/skills/catalogos", readyText: "Catálogo Público Rede Pronta" },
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

      if (entry.readyTestId) {
        await screen.findByTestId(entry.readyTestId);
      } else if (entry.readyText) {
        await screen.findByText(entry.readyText);
      }

      expect(screen.queryByRole("button", { name: /Configurações do Slice/i })).toBeNull();
      unmount();
    }
  });
});
