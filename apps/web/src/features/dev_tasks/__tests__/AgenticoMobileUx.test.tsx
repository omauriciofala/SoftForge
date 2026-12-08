import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DevTasksView } from "@/features/dev_tasks/DevTasksView";
import { TerminalView } from "@/features/terminal/TerminalView";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const sendRawInputSpy = vi.fn();
const pasteClipboardSpy = vi.fn().mockResolvedValue(true);

vi.mock("@/features/terminal/components/EmbeddedTerminalPane", async () => {
  const React = await import("react");
  return {
    EmbeddedTerminalPane: React.forwardRef(
      (
        props: {
          sessionId: string | null;
          profile?: string;
          fontSize?: number;
          onStatusChange?: (status: "connected") => void;
        },
        ref: React.Ref<unknown>
      ) => {
        React.useImperativeHandle(ref, () => ({
          sendRawInput: sendRawInputSpy,
          copySelection: vi.fn().mockResolvedValue(true),
          pasteClipboard: pasteClipboardSpy,
          fit: vi.fn(),
          focus: vi.fn(),
          reconnect: vi.fn(),
          getSelection: vi.fn().mockReturnValue(""),
          getDimensions: vi.fn().mockReturnValue({ cols: 80, rows: 24 }),
        }));
        React.useEffect(() => {
          props.onStatusChange?.("connected");
        }, [props.sessionId]);
        return (
          <div
            data-testid={`mock-xterm-mobile-${props.sessionId}`}
            data-font-size={props.fontSize}
          />
        );
      }
    ),
  };
});

const mockWs = {
  id: "ws-ia-mob",
  name: "SoftForge",
  slug: "softforge",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-11-20T00:00:00Z",
};

const mockNavigate = vi.fn();
const mockRouterState = {
  pathname: "/ia/tarefas/abertas",
  search: "",
  segments: ["ia", "tarefas", "abertas"],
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

vi.mock("@/features/storage/EntityAttachments", () => ({
  EntityAttachments: () => <div data-testid="mock-attachments" />,
}));

function setViewportWidth(width: number) {
  Object.defineProperty(window, "innerWidth", {
    configurable: true,
    writable: true,
    value: width,
  });
  window.dispatchEvent(new Event("resize"));
}

describe("RBX-WLL — App Agêntico Mobile-First (Tarefas Cards + Agentes Switcher & Teclas Touch)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    sendRawInputSpy.mockReset();
    pasteClipboardSpy.mockReset().mockResolvedValue(true);
    mockNavigate.mockReset();
    setViewportWidth(390);
  });

  afterEach(() => {
    cleanup();
  });

  it("renderiza chips de estágios e cards empilhados no DevTasksView mobile", async () => {
    mockRouterState.pathname = "/ia/tarefas/abertas";
    mockRouterState.segments = ["ia", "tarefas", "abertas"];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/projects")) {
        return { data: [] } as never;
      }
      if (url.includes("/dev-tasks")) {
        return {
          data: {
            items: [
              {
                id: "task-m1",
                task_number: 401,
                code: "MOB-401",
                formatted_number: "MOB-401",
                slice_name: "core",
                workspace_id: mockWs.id,
                project_id: null,
                title: "Ajustar card mobile de Tarefas",
                instruction: "Converter listagem para cards empilhados no celular.",
                description: "Detalhes",
                task_type: "feature",
                priority: "high",
                status: "new",
                target_files: [],
                acceptance_criteria: [],
                verification_command: null,
                verification_output: null,
                git_branch: null,
                assigned_agent: "antigravity",
                created_by_id: null,
                created_at: "2026-12-03T10:00:00Z",
                updated_at: "2026-12-03T10:00:00Z",
                notes: [],
              },
            ],
            total: 1,
          },
        } as never;
      }
      return { data: [] } as never;
    });

    render(<DevTasksView />);

    const stageChips = await screen.findByTestId("dev-tasks-mobile-stage-chips");
    expect(stageChips).toHaveTextContent("Abertas");
    expect(stageChips).toHaveTextContent("Execução");

    const mobileCards = await screen.findByTestId("dev-tasks-mobile-cards");
    expect(mobileCards).toHaveTextContent("MOB-401");
    expect(mobileCards).toHaveTextContent("Ajustar card mobile de Tarefas");
    expect(mobileCards).toHaveTextContent("Feature · core");

    fireEvent.click(screen.getByRole("button", { name: /Homologação/i }));
    expect(mockNavigate).toHaveBeenCalledWith("/ia/tarefas/homologacao");
  });

  it("renderiza switcher de agentes e barra touch (Esc, Tab, Ctrl+C, ↑, ↓, Enter, Colar) no TerminalView mobile", async () => {
    mockRouterState.pathname = "/ia/agy";
    mockRouterState.segments = ["ia", "agy"];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/terminal/catalog")) {
        return {
          data: {
            workspace_id: mockWs.id,
            allowed_cwds: [{ label: "Dev", path: "/var/www/dev-softforge.redepronta.com" }],
            profiles: [],
          },
        } as never;
      }
      if (url.includes("/terminal/sessions")) {
        return {
          data: {
            items: [
              {
                id: "sess-agy-1",
                workspace_id: mockWs.id,
                profile: "agy",
                title: "#01",
                cwd: "/var/www/dev-softforge.redepronta.com",
                pid: 12345,
                is_alive: true,
                activity_state: "idle",
                created_at: "2026-12-03T10:00:00Z",
              },
            ],
          },
        } as never;
      }
      if (url.includes("/terminal/snippets")) {
        return { data: { items: [] } } as never;
      }
      if (url.includes("/settings")) {
        return { data: { settings_json: {} } } as never;
      }
      return { data: [] } as never;
    });

    render(<TerminalView />);

    const switcher = await screen.findByTestId("terminal-mobile-agent-switcher");
    expect(switcher).toHaveTextContent("Gemini");
    expect(switcher).toHaveTextContent("Claude");
    expect(switcher).toHaveTextContent("Codex");
    expect(switcher).toHaveTextContent("OpenCode");
    expect(switcher).toHaveTextContent("Hermes");

    fireEvent.click(screen.getByRole("button", { name: "Claude" }));
    expect(mockNavigate).toHaveBeenCalledWith("/ia/claude");

    const helperBar = await screen.findByTestId("terminal-mobile-helper-keys");
    expect(helperBar).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Esc" }));
    fireEvent.click(screen.getByRole("button", { name: "Tab" }));
    fireEvent.click(screen.getByRole("button", { name: "Ctrl+C" }));
    fireEvent.click(screen.getByRole("button", { name: "Seta para cima" }));
    fireEvent.click(screen.getByRole("button", { name: "Seta para baixo" }));
    fireEvent.click(screen.getByRole("button", { name: "Enter" }));
    fireEvent.click(screen.getByRole("button", { name: "Colar" }));

    expect(sendRawInputSpy).toHaveBeenCalledWith("\x1b");
    expect(sendRawInputSpy).toHaveBeenCalledWith("\t");
    expect(sendRawInputSpy).toHaveBeenCalledWith("\x03");
    expect(sendRawInputSpy).toHaveBeenCalledWith("\x1b[A");
    expect(sendRawInputSpy).toHaveBeenCalledWith("\x1b[B");
    expect(sendRawInputSpy).toHaveBeenCalledWith("\r");
    await waitFor(() => {
      expect(pasteClipboardSpy).toHaveBeenCalled();
    });
  });
});
