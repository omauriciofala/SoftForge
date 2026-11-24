import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RouterProvider } from "@/core/router";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { ProjectsView } from "../ProjectsView";

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({
    activeWorkspace: {
      id: "ws-proj-1",
      name: "SoftForge",
      slug: "softforge",
      owner_id: "u-1",
      role: "owner",
      created_at: "2026-11-20T00:00:00Z",
    },
    workspaces: [],
    setActiveWorkspace: vi.fn(),
    createWorkspace: vi.fn(),
  }),
  useOptionalWorkspaces: () => null,
}));

vi.mock("@/features/storage/EntityAttachments", () => ({
  EntityAttachments: ({ entityType, entityId }: { entityType: string; entityId: string }) => (
    <div data-testid="mock-entity-attachments">
      {entityType}:{entityId}
    </div>
  ),
}));

const sampleProject = {
  id: "proj-1",
  workspace_id: "ws-proj-1",
  name: "SoftForge Core",
  slug: "softforge-core",
  kind: "product",
  status: "active",
  description: "Framework modular AI-native",
  domain: "softforge.redepronta.com",
  dev_path: "/var/www/dev-softforge.redepronta.com",
  prod_path: "/var/www/softforge.redepronta.com",
  git_repo_url: "https://github.com/org/softforge",
  stack: "FastAPI + React + PostgreSQL",
  obsidian_path: "5. Agêntico/Produtos/softforge.redepronta.com",
  is_archived: false,
  created_at: "2026-11-20T00:00:00Z",
  updated_at: "2026-11-22T00:00:00Z",
  tasks_count: 5,
  dev_tasks_count: 5,
  dev_tasks_open_count: 2,
  dev_tasks_by_stage: {
    interview: 1,
    planned: 1,
    in_progress: 0,
    review: 0,
    completed: 3,
  },
};

