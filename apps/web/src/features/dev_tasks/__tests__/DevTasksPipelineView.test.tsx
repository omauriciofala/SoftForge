import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RouterProvider } from "@/core/router";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { DEV_TASKS_SUB_NAV, DevTasksView } from "../DevTasksView";

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({
    activeWorkspace: {
      id: "ws-1",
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
  EntityAttachments: () => <div data-testid="mock-attachments" />,
}));

describe("DevTasksView — Pipeline de 5 Estágios, Subtarefas e Homologação", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    cleanup();
  });

  it("declara os 5 estágios na sub-sidebar com rótulos de uma palavra", () => {
    const items = DEV_TASKS_SUB_NAV[0].items.map((i) => ({ id: i.id, title: i.title }));
    expect(items).toEqual([
      { id: "todas", title: "Todas" },
      { id: "entrevista", title: "Entrevista" },
      { id: "plano", title: "Plano" },
      { id: "execucao", title: "Execução" },
      { id: "homologacao", title: "Homologação" },
      { id: "concluidas", title: "Concluídas" },
      { id: "bloqueadas", title: "Bloqueadas" },
    ]);
  });

  it("exibe contador X/Y de subtarefas na linha e botões Concluir / Devolver no Drawer em 4. Homologação", async () => {
    const rootTask = {
      id: "task-1",
      task_number: 204,
      code: "CXC-5AX",
      formatted_number: "CXC-5AX",
      slice_name: "dev_tasks",
      workspace_id: "ws-1",
      project_id: null,
      title: "Maturar Pipeline de 5 Estágios",
      instruction: "Executar pipeline completo",
      description: "Executar pipeline completo",
      plan_markdown: "## Plano\n- Etapa 1",
      delivery_summary: "Entrega validada",
      dev_commit_sha: "abc1234",
      prod_version: null,
      domain_target: "softforge.redepronta.com",
      task_type: "feature",
      priority: "high",
      status: "review",
      target_files: ["models.py"],
      acceptance_criteria: ["Passar verify"],
      verification_command: "pytest",
      verification_output: "OK",
      git_branch: "dev",
      assigned_agent: "antigravity",
      created_by_id: null,
      created_at: "2026-11-21T00:00:00Z",
      updated_at: "2026-11-21T00:00:00Z",
      subtasks_total: 2,
      subtasks_completed: 2,
      subtasks: [
        {
          id: "sub-1",
          task_number: 205,
          code: "SUB-111",
          formatted_number: "SUB-111",
          parent_task_id: "task-1",
          slice_name: "dev_tasks",
          title: "Subtarefa API",
          instruction: null,
          status: "completed",
          priority: "high",
          task_type: "feature",
          assigned_agent: "claude",
          verification_command: "pytest",
          delivery_summary: "API pronta",
          created_at: "2026-11-21T00:00:00Z",
          updated_at: "2026-11-21T00:00:00Z",
        },
      ],
      notes: [],
    };

    const getSpy = vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/dev-tasks/task-1")) {
        return { data: rootTask } as never;
      }
      if (url.includes("/dev-tasks")) {
        return { data: { items: [rootTask], total: 1 } } as never;
      }
      return { data: [] } as never;
    });
    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({
      data: { ...rootTask, status: "planned" },
    } as never);

    window.history.replaceState(null, "", "/ia/tarefas/homologacao");

    render(
      <RouterProvider>
        <DevTasksView />
      </RouterProvider>
    );

    expect(await screen.findByText("CXC-5AX")).toBeInTheDocument();
    expect(screen.getByText("2/2")).toBeInTheDocument();
    expect(getSpy).toHaveBeenCalledWith(expect.stringContaining("root_only=true"));

    // Abrir Drawer
    fireEvent.click(screen.getByText("Maturar Pipeline de 5 Estágios"));
    expect(await screen.findByText("Decisão da Homologação")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Concluir" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Devolver" })).toBeInTheDocument();
    expect(screen.getByText("SUB-111")).toBeInTheDocument();

    // Testar Devolver
    fireEvent.click(screen.getByRole("button", { name: "Devolver" }));
    const reasonBox = screen.getByLabelText("Motivo da devolução");
    fireEvent.change(reasonBox, { target: { value: "Ajustar espaçamento" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirmar" }));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/dev-tasks/task-1/return",
        { reason: "Ajustar espaçamento" }
      );
    });
  });
});
