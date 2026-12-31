import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RouterProvider } from "@/core/router";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { type DevTask, DevTasksView } from "../DevTasksView";
import { ExecuteTaskModal } from "../ExecuteTaskModal";
import { describeRemoteState } from "../remoteExecution";

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({
    activeWorkspace: { id: "ws-1", name: "SoftForge", slug: "softforge", role: "owner" },
    workspaces: [],
  }),
  useOptionalWorkspaces: () => null,
}));

vi.mock("@/features/storage/EntityAttachments", () => ({ EntityAttachments: () => null }));

const baseTask = {
  id: "task-r1",
  task_number: 1,
  code: "RMT-222",
  formatted_number: "RMT-222",
  slice_name: "core",
  workspace_id: "ws-1",
  project_id: "p-1",
  project_execution_host: "exec-1",
  title: "Tarefa remota",
  instruction: null,
  description: null,
  task_type: "feature",
  priority: "medium",
  status: "planned",
  target_files: ["a.py"],
  acceptance_criteria: ["OK"],
  verification_command: "echo OK",
  verification_output: null,
  git_branch: null,
  assigned_agent: "codex",
  created_by_id: null,
  created_at: "2026-12-31T00:00:00Z",
  updated_at: "2026-12-31T00:00:00Z",
  notes: [],
} as DevTask;

afterEach(() => vi.restoreAllMocks());

describe("Execução remota", () => {
  it.each([
    ["queued", true, "Aguardando o exec-1"],
    ["running", true, "Em execução no exec-1"],
    ["cancelling", true, "Cancelando no exec-1"],
    ["queued", false, "exec-1 sem resposta"],
    ["running", false, "exec-1 sem resposta"],
  ] as const)("mostra a situação %s (servidor respondendo: %s)", (state, online, label) => {
    const info = describeRemoteState({ ...baseTask, remote_state: state, executor_online: online });
    expect(info?.label).toBe(label);
  });

  it("não mostra situação remota fora da fila", () => {
    expect(describeRemoteState(baseTask)).toBeNull();
  });

  it("coloca na fila sem pedir pasta local, agente nem abrir terminal", async () => {
    const getSpy = vi.spyOn(AXIOS_INSTANCE, "get");
    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({
      data: {
        task: baseTask,
        session_id: null,
        agent_profile: "claude",
        agent_route: null,
        cwd: null,
        prompt_preview: "",
        execution_host: "exec-1",
      },
    } as never);
    const onExecuted = vi.fn();
    render(
      <ExecuteTaskModal
        open
        workspaceId="ws-1"
        task={{ ...baseTask, executor_online: false }}
        allTasks={[]}
        onClose={vi.fn()}
        onExecuted={onExecuted}
      />
    );

    expect(screen.getByTestId("execute-remote-note")).toHaveTextContent("não está respondendo agora");
    expect(screen.queryByText("Agente Executor")).not.toBeInTheDocument();
    expect(screen.queryByText(/Abrir sessão do agente/)).not.toBeInTheDocument();
    expect(getSpy).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText("Tempo máximo"), { target: { value: "60" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirmar" }));
    await waitFor(() => expect(onExecuted).toHaveBeenCalledWith(expect.anything(), false));
    expect(postSpy).toHaveBeenCalledWith("/api/v1/workspaces/ws-1/dev-tasks/task-r1/execute", {
      agent_profile: "claude",
      extra_instruction: null,
      timeout_minutes: 60,
    });
  });

  it("mostra a execução no outro servidor e permite cancelar pela tela", async () => {
    const running = {
      ...baseTask,
      status: "in_progress",
      execution_host: "exec-1",
      dispatch_status: "remote_running",
      remote_state: "running",
      executor_online: true,
    } as DevTask;
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/dev-tasks/task-r1")) return { data: running } as never;
      if (url.includes("/dev-tasks?")) return { data: { items: [running], total: 1 } } as never;
      return { data: [] } as never;
    });
    const postSpy = vi
      .spyOn(AXIOS_INSTANCE, "post")
      .mockResolvedValue({ data: { ...running, remote_state: "cancelling" } } as never);
    window.history.replaceState(null, "", "/ia/tarefas/execucao");
    render(
      <RouterProvider>
        <DevTasksView />
      </RouterProvider>
    );

    expect(await screen.findByTestId("remote-state-task-r1")).toHaveTextContent(
      "Em execução no exec-1"
    );
    fireEvent.click(screen.getAllByText("Tarefa remota")[0]);
    expect(await screen.findByTestId("drawer-remote-state")).toBeInTheDocument();
    expect(screen.queryByTestId("drawer-view-execution-btn")).not.toBeInTheDocument();
    expect(screen.queryByText(/remote_running/)).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId("drawer-cancel-execution-btn"));
    expect(postSpy).not.toHaveBeenCalled();
    fireEvent.click(await screen.findByRole("button", { name: "Confirmar cancelamento" }));
    await waitFor(() =>
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/dev-tasks/task-r1/cancel-execution",
        {}
      )
    );
    await waitFor(() =>
      expect(screen.getByTestId("drawer-remote-state")).toHaveTextContent("Cancelando no exec-1")
    );
  });
});
