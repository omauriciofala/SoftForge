import { cleanup, render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RouterProvider } from "@/core/router";
import { DashboardLayout } from "@/features/dashboard/DashboardLayout";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockWs = {
  id: "ws-zone4-1",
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

describe("ZONA 4 (<main>) — Largura horizontal 100% respeitando px-6", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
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

  it("renderiza <main> com px-6 pt-4 pb-6 e container interno 100% (w-full max-w-none) sem max-w-6xl nem mx-auto", () => {
    window.history.replaceState(null, "", "/proj");

    render(
      <RouterProvider>
        <DashboardLayout />
      </RouterProvider>
    );

    const mainEl = document.querySelector("main");
    expect(mainEl).not.toBeNull();
    expect(mainEl).toHaveClass("px-6", "pt-4", "pb-6", "flex-1", "min-w-0");

    const innerContainer = mainEl?.firstElementChild;
    expect(innerContainer).not.toBeNull();
    expect(innerContainer).toHaveClass("w-full", "max-w-none", "space-y-6");
    expect(innerContainer).not.toHaveClass("max-w-6xl");
    expect(innerContainer).not.toHaveClass("mx-auto");
  });
});
