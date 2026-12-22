import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AiChatView } from "@/features/ai_chat/AiChatView";
import {
  ShellDrawerHost,
  ShellDrawerProvider,
  useOptionalShellDrawerTrigger,
} from "@/components/ui/shell-drawer-context";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const TestShellDrawerTrigger = () => {
  const drawer = useOptionalShellDrawerTrigger();
  if (!drawer?.showDrawerButton) return null;
  return (
    <button
      type="button"
      data-testid="test-shell-drawer-trigger"
      aria-label={drawer.ariaLabel}
      onClick={drawer.onToggleDrawer}
    >
      Menu
    </button>
  );
};

let mockRole: "owner" | "admin" | "member" | "viewer" = "owner";

const mockNavigate = vi.fn();

vi.mock("@/core/router", () => ({
  useRouter: () => ({
    pathname: "/home/chat",
    segments: ["home", "chat"],
    navigate: mockNavigate,
  }),
}));

const WORKSPACES_BY_ROLE = {
  owner: {
    id: "ws-ai-chat-1",
    name: "Workspace IA",
    slug: "ws-ia",
    owner_id: "user-1",
    role: "owner" as const,
    created_at: "2026-11-20T00:00:00Z",
  },
  admin: {
    id: "ws-ai-chat-1",
    name: "Workspace IA",
    slug: "ws-ia",
    owner_id: "user-1",
    role: "admin" as const,
    created_at: "2026-11-20T00:00:00Z",
  },
  member: {
    id: "ws-ai-chat-1",
    name: "Workspace IA",
    slug: "ws-ia",
    owner_id: "user-1",
    role: "member" as const,
    created_at: "2026-11-20T00:00:00Z",
  },
  viewer: {
    id: "ws-ai-chat-1",
    name: "Workspace IA",
    slug: "ws-ia",
    owner_id: "user-1",
    role: "viewer" as const,
    created_at: "2026-11-20T00:00:00Z",
  },
};

const STATE_BY_ROLE = {
  owner: { activeWorkspace: WORKSPACES_BY_ROLE.owner, workspaces: [WORKSPACES_BY_ROLE.owner] },
  admin: { activeWorkspace: WORKSPACES_BY_ROLE.admin, workspaces: [WORKSPACES_BY_ROLE.admin] },
  member: { activeWorkspace: WORKSPACES_BY_ROLE.member, workspaces: [WORKSPACES_BY_ROLE.member] },
  viewer: { activeWorkspace: WORKSPACES_BY_ROLE.viewer, workspaces: [WORKSPACES_BY_ROLE.viewer] },
};

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => STATE_BY_ROLE[mockRole],
  useOptionalWorkspaces: () => STATE_BY_ROLE[mockRole],
}));

