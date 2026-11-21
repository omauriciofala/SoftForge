import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RouterProvider } from "@/core/router";
import { DashboardLayout } from "@/features/dashboard/DashboardLayout";
import {
  DEV_TASKS_CHANGED_EVENT,
  type RunningAgentTaskSummary,
  formatAgentRunningTasksTooltip,
  groupRunningTasksByAgentFeature,
  resolveAgentFeatureIdFromAssignedAgent,
} from "@/features/dashboard/agentWorkingTasks";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockWs = {
  id: "ws-agentico-1",
  name: "SoftForge",
  slug: "softforge",
  owner_id: "user-1",
  role: "owner" as const,
  created_at: "2026-11-20T10:00:00Z",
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

describe("AgentSidebarWorkingIndicator — IconLoader2 na Sidebar do App Agêntico", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  afterEach(() => {
    cleanup();
  });

  it("resolve assigned_agent para os perfis Hermes, Gemini (Agy), Claude, Codex e OpenCode", () => {
    expect(resolveAgentFeatureIdFromAssignedAgent("hermes")).toBe("terminal_hermes");
    expect(resolveAgentFeatureIdFromAssignedAgent("Hermes-Agent")).toBe("terminal_hermes");
    expect(resolveAgentFeatureIdFromAssignedAgent("antigravity")).toBe("terminal_agy");
    expect(resolveAgentFeatureIdFromAssignedAgent("agy")).toBe("terminal_agy");
    expect(resolveAgentFeatureIdFromAssignedAgent("agy-cli")).toBe("terminal_agy");
    expect(resolveAgentFeatureIdFromAssignedAgent("Gemini (Agy)")).toBe("terminal_agy");
    expect(resolveAgentFeatureIdFromAssignedAgent("claude")).toBe("terminal_claude");
    expect(resolveAgentFeatureIdFromAssignedAgent("claude-code")).toBe("terminal_claude");
    expect(resolveAgentFeatureIdFromAssignedAgent("anthropic")).toBe("terminal_claude");
    expect(resolveAgentFeatureIdFromAssignedAgent("codex")).toBe("terminal_codex");
    expect(resolveAgentFeatureIdFromAssignedAgent("openai-codex")).toBe("terminal_codex");
    expect(resolveAgentFeatureIdFromAssignedAgent("openai")).toBe("terminal_codex");
    expect(resolveAgentFeatureIdFromAssignedAgent("opencode")).toBe("terminal_opencode");
    expect(resolveAgentFeatureIdFromAssignedAgent("open-code")).toBe("terminal_opencode");
    expect(resolveAgentFeatureIdFromAssignedAgent("oc")).toBe("terminal_opencode");
    expect(resolveAgentFeatureIdFromAssignedAgent(null)).toBeNull();
    expect(resolveAgentFeatureIdFromAssignedAgent("")).toBeNull();
    expect(resolveAgentFeatureIdFromAssignedAgent("human-operator")).toBeNull();
  });

  it("filtra estritamente status === in_progress e formata tooltip para uma e múltiplas tarefas", () => {
    const tasks: RunningAgentTaskSummary[] = [
      {
        id: "t-1",
        code: "B4G-Y44",
        title: "Indicador na sidebar",
        status: "in_progress",
        assigned_agent: "antigravity",
      },
      {
        id: "t-2",
        code: "K7M-9P2",
        title: "Sincronizar fila",
        status: "in_progress",
        assigned_agent: "agy",
      },
      {
        id: "t-3",
        code: "HRM-123",
        title: "Investigar logs",
        status: "in_progress",
        assigned_agent: "hermes",
      },
      {
        id: "t-4",
        code: "CLD-999",
        title: "Tarefa pendente",
        status: "todo",
        assigned_agent: "claude",
      },
      {
        id: "t-5",
        code: "CLD-888",
        title: "Tarefa em revisão",
        status: "review",
        assigned_agent: "claude",
      },
      {
        id: "t-6",
        code: "CLD-777",
        title: "Tarefa concluída",
        status: "completed",
        assigned_agent: "claude",
      },
      {
        id: "t-7",
        code: "CLD-666",
        title: "Tarefa bloqueada",
        status: "blocked",
        assigned_agent: "claude",
      },
      {
        id: "t-8",
        code: "CLD-555",
        title: "Tarefa falhou",
        status: "failed",
        assigned_agent: "claude",
      },
      {
        id: "t-9",
        code: "CLD-444",
        title: "Tarefa cancelada",
        status: "cancelled",
        assigned_agent: "claude",
      },
    ];

    const grouped = groupRunningTasksByAgentFeature(tasks);
    expect(grouped.terminal_agy).toHaveLength(2);
    expect(grouped.terminal_hermes).toHaveLength(1);
    expect(grouped.terminal_claude).toBeUndefined();

    expect(formatAgentRunningTasksTooltip([])).toBe("");
    expect(formatAgentRunningTasksTooltip(grouped.terminal_hermes!)).toBe(
      "Em execução: HRM-123 — Investigar logs"
    );
    expect(formatAgentRunningTasksTooltip(grouped.terminal_agy!)).toBe(
      "2 em execução: B4G-Y44 — Indicador na sidebar • K7M-9P2 — Sincronizar fila"
    );
  });

  it("exibe IconLoader2 após o nome na Sidebar aberta, oculta ao recolher e atualiza via evento softforge:dev-tasks-changed", async () => {
    let currentRunningTasks: RunningAgentTaskSummary[] = [
      {
        id: "t-agy-1",
        code: "B4G-Y44",
        title: "Indicador na sidebar",
        status: "in_progress",
        assigned_agent: "antigravity",
      },
      {
        id: "t-hermes-1",
        code: "H9K-2M4",
        title: "Monitorar fila",
        status: "in_progress",
        assigned_agent: "hermes",
      },
      {
        id: "t-claude-todo",
        code: "C2P-8Q7",
        title: "Ainda pendente",
        status: "todo",
        assigned_agent: "claude",
      },
    ];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/dev-tasks?status=in_progress")) {
        return {
          data: {
            items: currentRunningTasks,
            total: currentRunningTasks.length,
          },
        } as never;
      }
      if (url.includes("/dev-tasks")) {
        return { data: { items: [], total: 0 } } as never;
      }
      if (url.includes("/session-tabs")) {
        return { data: { tabs: [] } } as never;
      }
      if (url.includes("/slices")) {
        return { data: [] } as never;
      }
      return { data: [] } as never;
    });
    vi.spyOn(AXIOS_INSTANCE, "put").mockResolvedValue({ data: {} } as never);

    window.history.replaceState(null, "", "/ia/tarefas/todas");

    render(
      <RouterProvider>
        <DashboardLayout />
      </RouterProvider>
    );

    const agySpinner = await screen.findByTestId("sidebar-agent-working-terminal_agy");
    const hermesSpinner = await screen.findByTestId("sidebar-agent-working-terminal_hermes");

    expect(agySpinner).toBeInTheDocument();
    expect(agySpinner.className).toContain("text-primary");
    expect(agySpinner.getAttribute("title")).toBe(
      "Em execução: B4G-Y44 — Indicador na sidebar"
    );
    expect(agySpinner.getAttribute("aria-label")).toBe(
      "Em execução: B4G-Y44 — Indicador na sidebar"
    );
    const agySvg = agySpinner.querySelector("svg");
    expect(agySvg).not.toBeNull();
    expect(agySvg?.getAttribute("class")).toContain("animate-spin");

    // Verifica que o texto "Gemini" aparece imediatamente antes do spinner no mesmo wrapper
    const sidebarNav = screen.getByRole("complementary", { name: "Navegação principal" });
    const agyLink = within(sidebarNav).getByRole("link", { name: /^Gemini\b/i });
    const agyLabelSpan = within(agyLink).getByText("Gemini");
    expect(
      agyLabelSpan.compareDocumentPosition(agySpinner) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();

    expect(hermesSpinner).toBeInTheDocument();
    expect(hermesSpinner.getAttribute("title")).toBe(
      "Em execução: H9K-2M4 — Monitorar fila"
    );

    // Claude tem apenas tarefa 'todo' e Codex/Tarefas/Console não têm execução ativa: sem spinner
    expect(screen.queryByTestId("sidebar-agent-working-terminal_claude")).toBeNull();
    expect(screen.queryByTestId("sidebar-agent-working-terminal_codex")).toBeNull();
    expect(screen.queryByTestId("sidebar-agent-working-terminal_opencode")).toBeNull();
    expect(screen.queryByTestId("sidebar-agent-working-dev_tasks")).toBeNull();
    expect(screen.queryByTestId("sidebar-agent-working-terminal")).toBeNull();

    // Recolher a Sidebar deve ocultar qualquer spinner
    fireEvent.click(
      screen.getByRole("button", { name: "Recolher barra lateral principal" })
    );
    await waitFor(() => {
      expect(screen.queryByTestId("sidebar-agent-working-terminal_agy")).toBeNull();
      expect(screen.queryByTestId("sidebar-agent-working-terminal_hermes")).toBeNull();
    });

    // Expandir novamente restaura os spinners
    fireEvent.click(
      screen.getByRole("button", { name: "Expandir barra lateral principal" })
    );
    await screen.findByTestId("sidebar-agent-working-terminal_agy");
    await screen.findByTestId("sidebar-agent-working-terminal_hermes");

    // Quando não há mais tarefas em execução e o evento customizado é disparado, os spinners somem imediatamente
    currentRunningTasks = [];
    act(() => {
      window.dispatchEvent(
        new CustomEvent(DEV_TASKS_CHANGED_EVENT, {
          detail: { workspaceId: mockWs.id },
        })
      );
    });

    await waitFor(() => {
      expect(screen.queryByTestId("sidebar-agent-working-terminal_agy")).toBeNull();
      expect(screen.queryByTestId("sidebar-agent-working-terminal_hermes")).toBeNull();
    });
  });
});
