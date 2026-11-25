import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { AiProvidersView } from "@/features/ai_providers/AiProvidersView";

const mockWs = {
  id: "ws-prov-1",
  name: "Workspace Provedores",
  slug: "ws-prov",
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
    pathname: "/ia/provedores",
    segments: ["ia", "provedores"],
    navigate: vi.fn(),
  }),
}));

describe("AiProvidersView (/ia/provedores)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    cleanup();
  });

  it("renderiza conexões, roteamento e abre modal de nova conexão", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.endsWith("/ai-providers/drivers")) {
        return {
          data: [
            {
              slug: "openrouter",
              label: "OpenRouter",
              description: "Gateway multi-modelos",
              default_base_url: "https://openrouter.ai/api/v1",
              requires_base_url: false,
              supports_model_discovery: true,
              supported_capabilities: ["chat", "fast_task"],
            },
            {
              slug: "groq",
              label: "Groq Cloud",
              description: "Whisper e LLMs rápidos",
              default_base_url: "https://api.groq.com/openai/v1",
              requires_base_url: false,
              supports_model_discovery: true,
              supported_capabilities: ["chat", "audio_transcription"],
            },
          ],
        } as never;
      }
      if (url.endsWith("/ai-providers/connections")) {
        return {
          data: [
            {
              id: "conn-1",
              workspace_id: "ws-prov-1",
              name: "OpenRouter Principal",
              provider_slug: "openrouter",
              api_key_masked: "••••1234",
              api_key_last4: "1234",
              has_api_key: true,
              base_url: "https://openrouter.ai/api/v1",
              extra_headers_json: {},
              is_active: true,
              last_test_status: "ok",
              models_count: 3,
              created_at: "2026-11-21T00:00:00Z",
              updated_at: "2026-11-21T00:00:00Z",
            },
          ],
        } as never;
      }
      if (url.endsWith("/ai-providers/models")) {
        return { data: [] } as never;
      }
      if (url.endsWith("/ai-providers/routes")) {
        return {
          data: [
            {
              workspace_id: "ws-prov-1",
              capability: "audio_transcription",
              primary_connection_id: "conn-1",
              primary_model: "whisper-large-v3-turbo",
              config_json: { language: "pt" },
              is_configured: true,
            },
            {
              workspace_id: "ws-prov-1",
              capability: "fast_task",
              config_json: {},
              is_configured: false,
            },
            {
              workspace_id: "ws-prov-1",
              capability: "embeddings",
              config_json: {},
              is_configured: false,
            },
          ],
        } as never;
      }
      if (url.endsWith("/ai-providers/usage")) {
        return {
          data: {
            total_calls: 2,
            success_calls: 2,
            error_calls: 0,
            total_tokens: 150,
            total_audio_seconds: 0,
            total_estimated_cost_usd: 0,
            avg_latency_ms: 42,
            recent_logs: [],
          },
        } as never;
      }
      return { data: {} } as never;
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const user = userEvent.setup();
    render(
      <QueryClientProvider client={qc}>
        <AiProvidersView />
      </QueryClientProvider>
    );

    expect(await screen.findByText("OpenRouter Principal")).toBeInTheDocument();
    expect(screen.getByText("1 / 3")).toBeInTheDocument();
    expect(screen.getByText("Áudio, Rápida, RAG")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Nova Conexão/i }));
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Cancelar" }));

    await user.click(screen.getByRole("button", { name: /Roteamento/i }));
    await waitFor(() => {
      expect(screen.getByText("Transcrição de Áudio")).toBeInTheDocument();
      expect(screen.getByText("Tarefas Rápidas")).toBeInTheDocument();
      expect(screen.getByText("Embeddings (RAG)")).toBeInTheDocument();
    });
    expect(screen.queryByText("Chat & Assistentes")).not.toBeInTheDocument();
  });
});
