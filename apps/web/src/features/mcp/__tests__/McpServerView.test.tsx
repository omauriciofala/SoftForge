import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiKeysView } from "@/features/apikeys/ApiKeysView";
import { ExecuteTaskModal } from "@/features/dev_tasks/ExecuteTaskModal";
import type { DevTask } from "@/features/dev_tasks/DevTasksView";
import { McpServerView } from "@/features/mcp/McpServerView";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockWs = {
  id: "ws-mcp-1",
  name: "SoftForge",
  slug: "softforge",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-12-01T00:00:00Z",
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

describe("Frentes 2, 4 e 5 — MCP Granular Xará, Bearer canônico e disponibilidade PTY", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("McpServerView aplica preset Xará (Leitura Negócio + DevTasks escrita) e padroniza snippets com Bearer", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({
      data: {
        server_name: "softforge",
        server_version: "1.1.47",
        protocol_version: "2025-11-25",
        endpoint_url: "https://sf.exemplo.com/api/v1/mcp",
        workspace_id: "ws-mcp-1",
        total_slices: 4,
        total_tools: 10,
        read_tools_count: 6,
        write_tools_count: 4,
        slices: [
          { slice_id: "financas", slice_label: "Finanças", category: "ERP", description: "", tools_count: 2, tools: [] },
          { slice_id: "conversa", slice_label: "Conversa", category: "CRM", description: "", tools_count: 2, tools: [] },
          { slice_id: "pessoas", slice_label: "Pessoas", category: "Core", description: "", tools_count: 2, tools: [] },
          { slice_id: "dev_tasks", slice_label: "DevTasks", category: "IA", description: "", tools_count: 4, tools: [] },
        ],
        tools: [],
      },
    } as never);

    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({
      data: { raw_key: "sf_live_xara_test_key" },
    } as never);

    render(<McpServerView />);

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Conectar Agente IA/i })).toBeTruthy();
    });

    fireEvent.click(screen.getByRole("button", { name: /Conectar Agente IA/i }));

    // Seleciona modo de fatias selecionadas para abrir o grid granular
    const selectedTrigger = await screen.findByText(/Todas as fatias/i);
    fireEvent.click(selectedTrigger);
    fireEvent.click(await screen.findByText(/Fatias selecionadas/i));

    const presetBtn = await screen.findByRole("button", {
      name: /Xará \(Muse\) — Leitura Negócio \+ DevTasks/i,
    });
    fireEvent.click(presetBtn);

    fireEvent.click(
      screen.getByRole("button", { name: /Gerar Chave de API para Agente/i })
    );

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-mcp-1/api-keys",
        expect.objectContaining({
          name: "Xará (Muse)",
          scopes: [
            "financas:read",
            "conversa:read",
            "pessoas:read",
            "dev_tasks:read",
            "dev_tasks:write",
          ],
        })
      );
    });

    const pageText = document.body.textContent || "";
    expect(pageText).toContain("Authorization: Bearer sf_live_xara_test_key");
    expect(pageText).toContain("https://sf.exemplo.com/api/v1/mcp");
    expect(pageText).not.toContain('--header "X-API-Key:');
  });

  it("ApiKeysView aplica preset Xará emitindo exatamente os 5 escopos granulares", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({
      data: { items: [], total: 0 },
    } as never);
    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({
      data: {
        id: "k-1",
        name: "Xará (Muse)",
        raw_key: "sf_live_xara_apikey",
        key_prefix: "sf_live_xara",
      },
    } as never);

    render(<ApiKeysView />);
    fireEvent.click(screen.getByRole("button", { name: /Gerar Chave de API/i }));

    fireEvent.click(await screen.findByText(/Todas as fatias/i));
    fireEvent.click(await screen.findByText(/Fatias específicas/i));

    fireEvent.click(
      await screen.findByRole("button", {
        name: /Xará \(Muse\) — Leitura Negócio \+ DevTasks/i,
      })
    );

    fireEvent.click(screen.getByRole("button", { name: "Gerar Chave" }));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-mcp-1/api-keys",
        expect.objectContaining({
          scopes: [
            "financas:read",
            "conversa:read",
            "pessoas:read",
            "dev_tasks:read",
            "dev_tasks:write",
          ],
        })
      );
    });
  });

  it("ApiKeysView abre 'Fatias específicas' sem nenhuma fatia marcada", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({
      data: { items: [], total: 0 },
    } as never);
    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({ data: {} } as never);

    render(<ApiKeysView />);
    fireEvent.click(screen.getByRole("button", { name: /Gerar Chave de API/i }));
    fireEvent.click(await screen.findByText(/Todas as fatias/i));
    fireEvent.click(await screen.findByText(/Fatias específicas/i));

    const boxes = await screen.findAllByRole("checkbox");
    expect(boxes.length).toBeGreaterThan(0);
    boxes.forEach((box) => expect((box as HTMLInputElement).checked).toBe(false));
    expect(postSpy).not.toHaveBeenCalled();
  });

  it("ExecuteTaskModal desabilita perfil OpenCode quando catálogo reporta available=false e exibe motivo", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({
      data: {
        allowed_cwds: [],
        profiles: [
          { id: "agy", available: true, unavailable_reason: null },
          {
            id: "opencode",
            available: false,
            unavailable_reason: "Binário opencode ausente no host.",
          },
        ],
      },
    } as never);

    const task: DevTask = {
      id: "task-pt-1",
      task_number: 1,
      code: "PTY-001",
      formatted_number: "PTY-001",
      slice_name: "terminal",
      workspace_id: "ws-mcp-1",
      project_id: null,
      title: "Validar perfil indisponível",
      instruction: null,
      description: null,
      task_type: "feature",
      priority: "medium",
      status: "planned",
      target_files: ["a.py"],
      acceptance_criteria: ["OK"],
      verification_command: "echo OK",
      verification_output: null,
      git_branch: "dev",
      assigned_agent: "opencode",
      agent_profile: "opencode",
      created_by_id: null,
      created_at: "2026-12-01T00:00:00Z",
      updated_at: "2026-12-01T00:00:00Z",
      notes: [],
    };

    render(
      <ExecuteTaskModal
        open={true}
        workspaceId="ws-mcp-1"
        task={task}
        allTasks={[task]}
        onClose={vi.fn()}
        onExecuted={vi.fn()}
      />
    );

    const openCodeBtn = await screen.findByRole("button", { name: /OpenCode/i });
    await waitFor(() => {
      expect((openCodeBtn as HTMLButtonElement).disabled).toBe(true);
    });
    expect(document.body.textContent).toContain("Binário opencode ausente no host.");
  });
});
