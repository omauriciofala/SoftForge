import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { AiChatView } from "@/features/ai_chat/AiChatView";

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

describe("AiChatView (/home/chat) — Conectar Chave de API no Menu Drawer", () => {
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
                active_source: "workspace_global",
                effective_provider: "openai",
                effective_model: "gpt-4o-mini",
                workspace_config: {
                  id: "cfg-1",
                  workspace_id: "ws-ai-chat-1",
                  user_id: null,
                  provider: "openai",
                  model: "gpt-4o-mini",
                  api_key_masked: "sk-••••1234",
                  has_api_key: true,
                  base_url: null,
                  system_prompt: null,
                  temperature: 0.7,
                  is_active: true,
                  updated_at: "2026-11-20T12:00:00Z",
                },
                user_config: null,
              }
            : {
                active_source: "unconfigured",
                effective_provider: null,
                effective_model: null,
                workspace_config: null,
                user_config: null,
              },
        } as any;
      }
      if (url.endsWith("/ai-chat/conversations")) {
        return { data: [] } as any;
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
        } as any;
      }
      return { data: {} } as any;
    });
  }

  it("remove o botão e status de API Key da subsidebar mantendo apenas Nova Conversa e Histórico", async () => {
    mockBackendEndpoints({ configured: false });

    render(<AiChatView />);

    const aside = await screen.findByRole("complementary", {
      name: "Histórico de conversas de IA",
    });

    expect(within(aside).getByRole("button", { name: /Nova Conversa/i })).toBeInTheDocument();
    expect(within(aside).getByText("Histórico Recente")).toBeInTheDocument();
    expect(within(aside).queryByText(/Conectar Chave de API/i)).not.toBeInTheDocument();
    expect(within(aside).queryByText(/Configurar IA/i)).not.toBeInTheDocument();
    expect(within(aside).queryByText(/API Key pendente/i)).not.toBeInTheDocument();
  });

  it("exibe card direto Conectar Chave de API no topo do Drawer para Owner e abre o modal em 1 clique sem Opções Específicas", async () => {
    mockBackendEndpoints({ configured: true });
    const user = userEvent.setup();

    render(<AiChatView />);

    const gearBtn = await screen.findByRole("button", {
      name: "Configurações do Slice Assistente IA",
    });
    await user.click(gearBtn);

    const drawer = await screen.findByRole("dialog", {
      name: "Painel de Operações de Assistente IA",
    });
    expect(within(drawer).queryByText(/Opções Específicas/i)).not.toBeInTheDocument();

    const connectCard = within(drawer).getByTestId("ai-chat-drawer-connect-key-card");
    expect(connectCard).toHaveTextContent("Conectar Chave de API");
    await waitFor(() => {
      expect(connectCard).toHaveTextContent("Conectado: OpenAI · gpt-4o-mini");
    });

    await user.click(connectCard);

    await waitFor(() => {
      expect(
        screen.queryByRole("dialog", { name: "Painel de Operações de Assistente IA" })
      ).not.toBeInTheDocument();
    });

    const configModal = await screen.findByRole("dialog", {
      name: "Configurar Conexão de IA",
    });
    expect(
      within(configModal).getByText(/Configurar Conexão & Chave de API de IA/i)
    ).toBeInTheDocument();
  });

  it("oculta o botão de engrenagem e o Drawer quando o usuário é member", async () => {
    mockRole = "member";
    mockBackendEndpoints({ configured: false });

    render(<AiChatView />);

    await screen.findByRole("complementary", {
      name: "Histórico de conversas de IA",
    });

    await waitFor(() => {
      expect(
        screen.queryByRole("button", { name: "Configurações do Slice Assistente IA" })
      ).not.toBeInTheDocument();
    });
  });
});
