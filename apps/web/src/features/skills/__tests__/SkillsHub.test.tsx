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
import { resolveSkillsHubOrigin } from "@/features/skills/SkillsView";
import { stripSkillFrontmatter } from "@/features/skills/components/SkillPostArticle";
import { AXIOS_INSTANCE } from "@/lib/api-client";

function mockPublicSkillsApi() {
  return vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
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
      return {
        data: {
          id: "sk-1",
          slug: "deploy-docker",
          name: "Deploy Docker Swarm",
          description: "Orquestra stacks Swarm com healthcheck.",
          tags: ["docker"],
          version: "1.0.0",
          content_sha256: "abcdef1234567890",
          view_count: 6,
          download_count: 2,
          files_count: 1,
          updated_at: "2026-11-19T10:00:00Z",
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
              path: "agents/openai.yaml",
              mime_type: "application/yaml",
              size_bytes: 120,
              is_binary: false,
            },
          ],
        },
      } as never;
    }
    throw new Error(`Unexpected GET ${url}`);
  });
}

describe("Hub de Skills, Meta, Vitrine Pública e Post Dedicado", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.history.replaceState(null, "", "/");
  });

  it("identifica hostnames, parseia rotas de post e remove frontmatter na renderização", () => {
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

    const stripped = stripSkillFrontmatter("---\nname: test\n---\n\n# Título\nCorpo");
    expect(stripped).toBe("# Título\nCorpo");
  });

  it("expõe metadados e sub-navegação Agêntico > Skills e Catálogos", () => {
    expect(FEATURE_META.id).toBe("skills");
    expect(FEATURE_META.appId).toBe("agentico");
    const items = SKILLS_SUB_NAV[0]?.items || [];
    expect(items.some((item) => item.id === "acervo" && item.title === "Skills")).toBe(true);
    expect(items.some((item) => item.id === "catalogos" && item.title === "Catálogos")).toBe(true);
  });

  it("renderiza seção #conectar inline sem modal e navega para /skills/<slug> estilo post", async () => {
    const getSpy = mockPublicSkillsApi();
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

    // Abas inline de conexão MCP para os 3 agentes (sem modal)
    expect(screen.getByRole("tab", { name: "Claude Code" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Antigravity" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "OpenAI Codex" })).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    // Clicar em Visualizar navega para /skills/deploy-docker e abre página estilo post sem modal
    await user.click(screen.getByRole("button", { name: "Visualizar" }));

    await waitFor(() => {
      expect(screen.getByTestId("skill-post-page")).toBeInTheDocument();
      expect(screen.getByText("Guia de Deploy")).toBeInTheDocument();
      expect(screen.getByText(/get_skill\("deploy-docker"\)/)).toBeInTheDocument();
    });

    expect(window.location.pathname).toBe("/skills/deploy-docker");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    // Alternar para aba SKILL.md mostra frontmatter e clicar em arquivo auxiliar carrega conteúdo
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
});
