import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { AiPromptsView } from "@/features/ai_prompts/AiPromptsView";

const mockWs = {
  id: "ws-pr-1",
  name: "Workspace Prompts",
  slug: "ws-pr",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-11-21T00:00:00Z",
};

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({ activeWorkspace: mockWs, workspaces: [mockWs] }),
  useOptionalWorkspaces: () => ({ activeWorkspace: mockWs, workspaces: [mockWs] }),
}));

vi.mock("@/core/router", () => ({
  useRouter: () => ({
    pathname: "/ia/prompts",
    segments: ["ia", "prompts"],
    navigate: vi.fn(),
  }),
}));

describe("AiPromptsView (/ia/prompts)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    cleanup();
  });

  it("lista templates de prompt com variáveis e abre modal de criação", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({
      data: [
        {
          id: "tpl-1",
          workspace_id: "ws-pr-1",
          name: "Resumo Executivo",
          slug: "resumo-executivo",
          category: "negocio",
          description: "Resumo para diretoria",
          content: "Resuma {{tema}} para {{cliente}}.",
          variables_json: ["tema", "cliente"],
          tags_json: ["executivo"],
          version: 1,
          is_active: true,
          created_at: "2026-11-21T00:00:00Z",
          updated_at: "2026-11-21T00:00:00Z",
        },
      ],
    } as never);

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const user = userEvent.setup();
    render(
      <QueryClientProvider client={qc}>
        <AiPromptsView />
      </QueryClientProvider>
    );

    expect(await screen.findByText("Resumo Executivo")).toBeInTheDocument();
    expect(screen.getByText("{{tema}}, {{cliente}}")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Novo Prompt/i }));
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
  });
});
