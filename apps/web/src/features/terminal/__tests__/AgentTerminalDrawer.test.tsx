import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RouterProvider } from "@/core/router";
import { DashboardLayout } from "@/features/dashboard/DashboardLayout";
import { AXIOS_INSTANCE } from "@/lib/api-client";

vi.mock("@/features/terminal/components/EmbeddedTerminalPane", async () => {
  const React = await import("react");
  return {
    EmbeddedTerminalPane: React.forwardRef(
      (
        props: {
          sessionId: string | null;
          profile?: string;
          onStatusChange?: (status: "connected") => void;
          onActivityChange?: (sid: string, state: "idle" | "working") => void;
          onFocusChange?: (focused: boolean) => void;
        },
        ref: React.Ref<unknown>
      ) => {
        React.useImperativeHandle(ref, () => ({
          sendRawInput: vi.fn(),
          copySelection: vi.fn().mockResolvedValue(true),
          pasteClipboard: vi.fn().mockResolvedValue(true),
          fit: vi.fn(),
          focus: vi.fn(),
          reconnect: vi.fn(),
          getSelection: vi.fn().mockReturnValue(""),
          getDimensions: vi.fn().mockReturnValue({ cols: 120, rows: 34 }),
        }));
        React.useEffect(() => {
          props.onStatusChange?.("connected");
        }, [props.sessionId]);
        return (
          <div data-testid={`mock-xterm-${props.profile || "unknown"}-${props.sessionId}`}>
            <button
              type="button"
              onClick={() => props.sessionId && props.onActivityChange?.(props.sessionId, "working")}
            >
              Simular ocupação {props.profile}
            </button>
            <button type="button" onClick={() => props.onFocusChange?.(true)}>
              Focar TUI {props.profile}
            </button>
          </div>
        );
      }
    ),
  };
});

type RoleType = "owner" | "admin" | "member";
let mockRole: RoleType = "owner";

const workspaceCache: Record<RoleType, Record<string, string>> = {
  owner: {
    id: "ws-drawer-1",
    name: "SoftForge",
    slug: "softforge",
    owner_id: "user-1",
    role: "owner",
    created_at: "2026-11-20T10:00:00Z",
  },
  admin: {
    id: "ws-drawer-1",
    name: "SoftForge",
    slug: "softforge",
    owner_id: "user-1",
    role: "admin",
    created_at: "2026-11-20T10:00:00Z",
  },
  member: {
    id: "ws-drawer-1",
    name: "SoftForge",
    slug: "softforge",
    owner_id: "user-1",
    role: "member",
    created_at: "2026-11-20T10:00:00Z",
  },
};

const workspacesListCache: Record<RoleType, Array<Record<string, string>>> = {
  owner: [workspaceCache.owner],
  admin: [workspaceCache.admin],
  member: [workspaceCache.member],
};

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({
    activeWorkspace: workspaceCache[mockRole],
    workspaces: workspacesListCache[mockRole],
    setActiveWorkspace: vi.fn(),
    createWorkspace: vi.fn(),
  }),
  useOptionalWorkspaces: () => ({
    activeWorkspace: workspaceCache[mockRole],
    workspaces: workspacesListCache[mockRole],
    setActiveWorkspace: vi.fn(),
    createWorkspace: vi.fn(),
  }),
}));

