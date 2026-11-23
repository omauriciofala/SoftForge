import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RouterProvider } from "@/core/router";
import { DashboardLayout } from "@/features/dashboard/DashboardLayout";
import { AXIOS_INSTANCE } from "@/lib/api-client";

type WorkspaceRole = "owner" | "admin" | "member";

let mockRole: WorkspaceRole = "owner";
let mockHostname = "softforge.redepronta.com";

vi.mock("@/lib/utils", async () => {
  const actual = await vi.importActual<typeof import("@/lib/utils")>("@/lib/utils");
  return {
    ...actual,
    isDevelopmentEnvironment: (h?: string) => actual.isDevelopmentEnvironment(h ?? mockHostname),
    resolveDevelopmentEnvironmentUrl: (h?: string, p?: string, o?: string) =>
      actual.resolveDevelopmentEnvironmentUrl(h ?? mockHostname, p ?? "https:", o),
  };
});

vi.mock("@/features/workspaces/WorkspaceContext", () => {
  const getWorkspace = () => ({
    id: "ws-home-dev-link-1",
    name: "SoftForge",
    slug: "softforge",
    owner_id: "user-1",
    role: mockRole,
    created_at: "2026-11-20T10:00:00Z",
  });
  return {
    useWorkspaces: () => {
      const ws = getWorkspace();
      return {
        activeWorkspace: ws,
        workspaces: [ws],
        setActiveWorkspace: vi.fn(),
        createWorkspace: vi.fn(),
      };
    },
    useOptionalWorkspaces: () => {
      const ws = getWorkspace();
      return {
        activeWorkspace: ws,
        workspaces: [ws],
        setActiveWorkspace: vi.fn(),
        createWorkspace: vi.fn(),
      };
    },
  };
});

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

describe("HomeDevEnvironmentLink — Atalho 'Desenvolvimento' na sidebar do App Home", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    mockRole = "owner";
    mockHostname = "softforge.redepronta.com";
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/session-tabs")) {
        return { data: { tabs: [] } } as never;
      }
      if (url.includes("/dev-tasks")) {
        return { data: { items: [], total: 0 } } as never;
      }
      return { data: [] } as never;
    });
    vi.spyOn(AXIOS_INSTANCE, "put").mockResolvedValue({ data: {} } as never);
  });

  afterEach(() => {
    cleanup();
  });

  it("exibe seção 'Ambiente' e link 'Desenvolvimento' em produção para owner no App Home (expandida e recolhida)", () => {
    window.history.replaceState(null, "", "/home/inicio");

    render(
      <RouterProvider>
        <DashboardLayout />
      </RouterProvider>
    );

    const sidebarAside = screen.getByRole("complementary", {
      name: "Navegação principal",
    });

    const sectionLabels = within(sidebarAside)
      .getAllByTestId("primary-sidebar-section-label")
      .map((el) => el.textContent);
    expect(sectionLabels).toEqual(["Ambiente"]);

    const devLink = within(sidebarAside).getByTestId("sidebar-dev-environment-link");
    expect(devLink).toHaveTextContent("Desenvolvimento");
    expect(devLink.getAttribute("href")).toBe("https://dev-softforge.redepronta.com");
    expect(devLink.getAttribute("target")).toBe("_blank");
    expect(devLink.getAttribute("rel")).toBe("noopener noreferrer");

    // Recolhe a sidebar principal (w-14): mantém o link compacto e sem hr/separator
    fireEvent.click(
      screen.getByRole("button", { name: "Recolher barra lateral principal" })
    );

    expect(
      within(sidebarAside).queryAllByTestId("primary-sidebar-section-label")
    ).toHaveLength(0);
    const collapsedLink = within(sidebarAside).getByTestId("sidebar-dev-environment-link");
    expect(collapsedLink.getAttribute("href")).toBe("https://dev-softforge.redepronta.com");
    expect(collapsedLink.getAttribute("target")).toBe("_blank");
    expect(collapsedLink.getAttribute("rel")).toBe("noopener noreferrer");
    expect(collapsedLink.getAttribute("aria-label")).toBe("Desenvolvimento");

    const navEl = sidebarAside.querySelector("nav");
    expect(navEl?.querySelectorAll("hr")).toHaveLength(0);
    expect(within(sidebarAside).queryAllByRole("separator")).toHaveLength(0);
  });

  it("oculta o atalho 'Desenvolvimento' para papéis não-owner (admin e member) em produção", () => {
    window.history.replaceState(null, "", "/home/inicio");

    mockRole = "admin";
    const { unmount } = render(
      <RouterProvider>
        <DashboardLayout />
      </RouterProvider>
    );
    expect(screen.queryByTestId("sidebar-dev-environment-link")).toBeNull();
    expect(screen.queryAllByTestId("primary-sidebar-section-label")).toHaveLength(0);
    unmount();

    mockRole = "member";
    render(
      <RouterProvider>
        <DashboardLayout />
      </RouterProvider>
    );
    expect(screen.queryByTestId("sidebar-dev-environment-link")).toBeNull();
    expect(screen.queryAllByTestId("primary-sidebar-section-label")).toHaveLength(0);
  });

  it("oculta o atalho 'Desenvolvimento' fora do App Home mesmo para owner em produção", () => {
    window.history.replaceState(null, "", "/ia/tarefas/todas");

    render(
      <RouterProvider>
        <DashboardLayout />
      </RouterProvider>
    );

    expect(screen.queryByTestId("sidebar-dev-environment-link")).toBeNull();
  });

  it("oculta o atalho 'Desenvolvimento' quando já está em dev-* ou localhost", () => {
    window.history.replaceState(null, "", "/home/inicio");

    mockHostname = "dev-softforge.redepronta.com";
    const { unmount } = render(
      <RouterProvider>
        <DashboardLayout />
      </RouterProvider>
    );
    expect(screen.queryByTestId("sidebar-dev-environment-link")).toBeNull();
    expect(screen.queryAllByTestId("primary-sidebar-section-label")).toHaveLength(0);
    unmount();

    mockHostname = "localhost";
    render(
      <RouterProvider>
        <DashboardLayout />
      </RouterProvider>
    );
    expect(screen.queryByTestId("sidebar-dev-environment-link")).toBeNull();
    expect(screen.queryAllByTestId("primary-sidebar-section-label")).toHaveLength(0);
  });
});
