import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { TerminalView } from "@/features/terminal/TerminalView";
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
          <div data-testid={`mock-tv-xterm-${props.profile || "unknown"}-${props.sessionId}`} />
        );
      }
    ),
  };
});

const mockWs = {
  id: "ws-tv-flow",
  name: "SoftForge",
  slug: "softforge",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-12-01T00:00:00Z",
};

const mockNavigate = vi.fn();
const mockRouterState = {
  pathname: "/ia/agy",
  search: "",
  segments: ["ia", "agy"],
};

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({
    activeWorkspace: mockWs,
    workspaces: [mockWs],
    setActiveWorkspace: vi.fn(),
  }),
  useOptionalWorkspaces: () => ({
    activeWorkspace: mockWs,
    workspaces: [mockWs],
  }),
}));

vi.mock("@/core/router", () => ({
  useRouter: () => ({
    pathname: mockRouterState.pathname,
    search: mockRouterState.search,
    segments: mockRouterState.segments,
    navigate: mockNavigate,
  }),
}));

vi.mock("@/core/mobile/useIsMobile", () => ({
  useIsMobile: () => false,
}));

vi.mock("@/features/dashboard/MobileShell", () => ({
  useMobileViewport: () => ({
    setMobileFullscreen: vi.fn(),
  }),
}));

const BASE_CATALOG = {
  host_bridge_connected: true,
  profiles: [
    {
      id: "agy",
      label: "Gemini (Agy)",
      description: "Gemini",
      default_cwd: "/var/www/dev-sf.redepronta.com",
      badge: "Agente",
      available: true,
    },
    {
      id: "claude",
      label: "Claude",
      description: "Claude",
      default_cwd: "/var/www/dev-sf.redepronta.com",
      badge: "Agente",
      available: true,
    },
    {
      id: "codex",
      label: "Codex",
      description: "Codex",
      default_cwd: "/var/www/dev-sf.redepronta.com",
      badge: "Agente",
      available: true,
    },
    {
      id: "opencode",
      label: "OpenCode",
      description: "OpenCode",
      default_cwd: "/var/www/dev-sf.redepronta.com",
      badge: "Agente",
      available: true,
    },
    {
      id: "hermes",
      label: "Hermes",
      description: "Hermes",
      default_cwd: "/var/www/dev-sf.redepronta.com",
      badge: "Agente",
      available: true,
    },
    {
      id: "host_bash",
      label: "Console",
      description: "Bash",
      default_cwd: "/var/www/dev-sf.redepronta.com",
      badge: "Host",
      available: true,
    },
  ],
  allowed_cwds: [
    { path: "/var/www/dev-sf.redepronta.com", label: "SoftForge DEV" },
  ],
};

function mockTerminalGets(sessionsItems: Array<Record<string, unknown>> = []) {
  return vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
    if (url.includes("/terminal/catalog")) {
      return { data: BASE_CATALOG } as never;
    }
    if (url.includes("/terminal/sessions")) {
      return { data: { items: sessionsItems } } as never;
    }
    if (url.includes("/terminal/snippets")) {
      return { data: { items: [] } } as never;
    }
    if (url.includes("/ai-assistants")) {
      return { data: [] } as never;
    }
    if (url.includes("/settings")) {
      return { data: { custom_params: {} } } as never;
    }
    return { data: [] } as never;
  });
}

