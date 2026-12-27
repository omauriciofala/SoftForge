import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RouterProvider } from "@/core/router";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { DEV_TASKS_SUB_NAV, type DevTask, DevTasksView, canDeleteDevTask } from "../DevTasksView";
import { ExecuteTaskModal } from "../ExecuteTaskModal";

let mockWorkspaceRole: "owner" | "admin" | "member" | "viewer" = "owner";

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({
    activeWorkspace: {
      id: "ws-1",
      name: "SoftForge",
      slug: "softforge",
      owner_id: "u-1",
      role: mockWorkspaceRole,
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

describe("DevTasksView — Pipeline de 6 Estágios, Subtarefas e Homologação", () => {
  beforeEach(() => {
    mockWorkspaceRole = "owner";
    vi.restoreAllMocks();
  });

  afterEach(() => {
    cleanup();
  });

  it("declara os estágios na sub-sidebar com Abertas e rótulos de uma palavra", () => {
    const items = DEV_TASKS_SUB_NAV[0].items.map((i) => ({ id: i.id, title: i.title }));
    expect(items).toEqual([
      { id: "todas", title: "Todas" },
      { id: "abertas", title: "Abertas" },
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
      domain_target: "sf.redepronta.com",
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

  it("abre modal Executar em /ia/tarefas/plano com alerta de concorrência, checkbox padrão e redireciona para o agente", async () => {
    const plannedTask = {
      id: "task-plan",
      task_number: 301,
      code: "PLN-111",
      formatted_number: "PLN-111",
      terminal_session_id: null,
      slice_name: "dev_tasks",
      workspace_id: "ws-1",
      project_id: null,
      title: "Implementar botão Executar na UI",
      instruction: "Criar modal de disparo",
      description: "Criar modal de disparo",
      plan_markdown: "## Plano\n- Modal",
      delivery_summary: null,
      dev_commit_sha: null,
      prod_version: null,
      domain_target: "sf.redepronta.com",
      task_type: "feature",
      priority: "high",
      status: "planned",
      target_files: ["DevTasksView.tsx"],
      acceptance_criteria: ["Abrir sessão PTY"],
      verification_command: "npm test",
      verification_output: null,
      git_branch: "dev",
      assigned_agent: "codex",
      created_by_id: null,
      created_at: "2026-11-21T00:00:00Z",
      updated_at: "2026-11-21T00:00:00Z",
      subtasks_total: 0,
      subtasks_completed: 0,
      subtasks: [],
      notes: [],
    };
    const runningTask = {
      ...plannedTask,
      id: "task-run",
      task_number: 302,
      code: "RUN-222",
      formatted_number: "RUN-222",
      status: "in_progress",
      terminal_session_id: "sess-run-222",
      assigned_agent: "antigravity",
      title: "Tarefa já em andamento no mesmo domínio",
    };

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/terminal/sessions")) {
        return {
          data: {
            items: [
              {
                id: "sess-claude-555",
                profile: "claude",
                is_alive: true,
                task_id: "task-exec",
                task_code: "EXE-555",
              },
            ],
          },
        } as never;
      }
      if (url.includes("/terminal/catalog")) {
        return {
          data: {
            host_bridge_connected: true,
            profiles: [],
            allowed_cwds: [
              { path: "/var/www/dev-sf.redepronta.com", label: "SoftForge DEV" },
              { path: "/var/www/sf.redepronta.com", label: "SoftForge PROD" },
            ],
          },
        } as never;
      }
      if (url.includes("/dev-tasks/task-plan")) {
        return { data: plannedTask } as never;
      }
      if (url.includes("/dev-tasks")) {
        return { data: { items: [plannedTask, runningTask], total: 2 } } as never;
      }
      return { data: [] } as never;
    });

    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({
      data: {
        task: {
          ...plannedTask,
          status: "in_progress",
          terminal_session_id: "sess-pln-999",
          assigned_agent: "codex",
        },
        session_id: "sess-pln-999",
        agent_profile: "codex",
        agent_route: "/ia/codex?session=sess-pln-999",
        cwd: "/var/www/dev-sf.redepronta.com",
        prompt_preview: "Execute a tarefa PLN-111",
      },
    } as never);

    window.history.replaceState(null, "", "/ia/tarefas/plano");

    render(
      <RouterProvider>
        <DevTasksView />
      </RouterProvider>
    );

    // Abrir pelo menu kebab da linha e fechar menu em seguida
    expect(await screen.findByText("PLN-111")).toBeInTheDocument();
    fireEvent.click(screen.getByTitle("Ações da tarefa PLN-111"));
    expect(
      within(screen.getByTestId("action-menu-content")).getByRole("button", { name: "Executar" })
    ).toBeInTheDocument();
    fireEvent.click(screen.getByTitle("Ações da tarefa PLN-111"));

    // Abrir Drawer e clicar em Executar
    fireEvent.click(screen.getByText("Implementar botão Executar na UI"));
    const execButton = await screen.findByTitle("Iniciar sessão PTY do agente para esta tarefa");
    fireEvent.click(execButton);

    // Modal exibe alerta de concorrência, exclui diretório PROD e traz checkbox marcado por padrão
    expect(await screen.findByText("Executar tarefa PLN-111")).toBeInTheDocument();
    expect(screen.getByText(/Concorrência detectada/i)).toBeInTheDocument();
    expect(screen.getByText(/RUN-222/)).toBeInTheDocument();

    const cwdSelect = screen.getByLabelText(/Diretório DEV/i) as HTMLSelectElement;
    const optionValues = Array.from(cwdSelect.options).map((o) => o.value);
    expect(optionValues).toContain("/var/www/dev-sf.redepronta.com");
    expect(optionValues).not.toContain("/var/www/sf.redepronta.com");

    const autoOpenCheckbox = screen.getByLabelText(
      /Abrir sessão do agente automaticamente/i
    ) as HTMLInputElement;
    expect(autoOpenCheckbox.checked).toBe(true);
    expect(screen.getByRole("button", { name: /OpenCode/i })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Confirmar" }));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/dev-tasks/task-plan/execute",
        expect.objectContaining({
          agent_profile: "codex",
          cwd: "/var/www/dev-sf.redepronta.com",
        })
      );
      expect(window.location.pathname).toBe("/ia/codex");
      expect(window.location.search).toBe("?session=sess-pln-999");
    });
  });

  it("permite reexecutar em Bloqueadas sem auto-open exibindo banner Ver Execução e abre sessão em 4. Em Execução", async () => {
    const blockedTask = {
      id: "task-blk",
      task_number: 401,
      code: "BLK-444",
      formatted_number: "BLK-444",
      terminal_session_id: null,
      slice_name: "webmail",
      workspace_id: "ws-1",
      project_id: null,
      title: "Corrigir falha SMTP",
      project_dev_path: "/var/www/dev-sf.redepronta.com",
      instruction: "Reexecutar após ajuste",
      description: "Reexecutar após ajuste",
      plan_markdown: "## Plano\n- Corrigir",
      domain_target: "sf.redepronta.com",
      task_type: "bugfix",
      priority: "urgent",
      status: "blocked",
      target_files: ["service.py"],
      acceptance_criteria: ["Enviar SMTP"],
      verification_command: "pytest",
      verification_output: null,
      git_branch: "dev",
      assigned_agent: "hermes",
      created_by_id: null,
      created_at: "2026-11-21T00:00:00Z",
      updated_at: "2026-11-21T00:00:00Z",
      subtasks_total: 0,
      subtasks_completed: 0,
      subtasks: [],
      notes: [],
    };
    const runningTask = {
      ...blockedTask,
      id: "task-exec",
      task_number: 402,
      code: "EXE-555",
      formatted_number: "EXE-555",
      status: "in_progress",
      assigned_agent: "claude",
      terminal_session_id: "sess-claude-555",
      title: "Tarefa rodando no Claude",
    };

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/terminal/sessions")) {
        return {
          data: {
            items: [
              {
                id: "sess-claude-555",
                profile: "claude",
                is_alive: true,
                task_id: "task-exec",
                task_code: "EXE-555",
              },
            ],
          },
        } as never;
      }
      if (url.includes("/terminal/catalog")) {
        return { data: { host_bridge_connected: true, profiles: [], allowed_cwds: [] } } as never;
      }
      if (url.includes("/dev-tasks/task-blk")) {
        return { data: blockedTask } as never;
      }
      if (url.includes("/dev-tasks/task-exec")) {
        return { data: runningTask } as never;
      }
      if (url.includes("/dev-tasks")) {
        return { data: { items: [blockedTask, runningTask], total: 2 } } as never;
      }
      return { data: [] } as never;
    });

    vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({
      data: {
        task: {
          ...blockedTask,
          status: "in_progress",
          terminal_session_id: "sess-hermes-777",
          assigned_agent: "hermes",
        },
        session_id: "sess-hermes-777",
        agent_profile: "hermes",
        agent_route: "/ia/hermes?session=sess-hermes-777",
        cwd: "/var/www/dev-sf.redepronta.com",
        prompt_preview: "Execute BLK-444",
      },
    } as never);

    window.history.replaceState(null, "", "/ia/tarefas/bloqueadas");

    render(
      <RouterProvider>
        <DevTasksView />
      </RouterProvider>
    );

    expect(await screen.findByText("BLK-444")).toBeInTheDocument();
    fireEvent.click(screen.getByTitle("Ações da tarefa BLK-444"));
    fireEvent.click(
      within(screen.getByTestId("action-menu-content")).getByRole("button", { name: "Reexecutar" })
    );

    const checkbox = (await screen.findByLabelText(
      /Abrir sessão do agente automaticamente/i
    )) as HTMLInputElement;
    fireEvent.click(checkbox);
    expect(checkbox.checked).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: "Confirmar" }));

    const openBannerBtn = await screen.findByRole("button", { name: "Ver Execução" });
    expect(window.location.pathname).toBe("/ia/tarefas/bloqueadas");

    fireEvent.click(openBannerBtn);
    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/hermes");
      expect(window.location.search).toBe("?session=sess-hermes-777");
    });

    // Em 4. Em Execução, o menu de linha oferece Ver Execução direto
    cleanup();
    window.history.replaceState(null, "", "/ia/tarefas/execucao");
    render(
      <RouterProvider>
        <DevTasksView />
      </RouterProvider>
    );

    expect(await screen.findByText("EXE-555")).toBeInTheDocument();
    fireEvent.click(screen.getByTitle("Ações da tarefa EXE-555"));
    fireEvent.click(
      within(screen.getByTestId("action-menu-content")).getByRole("button", {
        name: "Ver Execução",
      })
    );

    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/claude");
      expect(window.location.search).toBe("?session=sess-claude-555");
    });
  });

  it("cria tarefa em 1. Aberta via Nova Tarefa, agrupa new+draft em /ia/tarefas/abertas (e alias /nova) com badge Rascunho, confirma via confirm-new e inicia entrevista", async () => {
    const clipboardSpy = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: clipboardSpy },
      configurable: true,
    });

    const draftTask = {
      id: "task-draft-1",
      task_number: 225,
      code: "ZXY-789",
      formatted_number: "ZXY-789",
      terminal_session_id: null,
      slice_name: "core",
      workspace_id: "ws-1",
      project_id: null,
      title: "Adicionar exportação CSV",
      instruction: "Objetivo: Adicionar exportação CSV na listagem",
      description: "Objetivo: Adicionar exportação CSV na listagem",
      domain_target: "sf.redepronta.com",
      task_type: "feature",
      priority: "medium",
      status: "draft",
      target_files: [],
      acceptance_criteria: [],
      verification_command: null,
      verification_output: null,
      git_branch: null,
      assigned_agent: null,
      created_by_id: null,
      created_at: "2026-11-22T12:00:00Z",
      updated_at: "2026-11-22T12:00:00Z",
      subtasks_total: 0,
      subtasks_completed: 0,
      subtasks: [],
      notes: [],
    };

    const newTask = {
      ...draftTask,
      id: "task-new-2",
      task_number: 226,
      code: "NEW-456",
      formatted_number: "NEW-456",
      title: "Tarefa confirmada pronta para entrevista",
      instruction: "Objetivo: Iniciar fluxo da 1. Aberta",
      description: "Objetivo: Iniciar fluxo da 1. Aberta",
      status: "new",
    };

    let currentItems = [draftTask, newTask];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes(`/dev-tasks/${draftTask.id}`)) {
        return { data: currentItems.find((t) => t.id === draftTask.id) || draftTask } as never;
      }
      if (url.includes(`/dev-tasks/${newTask.id}`)) {
        return { data: currentItems.find((t) => t.id === newTask.id) || newTask } as never;
      }
      if (url.includes("/dev-tasks")) {
        return { data: { items: currentItems, total: currentItems.length } } as never;
      }
      return { data: [] } as never;
    });

    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockImplementation(async (url: string) => {
      if (url.endsWith("/dev-tasks")) {
        return { data: { ...newTask, title: "Criar filtro de auditoria" } } as never;
      }
      if (url.endsWith(`/${draftTask.id}/confirm-new`)) {
        currentItems = currentItems.map((t) =>
          t.id === draftTask.id ? { ...t, status: "new" } : t
        );
        return { data: { ...draftTask, status: "new" } } as never;
      }
      if (url.endsWith(`/${newTask.id}/interview`)) {
        currentItems = currentItems.map((t) =>
          t.id === newTask.id ? { ...t, status: "interview" } : t
        );
        return { data: { ...newTask, status: "interview" } } as never;
      }
      return { data: {} } as never;
    });

    const patchSpy = vi.spyOn(AXIOS_INSTANCE, "patch").mockResolvedValue({
      data: { ...draftTask, title: "Exportação CSV ajustada" },
    } as never);

    const deleteSpy = vi.spyOn(AXIOS_INSTANCE, "delete").mockImplementation(async () => {
      currentItems = currentItems.filter((t) => t.id !== draftTask.id);
      return { data: null } as never;
    });

    window.history.replaceState(null, "", "/ia/tarefas/todas");

    render(
      <RouterProvider>
        <DevTasksView />
      </RouterProvider>
    );

    expect(await screen.findByText("ZXY-789")).toBeInTheDocument();

    // 1. Botão primário 'Nova Tarefa' abre o modal Editor de Prompt limpo e salva direto em 1. Aberta (initial_status: "new")
    fireEvent.click(screen.getByRole("button", { name: "Nova Tarefa" }));
    const promptTextarea = await screen.findByLabelText("Prompt da Tarefa");
    expect((promptTextarea as HTMLTextAreaElement).value).toBe("");
    fireEvent.change(promptTextarea, {
      target: { value: "Objetivo: Criar filtro de auditoria" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Salvar" }));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/dev-tasks",
        expect.objectContaining({
          title: "Criar filtro de auditoria",
          initial_status: "new",
        })
      );
    });
    expect(postSpy).not.toHaveBeenCalledWith(
      expect.stringContaining("/execute"),
      expect.anything()
    );

    // 2. Na aba canônica /ia/tarefas/abertas: agrupa new + draft, mostra badge Rascunho e "1 pendente de revisão"
    cleanup();
    window.history.replaceState(null, "", "/ia/tarefas/abertas");
    render(
      <RouterProvider>
        <DevTasksView />
      </RouterProvider>
    );

    expect(await screen.findByText("ZXY-789")).toBeInTheDocument();
    expect(screen.getByText("NEW-456")).toBeInTheDocument();
    expect(screen.getByTestId(`draft-badge-${draftTask.id}`).textContent).toBe("Rascunho");
    expect(screen.getByTestId("dev-tasks-drafts-pending-hint").textContent).toContain(
      "1 pendente de revisão"
    );

    // Subfiltro /ia/tarefas/rascunho exibe apenas Rascunho e oculta NEW-456, e link aponta para /ia/tarefas/abertas
    fireEvent.click(screen.getByRole("button", { name: "Ver Rascunhos" }));
    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/tarefas/rascunho");
      expect(screen.getByText("ZXY-789")).toBeInTheDocument();
      expect(screen.queryByText("NEW-456")).toBeNull();
    });
    expect(screen.getByRole("button", { name: "Ver todas em 1. Aberta" })).toBeInTheDocument();

    // Abrir Drawer em Rascunho: testar Confirmar -> confirm-new
    fireEvent.click(screen.getByText("Adicionar exportação CSV"));
    const confirmBtn = await screen.findByRole("button", { name: "Confirmar" });
    fireEvent.click(confirmBtn);
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/ws-1/dev-tasks/${draftTask.id}/confirm-new`,
        {}
      );
    });

    // Alias retrocompatível /ia/tarefas/nova também carrega normalmente e restaurar draftTask no estado para testar Editar, Copiar Prompt e Excluir
    currentItems = [draftTask, newTask];
    cleanup();
    window.history.replaceState(null, "", "/ia/tarefas/nova");
    render(
      <RouterProvider>
        <DevTasksView />
      </RouterProvider>
    );

    expect(await screen.findByText("NEW-456")).toBeInTheDocument();

    // Em NEW-456 (status new): Abrir Drawer e clicar em Iniciar entrevista -> POST /interview
    fireEvent.click(screen.getByText("Tarefa confirmada pronta para entrevista"));
    const interviewBtn = await screen.findByRole("button", { name: "Iniciar entrevista" });
    fireEvent.click(interviewBtn);
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/ws-1/dev-tasks/${newTask.id}/interview`,
        {}
      );
    });
    fireEvent.click(screen.getByLabelText("Fechar Drawer"));

    // Copiar Prompt no ActionMenu do rascunho
    fireEvent.click(screen.getByTitle("Ações da tarefa ZXY-789"));
    fireEvent.click(
      within(screen.getByTestId("action-menu-content")).getByRole("button", {
        name: "Copiar Prompt",
      })
    );
    expect(clipboardSpy).toHaveBeenCalledWith(
      "Tarefa ZXY-789\n\nObjetivo: Adicionar exportação CSV na listagem"
    );

    // Editar pelo ActionMenu -> PATCH
    fireEvent.click(screen.getByTitle("Ações da tarefa ZXY-789"));
    fireEvent.click(
      within(screen.getByTestId("action-menu-content")).getByRole("button", {
        name: "Editar",
      })
    );
    const editTitleInput = await screen.findByLabelText("Título (opcional)");
    expect((editTitleInput as HTMLInputElement).value).toBe("Adicionar exportação CSV");
    fireEvent.change(editTitleInput, { target: { value: "Exportação CSV ajustada" } });
    fireEvent.click(screen.getByRole("button", { name: "Salvar" }));

    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/ws-1/dev-tasks/${draftTask.id}`,
        expect.objectContaining({ title: "Exportação CSV ajustada" })
      );
    });

    // Excluir pelo ActionMenu -> abre <Modal> de confirmação e chama DELETE
    fireEvent.click(screen.getByTitle("Ações da tarefa ZXY-789"));
    fireEvent.click(
      within(screen.getByTestId("action-menu-content")).getByRole("button", {
        name: "Excluir",
      })
    );

    expect(await screen.findByText("Excluir Rascunho")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Confirmar Exclusão" }));

    await waitFor(() => {
      expect(deleteSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/ws-1/dev-tasks/${draftTask.id}`
      );
    });
  });

  it("renderiza interview_summary, execution_prompt, autoavaliação e ação Entrevista no Drawer", async () => {
    const interviewTask = {
      id: "task-iv-drawer",
      task_number: 220,
      code: "WT6-CEF",
      formatted_number: "WT6-CEF",
      slice_name: "dev_tasks",
      workspace_id: "ws-1",
      project_id: null,
      title: "Assistente de entrevista no Drawer",
      instruction: "Renderizar compilação e prompt curado",
      description: "Renderizar compilação e prompt curado",
      interview_summary: "## Objetivo\n- Renderizar a compilação estruturada na UI.",
      plan_markdown: "## Plano\n- Drawer completo",
      execution_prompt: "[WT6-CEF] Prompt enxuto curado para o TUI.",
      self_evaluation: {
        score: 92,
        readiness: "ready",
        can_promote_to_plan: true,
        estimated_tokens: 140,
        checks: [
          {
            id: "objective_context",
            label: "Objetivo e Contexto",
            status: "pass",
            detail: "Contexto estruturado.",
          },
        ],
        open_questions: [],
        warnings: [],
        evaluated_at: "2026-11-23T12:00:00Z",
      },
      domain_target: "sf.redepronta.com",
      task_type: "feature",
      priority: "medium",
      status: "interview",
      target_files: ["DevTasksView.tsx"],
      acceptance_criteria: ["Renderizar interview_summary"],
      verification_command: "npm test",
      verification_output: null,
      git_branch: null,
      assigned_agent: "antigravity",
      created_by_id: null,
      created_at: "2026-11-23T00:00:00Z",
      updated_at: "2026-11-23T00:00:00Z",
      subtasks_total: 0,
      subtasks_completed: 0,
      subtasks: [],
      notes: [],
    };

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes(`/dev-tasks/${interviewTask.id}`)) {
        return { data: interviewTask } as never;
      }
      if (url.includes("/dev-tasks")) {
        return { data: { items: [interviewTask], total: 1 } } as never;
      }
      return { data: [] } as never;
    });

    window.history.replaceState(null, "", "/ia/tarefas/entrevista");

    render(
      <RouterProvider>
        <DevTasksView />
      </RouterProvider>
    );

    expect(await screen.findByText("WT6-CEF")).toBeInTheDocument();
    fireEvent.click(screen.getByText("Assistente de entrevista no Drawer"));

    const drawer = await screen.findByRole("dialog", { name: /Conteúdo da tarefa WT6-CEF/i });
    expect(within(drawer).getByText("Feature")).toHaveClass("uppercase");
    expect(within(drawer).getByText("dev_tasks")).toBeInTheDocument();

    expect(await screen.findByTestId("drawer-interview-summary")).toBeInTheDocument();
    expect(screen.getByText("Renderizar a compilação estruturada na UI.")).toBeInTheDocument();
    expect(screen.getByTestId("drawer-execution-prompt")).toBeInTheDocument();
    expect(screen.getByText("[WT6-CEF] Prompt enxuto curado para o TUI.")).toBeInTheDocument();
    expect(screen.getByTestId("drawer-self-evaluation")).toBeInTheDocument();
    expect(screen.getByText("92/100")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Entrevista" })).toBeInTheDocument();
  });

  it("remove kebab 'Ações dos filtros' e exibe botão inline condicional 'Limpar' preservando a aba /ia/tarefas/entrevista", async () => {
    const interviewTask = {
      id: "task-filter-1",
      task_number: 249,
      code: "YAZ-999",
      formatted_number: "YAZ-999",
      slice_name: "dev_tasks",
      workspace_id: "ws-1",
      project_id: "proj-1",
      project_slug: "softforge-core",
      title: "Filtro na entrevista",
      instruction: "Manter na mesma aba ao limpar",
      description: "Manter na mesma aba ao limpar",
      domain_target: "sf.redepronta.com",
      task_type: "feature",
      priority: "medium",
      status: "interview",
      target_files: ["DevTasksView.tsx"],
      acceptance_criteria: ["Permanecer em entrevista"],
      verification_command: "npm test",
      verification_output: null,
      git_branch: null,
      assigned_agent: "antigravity",
      created_by_id: null,
      created_at: "2026-11-23T00:00:00Z",
      updated_at: "2026-11-23T00:00:00Z",
      subtasks_total: 0,
      subtasks_completed: 0,
      subtasks: [],
      notes: [],
    };

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/dev-tasks")) {
        return { data: { items: [interviewTask], total: 1 } } as never;
      }
      if (url.includes("/projects")) {
        return {
          data: {
            items: [
              { id: "proj-1", name: "SoftForge Core", slug: "softforge-core" },
            ],
          },
        } as never;
      }
      return { data: [] } as never;
    });

    window.history.replaceState(null, "", "/ia/tarefas/entrevista?project=softforge-core");

    render(
      <RouterProvider>
        <DevTasksView />
      </RouterProvider>
    );

    expect(await screen.findByText("YAZ-999")).toBeInTheDocument();
    expect(screen.queryByTitle("Ações dos filtros")).toBeNull();

    // Com ?project ativo, botão inline Limpar está visível
    const clearBtnFromUrl = screen.getByRole("button", { name: /^Limpar$/i });
    fireEvent.click(clearBtnFromUrl);

    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/tarefas/entrevista");
      expect(window.location.search).toBe("");
      expect(screen.queryByRole("button", { name: /^Limpar$/i })).toBeNull();
    });

    // Digitar busca exibe botão inline Limpar; clicar limpa mantendo a aba
    const searchInput = screen.getByPlaceholderText("Buscar código, título ou slice...") as HTMLInputElement;
    fireEvent.change(searchInput, { target: { value: "entrevista" } });

    const clearBtnFromSearch = await screen.findByRole("button", { name: /^Limpar$/i });
    fireEvent.click(clearBtnFromSearch);

    await waitFor(() => {
      expect(searchInput.value).toBe("");
      expect(window.location.pathname).toBe("/ia/tarefas/entrevista");
      expect(screen.queryByRole("button", { name: /^Limpar$/i })).toBeNull();
    });
  });

  it("aplica PeriodListingFilters em /ia/tarefas/todas com totalizadores de período, Mais filtros e coluna Data DD/MM/AAAA", async () => {
    const octTask = {
      id: "task-oct-1",
      task_number: 251,
      code: "OCT-111",
      formatted_number: "OCT-111",
      slice_name: "core",
      workspace_id: "ws-1",
      project_id: null,
      title: "Tarefa de Outubro",
      instruction: "Escopo outubro",
      description: "Escopo outubro",
      domain_target: "sf.redepronta.com",
      task_type: "feature",
      priority: "high",
      status: "in_progress",
      target_files: [],
      acceptance_criteria: [],
      verification_command: null,
      verification_output: null,
      git_branch: null,
      assigned_agent: "antigravity",
      created_by_id: null,
      created_at: "2026-10-15T10:00:00Z",
      updated_at: "2026-10-15T10:00:00Z",
      subtasks_total: 0,
      subtasks_completed: 0,
      subtasks: [],
      notes: [],
    };
    const novTask = {
      ...octTask,
      id: "task-nov-2",
      task_number: 252,
      code: "NOV-222",
      formatted_number: "NOV-222",
      title: "Tarefa de Novembro",
      status: "completed",
      priority: "low",
      created_at: "2026-11-22T10:00:00Z",
      updated_at: "2026-11-22T10:00:00Z",
    };

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/dev-tasks")) {
        return { data: { items: [octTask, novTask], total: 2 } } as never;
      }
      if (url.includes("/projects")) {
        return { data: { items: [] } } as never;
      }
      return { data: [] } as never;
    });

    window.history.replaceState(null, "", "/ia/tarefas/todas");

    render(
      <RouterProvider>
        <DevTasksView />
      </RouterProvider>
    );

    expect(await screen.findByText("OCT-111")).toBeInTheDocument();
    expect(screen.getByText("NOV-222")).toBeInTheDocument();
    expect(screen.getByTestId("period-listing-filters")).toBeInTheDocument();
    expect(screen.getByText("Backlog")).toBeInTheDocument();
    expect(screen.getByText("Total no período")).toBeInTheDocument();
    expect(screen.getByText("15/10/2026")).toBeInTheDocument();
    expect(screen.getByText("22/11/2026")).toBeInTheDocument();

    // Selecionar intervalo de outubro via "Período personalizado"
    fireEvent.click(screen.getByTestId("period-selector-trigger"));
    fireEvent.click(screen.getByRole("button", { name: "Período personalizado" }));
    fireEvent.change(screen.getByLabelText("Data inicial"), {
      target: { value: "01/10/2026" },
    });
    fireEvent.change(screen.getByLabelText("Data final"), {
      target: { value: "31/10/2026" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Filtrar" }));

    await waitFor(() => {
      expect(screen.getByText("OCT-111")).toBeInTheDocument();
      expect(screen.queryByText("NOV-222")).toBeNull();
    });

    // Restaurar todo o período e filtrar por prioridade em Mais filtros
    fireEvent.click(screen.getByTestId("period-selector-trigger"));
    fireEvent.click(screen.getByRole("button", { name: "Todo o período" }));
    expect(await screen.findByText("NOV-222")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Mais filtros" }));
    const selects = screen.getAllByRole("combobox");
    fireEvent.change(selects[selects.length - 1], { target: { value: "low" } });

    await waitFor(() => {
      expect(screen.queryByText("OCT-111")).toBeNull();
      expect(screen.getByText("NOV-222")).toBeInTheDocument();
    });
  });

  it("permite ADMIN responder pergunta em aberto no Drawer para estágios permitidos e oculta em Concluídas", async () => {
    const taskWithPending = {
      id: "task-q-1",
      task_number: 258,
      code: "G8W-111",
      formatted_number: "G8W-111",
      slice_name: "dev_tasks",
      workspace_id: "ws-1",
      project_id: null,
      title: "Responder pergunta pendente",
      instruction: "Validar resposta via drawer",
      description: "Validar resposta via drawer",
      interview_summary: "## Perguntas em Aberto\n- Qual o limite de caracteres por resposta?",
      plan_markdown: "## Plano Original\n- Etapa 1",
      execution_prompt: "[G8W] Executar",
      self_evaluation: {
        score: 94,
        readiness: "needs_attention" as const,
        can_promote_to_plan: true,
        estimated_tokens: 90,
        checks: [
          {
            id: "open_questions",
            label: "Perguntas em Aberto",
            status: "warn" as const,
            detail: "1 pergunta(s) em aberto aguardando resposta do operador.",
          },
        ],
        open_questions: ["Qual o limite de caracteres por resposta?"],
        warnings: [],
        evaluated_at: "2026-11-24T12:00:00Z",
      },
      domain_target: "sf.redepronta.com",
      task_type: "bugfix",
      priority: "medium",
      status: "planned",
      target_files: ["apps/api/src/slices/dev_tasks/interview.py"],
      acceptance_criteria: ["Responder pelo drawer"],
      verification_command: "pytest",
      verification_output: null,
      git_branch: "dev",
      assigned_agent: "antigravity",
      created_by_id: null,
      created_at: "2026-11-24T12:00:00Z",
      updated_at: "2026-11-24T12:00:00Z",
      subtasks_total: 0,
      subtasks_completed: 0,
      subtasks: [],
      notes: [],
    };

    const updatedAfterAnswer = {
      ...taskWithPending,
      status: "interview",
      self_evaluation: {
        score: 100,
        readiness: "ready" as const,
        can_promote_to_plan: true,
        estimated_tokens: 95,
        checks: [
          {
            id: "open_questions",
            label: "Perguntas em Aberto",
            status: "pass" as const,
            detail: "Sem perguntas pendentes ou ambiguidades bloqueantes.",
          },
        ],
        open_questions: [],
        warnings: [],
        evaluated_at: "2026-11-24T12:05:00Z",
      },
    };

    const completedWithLegacyQuestion = {
      ...taskWithPending,
      id: "task-q-2",
      code: "G8W-222",
      formatted_number: "G8W-222",
      title: "Tarefa Concluída",
      status: "completed",
    };

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/dev-tasks/task-q-1")) {
        return { data: taskWithPending } as never;
      }
      if (url.includes("/dev-tasks/task-q-2")) {
        return { data: completedWithLegacyQuestion } as never;
      }
      if (url.includes("/dev-tasks")) {
        return {
          data: { items: [taskWithPending, completedWithLegacyQuestion], total: 2 },
        } as never;
      }
      if (url.includes("/projects")) {
        return { data: { items: [] } } as never;
      }
      return { data: [] } as never;
    });

    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValueOnce({
      data: {
        task: updatedAfterAnswer,
        compilation_markdown: "## Decisões\n- Limite de 260 caracteres.",
        self_evaluation: updatedAfterAnswer.self_evaluation,
        answered_question: "Qual o limite de caracteres por resposta?",
      },
    } as never);

    window.history.replaceState(null, "", "/ia/tarefas/todas");

    render(
      <RouterProvider>
        <DashboardLayoutSafeWrapper />
      </RouterProvider>
    );

    const rowCode = await screen.findByText("G8W-111");
    fireEvent.click(rowCode);

    const openQBox = await screen.findByTestId("drawer-open-questions");
    expect(openQBox.textContent).toContain("Qual o limite de caracteres por resposta?");

    fireEvent.click(screen.getByTestId("drawer-answer-question-btn-0"));

    expect(await screen.findByTestId("answer-question-reopen-hint")).toBeInTheDocument();
    expect(screen.getByTestId("answer-question-counter").textContent).toBe("0/260");

    const answerInput = screen.getByLabelText("Resposta / Decisão") as HTMLTextAreaElement;
    fireEvent.change(answerInput, { target: { value: "Limite fixo de 260 caracteres." } });
    expect(screen.getByTestId("answer-question-counter").textContent).toBe("30/260");

    fireEvent.click(screen.getByTestId("answer-question-submit-btn"));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/dev-tasks/task-q-1/interview/answer-question",
        {
          question: "Qual o limite de caracteres por resposta?",
          answer: "Limite fixo de 260 caracteres.",
        }
      );
      expect(screen.getByTestId("drawer-answer-feedback")).toBeInTheDocument();
      expect(screen.queryByTestId("drawer-open-questions")).toBeNull();
    });

    // Em tarefa concluída, mesmo se houver open_questions legado, botão Responder NÃO aparece
    fireEvent.click(screen.getByText("G8W-222"));
    await screen.findByTestId("drawer-open-questions");
    expect(screen.queryByTestId("drawer-answer-question-btn-0")).toBeNull();
  });

  it("exibe 'Retomar conversa' no ActionMenu/Drawer quando agent_conversation_id existe e dispara POST /resume-conversation", async () => {
    const taskWithSavedConv = {
      id: "task-conv-1",
      task_number: 250,
      code: "CNV-222",
      formatted_number: "CNV-222",
      slice_name: "dev_tasks",
      workspace_id: "ws-1",
      project_id: null,
      title: "Tarefa com conversa salva",
      instruction: "Continuar implementação",
      description: "Continuar implementação",
      plan_markdown: "## Plano",
      delivery_summary: null,
      dev_commit_sha: null,
      prod_version: null,
      domain_target: "sf.redepronta.com",
      task_type: "feature",
      priority: "high",
      status: "planned",
      target_files: ["a.py"],
      acceptance_criteria: ["OK"],
      verification_command: "echo OK",
      verification_output: null,
      git_branch: "dev",
      assigned_agent: "codex",
      agent_profile: "codex",
      agent_conversation_id: "codex-thr-12345678-aaaa",
      terminal_session_id: null,
      created_by_id: null,
      created_at: "2026-11-25T00:00:00Z",
      updated_at: "2026-11-25T00:00:00Z",
      subtasks_total: 0,
      subtasks_completed: 0,
      subtasks: [],
      notes: [],
    };

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/dev-tasks/task-conv-1")) {
        return { data: taskWithSavedConv } as never;
      }
      if (url.includes("/dev-tasks")) {
        return { data: { items: [taskWithSavedConv], total: 1 } } as never;
      }
      if (url.includes("/projects")) {
        return { data: { items: [] } } as never;
      }
      return { data: [] } as never;
    });

    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValueOnce({
      data: {
        task: { ...taskWithSavedConv, status: "in_progress", terminal_session_id: "pty-res-9" },
        session_id: "pty-res-9",
        agent_profile: "codex",
        agent_conversation_id: "codex-thr-12345678-aaaa",
        cwd: "/var/www/dev-sf.redepronta.com",
        prompt_preview: "Retomando...",
      },
    } as never);

    window.history.replaceState(null, "", "/ia/tarefas/todas");

    render(
      <RouterProvider>
        <DashboardLayoutSafeWrapper />
      </RouterProvider>
    );

    const rowCode = await screen.findByText("CNV-222");
    const row = rowCode.closest("tr");
    expect(row).not.toBeNull();
    fireEvent.click(within(row!).getByRole("button", { name: "Ações da tarefa CNV-222" }));
    expect(await screen.findByText("Retomar conversa")).toBeInTheDocument();

    fireEvent.click(rowCode);
    const meta = await screen.findByTestId("drawer-agent-conversation-meta");
    expect(meta.textContent).toContain("codex");
    expect(meta.textContent).toContain("codex-th");

    const resumeBtn = await screen.findByTestId("drawer-resume-conversation-btn");
    fireEvent.click(resumeBtn);

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/dev-tasks/task-conv-1/resume-conversation",
        {}
      );
    });
  });

  it("ExecuteTaskModal envia resume_conversation=true no mesmo agente, false ao desmarcar e false ao trocar de agente", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({
      data: { allowed_cwds: [] },
    } as never);
    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({
      data: {
        task: { id: "task-ex-conv" },
        session_id: "pty-1",
        agent_profile: "codex",
        cwd: "/var/www/dev-sf.redepronta.com",
        prompt_preview: "...",
      },
    } as never);

    const savedTask: DevTask = {
      id: "task-ex-conv",
      task_number: 251,
      code: "EXR-333",
      formatted_number: "EXR-333",
      slice_name: "dev_tasks",
      workspace_id: "ws-1",
      project_id: null,
      title: "Executar com retomada",
      project_dev_path: "/var/www/dev-sf.redepronta.com",
      instruction: "Executar",
      description: "Executar",
      plan_markdown: "## Plano",
      domain_target: "sf.redepronta.com",
      task_type: "feature",
      priority: "medium",
      status: "planned",
      target_files: ["a.py"],
      acceptance_criteria: ["OK"],
      verification_command: "echo OK",
      verification_output: null,
      git_branch: "dev",
      assigned_agent: "codex",
      agent_profile: "codex",
      agent_conversation_id: "codex-conv-98765432",
      created_by_id: null,
      created_at: "2026-11-25T00:00:00Z",
      updated_at: "2026-11-25T00:00:00Z",
      subtasks_total: 0,
      subtasks_completed: 0,
      subtasks: [],
      notes: [],
    };

    const { rerender } = render(
      <ExecuteTaskModal
        open={true}
        workspaceId="ws-1"
        task={savedTask}
        allTasks={[savedTask]}
        onClose={vi.fn()}
        onExecuted={vi.fn()}
      />
    );

    const resumeCheckbox = (await screen.findByTestId(
      "execute-task-resume-checkbox"
    )) as HTMLInputElement;
    expect(resumeCheckbox.checked).toBe(true);

    // 1. Submissão padrão no mesmo agente envia resume_conversation: true
    fireEvent.click(screen.getByRole("button", { name: "Confirmar" }));
    await waitFor(() => {
      expect(postSpy).toHaveBeenLastCalledWith(
        "/api/v1/workspaces/ws-1/dev-tasks/task-ex-conv/execute",
        expect.objectContaining({ agent_profile: "codex", resume_conversation: true })
      );
    });

    // 2. Desmarcar toggle envia resume_conversation: false
    rerender(
      <ExecuteTaskModal
        open={true}
        workspaceId="ws-1"
        task={{ ...savedTask }}
        allTasks={[savedTask]}
        onClose={vi.fn()}
        onExecuted={vi.fn()}
      />
    );
    const resumeCheckbox2 = (await screen.findByTestId(
      "execute-task-resume-checkbox"
    )) as HTMLInputElement;
    fireEvent.click(resumeCheckbox2);
    expect(resumeCheckbox2.checked).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Confirmar" }));
    await waitFor(() => {
      expect(postSpy).toHaveBeenLastCalledWith(
        "/api/v1/workspaces/ws-1/dev-tasks/task-ex-conv/execute",
        expect.objectContaining({ agent_profile: "codex", resume_conversation: false })
      );
    });

    // 3. Trocar para outro agente oculta toggle, mostra aviso e envia resume_conversation: false
    fireEvent.click(screen.getByRole("button", { name: /Claude/i }));
    expect(await screen.findByTestId("execute-task-clean-switch-hint")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Confirmar" }));
    await waitFor(() => {
      expect(postSpy).toHaveBeenLastCalledWith(
        "/api/v1/workspaces/ws-1/dev-tasks/task-ex-conv/execute",
        expect.objectContaining({ agent_profile: "claude", resume_conversation: false })
      );
    });

    // Sem pasta de desenvolvimento: avisa e não deixa confirmar; a captação do Carroz segue liberada
    const withoutDir = { ...savedTask, project_dev_path: null };
    rerender(
      <ExecuteTaskModal
        open={true}
        workspaceId="ws-1"
        task={withoutDir}
        allTasks={[withoutDir]}
        onClose={() => {}}
        onExecuted={() => {}}
      />
    );
    expect(await screen.findByText(/não tem pasta de desenvolvimento/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Confirmar" })).toBeDisabled();
    const operational = { ...withoutDir, created_by_actor: "carroz:external_sources" };
    rerender(
      <ExecuteTaskModal
        open={true}
        workspaceId="ws-1"
        task={operational}
        allTasks={[operational]}
        onClose={() => {}}
        onExecuted={() => {}}
      />
    );
    await waitFor(() => expect(screen.getByRole("button", { name: "Confirmar" })).toBeEnabled());
  });

  it("habilita <ColumnSelector /> em /ia/tarefas/todas com tableKey='dev-tasks' e ícone de raio em Ações mesmo com múltiplos filhos no DataTableCard", async () => {
    const sampleTask = {
      id: "task-cols-1",
      task_number: 300,
      code: "H82-GLW",
      formatted_number: "H82-GLW",
      slice_name: "design_system",
      workspace_id: "ws-1",
      project_id: null,
      title: "Canonizar ColumnSelector",
      instruction: "Testar colunas",
      description: "Testar colunas",
      plan_markdown: "## Plano",
      domain_target: "sf.redepronta.com",
      task_type: "feature",
      priority: "high",
      status: "planned",
      target_files: ["a.tsx"],
      acceptance_criteria: ["OK"],
      verification_command: "npm test",
      verification_output: null,
      git_branch: "dev",
      assigned_agent: "antigravity",
      created_by_id: null,
      created_at: "2026-11-26T08:00:00Z",
      updated_at: "2026-11-26T08:00:00Z",
      subtasks_total: 0,
      subtasks_completed: 0,
      subtasks: [],
      notes: [],
    };

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/dev-tasks")) {
        return { data: { items: [sampleTask], total: 1 } } as never;
      }
      return { data: [] } as never;
    });

    window.history.replaceState(null, "", "/ia/tarefas/todas");

    render(
      <RouterProvider>
        <DashboardLayoutSafeWrapper />
      </RouterProvider>
    );

    expect(await screen.findByText("H82-GLW")).toBeInTheDocument();

    // Coluna unificada 'Tipo' com Tipo acima de Slice (sem coluna 'Slice' separada)
    expect(screen.queryByRole("columnheader", { name: "Slice" })).toBeNull();
    expect(screen.getByRole("columnheader", { name: "Tipo" })).toBeInTheDocument();
    const row = screen.getByText("H82-GLW").closest("tr");
    expect(row).not.toBeNull();
    const typeTextEl = within(row!).getByText("Feature");
    const sliceTextEl = within(row!).getByText("design_system");
    expect(typeTextEl).toHaveClass("uppercase");
    expect(typeTextEl.closest("td")).toBe(sliceTextEl.closest("td"));

    // Prova que DataTableCard atravessou array de filhos e aplicou IconBolt na coluna Ações
    const actionHeader = screen.getByRole("columnheader", { name: "Ações" });
    expect(actionHeader.querySelector("svg")).not.toBeNull();

    const colTrigger = await screen.findByRole("button", {
      name: "Selecionar colunas da grade",
    });
    expect(colTrigger).toBeInTheDocument();

    fireEvent.click(colTrigger);
    const dialog = screen.getByRole("dialog", {
      name: "Configuração de colunas da tabela",
    });
    expect(within(dialog).getByLabelText("Ações")).toBeDisabled();
    expect(within(dialog).queryByLabelText("Slice")).toBeNull();
    fireEvent.click(within(dialog).getByLabelText("Tipo"));
    expect(screen.queryByRole("columnheader", { name: "Tipo" })).toBeNull();
    fireEvent.click(within(dialog).getByRole("button", { name: "Mostrar todas" }));
    expect(screen.getByRole("columnheader", { name: "Tipo" })).toBeInTheDocument();
  });

  it("DLL-SYN — canDeleteDevTask respeita RBAC por papel e estágio", () => {
    const mk = (status: DevTask["status"]) => ({ status }) as DevTask;
    for (const role of ["owner", "admin"] as const) {
      expect(canDeleteDevTask(mk("draft"), role)).toBe(true);
      expect(canDeleteDevTask(mk("new"), role)).toBe(true);
      expect(canDeleteDevTask(mk("interview"), role)).toBe(true);
      expect(canDeleteDevTask(mk("planned"), role)).toBe(true);
      expect(canDeleteDevTask(mk("in_progress"), role)).toBe(false);
      expect(canDeleteDevTask(mk("review"), role)).toBe(false);
      expect(canDeleteDevTask(mk("completed"), role)).toBe(false);
      expect(canDeleteDevTask(mk("blocked"), role)).toBe(false);
      expect(canDeleteDevTask(mk("failed"), role)).toBe(false);
      expect(canDeleteDevTask(mk("cancelled"), role)).toBe(false);
    }

    expect(canDeleteDevTask(mk("draft"), "member")).toBe(true);
    expect(canDeleteDevTask(mk("new"), "member")).toBe(true);
    expect(canDeleteDevTask(mk("interview"), "member")).toBe(false);
    expect(canDeleteDevTask(mk("planned"), "member")).toBe(false);
    expect(canDeleteDevTask(mk("in_progress"), "member")).toBe(false);

    expect(canDeleteDevTask(mk("draft"), "viewer")).toBe(false);
    expect(canDeleteDevTask(mk("new"), "viewer")).toBe(false);
  });

  it("DLL-SYN — permite excluir em Aberta, Entrevista e Plano via ActionMenu e Drawer em /ia/tarefas/todas e oculta nos estágios avançados", async () => {
    const buildTask = (id: string, code: string, status: DevTask["status"], title: string): DevTask => ({
      id,
      task_number: 330,
      code,
      formatted_number: code,
      slice_name: "dev_tasks",
      workspace_id: "ws-1",
      project_id: null,
      title,
      instruction: `Instrucao ${code}`,
      description: `Instrucao ${code}`,
      plan_markdown: "## Plano",
      domain_target: "sf.redepronta.com",
      task_type: "feature",
      priority: "medium",
      status,
      target_files: ["a.tsx"],
      acceptance_criteria: ["OK"],
      verification_command: "npm test",
      verification_output: null,
      git_branch: "dev",
      assigned_agent: "antigravity",
      created_by_id: null,
      created_at: "2026-12-03T10:00:00Z",
      updated_at: "2026-12-03T10:00:00Z",
      subtasks_total: 0,
      subtasks_completed: 0,
      subtasks: [],
      notes: [],
    });

    let tasksDb = [
      buildTask("t-new", "NEW-101", "new", "Tarefa Aberta"),
      buildTask("t-int", "INT-102", "interview", "Tarefa Entrevista"),
      buildTask("t-pln", "PLN-103", "planned", "Tarefa Plano"),
      buildTask("t-run", "RUN-104", "in_progress", "Tarefa Execucao"),
      buildTask("t-rev", "REV-105", "review", "Tarefa Homologacao"),
      buildTask("t-cmp", "CMP-106", "completed", "Tarefa Concluida"),
    ];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      const matched = tasksDb.find((t) => url.endsWith(`/dev-tasks/${t.id}`));
      if (matched) return { data: matched } as never;
      if (url.includes("/dev-tasks")) {
        return { data: { items: tasksDb, total: tasksDb.length } } as never;
      }
      return { data: [] } as never;
    });

    const deleteSpy = vi.spyOn(AXIOS_INSTANCE, "delete").mockImplementation(async (url: string) => {
      const id = url.split("/").pop();
      tasksDb = tasksDb.filter((t) => t.id !== id);
      return { data: {} } as never;
    });

    window.history.replaceState(null, "", "/ia/tarefas/todas");

    render(
      <RouterProvider>
        <DashboardLayoutSafeWrapper />
      </RouterProvider>
    );

    expect(await screen.findByText("NEW-101")).toBeInTheDocument();

    // 1. Excluir tarefa em 2. Entrevista via ActionMenu ([⋮])
    fireEvent.click(screen.getByTitle("Ações da tarefa INT-102"));
    fireEvent.click(
      within(screen.getByTestId("action-menu-content")).getByRole("button", { name: "Excluir" })
    );
    expect(await screen.findByText(/estágio 2\. Entrevista/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Confirmar Exclusão" }));

    await waitFor(() => {
      expect(deleteSpy).toHaveBeenCalledWith("/api/v1/workspaces/ws-1/dev-tasks/t-int");
    });
    await waitFor(() => {
      expect(screen.queryByText("INT-102")).toBeNull();
    });

    // 2. Excluir tarefa em 3. Plano via Drawer de detalhes
    fireEvent.click(screen.getByText("Tarefa Plano"));
    const drawerDeleteBtn = await screen.findByTestId("drawer-delete-task-btn");
    fireEvent.click(drawerDeleteBtn);
    expect(await screen.findByText(/estágio 3\. Plano/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Confirmar Exclusão" }));

    await waitFor(() => {
      expect(deleteSpy).toHaveBeenCalledWith("/api/v1/workspaces/ws-1/dev-tasks/t-pln");
    });
    await waitFor(() => {
      expect(screen.queryByText("PLN-103")).toBeNull();
    });

    // 3. Tarefa em 1. Aberta exibe Excluir no ActionMenu
    fireEvent.click(screen.getByTitle("Ações da tarefa NEW-101"));
    expect(
      within(screen.getByTestId("action-menu-content")).getByRole("button", { name: "Excluir" })
    ).toBeInTheDocument();
    fireEvent.click(screen.getByTitle("Ações da tarefa NEW-101"));

    // 4. Tarefas em Em Execução, Homologação e Concluída NÃO exibem Excluir no ActionMenu nem no Drawer
    for (const [code, title] of [
      ["RUN-104", "Tarefa Execucao"],
      ["REV-105", "Tarefa Homologacao"],
      ["CMP-106", "Tarefa Concluida"],
    ]) {
      fireEvent.click(screen.getByTitle(`Ações da tarefa ${code}`));
      expect(
        within(screen.getByTestId("action-menu-content")).queryByRole("button", { name: "Excluir" })
      ).toBeNull();
      fireEvent.click(screen.getByTitle(`Ações da tarefa ${code}`));
      fireEvent.click(screen.getByText(title));
      expect(screen.queryByTestId("drawer-delete-task-btn")).toBeNull();
    }
  });

  it("DLL-SYN — oculta exclusão em Entrevista e Plano para role member mantendo em Aberta/Rascunho", async () => {
    mockWorkspaceRole = "member";
    const mk = (id: string, code: string, status: DevTask["status"], title: string): DevTask => ({
      id,
      task_number: 331,
      code,
      formatted_number: code,
      slice_name: "dev_tasks",
      workspace_id: "ws-1",
      project_id: null,
      title,
      instruction: `Instrucao ${code}`,
      description: `Instrucao ${code}`,
      plan_markdown: "## Plano",
      domain_target: "sf.redepronta.com",
      task_type: "feature",
      priority: "medium",
      status,
      target_files: ["a.tsx"],
      acceptance_criteria: ["OK"],
      verification_command: "npm test",
      verification_output: null,
      git_branch: "dev",
      assigned_agent: "antigravity",
      created_by_id: null,
      created_at: "2026-12-03T10:00:00Z",
      updated_at: "2026-12-03T10:00:00Z",
      subtasks_total: 0,
      subtasks_completed: 0,
      subtasks: [],
      notes: [],
    });

    const tasksDb = [
      mk("t-m-new", "MNW-1", "new", "Member Aberta"),
      mk("t-m-int", "MIN-2", "interview", "Member Entrevista"),
      mk("t-m-pln", "MPL-3", "planned", "Member Plano"),
    ];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      const matched = tasksDb.find((t) => url.endsWith(`/dev-tasks/${t.id}`));
      if (matched) return { data: matched } as never;
      if (url.includes("/dev-tasks")) {
        return { data: { items: tasksDb, total: tasksDb.length } } as never;
      }
      return { data: [] } as never;
    });

    window.history.replaceState(null, "", "/ia/tarefas/todas");
    render(
      <RouterProvider>
        <DashboardLayoutSafeWrapper />
      </RouterProvider>
    );

    expect(await screen.findByText("MNW-1")).toBeInTheDocument();

    fireEvent.click(screen.getByTitle("Ações da tarefa MNW-1"));
    expect(
      within(screen.getByTestId("action-menu-content")).getByRole("button", { name: "Excluir" })
    ).toBeInTheDocument();
    fireEvent.click(screen.getByTitle("Ações da tarefa MNW-1"));

    fireEvent.click(screen.getByTitle("Ações da tarefa MIN-2"));
    expect(
      within(screen.getByTestId("action-menu-content")).queryByRole("button", { name: "Excluir" })
    ).toBeNull();
    fireEvent.click(screen.getByTitle("Ações da tarefa MIN-2"));
    fireEvent.click(screen.getByText("Member Entrevista"));
    expect(screen.queryByTestId("drawer-delete-task-btn")).toBeNull();

    fireEvent.click(screen.getByTitle("Ações da tarefa MPL-3"));
    expect(
      within(screen.getByTestId("action-menu-content")).queryByRole("button", { name: "Excluir" })
    ).toBeNull();
    fireEvent.click(screen.getByTitle("Ações da tarefa MPL-3"));
    fireEvent.click(screen.getByText("Member Plano"));
    expect(screen.queryByTestId("drawer-delete-task-btn")).toBeNull();
  });

  it("AHV-SLR: Ver Execução resolve perfil real (/ia/console e por task_code) e faz fallback para Drawer com Retomar conversa", async () => {
    const baseTask = {
      project_id: null,
      domain_target: "sf.redepronta.com",
      task_type: "feature",
      priority: "medium",
      target_files: ["a.tsx"],
      acceptance_criteria: ["OK"],
      verification_command: "npm test",
      verification_output: null,
      git_branch: "dev",
      created_by_id: null,
      created_at: "2026-12-08T10:00:00Z",
      updated_at: "2026-12-08T10:00:00Z",
      subtasks_total: 0,
      subtasks_completed: 0,
      subtasks: [],
      notes: [],
    };

    const consoleTask = {
      ...baseTask,
      id: "task-console-1",
      task_number: 501,
      code: "CON-501",
      formatted_number: "CON-501",
      title: "Execução no Console PTY",
      instruction: "Rodar via console",
      description: "Rodar via console",
      status: "in_progress",
      assigned_agent: "antigravity",
      terminal_session_id: "sess-console-99",
      agent_conversation_id: null,
      workspace_id: "ws-1",
    };

    const codeMatchTask = {
      ...baseTask,
      id: "task-code-2",
      task_number: 502,
      code: "COD-502",
      formatted_number: "COD-502",
      title: "Execução casada por task_code",
      instruction: "Sem terminal_session_id salvo",
      description: "Sem terminal_session_id salvo",
      status: "in_progress",
      assigned_agent: "antigravity",
      terminal_session_id: null,
      agent_conversation_id: null,
      workspace_id: "ws-1",
    };

    const deadSessionTask = {
      ...baseTask,
      id: "task-dead-3",
      task_number: 503,
      code: "DED-503",
      formatted_number: "DED-503",
      title: "Execução sem sessão viva",
      instruction: "Sessão encerrada",
      description: "Sessão encerrada",
      status: "in_progress",
      assigned_agent: "agy",
      terminal_session_id: "sess-morta-00",
      agent_conversation_id: "conv-retomar-777",
      workspace_id: "ws-1",
    };

    const tasksList = [consoleTask, codeMatchTask, deadSessionTask];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/terminal/sessions")) {
        return {
          data: {
            items: [
              {
                id: "sess-console-99",
                profile: "host_bash",
                is_alive: true,
                task_id: null,
                task_code: null,
              },
              {
                id: "sess-codex-502",
                profile: "codex",
                is_alive: true,
                task_id: null,
                task_code: "COD-502",
              },
              {
                id: "sess-morta-00",
                profile: "agy",
                is_alive: false,
                task_id: "task-dead-3",
                task_code: "DED-503",
              },
            ],
          },
        } as never;
      }
      const detail = tasksList.find((t) => url.endsWith(`/dev-tasks/${t.id}`));
      if (detail) return { data: detail } as never;
      if (url.includes("/dev-tasks")) {
        return { data: { items: tasksList, total: tasksList.length } } as never;
      }
      return { data: [] } as never;
    });

    // 1. Navega para /ia/console quando sessão viva tem profile=host_bash
    window.history.replaceState(null, "", "/ia/tarefas/execucao");
    render(
      <RouterProvider>
        <DevTasksView />
      </RouterProvider>
    );

    expect(await screen.findByText("CON-501")).toBeInTheDocument();
    fireEvent.click(screen.getByTitle("Ações da tarefa CON-501"));
    fireEvent.click(
      within(screen.getByTestId("action-menu-content")).getByRole("button", {
        name: "Ver Execução",
      })
    );
    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/console");
      expect(window.location.search).toBe("?session=sess-console-99");
    });

    // 2. Tarefa sem terminal_session_id mas com sessão viva casando por task_code -> /ia/codex
    cleanup();
    window.history.replaceState(null, "", "/ia/tarefas/execucao");
    render(
      <RouterProvider>
        <DevTasksView />
      </RouterProvider>
    );

    expect(await screen.findByText("COD-502")).toBeInTheDocument();
    fireEvent.click(screen.getByTitle("Ações da tarefa COD-502"));
    fireEvent.click(
      within(screen.getByTestId("action-menu-content")).getByRole("button", {
        name: "Ver Execução",
      })
    );
    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/codex");
      expect(window.location.search).toBe("?session=sess-codex-502");
    });

    // 3. Fallback quando não há sessão viva -> abre Drawer com aviso discreto e botão Retomar conversa
    cleanup();
    window.history.replaceState(null, "", "/ia/tarefas/execucao");
    render(
      <RouterProvider>
        <DevTasksView />
      </RouterProvider>
    );

    expect(await screen.findByText("DED-503")).toBeInTheDocument();
    fireEvent.click(screen.getByTitle("Ações da tarefa DED-503"));
    fireEvent.click(
      within(screen.getByTestId("action-menu-content")).getByRole("button", {
        name: "Ver Execução",
      })
    );

    const notice = await screen.findByTestId("drawer-no-live-session-notice");
    expect(notice).toHaveTextContent("Nenhuma sessão TUI ativa no servidor para esta tarefa.");
    expect(screen.getByTestId("drawer-view-execution-btn")).toHaveTextContent("Ver Execução");
    expect(screen.getByTestId("drawer-resume-conversation-btn")).toBeInTheDocument();
  });
});

function DashboardLayoutSafeWrapper() {
  return <DevTasksView />;
}
