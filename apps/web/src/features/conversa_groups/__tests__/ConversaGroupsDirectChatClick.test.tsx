import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ConversaGroupsView } from "@/features/conversa_groups/ConversaGroupsView";
import { AXIOS_INSTANCE } from "@/lib/api-client";

let mockRole: "owner" | "admin" | "member" | "viewer" = "member";
const mockNavigate = vi.fn();

const WORKSPACES_BY_ROLE = {
  owner: {
    id: "ws-grp-click-1",
    name: "Workspace Grupos Clique",
    slug: "ws-grp-click",
    owner_id: "u-owner",
    role: "owner" as const,
    created_at: "2026-11-23T10:00:00Z",
  },
  admin: {
    id: "ws-grp-click-1",
    name: "Workspace Grupos Clique",
    slug: "ws-grp-click",
    owner_id: "u-owner",
    role: "admin" as const,
    created_at: "2026-11-23T10:00:00Z",
  },
  member: {
    id: "ws-grp-click-1",
    name: "Workspace Grupos Clique",
    slug: "ws-grp-click",
    owner_id: "u-owner",
    role: "member" as const,
    created_at: "2026-11-23T10:00:00Z",
  },
  viewer: {
    id: "ws-grp-click-1",
    name: "Workspace Grupos Clique",
    slug: "ws-grp-click",
    owner_id: "u-owner",
    role: "viewer" as const,
    created_at: "2026-11-23T10:00:00Z",
  },
};

const STATE_BY_ROLE = {
  owner: { activeWorkspace: WORKSPACES_BY_ROLE.owner, workspaces: [WORKSPACES_BY_ROLE.owner] },
  admin: { activeWorkspace: WORKSPACES_BY_ROLE.admin, workspaces: [WORKSPACES_BY_ROLE.admin] },
  member: { activeWorkspace: WORKSPACES_BY_ROLE.member, workspaces: [WORKSPACES_BY_ROLE.member] },
  viewer: { activeWorkspace: WORKSPACES_BY_ROLE.viewer, workspaces: [WORKSPACES_BY_ROLE.viewer] },
};

vi.mock("@/features/auth/AuthContext", async (importOriginal) => {
  const mod = (await importOriginal()) as Record<string, unknown>;
  return {
    ...mod,
    useOptionalAuth: () => ({
      user: {
        id: "u-1",
        email: "operador@redepronta.com",
        full_name: "Operador SoftForge",
        is_active: true,
        is_superuser: false,
        created_at: "2026-11-23T00:00:00Z",
      },
      isLoading: false,
      login: vi.fn(),
      logout: vi.fn(),
      refreshUser: vi.fn(),
      updateUser: vi.fn(),
    }),
  };
});

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => STATE_BY_ROLE[mockRole],
  useOptionalWorkspaces: () => STATE_BY_ROLE[mockRole],
}));

vi.mock("@/core/router", () => ({
  useRouter: () => ({
    pathname: "/crm/grupos",
    search: "",
    segments: ["crm", "grupos"],
    navigate: mockNavigate,
  }),
}));