describe("TerminalView — Fluxo de abertura via TaskPromptModal em /ia/<agente> vs /ia/console", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockNavigate.mockReset();
  });

  afterEach(() => {
    cleanup();
  });

  it.each(["agy", "claude", "codex", "opencode", "hermes"] as const)(
    "acessar /ia/%s sem sessões abertas NÃO dispara auto-spawn e exibe estado vazio com + Tarefa",
    async (agentSlice) => {
      mockRouterState.pathname = `/ia/${agentSlice}`;
      mockRouterState.segments = ["ia", agentSlice];
      mockTerminalGets([]);
      const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({ data: {} } as never);

      render(<TerminalView />);

      await waitFor(() => {
        expect(screen.getByText(/Nenhuma tarefa aberta em/i)).toBeInTheDocument();
      });
      // Aguarda um ciclo para garantir que nenhum useEffect disparou POST /terminal/sessions
      await act(async () => {
        await Promise.resolve();
      });
      expect(postSpy).not.toHaveBeenCalledWith(
        expect.stringContaining("/terminal/sessions"),
        expect.anything()
      );
      expect(screen.getAllByRole("button", { name: /^Tarefa$/i }).length).toBeGreaterThanOrEqual(1);
    }
  );

  it("clicar em + Tarefa no estado vazio de /ia/agy abre TaskPromptModal pré-selecionado sem chamar POST /terminal/sessions", async () => {
    mockRouterState.pathname = "/ia/agy";
    mockRouterState.segments = ["ia", "agy"];
    mockTerminalGets([]);
    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({ data: {} } as never);

    render(<TerminalView />);

    await waitFor(() => {
      expect(screen.getByText(/Nenhuma tarefa aberta em Gemini/i)).toBeInTheDocument();
    });

    const taskButtons = screen.getAllByRole("button", { name: /^Tarefa$/i });
    fireEvent.click(taskButtons[taskButtons.length - 1]);

    expect(await screen.findByText("Nova Tarefa — Editor de Prompt")).toBeInTheDocument();
    expect(screen.getByTestId("task-modal-tab-prompt")).toHaveAttribute("aria-selected", "true");

    fireEvent.click(screen.getByTestId("task-modal-tab-terminal"));
    expect(screen.getByTestId("task-terminal-agent-agy")).toHaveAttribute("aria-checked", "true");
    expect(postSpy).not.toHaveBeenCalledWith(
      expect.stringContaining("/terminal/sessions"),
      expect.anything()
    );
  });

  it("com tarefa ativa em /ia/claude, clicar em + Tarefa na barra superior abre TaskPromptModal pré-selecionado para claude", async () => {
    mockRouterState.pathname = "/ia/claude";
    mockRouterState.segments = ["ia", "claude"];
    mockTerminalGets([
      {
        id: "sess-claude-1",
        workspace_id: mockWs.id,
        user_id: "u-1",
        user_email: "op@sf.com",
        profile: "claude",
        title: "CLD-001",
        cwd: "/var/www/dev-sf.redepronta.com",
        cols: 120,
        rows: 34,
        pid: 41001,
        is_alive: true,
        created_at: 1700000000,
        last_activity_at: 1700000000,
        attached_clients: 0,
        execution_target: "host",
        activity_state: "idle",
        task_code: "CLD-001",
        task_persisted: true,
        task_status: "interview",
      },
    ]);
    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({ data: {} } as never);

    render(<TerminalView />);

    expect(await screen.findByTestId("mock-tv-xterm-claude-sess-claude-1")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /^Tarefa$/i }));
    expect(await screen.findByText("Nova Tarefa — Editor de Prompt")).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("task-modal-tab-terminal"));
    expect(screen.getByTestId("task-terminal-agent-claude")).toHaveAttribute("aria-checked", "true");
    expect(postSpy).not.toHaveBeenCalled();
  });

  it("acessar /ia/console sem sessões abertas mantém o auto-spawn chamando POST /terminal/sessions com host_bash", async () => {
    mockRouterState.pathname = "/ia/console";
    mockRouterState.segments = ["ia", "console"];
    mockTerminalGets([]);

    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({
      data: {
        id: "sess-console-1",
        workspace_id: mockWs.id,
        user_id: "u-1",
        user_email: "op@sf.com",
        profile: "host_bash",
        title: "#01",
        cwd: "/var/www/dev-sf.redepronta.com",
        cols: 120,
        rows: 34,
        pid: 42001,
        is_alive: true,
        created_at: 1700000001,
        last_activity_at: 1700000001,
        attached_clients: 0,
        execution_target: "host",
        activity_state: "idle",
      },
    } as never);

    render(<TerminalView />);

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${mockWs.id}/terminal/sessions`,
        expect.objectContaining({
          profile: "host_bash",
        })
      );
    });
  });
});
