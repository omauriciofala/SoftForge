import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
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
  id: "ws-chat-features-1",
  name: "Workspace Conversa WhatsApp Web",
  slug: "ws-chat-features",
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
    pathname: "/crm/grupos",
    search: "",
    segments: ["crm", "grupos"],
    navigate: mockNavigate,
  }),
}));

describe("Tarefas #159, #160 e #161 — Menções @, Renomear Grupo no Drawer Ficha e Responder Mensagens", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockNavigate.mockReset();
    Element.prototype.scrollIntoView = vi.fn();
  });

  it("permite mencionar com @, listar participantes e renomear grupo pela Toolbar 32x32 + Modal da Ficha, e citar mensagens no grupo", async () => {
    const user = userEvent.setup();

    let groupsState = [
      {
        id: "grp-1",
        workspace_id: mockWs.id,
        group_jid: "120363999111222@g.us",
        instance_name: "mol",
        subject: "Equipe Campo",
        description: "Operação diária",
        participant_count: 3,
        is_monitored: true,
        unread_count: 0,
        last_message_at: "2026-11-19T09:00:00Z",
        last_message_preview: "Valber: Confirmado",
      },
    ];

    const participantsFixture = [
      {
        jid: "113624114811014@lid",
        mention_token: "113624114811014",
        lid_token: "113624114811014",
        phone: "5531988887777",
        display_name: "Valber Silva CRM",
        person_name: "Valber Silva",
        is_admin: true,
        is_super_admin: false,
        is_me: false,
        can_mention: true,
      },
      {
        jid: "5531977776666@s.whatsapp.net",
        mention_token: "5531977776666",
        lid_token: null,
        phone: "5531977776666",
        display_name: "Carlos Tecnico",
        person_name: null,
        is_admin: false,
        is_super_admin: false,
        is_me: false,
        can_mention: true,
      },
      {
        jid: "5531900000001@s.whatsapp.net",
        mention_token: "5531900000001",
        lid_token: null,
        phone: "5531900000001",
        display_name: "Nossa Empresa",
        person_name: null,
        is_admin: true,
        is_super_admin: true,
        is_me: true,
        can_mention: false,
      },
    ];

    const groupMessagesState = [
      {
        id: "gmsg-1",
        group_id: "grp-1",
        sender_jid: "113624114811014@lid",
        sender_name: "Valber Silva CRM",
        sender_phone: "5531988887777",
        direction: "inbound",
        message_type: "text",
        body: "@5531977776666 o material chegou na obra",
        external_id: "3EB0GRPORIG1",
        created_at: "2026-11-19T09:05:00Z",
      },
    ];

    const sentPayloads: Record<string, unknown>[] = [];
    const patchPayloads: Record<string, unknown>[] = [];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/groups/grp-1/participants")) {
        return { data: participantsFixture } as never;
      }
      if (url.includes("/conversa/groups/grp-1/messages")) {
        return { data: groupMessagesState } as never;
      }
      if (url.endsWith("/conversa/groups")) {
        return { data: groupsState } as never;
      }
      if (url.includes("/whatsapp/instances")) {
        return { data: [{ id: "inst-1", name: "mol", status: "connected" }] } as never;
      }
      return { data: [] } as never;
    });

    vi.spyOn(AXIOS_INSTANCE, "post").mockImplementation(
      async (url: string, body?: unknown) => {
        if (url.includes("/conversa/groups/grp-1/messages")) {
          const payload = (body || {}) as Record<string, unknown>;
          sentPayloads.push(payload);
          const created = {
            id: `gmsg-${groupMessagesState.length + 1}`,
            group_id: "grp-1",
            sender_jid: "operator@softforge",
            sender_name: "Maurício Operador",
            sender_phone: null,
            direction: "outbound",
            message_type: "text",
            body: String(payload.body || ""),
            quoted_message_id: (payload.quoted_message_id as string | undefined) || null,
            quoted_participant: (payload.quoted_participant as string | undefined) || null,
            quoted_sender_name: (payload.quoted_sender_name as string | undefined) || null,
            quoted_text: (payload.quoted_text as string | undefined) || null,
            external_id: `3EB0OUT${groupMessagesState.length + 1}`,
            created_at: "2026-11-19T09:06:00Z",
          };
          groupMessagesState.push(created as never);
          return { data: created } as never;
        }
        return { data: {} } as never;
      }
    );

    vi.spyOn(AXIOS_INSTANCE, "patch").mockImplementation(
      async (url: string, body?: unknown) => {
        if (url.endsWith("/conversa/groups/grp-1")) {
          const payload = (body || {}) as Record<string, unknown>;
          patchPayloads.push(payload);
          groupsState = groupsState.map((g) =>
            g.id === "grp-1"
              ? { ...g, subject: String(payload.subject || g.subject) }
              : g
          );
          return { data: groupsState[0] } as never;
        }
        return { data: {} } as never;
      }
    );

    render(<ConversaGroupsView />);

    await screen.findByText("Valber Silva CRM");
    // 1. Timeline traduz @5531977776666 para chip legível @Carlos Tecnico com tooltip
    const chip = await screen.findByTestId("group-mention-chip");
    expect(chip.textContent).toBe("@Carlos Tecnico");
    expect(chip).toHaveAttribute("title", "Carlos Tecnico · 5531977776666");

    // 2. Abre Drawer "Dados do Grupo" -> verifica Lista de Participantes + Toolbar 32x32 + Renomear via Modal
    const openFichaBtn = screen.getByLabelText(/Alternar painel da Ficha do Grupo/i);
    await user.click(openFichaBtn);

    const fichaAside = await screen.findByLabelText("Ficha do Grupo");
    const participantsSection = within(fichaAside).getByTestId("group-ficha-participants");
    expect(within(participantsSection).getByText("Participantes")).toBeInTheDocument();
    expect(within(participantsSection).getByText("Nossa Empresa")).toBeInTheDocument();
    expect(within(participantsSection).getByText("Você")).toBeInTheDocument();

    const renameBtn = within(fichaAside).getByTestId("group-ficha-rename-btn");
    await user.click(renameBtn);

    const renameDialog = await screen.findByRole("dialog");
    expect(within(renameDialog).getByText("Renomear Grupo")).toBeInTheDocument();
    const renameInput = within(renameDialog).getByLabelText(/Nome do grupo no WhatsApp/i);
    await user.clear(renameInput);
    await user.type(renameInput, "Equipe Campo VIP");
    await user.click(within(renameDialog).getByRole("button", { name: "Salvar" }));

    await waitFor(() => {
      expect(patchPayloads).toContainEqual({ subject: "Equipe Campo VIP" });
    });
    expect(await within(fichaAside).findByText("Equipe Campo VIP")).toBeInTheDocument();

    // 3. Hover "⌄" -> "Responder" + Autocomplete @Valber no mesmo envio
    const bubbleMenuBtns = screen.getAllByTestId("chat-bubble-menu-btn");
    await user.click(bubbleMenuBtns[0]);
    const replyMenuItem = await screen.findByTestId("chat-bubble-reply-action");
    await user.click(replyMenuItem);

    const replyBanner = await screen.findByTestId("chat-reply-banner");
    expect(within(replyBanner).getByText("Valber Silva CRM")).toBeInTheDocument();

    const composerTextarea = screen.getByLabelText("Mensagem") as HTMLTextAreaElement;
    fireEvent.change(composerTextarea, { target: { value: "@Val" } });
    fireEvent.click(composerTextarea);

    const mentionPopover = await screen.findByTestId("group-mention-popover");
    // Nossa Empresa (is_me=true) NÃO aparece no menu de menção @
    expect(within(mentionPopover).queryByText("Nossa Empresa")).not.toBeInTheDocument();
    const valberOption = within(mentionPopover).getByRole("option", {
      name: /Valber Silva CRM/i,
    });
    await user.click(valberOption);

    expect(composerTextarea.value).toBe("@Valber Silva CRM ");
    fireEvent.change(composerTextarea, {
      target: { value: "@Valber Silva CRM ciente!" },
    });
    await user.click(screen.getByRole("button", { name: /Enviar/i }));

    await waitFor(() => {
      expect(sentPayloads.length).toBe(1);
    });
    expect(sentPayloads[0]).toMatchObject({
      body: "@113624114811014 ciente!",
      mentioned_jids: ["113624114811014@lid"],
      quoted_message_id: "3EB0GRPORIG1",
      quoted_participant: "113624114811014@lid",
      quoted_sender_name: "Valber Silva CRM",
    });

    // Banner fecha e card de citação clicável aparece na nova bolha rolando ao clicar
    await waitFor(() => {
      expect(screen.queryByTestId("chat-reply-banner")).not.toBeInTheDocument();
    });
    const quotedCards = await screen.findAllByTestId("chat-bubble-quoted-card");
    await user.click(quotedCards[0]);
    await waitFor(() => {
      expect(Element.prototype.scrollIntoView).toHaveBeenCalled();
    });
  });

  it("permite acionar menu discreto Responder e saltar para mensagem original em /crm/inbox", async () => {
    const user = userEvent.setup();

    const threadsState = [
      {
        id: "thr-1",
        code: "CONV-0001",
        workspace_id: mockWs.id,
        contact_id: "cnt-1",
        contact_name: "Maria Cliente",
        contact_wa_identity: "5531999990000@s.whatsapp.net",
        contact_phone: "5531999990000",
        channel: "whatsapp",
        status: "open",
        unread_count: 0,
        is_test: false,
        ai_paused: false,
        window_open: true,
        last_message_preview: "Preciso do orçamento",
        last_message_at: "2026-11-19T10:00:00Z",
      },
    ];

    const threadMessagesState = [
      {
        id: "tmsg-1",
        thread_id: "thr-1",
        direction: "inbound",
        sender_type: "contact",
        sender_name: "Maria Cliente",
        message_type: "text",
        body: "Preciso do orçamento atualizado",
        external_id: "3EB0DMINB1",
        status: "read",
        created_at: "2026-11-19T10:00:00Z",
      },
    ];

    const sentDmPayloads: Record<string, unknown>[] = [];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/threads/thr-1/messages")) {
        return { data: threadMessagesState } as never;
      }
      if (url.includes("/conversa/threads") && !url.includes("/messages")) {
        return { data: threadsState } as never;
      }
      if (url.includes("/conversa/contacts/cnt-1")) {
        return {
          data: {
            id: "cnt-1",
            name: "Maria Cliente",
            name_source: "manual",
            phone: "5531999990000",
            wa_identity: "5531999990000@s.whatsapp.net",
            channel: "whatsapp",
            ficha: {},
          },
        } as never;
      }
      return { data: [] } as never;
    });

    vi.spyOn(AXIOS_INSTANCE, "post").mockImplementation(
      async (url: string, body?: unknown) => {
        if (url.includes("/conversa/threads/thr-1/messages")) {
          const payload = (body || {}) as Record<string, unknown>;
          sentDmPayloads.push(payload);
          const created = {
            id: `tmsg-${threadMessagesState.length + 1}`,
            thread_id: "thr-1",
            direction: "outbound",
            sender_type: "operator",
            sender_name: "Operador",
            message_type: "text",
            body: String(payload.body || ""),
            quoted_message_id: (payload.quoted_message_id as string | undefined) || null,
            quoted_sender_name: (payload.quoted_sender_name as string | undefined) || null,
            quoted_text: (payload.quoted_text as string | undefined) || null,
            external_id: "3EB0DMOUT1",
            status: "sent",
            created_at: "2026-11-19T10:01:00Z",
          };
          threadMessagesState.push(created as never);
          return { data: created } as never;
        }
        return { data: {} } as never;
      }
    );

    render(<ConversaInboxView />);

    await screen.findByText("Preciso do orçamento atualizado");

    const bubbleMenuBtns = screen.getAllByTestId("chat-bubble-menu-btn");
    await user.click(bubbleMenuBtns[0]);
    await user.click(await screen.findByTestId("chat-bubble-reply-action"));

    const banner = await screen.findByTestId("chat-reply-banner");
    expect(within(banner).getByText("Maria Cliente")).toBeInTheDocument();

    const composer = screen.getByLabelText("Mensagem");
    await user.type(composer, "Segue o orçamento combinado!");
    await user.click(screen.getByRole("button", { name: /Enviar/i }));

    await waitFor(() => {
      expect(sentDmPayloads.length).toBe(1);
    });
    expect(sentDmPayloads[0]).toMatchObject({
      body: "Segue o orçamento combinado!",
      quoted_message_id: "3EB0DMINB1",
      quoted_sender_name: "Maria Cliente",
      quoted_text: "Preciso do orçamento atualizado",
    });

    const quotedCards = await screen.findAllByTestId("chat-bubble-quoted-card");
    await user.click(quotedCards[0]);
    await waitFor(() => {
      expect(Element.prototype.scrollIntoView).toHaveBeenCalled();
    });
  });

  it("prioriza Nome de Perfil / Fantasia na busca por Nome Completo, nas bolhas inbound, na Ficha e desempata homônimos com @ no composer e legenda de anexo", async () => {
    const user = userEvent.setup();

    const groupsState = [
      {
        id: "grp-friendly-1",
        workspace_id: mockWs.id,
        group_jid: "120363999555444@g.us",
        instance_name: "mol",
        subject: "Diretoria & Obras",
        description: null,
        participant_count: 3,
        is_monitored: true,
        unread_count: 0,
        last_message_at: "2026-11-23T12:00:00Z",
        last_message_preview: "Valber Push: Bom dia",
      },
    ];

    const participantsFixture = [
      {
        jid: "113624114811014@lid",
        mention_token: "113624114811014",
        lid_token: "113624114811014",
        phone: "5531988887777",
        display_name: "Valber",
        person_name: "Valber Aparecido da Silva",
        person_profile_name: "Valber",
        is_admin: true,
        is_super_admin: false,
        is_me: false,
        can_mention: true,
      },
      {
        jid: "5531911110001@s.whatsapp.net",
        mention_token: "5531911110001",
        lid_token: null,
        phone: "5531911110001",
        display_name: "João",
        person_name: "João Carlos Silva",
        person_profile_name: "João",
        is_admin: false,
        is_super_admin: false,
        is_me: false,
        can_mention: true,
      },
      {
        jid: "5531922220002@s.whatsapp.net",
        mention_token: "5531922220002",
        lid_token: null,
        phone: "5531922220002",
        display_name: "João",
        person_name: "João Pedro Souza",
        person_profile_name: "João",
        is_admin: false,
        is_super_admin: false,
        is_me: false,
        can_mention: true,
      },
    ];

    const groupMessagesState = [
      {
        id: "gfmsg-1",
        group_id: "grp-friendly-1",
        sender_jid: "113624114811014@lid",
        sender_name: "Valber Push",
        sender_phone: "5531988887777",
        direction: "inbound",
        message_type: "text",
        body: "@113624114811014 confirmado",
        external_id: "3EB0FR1",
        created_at: "2026-11-23T12:00:00Z",
      },
    ];

    const sentPayloads: Record<string, unknown>[] = [];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/groups/grp-friendly-1/participants")) {
        return { data: participantsFixture } as never;
      }
      if (url.includes("/conversa/groups/grp-friendly-1/messages")) {
        return { data: groupMessagesState } as never;
      }
      if (url.endsWith("/conversa/groups")) {
        return { data: groupsState } as never;
      }
      if (url.includes("/whatsapp/instances")) {
        return { data: [{ id: "inst-1", name: "mol", status: "connected" }] } as never;
      }
      return { data: [] } as never;
    });

    vi.spyOn(AXIOS_INSTANCE, "post").mockImplementation(
      async (url: string, body?: unknown) => {
        if (url.includes("/conversa/groups/grp-friendly-1/messages")) {
          const payload = (body || {}) as Record<string, unknown>;
          sentPayloads.push(payload);
          const created = {
            id: `gfmsg-${groupMessagesState.length + 1}`,
            group_id: "grp-friendly-1",
            sender_jid: "operator@softforge",
            sender_name: "Maurício Operador",
            sender_phone: null,
            direction: "outbound",
            message_type: String(payload.message_type || "text"),
            body: String(payload.body || ""),
            external_id: `3EB0FROUT${groupMessagesState.length + 1}`,
            created_at: "2026-11-23T12:01:00Z",
          };
          groupMessagesState.push(created as never);
          return { data: created } as never;
        }
        return { data: {} } as never;
      }
    );

    render(<ConversaGroupsView />);

    // 1. Bolha inbound exibe "Valber" (em vez de "Valber Push") e chip traz tooltip com Nome Completo
    const chip = await screen.findByTestId("group-mention-chip");
    expect(chip.textContent).toBe("@Valber");
    expect(chip).toHaveAttribute(
      "title",
      "Valber · Valber Aparecido da Silva · 5531988887777"
    );
    expect(screen.getByText("Valber")).toBeInTheDocument();
    expect(screen.queryByText("Valber Push")).not.toBeInTheDocument();

    // 2. Busca por Nome Completo ("Valber Aparecido") encontra "Valber" e insere @Valber limpo
    const composer = screen.getByLabelText("Mensagem") as HTMLTextAreaElement;
    fireEvent.change(composer, { target: { value: "@Valber Aparecido" } });
    fireEvent.click(composer);

    const popover = await screen.findByTestId("group-mention-popover");
    expect(within(popover).getByText("Valber")).toBeInTheDocument();
    expect(
      within(popover).getByText("Valber Aparecido da Silva · 5531988887777")
    ).toBeInTheDocument();
    await user.click(within(popover).getByRole("option", { name: /Valber/i }));
    expect(composer.value).toBe("@Valber ");

    // 3. Desempate de homônimos: limpa campo, seleciona 2º "João" (João Pedro) e depois 1º "João" (João Carlos)
    fireEvent.change(composer, { target: { value: "@Jo" } });
    fireEvent.click(composer);
    let homonymPopover = await screen.findByTestId("group-mention-popover");
    await user.click(
      within(homonymPopover).getByRole("option", { name: /João Pedro Souza/i })
    );
    expect(composer.value).toBe("@João ");

    const stepWithSecond = "@João e @Jo";
    fireEvent.change(composer, { target: { value: stepWithSecond } });
    composer.setSelectionRange(stepWithSecond.length, stepWithSecond.length);
    fireEvent.click(composer);
    homonymPopover = await screen.findByTestId("group-mention-popover");
    await user.click(
      within(homonymPopover).getByRole("option", { name: /João Carlos Silva/i })
    );
    expect(composer.value).toBe("@João e @João ");

    await user.click(screen.getByRole("button", { name: /^Enviar$/i }));

    await waitFor(() => {
      expect(sentPayloads.length).toBe(1);
    });
    expect(sentPayloads[0]).toMatchObject({
      body: "@5531922220002 e @5531911110001",
      mentioned_jids: [
        "5531922220002@s.whatsapp.net",
        "5531911110001@s.whatsapp.net",
      ],
    });

    // 4. Legenda de anexo também desempata o homônimo selecionado mantendo @João limpo
    const fileInput = screen.getByLabelText("Selecionar arquivo para envio") as HTMLInputElement;
    const sampleFile = new File(["hello"], "obra.png", { type: "image/png" });
    const OrigFileReader = window.FileReader;
    class MockFileReader {
      result: string | ArrayBuffer | null = "data:image/png;base64,aGVsbG8=";
      onload: (() => void) | null = null;
      onerror: (() => void) | null = null;
      readAsDataURL() {
        this.onload?.();
      }
    }
    vi.stubGlobal("FileReader", MockFileReader);
    try {
      fireEvent.change(fileInput, { target: { files: [sampleFile] } });
      const captionInput = (await screen.findByLabelText("Legenda do anexo")) as HTMLTextAreaElement;
      fireEvent.change(captionInput, { target: { value: "@Jo" } });
      captionInput.setSelectionRange(3, 3);
      fireEvent.click(captionInput);

      const captionPopover = await screen.findByTestId("group-mention-popover");
      await user.click(
        within(captionPopover).getByRole("option", { name: /João Pedro Souza/i })
      );
      expect(captionInput.value).toBe("@João ");
      fireEvent.change(captionInput, { target: { value: "@João ciente" } });

      await user.click(screen.getByRole("button", { name: /^Enviar$/i }));
      await waitFor(() => {
        expect(sentPayloads.length).toBe(2);
      });
      expect(sentPayloads[1]).toMatchObject({
        message_type: "image",
        body: "@5531922220002 ciente",
        mentioned_jids: ["5531922220002@s.whatsapp.net"],
      });
    } finally {
      vi.stubGlobal("FileReader", OrigFileReader);
    }
  });
});