describe("3D3-WMW — Clique no nome do remetente no cabeçalho das bolhas de grupo abre chat 1:1", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    mockRole = "member";
    mockNavigate.mockReset();
    Element.prototype.scrollIntoView = vi.fn();
  });

  afterEach(() => {
    cleanup();
  });

  function mockGroupData() {
    const groupItem = {
      id: "grp-1",
      workspace_id: "ws-grp-click-1",
      group_jid: "120363000111@g.us",
      instance_name: "principal",
      subject: "Grupo Comercial",
      participant_count: 4,
      is_monitored: true,
      unread_count: 0,
      last_message_preview: "Nova foto",
      last_message_at: "2026-11-23T12:05:00Z",
      created_at: "2026-11-23T10:00:00Z",
      updated_at: "2026-11-23T12:05:00Z",
    };

    const participants = [
      {
        jid: "5531999110001@s.whatsapp.net",
        contact_id: null,
        mention_token: "5531999110001",
        lid_token: null,
        phone: "5531999110001",
        display_name: "João Silva",
        is_admin: false,
        is_super_admin: false,
        is_me: false,
        can_mention: true,
      },
      {
        jid: "111222333444@lid",
        contact_id: "ct-lid-1",
        mention_token: "111222333444",
        lid_token: "111222333444",
        phone: null,
        display_name: "Marina Álbum",
        is_admin: false,
        is_super_admin: false,
        is_me: false,
        can_mention: true,
      },
      {
        jid: "999888777666@lid",
        contact_id: null,
        mention_token: "999888777666",
        lid_token: "999888777666",
        phone: null,
        display_name: "LID Sem Telefone",
        is_admin: false,
        is_super_admin: false,
        is_me: false,
        can_mention: true,
      },
      {
        jid: "5531988880000@s.whatsapp.net",
        contact_id: null,
        mention_token: "5531988880000",
        lid_token: null,
        phone: "5531988880000",
        display_name: "Eu Mesmo",
        is_admin: true,
        is_super_admin: false,
        is_me: true,
        can_mention: false,
      },
    ];

    const messages = [
      {
        id: "m-text-inbound",
        workspace_id: "ws-grp-click-1",
        group_id: "grp-1",
        sender_jid: "5531999110001@s.whatsapp.net",
        sender_name: "João",
        sender_phone: "5531999110001",
        direction: "inbound",
        message_type: "text",
        body: "Olá @5531999110001, segue proposta!",
        created_at: "2026-11-23T12:00:00Z",
      },
      {
        id: "m-album-1",
        workspace_id: "ws-grp-click-1",
        group_id: "grp-1",
        sender_jid: "111222333444@lid",
        sender_name: "Marina",
        sender_phone: null,
        direction: "inbound",
        message_type: "image",
        body: "Fotos da obra",
        caption: "Fotos da obra",
        album_id: "alb-1",
        media_url: "https://media.example.com/1.jpg",
        created_at: "2026-11-23T12:01:00Z",
      },
      {
        id: "m-album-2",
        workspace_id: "ws-grp-click-1",
        group_id: "grp-1",
        sender_jid: "111222333444@lid",
        sender_name: "Marina",
        sender_phone: null,
        direction: "inbound",
        message_type: "image",
        body: "",
        album_id: "alb-1",
        media_url: "https://media.example.com/2.jpg",
        created_at: "2026-11-23T12:01:01Z",
      },
      {
        id: "m-lid-nopho",
        workspace_id: "ws-grp-click-1",
        group_id: "grp-1",
        sender_jid: "999888777666@lid",
        sender_name: "LID Sem Telefone",
        sender_phone: null,
        direction: "inbound",
        message_type: "text",
        body: "Mensagem sem telefone",
        created_at: "2026-11-23T12:02:00Z",
      },
      {
        id: "m-is-me",
        workspace_id: "ws-grp-click-1",
        group_id: "grp-1",
        sender_jid: "5531988880000@s.whatsapp.net",
        sender_name: "Eu Mesmo",
        sender_phone: "5531988880000",
        direction: "inbound",
        message_type: "text",
        body: "Eu falando de outro device",
        created_at: "2026-11-23T12:03:00Z",
      },
      {
        id: "m-outbound",
        workspace_id: "ws-grp-click-1",
        group_id: "grp-1",
        sender_jid: "operator@softforge",
        sender_name: "Operador Envio",
        sender_phone: null,
        direction: "outbound",
        message_type: "text",
        body: "Resposta do sistema",
        created_at: "2026-11-23T12:04:00Z",
      },
    ];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.endsWith("/conversa/groups")) {
        return { data: [groupItem] } as never;
      }
      if (url.includes("/participants")) {
        return { data: participants } as never;
      }
      if (url.includes("/messages")) {
        return { data: messages } as never;
      }
      if (url.endsWith("/whatsapp/instances")) {
        return { data: [] } as never;
      }
      return { data: [] } as never;
    });
  }

  it("torna clicável remetente de bolha individual e álbum inbound abrindo /crm/inbox?thread=<id> e mantém não-elegíveis estáticos", async () => {
    mockGroupData();

    const postSpy = vi
      .spyOn(AXIOS_INSTANCE, "post")
      .mockResolvedValueOnce({ data: { id: "th-joao-1" } } as never)
      .mockResolvedValueOnce({ data: { id: "th-marina-2" } } as never);

    render(<ConversaGroupsView />);

    const joaoBtn = await screen.findByRole("button", { name: "João Silva" });
    expect(joaoBtn).toHaveAttribute("title", "Conversar com João Silva");

    const marinaBtn = screen.getByRole("button", { name: "Marina Álbum" });
    expect(marinaBtn).toHaveAttribute("title", "Conversar com Marina Álbum");

    // @lid sem telefone/contato, is_me e outbound não são botões clicáveis no cabeçalho
    expect(screen.queryByRole("button", { name: "LID Sem Telefone" })).toBeNull();
    expect(screen.getByText("LID Sem Telefone")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Eu Mesmo" })).toBeNull();
    expect(screen.getByText("Eu Mesmo")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Operador Envio" })).toBeNull();
    expect(screen.getByText("Operador Envio")).toBeInTheDocument();

    // Menção @João Silva dentro do corpo não dispara navegação
    const mentionChip = screen.getByTestId("group-mention-chip");
    expect(mentionChip.tagName.toLowerCase()).toBe("span");

    // 1. Clique em bolha individual -> open-direct-chat + navigate
    fireEvent.click(joaoBtn);
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-grp-click-1/conversa/groups/grp-1/open-direct-chat",
        {
          contact_id: null,
          sender_jid: "5531999110001@s.whatsapp.net",
          sender_phone: "5531999110001",
          sender_name: "João Silva",
        }
      );
      expect(mockNavigate).toHaveBeenCalledWith("/crm/inbox?thread=th-joao-1");
    });

    // 2. Clique em cabeçalho de álbum (@lid com contact_id) -> open-direct-chat + navigate
    fireEvent.click(marinaBtn);
    await waitFor(() => {
      expect(postSpy).toHaveBeenLastCalledWith(
        "/api/v1/workspaces/ws-grp-click-1/conversa/groups/grp-1/open-direct-chat",
        {
          contact_id: "ct-lid-1",
          sender_jid: "111222333444@lid",
          sender_phone: null,
          sender_name: "Marina Álbum",
        }
      );
      expect(mockNavigate).toHaveBeenCalledWith("/crm/inbox?thread=th-marina-2");
    });

    // Lista de participantes na Ficha continua sem botões de navegação direta para conversa
    const fichaPanel = screen.getByRole("complementary");
    expect(within(fichaPanel).queryByRole("button", { name: "João Silva" })).toBeNull();
  });

  it("mantém cabeçalhos das bolhas estáticos para usuário com papel viewer", async () => {
    mockRole = "viewer";
    mockGroupData();
    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post");

    render(<ConversaGroupsView />);

    await screen.findByText("Resposta do sistema");
    expect(screen.queryByRole("button", { name: "João Silva" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Marina Álbum" })).toBeNull();
    expect(screen.getAllByText("João Silva").length).toBeGreaterThanOrEqual(1);
    expect(postSpy).not.toHaveBeenCalled();
  });
});