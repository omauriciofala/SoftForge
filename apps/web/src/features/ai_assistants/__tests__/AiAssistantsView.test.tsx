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

  it("separa seleção de Provedor/Conexão e Modelo filtrado no modal e exibe ambos na tabela", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/ai-assistants")) {
        return {
          data: [
            {
              id: "asst-1",
              workspace_id: "ws-asst-1",
              name: "Assistente Especialista",
              slug: "assistente-especialista",
              description: "Com provedor e modelo explícitos",
              icon: "sparkles",
              system_prompt: "Você é útil.",
              provider_connection_id: "conn-or-1",
              model_override: "openai/gpt-4o-mini",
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
      if (url.includes("/ai-providers/catalog")) {
        return {
          data: {
            capabilities: [],
            connections: [
              {
                id: "conn-or-1",
                name: "OpenRouter Principal",
                provider_slug: "openrouter",
                is_active: true,
              },
              {
                id: "conn-groq-1",
                name: "Groq Rápido",
                provider_slug: "groq",
                is_active: true,
              },
            ],
            models: [
              {
                connection_id: "conn-or-1",
                connection_name: "OpenRouter Principal",
                provider_slug: "openrouter",
                model_id: "openai/gpt-4o-mini",
                display_name: "GPT-4o Mini",
                capabilities: ["chat"],
              },
              {
                connection_id: "conn-groq-1",
                connection_name: "Groq Rápido",
                provider_slug: "groq",
                model_id: "llama-3.3-70b-versatile",
                display_name: "Llama 3.3 70B",
                capabilities: ["chat"],
              },
            ],
          },
        } as never;
      }
      return { data: {} } as never;
    });

    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValueOnce({
      data: {
        id: "asst-2",
        workspace_id: "ws-asst-1",
        name: "Novo Agente Groq",
        slug: "novo-agente-groq",
        system_prompt: "Seja rápido.",
        provider_connection_id: "conn-groq-1",
        model_override: "llama-3.3-70b-versatile",
        temperature: 0.7,
        rag_enabled: true,
        is_default: false,
        is_active: true,
        created_at: "2026-11-21T00:00:00Z",
        updated_at: "2026-11-21T00:00:00Z",
      },
    } as never);

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const user = userEvent.setup();
    render(
      <QueryClientProvider client={qc}>
        <AiAssistantsView />
      </QueryClientProvider>
    );

    expect(await screen.findByText("OpenRouter Principal")).toBeInTheDocument();
    expect(screen.getByText("openai/gpt-4o-mini")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Novo Assistente/i }));
    const dialog = await screen.findByRole("dialog");

    await user.type(
      screen.getByPlaceholderText(/Analista Financeiro, Arquiteto/i),
      "Novo Agente Groq"
    );

    const connField = dialog.querySelector("[data-testid='assistant-connection-field']") as HTMLElement;
    const connCombobox = connField.querySelector("[role='combobox']") as HTMLElement;
    await user.click(connCombobox);
    await user.click(await screen.findByText("Groq Rápido"));

    const modelField = dialog.querySelector("[data-testid='assistant-model-field']") as HTMLElement;
    const modelCombobox = modelField.querySelector("[role='combobox']") as HTMLElement;
    await user.click(modelCombobox);
    expect(screen.queryByText("GPT-4o Mini")).not.toBeInTheDocument();
    await user.click(await screen.findByText("Llama 3.3 70B"));

    await user.click(screen.getByRole("button", { name: /^Salvar$/i }));

    expect(postSpy).toHaveBeenCalledWith(
      "/api/v1/workspaces/ws-asst-1/ai-assistants",
      expect.objectContaining({
        name: "Novo Agente Groq",
        provider_connection_id: "conn-groq-1",
        model_override: "llama-3.3-70b-versatile",
      })
    );
  });
});