vi.mock("@/features/auth/AuthContext", () => ({
  useAuth: () => ({
    user: { id: "user-1", full_name: "Operador", email: "op@sf.com" },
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

describe("AgentTerminalDrawer — Drawer TUI Global Terminal de Agentes (QWG-W7A)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    mockRole = "owner";
    window.history.replaceState(null, "", "/home/inicio");
  });

  afterEach(() => {
    cleanup();
  });

  it("oculta o ícone da Top Bar para role member e exibe para owner e admin", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/session-tabs")) return { data: { tabs: [] } } as never;
      if (url.includes("/dev-tasks")) return { data: { items: [], total: 0 } } as never;
      return { data: [] } as never;
    });
    vi.spyOn(AXIOS_INSTANCE, "put").mockResolvedValue({ data: {} } as never);

    mockRole = "member";
    const { rerender } = render(
      <RouterProvider>
        <DashboardLayout />
      </RouterProvider>
    );
    expect(screen.queryByTestId("topbar-agent-terminal-btn")).toBeNull();

    mockRole = "admin";
    rerender(
      <RouterProvider>
        <DashboardLayout />
      </RouterProvider>
    );
    expect(await screen.findByTestId("topbar-agent-terminal-btn")).toBeInTheDocument();
  });

  it("abre auto-iniciando OpenCode, troca abas mantendo sessões vivas, gerencia agentes, alterna modos, promove e confirma fechamento ocupado", async () => {
    let settingsState = [
      { agent_profile: "opencode", is_enabled: true },
      { agent_profile: "agy", is_enabled: true },
      { agent_profile: "claude", is_enabled: true },
      { agent_profile: "codex", is_enabled: true },
      { agent_profile: "hermes", is_enabled: true },
    ];
    let spawnCounter = 0;

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/session-tabs")) return { data: { tabs: [] } } as never;
      if (url.includes("/dev-tasks")) return { data: { items: [], total: 0 } } as never;
      if (url.includes("/terminal/agent-settings")) {
        return { data: { items: settingsState } } as never;
      }
      return { data: [] } as never;
    });

    const postSpy = vi
      .spyOn(AXIOS_INSTANCE, "post")
      .mockImplementation(async (url: string, body?: unknown) => {
        if (url.endsWith("/terminal/sessions")) {
          spawnCounter += 1;
          const req = body as { profile: string; ephemeral?: boolean };
          return {
            data: {
              id: `sess-${req.profile}-${spawnCounter}`,
              workspace_id: "ws-drawer-1",
              user_id: "user-1",
              user_email: "op@sf.com",
              profile: req.profile,
              title: req.profile,
              cwd: "/var/www/dev-softforge.redepronta.com",
              cols: 120,
              rows: 34,
              pid: 9000 + spawnCounter,
              is_alive: true,
              created_at: 1700000000 + spawnCounter,
              last_activity_at: 1700000000 + spawnCounter,
              attached_clients: 1,
              execution_target: "host",
              activity_state: "idle",
            },
          } as never;
        }
        if (url.endsWith("/promote")) {
          return {
            data: {
              id: "sess-opencode-1",
              profile: "opencode",
            },
          } as never;
        }
        return { data: {} } as never;
      });

    const putSpy = vi
      .spyOn(AXIOS_INSTANCE, "put")
      .mockImplementation(async (url: string, body?: unknown) => {
        if (url.includes("/terminal/agent-settings")) {
          const payload = body as { items: typeof settingsState };
          settingsState = payload.items;
          return { data: { items: settingsState } } as never;
        }
        return { data: {} } as never;
      });

    const deleteSpy = vi
      .spyOn(AXIOS_INSTANCE, "delete")
      .mockResolvedValue({ data: {} } as never);

    render(
      <RouterProvider>
        <DashboardLayout />
      </RouterProvider>
    );

    fireEvent.click(await screen.findByTestId("topbar-agent-terminal-btn"));

    expect(await screen.findByTestId("agent-terminal-drawer")).toBeInTheDocument();
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-drawer-1/terminal/sessions",
        expect.objectContaining({ profile: "opencode", ephemeral: true })
      );
    });
    expect(await screen.findByTestId("mock-xterm-opencode-sess-opencode-1")).toBeInTheDocument();

    // Troca para aba Gemini (Agy) e verifica que sessão OpenCode segue montada no DOM
    fireEvent.click(screen.getByTestId("agent-drawer-tab-agy"));
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-drawer-1/terminal/sessions",
        expect.objectContaining({ profile: "agy", ephemeral: true })
      );
    });
    expect(await screen.findByTestId("mock-xterm-agy-sess-agy-2")).toBeInTheDocument();
    expect(screen.getByTestId("mock-xterm-opencode-sess-opencode-1")).toBeInTheDocument();

    // Placeholder de Fluxos Autônomos (Em breve)
    fireEvent.click(screen.getByTestId("drawer-mode-autonomous"));
    expect(await screen.findByTestId("drawer-autonomous-placeholder")).toBeInTheDocument();

    // Gerenciar agentes -> desabilitar Hermes via Switch
    fireEvent.click(screen.getByTestId("agent-drawer-manage-btn"));
    expect(await screen.findByTestId("agent-drawer-manage-panel")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("switch", { name: "Habilitar Hermes Agent TUI" }));
    await waitFor(() => {
      expect(putSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-drawer-1/terminal/agent-settings",
        expect.objectContaining({
          items: expect.arrayContaining([
            expect.objectContaining({ agent_profile: "hermes", is_enabled: false }),
          ]),
        })
      );
    });
    expect(screen.queryByTestId("agent-drawer-tab-hermes")).toBeNull();

    // Volta ao Desenvolvimento na aba Agy, simula ocupação, garante Esc reservado com foco na TUI e tenta fechar -> exige confirmação
    fireEvent.click(screen.getByTestId("agent-drawer-tab-agy"));
    fireEvent.click(screen.getByText("Simular ocupação agy"));
    fireEvent.click(screen.getByText("Focar TUI agy"));
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByTestId("agent-drawer-close-confirm")).toBeNull();
    fireEvent.click(screen.getByTestId("agent-drawer-close-btn"));
    expect(await screen.findByTestId("agent-drawer-close-confirm")).toBeInTheDocument();
    fireEvent.click(screen.getByText("Continuar no Terminal"));

    // Promove sessão do OpenCode ('Abrir no Console')
    fireEvent.click(screen.getByTestId("agent-drawer-tab-opencode"));
    fireEvent.click(await screen.findByTestId("agent-drawer-open-console-btn"));
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-drawer-1/terminal/sessions/sess-opencode-1/promote"
      );
      expect(deleteSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-drawer-1/terminal/sessions/sess-agy-2"
      );
    });
  });
});
