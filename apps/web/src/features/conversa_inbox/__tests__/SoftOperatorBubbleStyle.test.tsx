import { cleanup, render, screen, waitFor } from "@testing-library/react";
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
        email: "mauricio@redepronta.com",
        full_name: "Maurício Operador",
        is_active: true,
        is_superuser: false,
        created_at: "2026-11-20T00:00:00Z",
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
  id: "ws-soft-1",
  name: "Workspace Bolha Suave",
  slug: "ws-soft",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-11-20T00:00:00Z",
};

const mockNavigate = vi.fn();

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
    navigate: mockNavigate,
  }),
}));

describe("Bolha pastel suave nas interações do operador no Chat (Inbox e Grupos)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockNavigate.mockReset();
    Element.prototype.scrollIntoView = vi.fn();
  });

  afterEach(() => {
    cleanup();
  });

  it("/crm/inbox: aplica fundo pastel suave com texto escuro nas bolhas outbound (citação, link, código e documento) mantendo o botão Enviar padrão", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/threads/th-soft-1/messages")) {
        return {
          data: [
            {
              id: "msg-in-1",
              thread_id: "th-soft-1",
              direction: "inbound",
              sender_type: "contact",
              sender_name: "Cliente Suave",
              message_type: "text",
              body: "Resposta do cliente",
              status: "read",
              created_at: "2026-11-20T10:00:00Z",
            },
            {
              id: "msg-out-text",
              thread_id: "th-soft-1",
              direction: "outbound",
              sender_type: "operator",
              sender_name: "Maurício Operador",
              message_type: "text",
              body: "Veja `npm run build` em https://softforge.redepronta.com",
              quoted_message_id: "msg-in-1",
              quoted_sender_name: "Cliente Suave",
              quoted_text: "Resposta do cliente",
              status: "sent",
              created_at: "2026-11-20T10:05:00Z",
            },
            {
              id: "msg-out-doc",
              thread_id: "th-soft-1",
              direction: "outbound",
              sender_type: "operator",
              sender_name: "Maurício Operador",
              message_type: "document",
              body: "Segue a proposta em anexo",
              media_url: "https://media.example.com/proposta.pdf",
              media_filename: "proposta.pdf",
              media_mime_type: "application/pdf",
              stored_file_id: "sf-11",
              stored_file_code: "ARQ-0011",
              status: "sent",
              created_at: "2026-11-20T10:10:00Z",
            },
          ],
        };
      }
      if (url.includes("/conversa/threads")) {
        return {
          data: [
            {
              id: "th-soft-1",
              code: "CNV-SF01",
              workspace_id: mockWs.id,
              contact_id: "ct-soft-1",
              contact_name: "Cliente Suave",
              contact_wa_identity: "5531999112233",
              contact_phone: "5531999112233",
              channel: "whatsapp",
              status: "open",
              ai_paused: false,
              unread_count: 0,
              last_message_at: "2026-11-20T10:10:00Z",
              started_at: "2026-11-20T10:00:00Z",
              closed_at: null,
              window_open: true,
            },
          ],
        };
      }
      if (url.includes("/conversa/contacts/ct-soft-1")) {
        return {
          data: {
            id: "ct-soft-1",
            name: "Cliente Suave",
            name_source: "manual",
            phone: "5531999112233",
            wa_identity: "5531999112233",
            channel: "whatsapp",
            ficha: {},
          },
        };
      }
      return { data: [] };
    });

    render(<ConversaInboxView />);

    await waitFor(
      () => {
        expect(screen.getByText("https://softforge.redepronta.com")).toBeInTheDocument();
        expect(screen.getByText("proposta.pdf")).toBeInTheDocument();
      },
      { timeout: 4000 }
    );

    const outMsgWrapper = document.getElementById("chat-msg-msg-out-text")!;
    const outBubble = outMsgWrapper.querySelector(".group\\/bubble")!;
    expect(outBubble.className).toContain("bg-primary/10");
    expect(outBubble.className).toContain("border-primary/25");
    expect(outBubble.className).toContain("text-foreground");
    expect(outBubble.classList.contains("bg-primary")).toBe(false);
    expect(outBubble.classList.contains("text-primary-foreground")).toBe(false);

    // Bolha inbound permanece no padrão card/borda
    const inMsgWrapper = document.getElementById("chat-msg-msg-in-1")!;
    const inBubble = inMsgWrapper.querySelector(".group\\/bubble")!;
    expect(inBubble.className).toContain("bg-card");
    expect(inBubble.className).toContain("border-border");

    // Citação, link, código inline, documento e chip ARQ-0011 sem text-primary-foreground
    const quotedCard = screen.getByTestId("chat-bubble-quoted-card");
    expect(quotedCard.className).not.toContain("text-primary-foreground");
    expect(quotedCard.className).toContain("text-foreground");

    const externalLink = screen.getByRole("link", { name: "https://softforge.redepronta.com" });
    expect(externalLink.className).toContain("text-primary");
    expect(externalLink.className).not.toContain("text-primary-foreground");

    const inlineCode = screen.getByText("npm run build");
    expect(inlineCode.className).not.toContain("text-primary-foreground");
    expect(inlineCode.className).toContain("text-foreground");

    const outDocWrapper = document.getElementById("chat-msg-msg-out-doc")!;
    const outDocBubble = outDocWrapper.querySelector(".group\\/bubble")!;
    expect(outDocBubble.className).toContain("bg-primary/10");
    expect(outDocBubble.innerHTML).not.toContain("text-primary-foreground");

    const storageBtn = screen.getByRole("button", { name: /ARQ-0011/i });
    expect(storageBtn.className).not.toContain("text-primary-foreground");

    // Botão Enviar mantém variante padrão do tema
    const sendBtn = screen.getByRole("button", { name: /Enviar/i });
    expect(sendBtn.className).toContain("bg-primary");
    expect(sendBtn.className).toContain("text-primary-foreground");
  });

  it("/crm/grupos: aplica fundo pastel suave na bolha outbound com menção @ em text-primary", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/groups/grp-soft-1/messages")) {
        return {
          data: [
            {
              id: "gm-out-1",
              group_id: "grp-soft-1",
              sender_jid: "5531900000001@s.whatsapp.net",
              sender_name: "Maurício Operador",
              direction: "outbound",
              message_type: "text",
              body: "Combinado @5531977776666, enviando agora.",
              created_at: "2026-11-20T10:15:00Z",
            },
          ],
        };
      }
      if (url.includes("/conversa/groups/grp-soft-1/participants")) {
        return {
          data: [
            {
              jid: "5531977776666@s.whatsapp.net",
              mention_token: "5531977776666",
              phone: "5531977776666",
              display_name: "Carlos Técnico",
              is_me: false,
              can_mention: true,
            },
          ],
        };
      }
      if (url.includes("/conversa/groups")) {
        return {
          data: [
            {
              id: "grp-soft-1",
              workspace_id: mockWs.id,
              group_jid: "120363999111222@g.us",
              instance_name: "mol",
              subject: "Grupo Obra Suave",
              description: null,
              participant_count: 3,
              is_monitored: true,
              unread_count: 0,
              last_message_at: "2026-11-20T10:15:00Z",
              last_message_preview: "Combinado",
            },
          ],
        };
      }
      return { data: [] };
    });

    render(<ConversaGroupsView />);

    const mentionChip = await screen.findByTestId("group-mention-chip", {}, { timeout: 4000 });
    expect(mentionChip.textContent).toBe("@Carlos Técnico");
    expect(mentionChip.className).toContain("text-primary");
    expect(mentionChip.className).not.toContain("text-primary-foreground");

    const gmWrapper = document.getElementById("chat-msg-gm-out-1")!;
    const gmBubble = gmWrapper.querySelector(".group\\/bubble")!;
    expect(gmBubble.className).toContain("bg-primary/10");
    expect(gmBubble.className).toContain("border-primary/25");
    expect(gmBubble.className).toContain("text-foreground");
    expect(gmBubble.classList.contains("bg-primary")).toBe(false);
  });
});
