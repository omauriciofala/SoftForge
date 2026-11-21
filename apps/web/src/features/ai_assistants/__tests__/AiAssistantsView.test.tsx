import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { AiAssistantsView } from "@/features/ai_assistants/AiAssistantsView";

const mockWs = {
  id: "ws-asst-1",
  name: "Workspace Assistentes",
  slug: "ws-asst",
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
    pathname: "/ia/assistentes",
    segments: ["ia", "assistentes"],
    navigate: vi.fn(),
  }),
}));

describe("AiAssistantsView (/ia/assistentes)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    cleanup();
  });

  it("lista assistentes do Agêntico e abre modal de criação", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/ai-assistants")) {
        return {
          data: [
            {
              id: "asst-1",
              workspace_id: "ws-asst-1",
              name: "Assistente SoftForge",
              slug: "assistente-softforge",
              description: "Assistente padrão",
              icon: "sparkles",
              system_prompt: "Você é útil.",
              temperature: 0.7,
              rag_enabled: true,
              is_default: true,
              is_active: true,
              created_at: "2026-11-21T00:00:00Z",
              updated_at: "2026-11-21T00:00:00Z",
            },
          ],
        } as never;
      }
      if (url.includes("/ai-prompts")) return { data: [] } as never;
      if (url.includes("/ai-providers/catalog")) return { data: { capabilities: [], models: [] } } as never;
      return { data: {} } as never;
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const user = userEvent.setup();
    render(
      <QueryClientProvider client={qc}>
        <AiAssistantsView />
      </QueryClientProvider>
    );

    expect(await screen.findAllByText("Assistente SoftForge")).not.toHaveLength(0);
    await user.click(screen.getByRole("button", { name: /Novo Assistente/i }));
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
  });
});