describe("AiChatView (/home/chat) — Integração com Catálogo, Agêntico e SSE Streaming", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockNavigate.mockReset();
    mockRole = "owner";
  });

  function mockBackendEndpoints(options?: { configured?: boolean }) {
    const configured = Boolean(options?.configured);
    return vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.endsWith("/ai-chat/settings")) {
        return {
          data: configured
            ? {
                active_source: "catalog",
                catalog_configured: true,
                active_connection_id: "conn-1",
                active_connection_name: "OpenRouter Principal",
                effective_provider: "openrouter",
                effective_model: "openai/gpt-4o-mini",
              }
            : {
                active_source: "unconfigured",
                catalog_configured: false,
                active_connection_id: null,
                active_connection_name: null,
                effective_provider: null,
                effective_model: null,
              },
        } as never;
      }
      if (url.endsWith("/ai-chat/conversations")) {
        return { data: [] } as never;
      }
      if (url.includes("/ai-assistants")) {
        return {
          data: [
            {
              id: "asst-1",
              name: "Arquiteto SoftForge",
              slug: "arquiteto",
              description: "Assistente técnico",
              icon: "robot",
              system_prompt: "Responda como arquiteto.",
              temperature: 0.5,
              rag_enabled: true,
              is_default: true,
              is_active: true,
            },
          ],
        } as never;
      }
      if (url.includes("/ai-providers/catalog")) {
        return {
          data: {
            workspace_id: "ws-ai-chat-1",
            capabilities: [],
            models: [
              {
                connection_id: "conn-1",
                connection_name: "OpenRouter Principal",
                provider_slug: "openrouter",
                model_id: "openai/gpt-4o-mini",
                display_name: "GPT-4o Mini",
                capabilities: ["chat"],
                is_primary_for: ["chat"],
              },
            ],
          },
        } as never;
      }
      if (url.includes("/ai-prompts")) {
        return {
          data: [
            {
              id: "tpl-1",
              name: "Revisão de Código",
              slug: "revisao-de-codigo",
              category: "engenharia",
              description: "Revisa mudanças de um módulo.",
              content: "Revise o módulo {{modulo}} considerando {{criterio}}.",
              variables_json: ["modulo", "criterio"],
              is_active: true,
            },
          ],
        } as never;
      }
      if (url.includes("/slices/ai_chat/settings")) {
        return {
          data: {
            workspace_id: "ws-ai-chat-1",
            slice_id: "ai_chat",
            is_enabled: true,
            audit_mutations: true,
            emit_webhooks: true,
            custom_params: {},
            role_permissions: [],
          },
        } as never;
      }
      return { data: {} } as never;
    });
  }

  it("mantém subsidebar minimalista, oculta modal duplicado de API Key e direciona CTA para /ia/provedores", async () => {
    mockBackendEndpoints({ configured: false });
    const user = userEvent.setup();

    render(<AiChatView />);

    const aside = await screen.findByRole("complementary", {
      name: "Histórico de conversas de IA",
    });

    expect(within(aside).getByRole("button", { name: /Nova Conversa/i })).toBeInTheDocument();
    expect(within(aside).getByText("Histórico Recente")).toBeInTheDocument();
    expect(within(aside).queryByText(/Minha Chave Pessoal/i)).not.toBeInTheDocument();

    const cta = await screen.findByTestId("ai-chat-unconfigured-cta");
    await user.click(within(cta).getByRole("button", { name: /Configurar Provedores de IA/i }));
    expect(mockNavigate).toHaveBeenCalledWith("/ia/provedores");
  });

  it("exibe atalho Provedores de IA no Drawer do Owner e libera apenas Acessibilidade (fonte) para member", async () => {
    mockBackendEndpoints({ configured: true });
    const user = userEvent.setup();

    const { unmount } = render(
      <ShellDrawerProvider workspaceRole={mockRole} pathname="/home/chat">
        <TestShellDrawerTrigger />
        <div data-testid="aichat-page-body">
          <AiChatView />
        </div>
        <ShellDrawerHost />
      </ShellDrawerProvider>
    );

    expect(
      within(screen.getByTestId("aichat-page-body")).queryByRole("button", {
        name: "Configurações do Slice Assistente IA",
      })
    ).toBeNull();
    const gearBtn = await screen.findByRole("button", {
      name: "Configurações do Slice Assistente IA",
    });
    await user.click(gearBtn);

    const drawer = await screen.findByRole("dialog", {
      name: "Painel de Operações de Assistente IA",
    });

    const providersCard = within(drawer).getByTestId("ai-chat-drawer-providers-card");
    expect(providersCard).toHaveTextContent("Provedores de IA");
    await waitFor(() => {
      expect(providersCard).toHaveTextContent("Ativo: OpenRouter · openai/gpt-4o-mini");
    });

    await user.click(providersCard);
    expect(mockNavigate).toHaveBeenCalledWith("/ia/provedores");

    unmount();

    mockRole = "member";
    mockBackendEndpoints({ configured: false });
    render(
      <ShellDrawerProvider workspaceRole={mockRole} pathname="/home/chat">
        <TestShellDrawerTrigger />
        <AiChatView />
        <ShellDrawerHost />
      </ShellDrawerProvider>
    );

    const memberGearBtn = await screen.findByRole("button", {
      name: "Configurações do Slice Assistente IA",
    });
    await user.click(memberGearBtn);

    const memberDrawer = await screen.findByRole("dialog", {
      name: "Painel de Operações de Assistente IA",
    });
    expect(within(memberDrawer).getByTestId("drawer-accessibility-section")).toBeInTheDocument();
    expect(within(memberDrawer).queryByTestId("ai-chat-drawer-providers-card")).not.toBeInTheDocument();

    const feedEl = screen.getByTestId("chat-feed-scroll-container");
    expect(feedEl.style.getPropertyValue("--sf-chat-font-size")).toBe("13px");
    await user.click(within(memberDrawer).getByTestId("chat-font-increase-btn"));
    expect(feedEl.style.getPropertyValue("--sf-chat-font-size")).toBe("14px");
  });

  it("preenche template da Biblioteca de Prompts ({{variáveis}}) e executa streaming SSE com botão Parar", async () => {
    mockBackendEndpoints({ configured: true });
    const user = userEvent.setup();

    vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValueOnce({
      data: {
        id: "conv-sse-1",
        workspace_id: "ws-ai-chat-1",
        user_id: "user-1",
        title: "Nova Conversa",
        assistant_id: "asst-1",
        created_at: "2026-11-21T12:00:00Z",
        updated_at: "2026-11-21T12:00:00Z",
        messages: [],
      },
    } as never);

    const encoder = new TextEncoder();
    const sseBody = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(
          encoder.encode(
            `event: meta\ndata: ${JSON.stringify({
              conversation_id: "conv-sse-1",
              provider: "openrouter",
              model: "openai/gpt-4o-mini",
              active_source: "catalog",
              knowledge_sources: [],
              user_message: {
                id: "msg-u-1",
                conversation_id: "conv-sse-1",
                workspace_id: "ws-ai-chat-1",
                role: "user",
                content: "Revise o módulo ai_providers considerando segurança.",
                created_at: "2026-11-21T12:00:01Z",
              },
            })}\n\n`
          )
        );
        controller.enqueue(
          encoder.encode(
            `event: delta\ndata: ${JSON.stringify({
              text: "Análise SSE: ",
              provider: "openrouter",
              model: "openai/gpt-4o-mini",
            })}\n\n`
          )
        );
        controller.enqueue(
          encoder.encode(
            `event: done\ndata: ${JSON.stringify({
              conversation: {
                id: "conv-sse-1",
                workspace_id: "ws-ai-chat-1",
                user_id: "user-1",
                title: "Revise o módulo ai_providers",
                assistant_id: "asst-1",
                provider: "openrouter",
                model: "openai/gpt-4o-mini",
                created_at: "2026-11-21T12:00:00Z",
                updated_at: "2026-11-21T12:00:02Z",
              },
              user_message: {
                id: "msg-u-1",
                conversation_id: "conv-sse-1",
                workspace_id: "ws-ai-chat-1",
                role: "user",
                content: "Revise o módulo ai_providers considerando segurança.",
                created_at: "2026-11-21T12:00:01Z",
              },
              assistant_message: {
                id: "msg-a-1",
                conversation_id: "conv-sse-1",
                workspace_id: "ws-ai-chat-1",
                role: "assistant",
                content: "Análise SSE: criptografia encv1: validada.",
                provider: "openrouter",
                model: "openai/gpt-4o-mini",
                latency_ms: 42,
                created_at: "2026-11-21T12:00:02Z",
              },
              active_source: "catalog",
              knowledge_sources: [],
            })}\n\n`
          )
        );
        controller.close();
      },
    });

    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(sseBody, {
        status: 200,
        headers: { "Content-Type": "text/event-stream" },
      })
    );

    render(<AiChatView />);

    await screen.findByTestId("ai-chat-assistant-selector");
    await user.click(screen.getByTestId("ai-chat-open-prompts-btn"));

    const promptOption = await screen.findByTestId("ai-chat-prompt-option-revisao-de-codigo");
    await user.click(promptOption);

    const modInput = await screen.findByPlaceholderText("Informe modulo...");
    const critInput = await screen.findByPlaceholderText("Informe criterio...");
    await user.type(modInput, "ai_providers");
    await user.type(critInput, "segurança");

    await user.click(screen.getByTestId("ai-chat-insert-rendered-prompt-btn"));

    const textarea = screen.getByPlaceholderText(/Digite sua pergunta/i) as HTMLTextAreaElement;
    expect(textarea.value).toContain("Revise o módulo ai_providers considerando segurança.");

    await user.click(screen.getByRole("button", { name: /Enviar Mensagem/i }));

    await waitFor(() => {
      expect(screen.getByText(/criptografia encv1: validada/i)).toBeInTheDocument();
    });

    // Valida feed fluido com bolha pastel para usuário, divisor diário e sem Card encaixotando
    expect(screen.getByTestId("chat-feed-scroll-container")).toBeInTheDocument();
    expect(screen.getByTestId("chat-date-divider")).toBeInTheDocument();
    const userBubbleWrapper = document.querySelector('[data-chat-message-id="msg-u-1"]');
    expect(userBubbleWrapper?.firstElementChild?.className).toContain("bg-primary/10");
    expect(userBubbleWrapper?.firstElementChild?.className).not.toMatch(/(^|\s)bg-primary(\s|$)/);
  });

  it("permite interromper geração em streaming pelo botão Parar (AbortController)", async () => {
    mockBackendEndpoints({ configured: true });
    const user = userEvent.setup();

    vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValueOnce({
      data: {
        id: "conv-abort-1",
        workspace_id: "ws-ai-chat-1",
        user_id: "user-1",
        title: "Nova Conversa",
        created_at: "2026-11-21T12:00:00Z",
        updated_at: "2026-11-21T12:00:00Z",
        messages: [],
      },
    } as never);

    vi.spyOn(globalThis, "fetch").mockImplementation((_url, init) => {
      return new Promise<Response>((_resolve, reject) => {
        init?.signal?.addEventListener("abort", () => {
          reject(new DOMException("Aborted", "AbortError"));
        });
      });
    });

    render(<AiChatView />);

    const textarea = await screen.findByPlaceholderText(/Digite sua pergunta/i);
    await user.type(textarea, "Gere um relatório longo");
    await user.click(screen.getByRole("button", { name: /Enviar Mensagem/i }));

    const stopBtn = await screen.findByTestId("ai-chat-stop-btn");
    expect(stopBtn).toHaveTextContent("Parar");
    await user.click(stopBtn);

    await waitFor(() => {
      expect(screen.queryByTestId("ai-chat-stop-btn")).not.toBeInTheDocument();
    });
  });

  it("isola falha HTTP 500 de /ai-chat/conversations com Promise.allSettled sem exibir CTA falso de não configurado", async () => {
    const user = userEvent.setup();
    let failConversations = true;

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.endsWith("/ai-chat/settings")) {
        return {
          data: {
            active_source: "catalog",
            catalog_configured: true,
            active_connection_id: "conn-1",
            active_connection_name: "OpenRouter Principal",
            effective_provider: "openrouter",
            effective_model: "openai/gpt-4o-mini",
          },
        } as never;
      }
      if (url.endsWith("/ai-chat/conversations")) {
        if (failConversations) {
          throw new Error("Request failed with status code 500");
        }
        return { data: [] } as never;
      }
      if (url.includes("/ai-assistants")) {
        return { data: [] } as never;
      }
      if (url.includes("/ai-providers/catalog")) {
        return { data: { connections: [], models: [] } } as never;
      }
      if (url.includes("/ai-prompts")) {
        return { data: [] } as never;
      }
      return { data: {} } as never;
    });

    render(<AiChatView />);

    await waitFor(() => {
      expect(
        screen.getByText(/Não foi possível carregar o histórico de conversas/i)
      ).toBeInTheDocument();
    });
    expect(screen.queryByTestId("ai-chat-unconfigured-cta")).not.toBeInTheDocument();

    failConversations = false;
    await user.click(screen.getByRole("button", { name: /Tentar novamente/i }));

    await waitFor(() => {
      expect(
        screen.queryByText(/Não foi possível carregar o histórico de conversas/i)
      ).not.toBeInTheDocument();
    });
  });

  it("reconhece prontidão via Assistente com conexão vinculada mesmo se settings.active_source vier unconfigured", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.endsWith("/ai-chat/settings")) {
        return {
          data: {
            active_source: "unconfigured",
            catalog_configured: false,
            active_connection_id: null,
            active_connection_name: null,
            effective_provider: null,
            effective_model: null,
          },
        } as never;
      }
      if (url.endsWith("/ai-chat/conversations")) {
        return { data: [] } as never;
      }
      if (url.includes("/ai-assistants")) {
        return {
          data: [
            {
              id: "asst-linked-1",
              name: "Assistente Direto",
              slug: "assistente-direto",
              description: "Com vínculo próprio",
              icon: "robot",
              system_prompt: "Responda.",
              provider_connection_id: "conn-openrouter-1",
              model_override: "anthropic/claude-3.5-sonnet",
              temperature: 0.5,
              rag_enabled: true,
              is_default: true,
              is_active: true,
            },
          ],
        } as never;
      }
      if (url.includes("/ai-providers/catalog")) {
        return {
          data: {
            connections: [
              {
                id: "conn-openrouter-1",
                name: "OpenRouter (Uso Geral)",
                provider_slug: "openrouter",
                is_active: true,
              },
            ],
            models: [
              {
                connection_id: "conn-openrouter-1",
                connection_name: "OpenRouter (Uso Geral)",
                provider_slug: "openrouter",
                model_id: "anthropic/claude-3.5-sonnet",
                display_name: "Claude 3.5 Sonnet",
                capabilities: ["chat"],
              },
            ],
          },
        } as never;
      }
      if (url.includes("/ai-prompts")) {
        return { data: [] } as never;
      }
      return { data: {} } as never;
    });

    render(<AiChatView />);

    await screen.findByTestId("ai-chat-model-selector");
    await waitFor(() => {
      expect(screen.queryByTestId("ai-chat-unconfigured-cta")).not.toBeInTheDocument();
    });
    expect(
      screen.getByText(/Padrão do Assistente \(anthropic\/claude-3\.5-sonnet\)/i)
    ).toBeInTheDocument();
  });
});
