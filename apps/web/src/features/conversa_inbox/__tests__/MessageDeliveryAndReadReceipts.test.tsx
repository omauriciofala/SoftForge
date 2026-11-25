import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ConversaGroupsView } from "@/features/conversa_groups/ConversaGroupsView";
import { ConversaInboxView } from "@/features/conversa_inbox/ConversaInboxView";
import { AXIOS_INSTANCE } from "@/lib/api-client";

vi.mock("@/features/auth/AuthContext", async (importOriginal) => {
  const mod = (await importOriginal()) as Record<string, unknown>;
  return {
    ...mod,
    useOptionalAuth: () => ({
      user: {
        id: "u-1",
        email: "operador@redepronta.com",
        full_name: "Operador Teste",
        is_active: true,
        is_superuser: false,
        created_at: "2026-11-21T00:00:00Z",
      },
      isLoading: false,
      login: vi.fn(),
      logout: vi.fn(),
      refreshUser: vi.fn(),
      updateUser: vi.fn(),
    }),
  };
});

const mockWs = {
  id: "ws-receipts-1",
  name: "Workspace Recibos",
  slug: "ws-receipts",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-11-21T00:00:00Z",
};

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
    pathname: "/crm/inbox",
    search: "",
    segments: ["crm", "inbox"],
    navigate: vi.fn(),
  }),
}));

