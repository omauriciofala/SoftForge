import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ConversaGroupsView } from "@/features/conversa_groups/ConversaGroupsView";
import { ConversaInboxView } from "@/features/conversa_inbox/ConversaInboxView";
import { ChatFormattedBody } from "@/features/conversa_inbox/components/ChatFormattedBody";
import {
  buildContactsStampPayload,
  formatContactStampPhone,
} from "@/features/conversa_inbox/components/ContactStampPickerModal";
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
        created_at: "2026-11-19T00:00:00Z",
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
  id: "ws-stamp-fmt-1",
  name: "Workspace Carimbo e Markdown",
  slug: "ws-stamp-fmt",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-11-19T00:00:00Z",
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

describe("Carimbo de Contato + Formatação Híbrida WhatsApp & Markdown", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockNavigate.mockReset();
    Element.prototype.scrollIntoView = vi.fn();
  });

  it("formata telefones no padrão XX X XXXX-XXXX e monta Carimbo único ou múltiplo", () => {
    expect(formatContactStampPhone("5531999887766")).toBe("31 9 9988-7766");
    expect(formatContactStampPhone("(31) 98877-6655")).toBe("31 9 8877-6655");
    expect(formatContactStampPhone("3133445566")).toBe("31 3344-5566");

    const single = buildContactsStampPayload([
      { name: "Maria Silva", phone: "5531999887766" },
    ]);
    expect(single).toBe("*Nome:* Maria Silva\n*Tel.:* 31 9 9988-7766");

    const multi = buildContactsStampPayload([
      { name: "Maria Silva", phone: "5531999887766" },
      { name: "Portaria Central", phone: "3133445566" },
    ]);
    expect(multi).toBe(
      "*Nome:* Maria Silva\n*Tel.:* 31 9 9988-7766\n\n*Nome:* Portaria Central\n*Tel.:* 31 3344-5566"
    );
  });

  it("renderiza padrões WhatsApp e Markdown preservando snake_case e chips @menção", () => {
    const participants = [
      {
        jid: "5531977776666@s.whatsapp.net",
        mention_token: "5531977776666",
        phone: "5531977776666",
        display_name: "Carlos Técnico",
        can_mention: true,
      },
    ];

    const sample = [
      "# Resumo da Obra",
      "*Nome:* Maria Silva",
      "*Tel.:* 31 9 9988-7766",
      "Veja _detalhe importante_ e ~valor antigo~ ou ~~descartado~~ e **Markdown forte**.",
      "Código ```docker ps``` e `git status` com var snake_case_ident e conta 2 * 3 * 4.",
      "> Citação de atendimento para @5531977776666 confirmar",
      "- Item de lista *com negrito*",
      "Acesse [Portal](https://softforge.redepronta.com) ou https://redepronta.com/path_a_b.",
    ].join("\n");

    const { container } = render(
      <ChatFormattedBody text={sample} participants={participants} />
    );

    expect(screen.getByText("Resumo da Obra")).toBeTruthy();
    expect(container.querySelectorAll("strong").length).toBeGreaterThanOrEqual(4);
    expect(screen.getByText("Nome:")).toBeTruthy();
    expect(screen.getByText("Tel.:")).toBeTruthy();
    expect(container.querySelector("em")?.textContent).toBe("detalhe importante");
    const dels = Array.from(container.querySelectorAll("del")).map((el) => el.textContent);
    expect(dels).toEqual(expect.arrayContaining(["valor antigo", "descartado"]));
    const codes = Array.from(container.querySelectorAll("code")).map((el) => el.textContent);
    expect(codes).toEqual(expect.arrayContaining(["docker ps", "git status"]));
    expect(screen.getByText(/snake_case_ident/)).toBeTruthy();
    expect(screen.getByText(/2 \* 3 \* 4/)).toBeTruthy();
    expect(container.querySelector("blockquote")).toBeTruthy();
    expect(screen.getByTestId("group-mention-chip").textContent).toBe("@Carlos Técnico");
    expect(screen.getByRole("link", { name: /Portal/i }).getAttribute("href")).toBe(
      "https://softforge.redepronta.com"
    );
    expect(
      screen.getByRole("link", { name: "https://redepronta.com/path_a_b" }).getAttribute("href")
    ).toBe("https://redepronta.com/path_a_b");
  });

  it("permite inserir Carimbo (catálogo + avulso) na caixa de texto em /crm/inbox antes de enviar", async () => {
    const user = userEvent.setup();
    const sentPayloads: Array<{ url: string; body: Record<string, unknown> }> = [];

    const threadsFixture = [
      {
        id: "th-1",
        code: "CNV-AB12",
        workspace_id: mockWs.id,
        contact_id: "ct-1",
        contact_name: "Cliente Alpha",
        contact_wa_identity: "5531988881111",
        contact_phone: "5531988881111",
        contact_ficha: {},
        channel: "whatsapp",
        status: "open",
        ai_paused: false,
        unread_count: 0,
        last_message_preview: "Oi",
        last_message_at: "2026-11-19T12:00:00Z",
        started_at: "2026-11-19T12:00:00Z",
        closed_at: null,
        window_open: true,
      },
    ];

    const msgsState = [
      {
        id: "msg-1",
        thread_id: "th-1",
        direction: "inbound",
        sender_type: "contact",
        sender_name: "Cliente Alpha",
        message_type: "text",
        body: "Me passa o contato do suporte?",
        status: "read",
        created_at: "2026-11-19T12:00:00Z",
      },
    ];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/threads/th-1/messages")) {
        return { data: [...msgsState] };
      }
      if (url.includes("/conversa/threads")) {
        return { data: [...threadsFixture] };
      }
      if (url.includes("/conversa/templates")) {
        return { data: [] };
      }
      if (url.includes("/conversa/contacts")) {
        return {
          data: [
            {
              id: "ct-sup",
              name: "Suporte Campo",
              name_source: "manual",
              phone: "5531999887766",
              wa_identity: "5531999887766",
              channel: "whatsapp",
              ficha: {},
            },
          ],
        };
      }
      if (url.includes("/pessoas/list")) {
        return { data: [] };
      }
      if (url.includes("/whatsapp/instances")) {
        return { data: [] };
      }
      return { data: [] };
    });

    vi.spyOn(AXIOS_INSTANCE, "patch").mockResolvedValue({ data: {} });
    vi.spyOn(AXIOS_INSTANCE, "post").mockImplementation(
      async (url: string, data?: unknown) => {
        const body = (data || {}) as Record<string, unknown>;
        sentPayloads.push({ url, body });
        const newMsg = {
          id: `msg-${msgsState.length + 1}`,
          thread_id: "th-1",
          direction: "outbound",
          sender_type: "operator",
          sender_name: "Maurício Operador",
          message_type: "text",
          body: String(body.body || ""),
          status: "sent",
          created_at: "2026-11-19T12:05:00Z",
        };
        msgsState.push(newMsg);
        return { data: newMsg };
      }
    );

    render(<ConversaInboxView />);

    const moreOptionsBtn = await screen.findByTestId("composer-more-options-btn");
    await user.click(moreOptionsBtn);
    expect(screen.getByTestId("composer-more-options-bar")).toBeTruthy();

    const shareBtn = await screen.findByTestId("composer-share-contact-btn");
    await user.click(shareBtn);

    const dialog = await screen.findByRole("dialog");
    const optBtn = await within(dialog).findByTestId("contact-stamp-option-5531999887766");
    await user.click(optBtn);

    await user.type(within(dialog).getByLabelText("Nome do contato avulso"), "Plantão NOC");
    await user.type(within(dialog).getByLabelText("Telefone do contato avulso"), "3133445566");

    await user.click(within(dialog).getByTestId("contact-stamp-insert-btn"));

    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });

    const input = screen.getByLabelText("Mensagem") as HTMLTextAreaElement;
    expect(input.value).toBe(
      "*Nome:* Suporte Campo\n*Tel.:* 31 9 9988-7766\n\n*Nome:* Plantão NOC\n*Tel.:* 31 3344-5566"
    );

    await user.click(screen.getByRole("button", { name: /Enviar/i }));

    await waitFor(() => {
      expect(sentPayloads.length).toBe(1);
    });
    expect(sentPayloads[0].url).toContain("/conversa/threads/th-1/messages");
    expect(sentPayloads[0].body.body).toBe(
      "*Nome:* Suporte Campo\n*Tel.:* 31 9 9988-7766\n\n*Nome:* Plantão NOC\n*Tel.:* 31 3344-5566"
    );
  });

  it("permite enviar Carimbo diretamente do modal em /crm/grupos usando Pessoas e participantes", async () => {
    const user = userEvent.setup();
    const sentGroupPayloads: Array<{ url: string; body: Record<string, unknown> }> = [];

    const groupsFixture = [
      {
        id: "grp-1",
        workspace_id: mockWs.id,
        group_jid: "120363999111222@g.us",
        instance_name: "mol",
        subject: "Equipe Campo",
        description: null,
        participant_count: 2,
        is_monitored: true,
        unread_count: 0,
        last_message_at: "2026-11-19T12:00:00Z",
        last_message_preview: "Bom dia",
      },
    ];

    const groupMsgs: Array<Record<string, unknown>> = [
      {
        id: "gm-1",
        group_id: "grp-1",
        sender_jid: "5531977776666@s.whatsapp.net",
        sender_name: "Carlos Técnico",
        direction: "inbound",
        message_type: "text",
        body: "Quem é o responsável de campo?",
        created_at: "2026-11-19T12:00:00Z",
      },
    ];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/groups/grp-1/messages")) {
        return { data: [...groupMsgs] };
      }
      if (url.includes("/conversa/groups/grp-1/participants")) {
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
        return { data: groupsFixture };
      }
      if (url.includes("/conversa/contacts")) {
        return { data: [] };
      }
      if (url.includes("/pessoas/list")) {
        return {
          data: [
            {
              id: "pes-1",
              code: 10,
              name: "Eng. João Rocha",
              profile_name: null,
              doc_num: null,
              person_type: "PF",
              status: "active",
              is_trashed: false,
              is_employee: true,
              is_customer: false,
              is_supplier: false,
              is_contact: false,
              ct_whatsapp_phone: "5511988776655",
              ct_mobile_phone: null,
              ct_landline_phone: null,
            },
          ],
        };
      }
      return { data: [] };
    });

    vi.spyOn(AXIOS_INSTANCE, "patch").mockResolvedValue({ data: {} });
    vi.spyOn(AXIOS_INSTANCE, "post").mockImplementation(
      async (url: string, data?: unknown) => {
        const body = (data || {}) as Record<string, unknown>;
        sentGroupPayloads.push({ url, body });
        const created = {
          id: `gm-${groupMsgs.length + 1}`,
          group_id: "grp-1",
          sender_jid: "operator@softforge",
          sender_name: "Maurício Operador",
          direction: "outbound",
          message_type: "text",
          body: String(body.body || ""),
          created_at: "2026-11-19T12:10:00Z",
        };
        groupMsgs.push(created);
        return { data: created };
      }
    );

    render(<ConversaGroupsView />);

    const moreOptionsBtn = await screen.findByTestId("composer-more-options-btn");
    await user.click(moreOptionsBtn);
    expect(screen.getByTestId("composer-more-options-bar")).toBeTruthy();

    const shareBtn = await screen.findByTestId("composer-share-contact-btn");
    await user.click(shareBtn);

    const dialog = await screen.findByRole("dialog");
    const pessoaOption = await within(dialog).findByTestId(
      "contact-stamp-option-5511988776655"
    );
    await user.click(pessoaOption);

    await user.click(within(dialog).getByTestId("contact-stamp-send-now-btn"));

    await waitFor(() => {
      expect(sentGroupPayloads.length).toBe(1);
    });
    expect(sentGroupPayloads[0].url).toContain("/conversa/groups/grp-1/messages");
    expect(sentGroupPayloads[0].body.body).toBe(
      "*Nome:* Eng. João Rocha\n*Tel.:* 11 9 8877-6655"
    );
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    expect(await screen.findByText(/Eng\. João Rocha/)).toBeTruthy();
    expect(await screen.findByText(/11 9 8877-6655/)).toBeTruthy();
  });
});