describe("ProjectsView — Hub de Contexto de Código & Produto (/ia/projetos)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.history.replaceState(null, "", "/ia/projetos");
  });

  afterEach(() => {
    cleanup();
  });

  it("lista projetos, abre FormModal com auto-sugestão editável e abre DetailDrawer com Agente PTY e Anexos", async () => {
    const getSpy = vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/dev-tasks")) {
        return {
          data: {
            items: [
              {
                id: "dt-1",
                task_number: 222,
                code: "V3N-68F",
                formatted_number: "V3N-68F",
                slice_name: "projects",
                title: "Hub de Projetos no Agêntico",
                status: "planned",
                priority: "high",
                task_type: "feature",
                assigned_agent: "antigravity",
                domain_target: "softforge.redepronta.com",
                updated_at: "2026-11-22T12:00:00Z",
              },
            ],
            total: 1,
          },
        } as never;
      }
      if (url.includes("/projects")) {
        return {
          data: {
            items: [sampleProject],
            total: 1,
            limit: 100,
            offset: 0,
          },
        } as never;
      }
      return { data: [] } as never;
    });

    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockImplementation(async (url: string) => {
      if (url.includes("/terminal/sessions")) {
        return {
          data: {
            id: "sess-pty-99",
            profile: "agy",
            title: "ABC-123",
            cwd: "/var/www/dev-softforge.redepronta.com",
          },
        } as never;
      }
      return { data: sampleProject } as never;
    });

    render(
      <RouterProvider>
        <ProjectsView />
      </RouterProvider>
    );

    expect(await screen.findByText("SoftForge Core")).toBeInTheDocument();
    expect(screen.getByText("/softforge-core")).toBeInTheDocument();
    expect(screen.getByText("2 abertas / 5")).toBeInTheDocument();
    expect(getSpy).toHaveBeenCalledWith(expect.stringContaining("/workspaces/ws-proj-1/projects"));

    // 1. Testar auto-sugestão no ProjectFormModal
    fireEvent.click(screen.getByRole("button", { name: /Novo Projeto/i }));
    const nameInput = await screen.findByLabelText(/Nome do Projeto/i);
    const domainInput = screen.getByLabelText(/Domínio/i);

    fireEvent.change(nameInput, { target: { value: "Novo Portal" } });
    fireEvent.change(domainInput, { target: { value: "portal.redepronta.com" } });

    expect((screen.getByLabelText(/Slug/i) as HTMLInputElement).value).toBe("novo-portal");
    expect((screen.getByLabelText(/Diretório DEV/i) as HTMLInputElement).value).toBe(
      "/var/www/dev-portal.redepronta.com"
    );
    expect((screen.getByLabelText(/Diretório PROD/i) as HTMLInputElement).value).toBe(
      "/var/www/portal.redepronta.com"
    );
    expect((screen.getByLabelText(/Caminho no Obsidian/i) as HTMLInputElement).value).toBe(
      "5. Agêntico/Projetos/portal.redepronta.com"
    );

    fireEvent.click(screen.getByRole("button", { name: "Salvar" }));
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-proj-1/projects",
        expect.objectContaining({
          name: "Novo Portal",
          slug: "novo-portal",
          domain: "portal.redepronta.com",
          dev_path: "/var/www/dev-portal.redepronta.com",
        })
      );
    });

    // 2. Clicar na linha abre DetailDrawer com Contexto, Agente PTY, DevTasks e Anexos
    fireEvent.click(screen.getByText("SoftForge Core"));
    expect(await screen.findByText(/Diretório PROD \(Somente leitura/i)).toBeInTheDocument();
    expect(screen.getByText("V3N-68F")).toBeInTheDocument();
    expect(screen.getByTestId("mock-entity-attachments")).toHaveTextContent("projects:proj-1");

    // 3. Disparo rápido de Agente PTY
    fireEvent.click(screen.getByRole("button", { name: "Abrir Gemini" }));
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-proj-1/terminal/sessions",
        expect.objectContaining({
          profile: "agy",
          cwd: "/var/www/dev-softforge.redepronta.com",
        })
      );
      expect(window.location.pathname).toBe("/ia/agy");
    });
  });

  it("remove kebab 'Ações dos filtros' e exibe botão inline 'Limpar' apenas quando há filtros ativos", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/projects")) {
        return {
          data: {
            items: [sampleProject],
            total: 1,
            limit: 100,
            offset: 0,
          },
        } as never;
      }
      return { data: [] } as never;
    });

    render(
      <RouterProvider>
        <ProjectsView />
      </RouterProvider>
    );

    expect(await screen.findByText("SoftForge Core")).toBeInTheDocument();
    expect(screen.queryByTitle("Ações dos filtros")).toBeNull();
    expect(screen.queryByRole("button", { name: /^Limpar$/i })).toBeNull();

    const searchInput = screen.getByPlaceholderText(
      "Buscar por nome, slug, domínio ou stack..."
    ) as HTMLInputElement;
    fireEvent.change(searchInput, { target: { value: "SoftForge" } });

    const clearBtn = await screen.findByRole("button", { name: /^Limpar$/i });
    fireEvent.click(clearBtn);

    await waitFor(() => {
      expect(searchInput.value).toBe("");
      expect(screen.queryByRole("button", { name: /^Limpar$/i })).toBeNull();
    });

    const archivedSwitch = screen.getByRole("switch", { name: /Arquivados/i });
    fireEvent.click(archivedSwitch);
    expect(archivedSwitch).toHaveAttribute("aria-checked", "true");

    const clearFromSwitchBtn = await screen.findByRole("button", { name: /^Limpar$/i });
    fireEvent.click(clearFromSwitchBtn);

    await waitFor(() => {
      expect(archivedSwitch).toHaveAttribute("aria-checked", "false");
      expect(screen.queryByRole("button", { name: /^Limpar$/i })).toBeNull();
    });
  });
});
