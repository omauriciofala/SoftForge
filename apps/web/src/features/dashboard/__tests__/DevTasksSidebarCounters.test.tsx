import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RouterProvider } from "@/core/router";
import { DashboardLayout } from "@/features/dashboard/DashboardLayout";
import { DEV_TASKS_CHANGED_EVENT } from "@/features/dashboard/agentWorkingTasks";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockWs = {
  id: "ws-dev-tasks-counters-1",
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

describe("DevTasksSidebarCounters — Contadores em Aba Agêntico, Menu Tarefas e Sub-Sidebar", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  afterEach(() => {
    cleanup();
  });

  it("exibe contadores na Sidebar expandida (bg-primary), Sub-Sidebar (agrupa Abertas new+draft fora de attention_total) e Aba Agêntico (bg-muted), oculta ao recolher e reage a eventos", async () => {
    let countsPayload = {
      new: 3,
      draft: 2,
      interview: 2,
      planned: 3,
      in_progress: 1,
      review: 2,
      completed: 9,
      blocked: 1,
      attention_total: 6,
      total: 23,
    };

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/dev-tasks/counts")) {
        return { data: countsPayload } as never;
      }
      if (url.includes("/dev-tasks")) {
        return { data: { items: [], total: 0 } } as never;
      }
      if (url.includes("/session-tabs")) {
        return {
          data: { tabs: [{ app_id: "agentico", last_path: "/ia/tarefas/todas" }] },
        } as never;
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

    // 1. Sidebar Principal expandida: destaque bg-primary no item Tarefas (não soma draft)
    const sidebarCounter = await screen.findByTestId("sidebar-dev-tasks-attention");
    expect(sidebarCounter.textContent).toBe("6");
    expect(sidebarCounter.className).toContain("bg-primary");
    expect(sidebarCounter.className).toContain("text-primary-foreground");
    expect(sidebarCounter.getAttribute("title")).toBe(
      "6 tarefas em atenção: 3 em Plano, 1 em Execução, 2 em Homologação"
    );

    // 2. Sub-Sidebar (/ia/tarefas/*): destrincha Abertas (new + draft) + os estágios com cores semânticas suaves (/15)
    const subSidebar = screen.getByRole("complementary", {
      name: "Sub-navegação de Tarefas de IA",
    });

    const abertasEl = within(subSidebar).getByTestId("subnav-dev-tasks-count-abertas");
    expect(abertasEl.textContent).toBe("5");
    expect(abertasEl.className).toContain("bg-indigo-500/15");
    expect(abertasEl.getAttribute("title")).toBe("5 em Abertas (2 pendentes de revisão)");

    const entrevistaEl = within(subSidebar).getByTestId("subnav-dev-tasks-count-entrevista");
    expect(entrevistaEl.textContent).toBe("2");
    expect(entrevistaEl.className).toContain("bg-sky-500/15");

    const planoEl = within(subSidebar).getByTestId("subnav-dev-tasks-count-plano");
    expect(planoEl.textContent).toBe("3");
    expect(planoEl.className).toContain("bg-primary/15");

    const execucaoEl = within(subSidebar).getByTestId("subnav-dev-tasks-count-execucao");
    expect(execucaoEl.textContent).toBe("1");
    expect(execucaoEl.className).toContain("bg-blue-500/15");

    const homologacaoEl = within(subSidebar).getByTestId("subnav-dev-tasks-count-homologacao");
    expect(homologacaoEl.textContent).toBe("2");
    expect(homologacaoEl.className).toContain("bg-amber-500/15");

    const bloqueadasEl = within(subSidebar).getByTestId("subnav-dev-tasks-count-bloqueadas");
    expect(bloqueadasEl.textContent).toBe("1");
    expect(bloqueadasEl.className).toContain("bg-red-500/15");

    // Todas e Concluídas não exibem contador
    expect(within(subSidebar).getByRole("link", { name: "Todas" }).textContent).toBe("Todas");
    expect(within(subSidebar).getByRole("link", { name: "Concluídas" }).textContent).toBe(
      "Concluídas"
    );

    // 3. Aba Agêntico (SessionAppTabBar): visual discreto bg-muted igual a Conversa (exclui draft)
    const tabCounter = await screen.findByTestId("session-tab-agentico-attention");
    expect(tabCounter.textContent).toBe("6");
    expect(tabCounter.className).toContain("bg-muted");
    expect(tabCounter.className).toContain("text-muted-foreground");

    // 4. Zerar Abertas (new+draft), Entrevista e Bloqueadas oculta apenas esses estágios mantendo os demais
    countsPayload = {
      ...countsPayload,
      new: 0,
      draft: 0,
      interview: 0,
      blocked: 0,
      total: 15,
    };
    act(() => {
      window.dispatchEvent(
        new CustomEvent(DEV_TASKS_CHANGED_EVENT, {
          detail: { workspaceId: mockWs.id },
        })
      );
    });

    await waitFor(() => {
      expect(within(subSidebar).queryByTestId("subnav-dev-tasks-count-abertas")).toBeNull();
      expect(within(subSidebar).queryByTestId("subnav-dev-tasks-count-entrevista")).toBeNull();
      expect(within(subSidebar).queryByTestId("subnav-dev-tasks-count-bloqueadas")).toBeNull();
    });
    expect(within(subSidebar).getByTestId("subnav-dev-tasks-count-plano").textContent).toBe("3");
    expect(within(subSidebar).getByTestId("subnav-dev-tasks-count-execucao").textContent).toBe("1");
    expect(within(subSidebar).getByTestId("subnav-dev-tasks-count-homologacao").textContent).toBe(
      "2"
    );

    // 5. Recolher Sidebar Principal oculta contador visual do menu mantendo tooltip e contador na Aba Agêntico
    fireEvent.click(
      screen.getByRole("button", { name: "Recolher barra lateral principal" })
    );
    await waitFor(() => {
      expect(screen.queryByTestId("sidebar-dev-tasks-attention")).toBeNull();
    });

    const primaryAside = screen.getByRole("complementary", { name: "Navegação principal" });
    const collapsedTarefasLink = within(primaryAside).getByRole("link", { name: "Tarefas de IA" });
    expect(collapsedTarefasLink.getAttribute("title")).toBe(
      "Tarefas de IA — 6 tarefas em atenção: 3 em Plano, 1 em Execução, 2 em Homologação"
    );
    expect(screen.getByTestId("session-tab-agentico-attention").textContent).toBe("6");

    // Expandir novamente restaura o contador no menu
    fireEvent.click(
      screen.getByRole("button", { name: "Expandir barra lateral principal" })
    );
    expect(await screen.findByTestId("sidebar-dev-tasks-attention")).toBeInTheDocument();

    // 6. Zerar tudo remove contadores de aba, sidebar e sub-sidebar
    countsPayload = {
      new: 0,
      draft: 0,
      interview: 0,
      planned: 0,
      in_progress: 0,
      review: 0,
      completed: 15,
      blocked: 0,
      attention_total: 0,
      total: 15,
    };
    act(() => {
      window.dispatchEvent(
        new CustomEvent(DEV_TASKS_CHANGED_EVENT, {
          detail: { workspaceId: mockWs.id },
        })
      );
    });

    await waitFor(() => {
      expect(screen.queryByTestId("sidebar-dev-tasks-attention")).toBeNull();
      expect(screen.queryByTestId("session-tab-agentico-attention")).toBeNull();
      expect(within(subSidebar).queryByTestId("subnav-dev-tasks-count-abertas")).toBeNull();
      expect(within(subSidebar).queryByTestId("subnav-dev-tasks-count-plano")).toBeNull();
      expect(within(subSidebar).queryByTestId("subnav-dev-tasks-count-execucao")).toBeNull();
      expect(within(subSidebar).queryByTestId("subnav-dev-tasks-count-homologacao")).toBeNull();
    });
  });
});
