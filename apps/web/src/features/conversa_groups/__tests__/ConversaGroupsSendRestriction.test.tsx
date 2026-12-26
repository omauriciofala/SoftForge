import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ConversaGroupsView } from "@/features/conversa_groups/ConversaGroupsView";
import { ForwardMessageModal } from "@/features/conversa_inbox/components/ForwardMessageModal";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockWs = {
  id: "ws-grp-restrict-1",
  name: "Workspace Restrito",
  slug: "ws-grp-restrict",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-12-08T10:00:00Z",
};

vi.mock("@/features/auth/AuthContext", async (importOriginal) => {
  const mod = (await importOriginal()) as Record<string, unknown>;
  return {
    ...mod,
    useOptionalAuth: () => ({
      user: {
        id: "u-1",
        email: "mauricio@redepronta.com",
        full_name: "Maurício Operador",
        is_active: true,
        is_superuser: false,
        created_at: "2026-12-08T00:00:00Z",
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
  useWorkspaces: () => ({
    activeWorkspace: mockWs,
    workspaces: [mockWs],
  }),
  useOptionalWorkspaces: () => ({
    activeWorkspace: mockWs,
    workspaces: [mockWs],
  }),
}));

vi.mock("@/core/router", () => ({
  useRouter: () => ({
    pathname: "/crm/grupos",
    search: "",
    segments: ["crm", "grupos"],
    navigate: vi.fn(),
  }),
}));

function setupGroupsMocks(groupOverride: Record<string, unknown>) {
  const groupItem = {
    id: "grp-restrict-1",
    workspace_id: mockWs.id,
    group_jid: "120363000000000102@g.us",
    instance_name: "M&M Representações",
    subject: "AVISOS - 2 LGND MA",
    slug: "avisos-2-lgnd-ma",
    participant_count: 409,
    is_monitored: true,
    unread_count: 0,
    last_message_preview: "Comunicado oficial",
    last_message_at: "2026-12-08T09:00:00Z",
    created_at: "2026-12-08T08:00:00Z",
    updated_at: "2026-12-08T09:00:00Z",
    ...groupOverride,
  };

  vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
    if (url.endsWith("/conversa/groups")) {
      return { data: [groupItem] } as never;
    }
    if (url.includes(`/conversa/groups/${groupItem.id}/messages`)) {
      return {
        data: [
          {
            id: "msg-1",
            group_id: groupItem.id,
            sender_jid: "559999990001@s.whatsapp.net",
            sender_name: "Admin Grupo",
            direction: "inbound",
            message_type: "text",
            body: "Aviso importante para todos",
            external_id: "WA_EXT_1",
            created_at: "2026-12-08T09:00:00Z",
          },
        ],
      } as never;
    }
    if (url.includes(`/conversa/groups/${groupItem.id}/participants`)) {
      return {
        data: [
          {
            jid: "559999990001@s.whatsapp.net",
            mention_token: "559999990001",
            display_name: "Admin Grupo",
            is_admin: true,
            is_super_admin: true,
            is_me: false,
            can_mention: true,
          },
        ],
      } as never;
    }
    if (url.endsWith("/whatsapp/instances")) {
      return {
        data: [
          { id: "inst-1", name: "M&M Representações", status: "connected", is_active: true },
        ],
      } as never;
    }
    if (url.includes("/conversa/favorites")) {
      return { data: [] } as never;
    }
    return { data: [] } as never;
  });
}

describe("SJV-EF3 — Restrição de envio em grupos somente administradores e não-participantes", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    Element.prototype.scrollIntoView = vi.fn();
  });

  afterEach(() => {
    cleanup();
  });

  it("substitui compositor pelo aviso de admins_only, oculta Responder, ignora drag&drop, mantém reações e exibe na Ficha", async () => {
    const user = userEvent.setup();
    setupGroupsMocks({
      is_announce: true,
      me_is_admin: false,
      is_participant: true,
      can_send_messages: false,
      send_restriction_reason: "admins_only",
    });

    const { container } = render(<ConversaGroupsView />);

    const banner = await screen.findByTestId("group-send-restricted-banner");
    expect(banner.textContent).toContain(
      "Somente administradores podem enviar mensagens neste grupo."
    );

    // Caixa de texto do composer não deve existir
    expect(container.querySelector("textarea")).toBeNull();

    // Ação Responder oculta, mas reação com emoji liberada (como no WhatsApp Web)
    await screen.findByText("Aviso importante para todos");
    await user.click(screen.getByTestId("chat-bubble-menu-btn"));
    expect(screen.queryByTestId("chat-bubble-reply-action")).toBeNull();
    expect(screen.getByTestId("chat-quick-reaction-row")).toBeTruthy();
    expect(screen.getByTestId("chat-bubble-forward-action")).toBeTruthy();
    await user.keyboard("{Escape}");

    // Drag & drop ignorado (sem exibir overlay de upload)
    const chatSection = container.querySelector("section");
    expect(chatSection).not.toBeNull();
    fireEvent.dragOver(chatSection!, {
      dataTransfer: { types: ["Files"], files: [] },
    });
    expect(screen.queryByText(/Solte para anexar/i)).toBeNull();

    // Ficha lateral exibe linha informativa
    await user.click(screen.getByRole("button", { name: "Alternar painel da Ficha do Grupo" }));
    const fichaRow = await screen.findByTestId("group-ficha-send-permission");
    expect(fichaRow.textContent).toContain("Envio de mensagens:");
    expect(fichaRow.textContent).toContain("Somente administradores");
  });

  it("mantém a caixa de texto liberada quando a instância conectada é admin em grupo restrito", async () => {
    const user = userEvent.setup();
    setupGroupsMocks({
      is_announce: true,
      me_is_admin: true,
      is_participant: true,
      can_send_messages: true,
      send_restriction_reason: null,
    });

    const { container } = render(<ConversaGroupsView />);

    await screen.findByText("Aviso importante para todos");
    expect(screen.queryByTestId("group-send-restricted-banner")).toBeNull();
    expect(container.querySelector("textarea")).not.toBeNull();

    await user.click(screen.getByTestId("chat-bubble-menu-btn"));
    expect(screen.getByTestId("chat-bubble-reply-action")).toBeTruthy();
    await user.keyboard("{Escape}");

    await user.click(screen.getByRole("button", { name: "Alternar painel da Ficha do Grupo" }));
    const fichaRow = await screen.findByTestId("group-ficha-send-permission");
    expect(fichaRow.textContent).toContain("Somente administradores");
  });

  it("exibe aviso de não-participante e desabilita Responder e reações quando is_participant=false", async () => {
    const user = userEvent.setup();
    setupGroupsMocks({
      is_announce: false,
      me_is_admin: false,
      is_participant: false,
      can_send_messages: false,
      send_restriction_reason: "not_participant",
    });

    render(<ConversaGroupsView />);

    const banner = await screen.findByTestId("group-send-restricted-banner");
    expect(banner.textContent).toContain(
      "Você não pode enviar mensagens porque não participa mais deste grupo."
    );
    await screen.findByText("Aviso importante para todos");

    await user.click(screen.getByTestId("chat-bubble-menu-btn"));
    expect(screen.queryByTestId("chat-bubble-reply-action")).toBeNull();
    expect(screen.queryByTestId("chat-quick-reaction-row")).toBeNull();
    expect(screen.getByTestId("chat-bubble-forward-action")).toBeTruthy();
    await user.keyboard("{Escape}");

    await user.click(screen.getByRole("button", { name: "Alternar painel da Ficha do Grupo" }));
    const fichaRow = await screen.findByTestId("group-ficha-send-permission");
    expect(fichaRow.textContent).toContain("Você não participa mais");
  });

  it("omite grupos restritos ou fora de participação no modal Encaminhar mensagem", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/groups")) {
        return {
          data: [
            {
              id: "g-open",
              group_jid: "111@g.us",
              instance_name: "inst-1",
              subject: "Grupo Aberto",
              participant_count: 10,
              is_monitored: true,
              is_announce: false,
              me_is_admin: false,
              is_participant: true,
              can_send_messages: true,
            },
            {
              id: "g-admin-ok",
              group_jid: "222@g.us",
              instance_name: "inst-1",
              subject: "Avisos Onde Sou Admin",
              participant_count: 50,
              is_monitored: true,
              is_announce: true,
              me_is_admin: true,
              is_participant: true,
              can_send_messages: true,
            },
            {
              id: "g-blocked-announce",
              group_jid: "333@g.us",
              instance_name: "inst-1",
              subject: "AVISOS - 2 LGND MA",
              participant_count: 409,
              is_monitored: true,
              is_announce: true,
              me_is_admin: false,
              is_participant: true,
              can_send_messages: false,
            },
            {
              id: "g-blocked-left",
              group_jid: "444@g.us",
              instance_name: "inst-1",
              subject: "Grupo Que Saí",
              participant_count: 5,
              is_monitored: true,
              is_announce: false,
              me_is_admin: false,
              is_participant: false,
              can_send_messages: false,
            },
          ],
        } as never;
      }
      return { data: [] } as never;
    });

    render(
      <ForwardMessageModal
        open={true}
        workspaceId={mockWs.id}
        payload={{
          items: [{ message_type: "text", body: "Encaminhar texto" }],
          initialCaption: "Encaminhar texto",
          isTextOnly: true,
          summaryLabel: "Mensagem de texto",
        }}
        onClose={vi.fn()}
        onForwarded={vi.fn()}
      />
    );

    await waitFor(() => {
      expect(screen.getByText("Grupo Aberto")).toBeTruthy();
      expect(screen.getByText("Avisos Onde Sou Admin")).toBeTruthy();
    });

    expect(screen.queryByText("AVISOS - 2 LGND MA")).toBeNull();
    expect(screen.queryByText("Grupo Que Saí")).toBeNull();
  });
});
