import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ConversaGroupsView } from "@/features/conversa_groups/ConversaGroupsView";
import { ConversaInboxView } from "@/features/conversa_inbox/ConversaInboxView";
import {
  buildChatContactDirectory,
  extractMessageContacts,
  resolveContactInDirectory,
  segmentMessageForContactCards,
} from "@/features/conversa_inbox/components/chatContactCards";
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
  id: "ws-card-1",
  name: "Workspace Cartão Contato",
  slug: "ws-card",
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

describe("Cartão Visual de Contato (Colorido/Cinza) e Inserção Rápida em Inbox e Grupos", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockNavigate.mockReset();
    Element.prototype.scrollIntoView = vi.fn();
  });

  it("extrai Carimbos e telefones avulsos sem falsos positivos em menções, URLs, código, CPF, CNPJ ou CEP", () => {
    const complexMsg = [
      "Confira com @5531977776666 no https://softforge.redepronta.com/5531999887766",
      "Código: `5531988887777` | CPF 123.456.789-01 | CNPJ 12.345.678/0001-99 | CEP 30130-000",
      "Data 20/11/2026 | Valor R$ 1.500,00",
      "*Nome:* Suporte Campo",
      "*Tel.:* 31 9 9988-7766",
      "",
      "Ligar também para (11) 98877-6655 depois do almoço.",
    ].join("\n");

    const segmented = segmentMessageForContactCards(complexMsg);
    expect(segmented.segments.some((s) => s.kind === "stamp_card")).toBe(true);
    expect(segmented.appendedLooseContacts).toHaveLength(1);
    expect(segmented.appendedLooseContacts[0].phoneKey).toBe("5511988776655");

    const extracted = extractMessageContacts(complexMsg);
    expect(extracted.map((c) => c.phoneKey)).toEqual([
      "5531999887766",
      "5511988776655",
    ]);
    expect(extracted[0].extractedName).toBe("Suporte Campo");
    expect(extracted[1].extractedName).toBe("");

    // Tolerância do 9º dígito na resolução com diretório unificado (/crm/contatos + /pes)
    const dir = buildChatContactDirectory(
      [
        {
          id: "ct-9dig",
          name: "Suporte Campo 8D",
          name_source: "manual",
          phone: "553199887766",
          wa_identity: "553199887766",
          channel: "whatsapp",
          ficha: {},
        },
        {
          id: "ct-raw-num",
          name: "5511988776655",
          name_source: "perfil",
          phone: "5511988776655",
          wa_identity: "5511988776655",
          channel: "whatsapp",
          ficha: {},
          person_id: "pes-clara",
          person_name: "Dra. Clara Mendes",
        },
      ],
      []
    );
    const resolved = resolveContactInDirectory(extracted[0], dir);
    expect(resolved.existsInBase).toBe(true);
    expect(resolved.displayName).toBe("Suporte Campo 8D");

    const resolvedFromRaw = resolveContactInDirectory(extracted[1], dir);
    expect(resolvedFromRaw.existsInBase).toBe(true);
    expect(resolvedFromRaw.displayName).toBe("Dra. Clara Mendes");
  });

  it("/crm/inbox: substitui Carimbo existente (colorido), omite Inserir no menu de seta e abre 1:1 ao clicar", async () => {
    const user = userEvent.setup();
    const postCalls: Array<{ url: string; body: Record<string, unknown> }> = [];

    const threadsFixture = [
      {
        id: "th-main",
        code: "CNV-AA11",
        workspace_id: mockWs.id,
        contact_id: "ct-main",
        contact_name: "Cliente Principal",
        contact_wa_identity: "5531911112222",
        contact_phone: "5531911112222",
        channel: "whatsapp",
        status: "open",
        ai_paused: false,
        unread_count: 0,
        last_message_at: "2026-11-20T10:00:00Z",
        started_at: "2026-11-20T10:00:00Z",
        closed_at: null,
        window_open: true,
      },
      {
        id: "th-sup",
        code: "CNV-BB22",
        workspace_id: mockWs.id,
        contact_id: "ct-sup",
        contact_name: "Suporte Campo",
        contact_wa_identity: "5531999887766",
        contact_phone: "5531999887766",
        channel: "whatsapp",
        status: "open",
        ai_paused: false,
        unread_count: 0,
        last_message_at: "2026-11-20T09:00:00Z",
        started_at: "2026-11-20T09:00:00Z",
        closed_at: null,
        window_open: true,
      },
    ];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/threads/th-main/messages")) {
        return {
          data: [
            {
              id: "msg-stamp-1",
              thread_id: "th-main",
              direction: "inbound",
              sender_type: "contact",
              sender_name: "Cliente Principal",
              message_type: "text",
              body: "Segue contato:\n*Nome:* Suporte Campo\n*Tel.:* 31 9 9988-7766",
              status: "read",
              created_at: "2026-11-20T10:00:00Z",
            },
          ],
        };
      }
      if (url.includes("/conversa/threads/th-sup/messages")) {
        return { data: [] };
      }
      if (url.includes("/conversa/threads")) {
        return { data: threadsFixture };
      }
      if (url.includes("/conversa/contacts/ct-main")) {
        return {
          data: {
            id: "ct-main",
            name: "Cliente Principal",
            name_source: "manual",
            phone: "5531911112222",
            wa_identity: "5531911112222",
            channel: "whatsapp",
            ficha: {},
          },
        };
      }
      if (url.includes("/conversa/contacts/ct-sup")) {
        return {
          data: {
            id: "ct-sup",
            name: "Suporte Campo",
            name_source: "manual",
            phone: "5531999887766",
            wa_identity: "5531999887766",
            channel: "whatsapp",
            ficha: {},
          },
        };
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
      return { data: [] };
    });

    vi.spyOn(AXIOS_INSTANCE, "post").mockImplementation(async (url: string, data?: unknown) => {
      postCalls.push({ url, body: (data || {}) as Record<string, unknown> });
      return { data: threadsFixture[1] };
    });

    render(<ConversaInboxView />);

    const card = await screen.findByTestId("chat-contact-card-5531999887766");
    await waitFor(() => {
      expect(card.getAttribute("data-contact-status")).toBe("registered");
    });
    expect(within(card).getByText("Suporte Campo")).toBeTruthy();
    expect(within(card).getByText("31 9 9988-7766")).toBeTruthy();

    // Texto antes do Carimbo permanece, mas rótulos brutos *Nome:* / *Tel.:* são substituídos
    expect(screen.getByText("Segue contato:")).toBeTruthy();
    expect(screen.queryByText("Tel.:")).toBeNull();

    // Menu de seta não deve exibir "Inserir contato" quando já existe na base
    const menuBtn = screen.getByTestId("chat-bubble-menu-btn");
    await user.click(menuBtn);
    expect(screen.queryByTestId("chat-bubble-insert-contact-action")).toBeNull();
    await user.keyboard("{Escape}");

    // Clicar no cartão colorido abre conversa 1:1
    await user.click(card);
    await waitFor(() => {
      expect(postCalls.some((c) => c.url.includes("/conversa/threads") && c.body.contact_id === "ct-sup")).toBe(true);
      expect(mockNavigate).toHaveBeenCalledWith("/crm/inbox?thread=CNV-BB22");
    });
  });

  it("/crm/inbox: mantém frase com telefone avulso cinza, insere via menu de seta com vínculo Pessoa e colore na hora", async () => {
    const user = userEvent.setup();
    const contactsDb: Array<Record<string, unknown>> = [];
    const postPayloads: Array<{ url: string; body: Record<string, unknown> }> = [];
    const patchPayloads: Array<{ url: string; body: Record<string, unknown> }> = [];

    const threadsFixture = [
      {
        id: "th-1",
        code: "CNV-CC33",
        workspace_id: mockWs.id,
        contact_id: "ct-1",
        contact_name: "Cliente Origem",
        contact_wa_identity: "5531911112222",
        contact_phone: "5531911112222",
        channel: "whatsapp",
        status: "open",
        ai_paused: false,
        unread_count: 0,
        last_message_at: "2026-11-20T10:00:00Z",
        started_at: "2026-11-20T10:00:00Z",
        closed_at: null,
        window_open: true,
      },
    ];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/threads/th-1/messages")) {
        return {
          data: [
            {
              id: "msg-loose-1",
              thread_id: "th-1",
              direction: "inbound",
              sender_type: "contact",
              sender_name: "Cliente Origem",
              message_type: "text",
              body: "Fale com o plantão no 31 9 8877-6655 urgente",
              status: "read",
              created_at: "2026-11-20T10:05:00Z",
            },
          ],
        };
      }
      if (url.includes("/conversa/threads")) {
        return { data: threadsFixture };
      }
      if (url.includes("/conversa/contacts/ct-1")) {
        return {
          data: {
            id: "ct-1",
            name: "Cliente Origem",
            name_source: "manual",
            phone: "5531911112222",
            wa_identity: "5531911112222",
            channel: "whatsapp",
            ficha: {},
          },
        };
      }
      if (url.includes("/conversa/contacts")) {
        return { data: contactsDb };
      }
      if (url.includes("/pessoas/list")) {
        return {
          data: [
            {
              id: "pes-22",
              code: 22,
              name: "Plantão Engenharia Ltda",
              profile_name: null,
              doc_num: "12345678000199",
              person_type: "PJ",
              status: "active",
              is_trashed: false,
              ct_whatsapp_phone: null,
              ct_mobile_phone: null,
              ct_landline_phone: null,
            },
          ],
        };
      }
      return { data: [] };
    });

    vi.spyOn(AXIOS_INSTANCE, "post").mockImplementation(async (url: string, data?: unknown) => {
      const body = (data || {}) as Record<string, unknown>;
      postPayloads.push({ url, body });
      const created = {
        id: "ct-inserted-1",
        workspace_id: mockWs.id,
        name: String(body.name || ""),
        name_source: "manual",
        phone: String(body.phone || ""),
        wa_identity: String(body.wa_identity || ""),
        channel: String(body.channel || "whatsapp"),
        ficha: {},
      };
      contactsDb.push(created);
      return { data: created };
    });

    vi.spyOn(AXIOS_INSTANCE, "patch").mockImplementation(async (url: string, data?: unknown) => {
      const body = (data || {}) as Record<string, unknown>;
      patchPayloads.push({ url, body });
      const updated = {
        id: "ct-inserted-1",
        workspace_id: mockWs.id,
        name: String(body.name || "Plantão BH"),
        name_source: "manual",
        phone: String(body.phone || "5531988776655"),
        wa_identity: "5531988776655",
        channel: "whatsapp",
        ficha: {},
        person_id: "pes-22",
        person_name: "Plantão Engenharia Ltda",
      };
      contactsDb.splice(0, contactsDb.length, updated);
      return { data: updated };
    });

    render(<ConversaInboxView />);

    // Frase original preservada + cartão cinza abaixo
    expect(await screen.findByText("Fale com o plantão no 31 9 8877-6655 urgente")).toBeTruthy();
    const grayCard = await screen.findByTestId("chat-contact-card-5531988776655");
    expect(grayCard.getAttribute("data-contact-status")).toBe("unregistered");
    expect(within(grayCard).getByText("Contato não cadastrado")).toBeTruthy();

    // Abrir menu de seta -> clicar em "Inserir contato"
    const menuBtn = screen.getByTestId("chat-bubble-menu-btn");
    await user.click(menuBtn);
    const insertAction = await screen.findByTestId("chat-bubble-insert-contact-action");
    await user.click(insertAction);

    const dialog = await screen.findByRole("dialog");
    const nameInput = within(dialog).getByLabelText(/Nome do Contato/i) as HTMLInputElement;
    const phoneInput = within(dialog).getByLabelText(/Telefone/i) as HTMLInputElement;
    expect(phoneInput.value).toBe("31 9 8877-6655");

    await user.type(nameInput, "Plantão BH");

    // Vincula à Pessoa existente via SearchableSelect
    const selectBtn = within(dialog).getByRole("combobox");
    await user.click(selectBtn);
    const personOption = await screen.findByText(/Plantão Engenharia Ltda/i);
    await user.click(personOption);

    await user.click(within(dialog).getByTestId("chat-insert-contact-submit-btn"));

    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });

    expect(postPayloads.some((p) => p.url.includes("/conversa/contacts") && p.body.wa_identity === "5531988776655")).toBe(true);
    expect(patchPayloads.some((p) => p.url.includes("/conversa/contacts/ct-inserted-1") && p.body.person_id === "pes-22")).toBe(true);

    // Cartão muda instantaneamente para colorido e remove opção do menu de seta
    await waitFor(() => {
      const registeredCard = screen.getByTestId("chat-contact-card-5531988776655");
      expect(registeredCard.getAttribute("data-contact-status")).toBe("registered");
      expect(within(registeredCard).getByText("Plantão BH")).toBeTruthy();
      expect(within(registeredCard).getByText("Plantão Engenharia Ltda")).toBeTruthy();
    });

    await user.click(screen.getByTestId("chat-bubble-menu-btn"));
    expect(screen.queryByTestId("chat-bubble-insert-contact-action")).toBeNull();
  });

  it("/crm/grupos: preserva menção @, exibe cartão cinza para Carimbo novo, insere via clique no cartão e abre 1:1 depois de salvo", async () => {
    const user = userEvent.setup();
    const contactsDb: Array<Record<string, unknown>> = [];
    const postPayloads: Array<{ url: string; body: Record<string, unknown> }> = [];

    const groupsFixture = [
      {
        id: "grp-cards-1",
        workspace_id: mockWs.id,
        group_jid: "120363999111222@g.us",
        instance_name: "mol",
        subject: "Obra Norte",
        description: null,
        participant_count: 3,
        is_monitored: true,
        unread_count: 0,
        last_message_at: "2026-11-20T10:00:00Z",
        last_message_preview: "Contato novo",
      },
    ];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/groups/grp-cards-1/messages")) {
        return {
          data: [
            {
              id: "gm-mention-card",
              group_id: "grp-cards-1",
              sender_jid: "5531977776666@s.whatsapp.net",
              sender_name: "Carlos Técnico",
              direction: "inbound",
              message_type: "text",
              body: "@5531977776666 segue o eletricista:\n*Nome:* Marcos Eletricista\n*Tel.:* 31 9 7766-5544",
              created_at: "2026-11-20T10:00:00Z",
            },
          ],
        };
      }
      if (url.includes("/conversa/groups/grp-cards-1/participants")) {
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
        return { data: contactsDb };
      }
      if (url.includes("/pessoas/list")) {
        return { data: [] };
      }
      return { data: [] };
    });

    vi.spyOn(AXIOS_INSTANCE, "post").mockImplementation(async (url: string, data?: unknown) => {
      const body = (data || {}) as Record<string, unknown>;
      postPayloads.push({ url, body });
      if (url.includes("/conversa/contacts")) {
        const created = {
          id: "ct-marcos",
          workspace_id: mockWs.id,
          name: String(body.name || "Marcos Eletricista"),
          name_source: "manual",
          phone: "5531977665544",
          wa_identity: "5531977665544",
          channel: "whatsapp",
          ficha: {},
        };
        contactsDb.push(created);
        return { data: created };
      }
      if (url.includes("/conversa/threads")) {
        return { data: { id: "th-marcos" } };
      }
      return { data: {} };
    });

    render(<ConversaGroupsView />);

    // Menção @ continua renderizada e NÃO gera cartão para 5531977776666
    expect((await screen.findByTestId("group-mention-chip")).textContent).toBe("@Carlos Técnico");
    expect(screen.queryByTestId("chat-contact-card-5531977776666")).toBeNull();

    // Cartão do Carimbo aparece cinza (não cadastrado)
    const grayCard = await screen.findByTestId("chat-contact-card-5531977665544");
    expect(grayCard.getAttribute("data-contact-status")).toBe("unregistered");
    expect(within(grayCard).getByText("Marcos Eletricista")).toBeTruthy();

    // Clicar diretamente no cartão cinza abre modal pré-preenchido
    await user.click(grayCard);
    const dialog = await screen.findByRole("dialog");
    const nameInput = within(dialog).getByLabelText(/Nome do Contato/i) as HTMLInputElement;
    expect(nameInput.value).toBe("Marcos Eletricista");

    await user.click(within(dialog).getByTestId("chat-insert-contact-submit-btn"));

    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
      expect(screen.getByTestId("chat-contact-card-5531977665544").getAttribute("data-contact-status")).toBe("registered");
    });

    // Clicar no cartão agora colorido abre a conversa 1:1 no Inbox
    await user.click(screen.getByTestId("chat-contact-card-5531977665544"));
    await waitFor(() => {
      expect(postPayloads.some((p) => p.url.includes("/conversa/threads") && p.body.contact_id === "ct-marcos")).toBe(true);
      expect(mockNavigate).toHaveBeenCalledWith("/crm/inbox?thread=th-marcos");
    });
  });

  it("/crm/inbox: reconhece contato existente apenas em /pes como colorido, puxa nome e cria/vincula 1:1 ao clicar", async () => {
    const user = userEvent.setup();
    const postPayloads: Array<{ url: string; body: Record<string, unknown> }> = [];
    const patchPayloads: Array<{ url: string; body: Record<string, unknown> }> = [];

    const threadsFixture = [
      {
        id: "th-origem",
        code: "CNV-DD44",
        workspace_id: mockWs.id,
        contact_id: "ct-origem",
        contact_name: "Solicitante",
        contact_wa_identity: "5531911112222",
        contact_phone: "5531911112222",
        channel: "whatsapp",
        status: "open",
        ai_paused: false,
        unread_count: 0,
        last_message_at: "2026-11-20T10:00:00Z",
        started_at: "2026-11-20T10:00:00Z",
        closed_at: null,
        window_open: true,
      },
    ];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/threads/th-origem/messages")) {
        return {
          data: [
            {
              id: "msg-pes-only",
              thread_id: "th-origem",
              direction: "inbound",
              sender_type: "contact",
              sender_name: "Solicitante",
              message_type: "text",
              body: "Chamar 11 9 7777-8888 e também 31 9 6666-5555",
              status: "read",
              created_at: "2026-11-20T10:00:00Z",
            },
          ],
        };
      }
      if (url.includes("/conversa/threads/th-helena/messages")) {
        return { data: [] };
      }
      if (url.includes("/conversa/threads")) {
        return { data: threadsFixture };
      }
      if (url.includes("/conversa/contacts/ct-origem")) {
        return {
          data: {
            id: "ct-origem",
            name: "Solicitante",
            name_source: "manual",
            phone: "5531911112222",
            wa_identity: "5531911112222",
            channel: "whatsapp",
            ficha: {},
          },
        };
      }
      if (url.includes("/conversa/contacts")) {
        return { data: [] };
      }
      if (url.includes("/pessoas/list")) {
        return {
          data: [
            {
              id: "pes-only-1",
              code: 88,
              name: "Dra. Helena Andrade",
              profile_name: "Helena",
              doc_num: null,
              person_type: "PF",
              status: "active",
              is_trashed: false,
              ct_whatsapp_phone: "5511977778888",
              ct_mobile_phone: null,
              ct_landline_phone: null,
            },
          ],
        };
      }
      return { data: [] };
    });

    vi.spyOn(AXIOS_INSTANCE, "post").mockImplementation(async (url: string, data?: unknown) => {
      const body = (data || {}) as Record<string, unknown>;
      postPayloads.push({ url, body });
      if (url.includes("/conversa/contacts")) {
        return {
          data: {
            id: "ct-from-pes",
            workspace_id: mockWs.id,
            name: String(body.name || "Helena"),
            name_source: "manual",
            phone: "5511977778888",
            wa_identity: "5511977778888",
            channel: "whatsapp",
            ficha: {},
          },
        };
      }
      if (url.includes("/conversa/threads")) {
        return { data: { id: "th-helena" } };
      }
      return { data: {} };
    });

    vi.spyOn(AXIOS_INSTANCE, "patch").mockImplementation(async (url: string, data?: unknown) => {
      const body = (data || {}) as Record<string, unknown>;
      patchPayloads.push({ url, body });
      return {
        data: {
          id: "ct-from-pes",
          workspace_id: mockWs.id,
          name: "Helena",
          name_source: "manual",
          phone: "5511977778888",
          wa_identity: "5511977778888",
          channel: "whatsapp",
          ficha: {},
          person_id: "pes-only-1",
          person_name: "Dra. Helena Andrade",
        },
      };
    });

    render(<ConversaInboxView />);

    const registeredCard = await screen.findByTestId("chat-contact-card-5511977778888");
    await waitFor(() => {
      expect(registeredCard.getAttribute("data-contact-status")).toBe("registered");
    });
    expect(within(registeredCard).getByText("Helena")).toBeTruthy();
    expect(within(registeredCard).getByText("Dra. Helena Andrade")).toBeTruthy();

    // Segundo número não está cadastrado -> permanece cinza e aparece no menu de seta
    const grayCard = screen.getByTestId("chat-contact-card-5531966665555");
    expect(grayCard.getAttribute("data-contact-status")).toBe("unregistered");

    await user.click(screen.getByTestId("chat-bubble-menu-btn"));
    expect(await screen.findByTestId("chat-bubble-insert-contact-action")).toBeTruthy();
    await user.keyboard("{Escape}");

    // Clicar no cartão de /pes cria/vincula ConversaContact e abre conversa 1:1
    await user.click(registeredCard);
    await waitFor(() => {
      expect(postPayloads.some((p) => p.url.includes("/conversa/contacts") && p.body.wa_identity === "5511977778888")).toBe(true);
      expect(patchPayloads.some((p) => p.url.includes("/conversa/contacts/ct-from-pes") && p.body.person_id === "pes-only-1")).toBe(true);
      expect(postPayloads.some((p) => p.url.includes("/conversa/threads") && p.body.contact_id === "ct-from-pes")).toBe(true);
      expect(mockNavigate).toHaveBeenCalledWith("/crm/inbox?thread=th-helena");
    });
  });
});