describe("DKU-U2E — Pauzinhos estilo WhatsApp Web, microfone azul e modal Dados em /crm/inbox e /crm/grupos", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    Element.prototype.scrollIntoView = vi.fn();
  });

  afterEach(() => {
    cleanup();
  });

  it("exibe ticks nas bolhas outbound e lista lateral de /crm/inbox, microfone azul em áudio played e abre modal Dados pelo menu", async () => {
    const user = userEvent.setup();

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/threads/th-1/messages")) {
        return {
          data: [
            {
              id: "m-in-1",
              thread_id: "th-1",
              direction: "inbound",
              sender_type: "contact",
              sender_name: "Cliente João",
              message_type: "text",
              body: "Olá, conseguiu ver?",
              status: "delivered",
              created_at: "2026-11-24T13:00:00Z",
            },
            {
              id: "m-out-read",
              thread_id: "th-1",
              direction: "outbound",
              sender_type: "operator",
              sender_name: "Operador",
              message_type: "text",
              body: "Sim, proposta enviada!",
              status: "read",
              delivered_at: "2026-11-24T13:01:00Z",
              read_at: "2026-11-24T13:02:00Z",
              created_at: "2026-11-24T13:00:30Z",
            },
            {
              id: "m-out-audio",
              thread_id: "th-1",
              direction: "outbound",
              sender_type: "operator",
              sender_name: "Operador",
              message_type: "audio",
              body: "[audio]",
              media_url: "/api/v1/storage/files/aud-1/download",
              status: "played",
              delivered_at: "2026-11-24T13:03:00Z",
              read_at: "2026-11-24T13:04:00Z",
              played_at: "2026-11-24T13:05:00Z",
              created_at: "2026-11-24T13:02:30Z",
            },
            {
              id: "m-out-fail",
              thread_id: "th-1",
              direction: "outbound",
              sender_type: "operator",
              sender_name: "Operador",
              message_type: "text",
              body: "Mensagem com falha no gateway",
              status: "failed",
              created_at: "2026-11-24T13:06:00Z",
            },
          ],
        };
      }
      if (url.includes("/conversa/threads")) {
        return {
          data: [
            {
              id: "th-1",
              code: "CNV-0001",
              workspace_id: "ws-receipts-1",
              contact_id: "ct-1",
              contact_name: "Cliente João",
              contact_wa_identity: "5511999990001@s.whatsapp.net",
              contact_phone: "5511999990001",
              channel: "whatsapp",
              status: "open",
              unread_count: 0,
              is_test: false,
              ai_paused: false,
              window_open: true,
              last_message_preview: "Prévia lateral 1:1",
              last_message_at: "2026-11-24T13:02:30Z",
              last_message_direction: "outbound",
              last_message_status: "delivered",
            },
            {
              id: "th-2",
              code: "CNV-0002",
              workspace_id: "ws-receipts-1",
              contact_id: "ct-2",
              contact_name: "Cliente Maria",
              contact_wa_identity: "5511999990002@s.whatsapp.net",
              contact_phone: "5511999990002",
              channel: "whatsapp",
              status: "open",
              unread_count: 1,
              is_test: false,
              ai_paused: false,
              window_open: true,
              last_message_preview: "Oi tudo bem?",
              last_message_at: "2026-11-24T12:00:00Z",
              last_message_direction: "inbound",
              last_message_status: "delivered",
            },
          ],
        };
      }
      if (url.includes("/conversa/agent-config")) {
        return { data: { enabled: false } };
      }
      if (url.includes("/conversa/contacts/ct-1")) {
        return {
          data: {
            id: "ct-1",
            name: "Cliente João",
            wa_identity: "5511999990001@s.whatsapp.net",
            phone: "5511999990001",
          },
        };
      }
      return { data: [] };
    });

    render(<ConversaInboxView />);

    await waitFor(() => {
      expect(screen.getByText("Mensagem com falha no gateway")).toBeInTheDocument();
      expect(screen.getByTestId("chat-audio-played-mic")).toBeInTheDocument();
    });

    // Ticks na timeline: 1 read, 1 played, 1 failed + 1 delivered na lista lateral (th-1 outbound),
    // e nenhum tick para m-in-1 (inbound) nem th-2 (inbound).
    const allTicks = screen.getAllByTestId("chat-message-status-ticks");
    expect(allTicks.filter((el) => el.getAttribute("data-status") === "delivered")).toHaveLength(1);
    expect(allTicks.filter((el) => el.getAttribute("data-status") === "read")).toHaveLength(1);
    expect(allTicks.filter((el) => el.getAttribute("data-status") === "played")).toHaveLength(1);
    expect(allTicks.filter((el) => el.getAttribute("data-status") === "failed")).toHaveLength(1);

    // Microfone azul no áudio outbound `played`
    const micEl = screen.getByTestId("chat-audio-played-mic");
    expect(micEl).toHaveAttribute("data-played", "true");
    expect(micEl.className).toContain("text-sky-500");

    // Menu de seta da bolha inbound NÃO possui item "Dados"
    const inboundBubble = screen.getByText("Olá, conseguiu ver?").closest(".group\\/bubble") as HTMLElement;
    const inboundMenuBtn = within(inboundBubble).getByTestId("chat-bubble-menu-btn");
    await user.click(inboundMenuBtn);
    expect(screen.queryByTestId("chat-bubble-info-action")).not.toBeInTheDocument();

    // Menu de seta da bolha outbound ("Sim, proposta enviada!") abre item "Dados" -> ChatMessageInfoModal
    const outboundBubble = screen.getByText("Sim, proposta enviada!").closest(".group\\/bubble") as HTMLElement;
    const outboundMenuBtn = within(outboundBubble).getByTestId("chat-bubble-menu-btn");
    await user.click(outboundMenuBtn);
    const infoAction = await screen.findByTestId("chat-bubble-info-action");
    await user.click(infoAction);

    const modal = await screen.findByTestId("chat-message-info-modal");
    expect(within(modal).getByTestId("msg-info-read-row")).not.toHaveTextContent("—");
    expect(within(modal).getByTestId("msg-info-delivered-row")).not.toHaveTextContent("—");
  });

  it("exibe ticks com contagem por participante e modal Dados resolvendo nomes em /crm/grupos", async () => {
    const user = userEvent.setup();

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/groups/grp-1/messages")) {
        return {
          data: [
            {
              id: "gm-out-1",
              group_id: "grp-1",
              sender_jid: "5511900000000@s.whatsapp.net",
              sender_name: "Operador Teste",
              direction: "outbound",
              message_type: "text",
              body: "Bom dia equipe, cronograma atualizado!",
              status: "delivered",
              delivered_at: "2026-11-24T16:01:00Z",
              receipts_json: {
                "5511911111111@s.whatsapp.net": {
                  jid: "5511911111111@s.whatsapp.net",
                  phone: "5511911111111",
                  delivered_at: "2026-11-24T16:00:30Z",
                  read_at: "2026-11-24T16:02:00Z",
                },
                "5511922222222@s.whatsapp.net": {
                  jid: "5511922222222@s.whatsapp.net",
                  phone: "5511922222222",
                  delivered_at: "2026-11-24T16:00:40Z",
                },
              },
              created_at: "2026-11-24T16:00:00Z",
            },
          ],
        };
      }
      if (url.includes("/conversa/groups/grp-1/participants")) {
        return {
          data: [
            {
              jid: "5511911111111@s.whatsapp.net",
              mention_token: "5511911111111",
              phone: "5511911111111",
              display_name: "Ana Supervisora",
              can_mention: true,
            },
            {
              jid: "5511922222222@s.whatsapp.net",
              mention_token: "5511922222222",
              phone: "5511922222222",
              display_name: "Bruno Técnico",
              can_mention: true,
            },
          ],
        };
      }
      if (url.includes("/conversa/groups")) {
        return {
          data: [
            {
              id: "grp-1",
              workspace_id: "ws-receipts-1",
              group_jid: "120363999000@g.us",
              instance_name: "mol",
              subject: "Grupo Obra Leste",
              participant_count: 5,
              is_monitored: true,
              unread_count: 0,
              last_message_preview: "Prévia lateral do grupo",
              last_message_at: "2026-11-24T16:00:00Z",
              last_message_direction: "outbound",
              last_message_status: "delivered",
            },
          ],
        };
      }
      return { data: [] };
    });

    render(<ConversaGroupsView />);

    await waitFor(() => {
      expect(screen.getByText("Bom dia equipe, cronograma atualizado!")).toBeInTheDocument();
      expect(screen.getAllByTestId("chat-bubble-menu-btn").length).toBeGreaterThan(0);
    });

    // Tooltip por participante (participant_count = 5 => 4 destinatários esperados; 1 lido, 2 entregues)
    const ticksList = screen.getAllByTestId("chat-message-status-ticks");
    expect(ticksList.some((el) => el.getAttribute("title") === "Lido por 1 de 4 · Entregue para 2 de 4")).toBe(true);

    // Abrir "Dados" pelo menu da bolha do grupo
    const msgBubble = screen.getByText("Bom dia equipe, cronograma atualizado!").closest(".group\\/bubble") as HTMLElement;
    await user.click(within(msgBubble).getByTestId("chat-bubble-menu-btn"));
    await user.click(await screen.findByTestId("chat-bubble-info-action"));

    const modal = await screen.findByTestId("chat-message-info-modal");
    await waitFor(() => {
      expect(within(modal).getByTestId("msg-info-read-section")).toHaveTextContent("Ana Supervisora");
    });
    expect(within(modal).getByTestId("msg-info-delivered-section")).toHaveTextContent("Bruno Técnico");
    expect(within(modal).getByTestId("msg-info-pending-section")).toHaveTextContent("2 participante(s) pendente(s)");
  });
});
