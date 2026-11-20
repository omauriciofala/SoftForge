import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { FEATURE_META, SKILLS_SUB_NAV } from "@/features/skills/meta";
import { PublicSkillsHubPage, isPublicSkillsHost } from "@/features/skills/PublicSkillsHubPage";
import { resolveSkillsHubOrigin } from "@/features/skills/SkillsView";
import { AXIOS_INSTANCE } from "@/lib/api-client";

describe("Hub de Skills, Meta e Vitrine Pública", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("identifica corretamente hostnames públicos de Skills", () => {
    expect(isPublicSkillsHost("skills.redepronta.com")).toBe(true);
    expect(isPublicSkillsHost("dev-skills.redepronta.com")).toBe(true);
    expect(isPublicSkillsHost("dev-skills.agy1.redepronta.com:443")).toBe(true);
    expect(isPublicSkillsHost("softforge.redepronta.com")).toBe(false);
    expect(isPublicSkillsHost("dev-softforge.redepronta.com")).toBe(false);
    expect(isPublicSkillsHost("localhost")).toBe(false);
  });

  it("resolve a origem dedicada de Skills para produção e dev", () => {
    expect(resolveSkillsHubOrigin("softforge.redepronta.com")).toBe("https://skills.redepronta.com");
    expect(resolveSkillsHubOrigin("dev-softforge.redepronta.com")).toBe("https://dev-skills.redepronta.com");
    expect(resolveSkillsHubOrigin("localhost:5173")).toBe("https://dev-skills.redepronta.com");
  });

  it("expõe metadados e sub-navegação Agêntico > Skills e Catálogos", () => {
    expect(FEATURE_META.id).toBe("skills");
    expect(FEATURE_META.appId).toBe("agentico");
    expect(SKILLS_SUB_NAV.length).toBeGreaterThan(0);
    const items = SKILLS_SUB_NAV[0]?.items || [];
    expect(items.some((item) => item.id === "acervo" && item.title === "Skills")).toBe(true);
    expect(items.some((item) => item.id === "catalogos" && item.title === "Catálogos")).toBe(true);
  });

  it("renderiza vitrine pública e abre snippet de conexão MCP do catálogo", async () => {
    const getSpy = vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.startsWith("/api/v1/skills/public/catalog")) {
        return {
          data: {
            title: "Skills Hub",
            mode: "catalog",
            total: 1,
            default_catalog_slug: "vitrine",
            tags: ["docker"],
            catalogs: [
              {
                id: "cat-pub-1",
                slug: "vitrine",
                name: "Vitrine Rede Pronta",
                description: "Catálogo aberto",
                instructions: "Use search_skills antes de agir.",
                is_default: true,
                skills_count: 1,
                mcp_path: "/mcp/vitrine",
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
            skill_md: "# Deploy Docker Swarm\nUse `docker stack deploy`.",
            files: [],
          },
        } as never;
      }
      throw new Error(`Unexpected GET ${url}`);
    });

    const user = userEvent.setup();
    render(<PublicSkillsHubPage />);

    await waitFor(() => {
      expect(screen.getByText("Deploy Docker Swarm")).toBeInTheDocument();
      expect(screen.getByText("deploy-docker")).toBeInTheDocument();
    });

    await user.click(screen.getByTestId("public-hub-connect-btn"));

    await waitFor(() => {
      expect(screen.getAllByText(/\/mcp\/vitrine/).length).toBeGreaterThan(0);
      expect(screen.getByText(/mcp_config\.json/)).toBeInTheDocument();
    });

    expect(getSpy).toHaveBeenCalled();
  });
});
