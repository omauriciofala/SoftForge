import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ConversaGroupsView } from "@/features/conversa_groups/ConversaGroupsView";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockWs = {
  id: "ws-grp-create-1",
  name: "Workspace Grupos",
  slug: "ws-grp-create",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-11-23T10:00:00Z",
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

describe("TB7-TG3 — Criação real de grupo WhatsApp, Participantes no Drawer e Verificação Silenciosa", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    Element.prototype.scrollIntoView = vi.fn();
  });

  afterEach(() => {
    cleanup();
  });

  it("exibe botão 'Novo' sem ícone +, valida WhatsApp silenciosamente ao selecionar contato e cria grupo via modal compacto", async () => {
    const checkCalls: Array<{ phones: string[]; instance_name?: string }> = [];
    const createPayloads: Array<Record<string, unknown>> = [];
    const groupsStore = [
      {
        id: "grp-exist-1",
        workspace_id: mockWs.id,
        group_jid: "120363000111@g.us",
        instance_name: "principal",
        subject: "Grupo Existente",
        participant_count: 2,
        is_monitored: true,
        unread_count: 0,
        last_message_preview: "Olá",
        last_message_at: "2026-11-23T11:00:00Z",
        created_at: "2026-11-23T10:00:00Z",
        updated_at: "2026-11-23T11:00:00Z",
      },
    ];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.endsWith("/conversa/groups")) {
        return { data: groupsStore } as never;
      }
      if (url.endsWith("/whatsapp/instances")) {
        return {
          data: [
            { id: "inst-1", name: "principal", status: "connected", is_active: true },
          ],
        } as never;
      }
      if (url.includes("/conversa/groups/") && url.endsWith("/participants")) {
        return { data: [] } as never;
      }
      if (url.includes("/conversa/groups/") && url.endsWith("/messages")) {
        return { data: [] } as never;
      }
      if (url.endsWith("/conversa/contacts")) {
        return {
          data: [
            {
              id: "cnt-1",
              name: "Maria WhatsApp",
              name_source: "manual",
              phone: "31999110001",
              wa_identity: "5531999110001@s.whatsapp.net",
              channel: "whatsapp",
              ficha: {},
            },
            {
              id: "cnt-2",
              name: "Carlos Sem Zap",
              name_source: "manual",
              phone: "31988880000",
              wa_identity: "5531988880000@s.whatsapp.net",
              channel: "whatsapp",
              ficha: {},
            },
          ],
        } as never;
      }
      if (url.endsWith("/pessoas/list")) {
        return {
          data: [
            {
              id: "pes-1",
              workspace_id: mockWs.id,
              code: 101,
              name: "Joana Pessoa",
              profile_name: null,
              doc_num: null,
              person_type: "PF",
              status: "active",
              register_date: "2026-11-20",
              ct_whatsapp_phone: "31999110002",
              is_trashed: false,
            },
          ],
        } as never;
      }
      return { data: [] } as never;
    });

    vi.spyOn(AXIOS_INSTANCE, "post").mockImplementation(
      async (url: string, body?: unknown) => {
        if (url.endsWith("/conversa/whatsapp/check-numbers")) {
          const payload = body as { phones: string[]; instance_name?: string };
          checkCalls.push(payload);
          const phone = payload.phones[0];
          if (phone === "5531988880000") {
            return {
              data: {
                instance_name: "principal",
                results: [{ input: phone, phone, is_registered: false, jid: null }],
              },
            } as never;
          }
          return {
            data: {
              instance_name: "principal",
              results: [
                {
                  input: phone,
                  phone,
                  is_registered: true,
                  jid: `${phone}@s.whatsapp.net`,
                },
              ],
            },
          } as never;
        }

        if (url.endsWith("/conversa/groups/create-whatsapp")) {
          const payload = body as Record<string, unknown>;
          createPayloads.push(payload);
          const created = {
            id: "grp-created-1",
            workspace_id: mockWs.id,
            group_jid: "120363999000111@g.us",
            instance_name: "principal",
            subject: String(payload.subject || "Projeto Novo"),
            participant_count: 2,
            is_monitored: true,
            unread_count: 0,
            last_message_preview: "",
            last_message_at: "2026-11-23T12:00:00Z",
            created_at: "2026-11-23T12:00:00Z",
            updated_at: "2026-11-23T12:00:00Z",
          };
          groupsStore.unshift(created);
          return { data: created } as never;
        }

        return { data: {} } as never;
      }
    );

    render(<ConversaGroupsView />);

    const newBtn = await screen.findByTestId("conversa-groups-new-btn");
    expect(newBtn).toHaveTextContent(/^Novo$/);
    expect(newBtn.querySelector("svg")).toBeNull();

    fireEvent.click(newBtn);

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("heading", { name: "Criar Grupo" })).toBeInTheDocument();
    expect(within(dialog).getByLabelText(/Nome do Grupo/i)).toBeInTheDocument();
    expect(within(dialog).getByText("Contato *")).toBeInTheDocument();
    expect(within(dialog).getByTestId("create-group-submit-btn")).toHaveTextContent(
      "Criar Grupo"
    );
    // Apenas 1 instância conectada -> não exibe seletor de instância
    expect(within(dialog).queryByText("Instância WhatsApp")).not.toBeInTheDocument();

    // Tenta clicar em contato sem WhatsApp -> verificação silenciosa bloqueia inclusão
    const invalidCandidate = await within(dialog).findByTestId(
      "group-participant-candidate-5531988880000"
    );
    fireEvent.click(invalidCandidate);

    const pickerError = await within(dialog).findByTestId("group-participant-picker-error");
    expect(pickerError).toHaveTextContent("Carlos Sem Zap não possui WhatsApp ativo");
    expect(within(dialog).queryByTestId("group-participant-selected-chips")).toBeNull();
    expect(within(dialog).getByTestId("create-group-submit-btn")).toBeDisabled();

    // Seleciona Maria (Contato) e Joana (Pessoa) com WhatsApp válido
    fireEvent.click(within(dialog).getByTestId("group-participant-candidate-5531999110001"));
    await waitFor(() => {
      expect(within(dialog).getByTestId("group-participant-selected-chips")).toHaveTextContent(
        "Maria WhatsApp"
      );
    });

    fireEvent.click(within(dialog).getByTestId("group-participant-candidate-5531999110002"));
    await waitFor(() => {
      expect(within(dialog).getByTestId("group-participant-selected-chips")).toHaveTextContent(
        "Joana Pessoa"
      );
    });
    expect(checkCalls).toHaveLength(3);

    fireEvent.change(within(dialog).getByLabelText(/Nome do Grupo/i), {
      target: { value: "Obra Torre Sul" },
    });
    const submitBtn = within(dialog).getByTestId("create-group-submit-btn");
    expect(submitBtn).not.toBeDisabled();
    fireEvent.click(submitBtn);

    await waitFor(() => {
      expect(createPayloads).toHaveLength(1);
    });
    expect(createPayloads[0]).toEqual({
      subject: "Obra Torre Sul",
      instance_name: "principal",
      participants: [
        { phone: "5531999110001", name: "Maria WhatsApp" },
        { phone: "5531999110002", name: "Joana Pessoa" },
      ],
    });
  });

  it("permite adicionar participantes no Drawer ocultando membros já presentes e tratando falha parcial / erro 403", async () => {
    let simulateForbidden = false;

    const currentParticipants = [
      {
        jid: "5531900000001@s.whatsapp.net",
        mention_token: "5531900000001",
        phone: "5531900000001",
        display_name: "Você (Instância)",
        is_admin: true,
        is_super_admin: true,
        is_me: true,
        can_mention: false,
      },
      {
        jid: "5531999110001@s.whatsapp.net",
        mention_token: "5531999110001",
        phone: "5531999110001",
        display_name: "Maria Já Membro",
        is_admin: false,
        is_super_admin: false,
        is_me: false,
        can_mention: true,
      },
    ];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.endsWith("/conversa/groups")) {
        return {
          data: [
            {
              id: "grp-drawer-1",
              workspace_id: mockWs.id,
              group_jid: "120363777111@g.us",
              instance_name: "principal",
              subject: "Diretoria",
              participant_count: currentParticipants.length,
              is_monitored: true,
              unread_count: 0,
              created_at: "2026-11-23T10:00:00Z",
              updated_at: "2026-11-23T11:00:00Z",
            },
          ],
        } as never;
      }
      if (url.endsWith("/whatsapp/instances")) {
        return {
          data: [
            { id: "inst-1", name: "principal", status: "connected", is_active: true },
            { id: "inst-2", name: "comercial", status: "connected", is_active: true },
          ],
        } as never;
      }
      if (url.includes("/conversa/groups/") && url.endsWith("/participants")) {
        return { data: currentParticipants } as never;
      }
      if (url.includes("/conversa/groups/") && url.endsWith("/messages")) {
        return { data: [] } as never;
      }
      if (url.endsWith("/conversa/contacts")) {
        return {
          data: [
            {
              id: "cnt-exist",
              name: "Maria Já Membro",
              name_source: "manual",
              phone: "5531999110001",
              wa_identity: "5531999110001@s.whatsapp.net",
              channel: "whatsapp",
              ficha: {},
            },
            {
              id: "cnt-new",
              name: "Pedro Novo",
              name_source: "manual",
              phone: "31999220003",
              wa_identity: "5531999220003@s.whatsapp.net",
              channel: "whatsapp",
              ficha: {},
            },
          ],
        } as never;
      }
      if (url.endsWith("/pessoas/list")) {
        return { data: [] } as never;
      }
      return { data: [] } as never;
    });

    vi.spyOn(AXIOS_INSTANCE, "post").mockImplementation(async (url: string, body?: unknown) => {
      if (url.endsWith("/conversa/whatsapp/check-numbers")) {
        const payload = body as { phones: string[] };
        const phone = payload.phones[0];
        return {
          data: {
            instance_name: "principal",
            results: [
              { input: phone, phone, is_registered: true, jid: `${phone}@s.whatsapp.net` },
            ],
          },
        } as never;
      }
      if (url.endsWith("/conversa/groups/grp-drawer-1/participants")) {
        if (simulateForbidden) {
          return Promise.reject({
            response: {
              status: 403,
              data: {
                message:
                  "Você precisa ser administrador deste grupo no WhatsApp para adicionar participantes.",
              },
            },
          });
        }
        const addedParticipant = {
          jid: "5531999220003@s.whatsapp.net",
          mention_token: "5531999220003",
          phone: "5531999220003",
          display_name: "Pedro Novo",
          is_admin: false,
          is_super_admin: false,
          is_me: false,
          can_mention: true,
        };
        currentParticipants.push(addedParticipant);
        return {
          data: {
            added_jids: ["5531999220003@s.whatsapp.net"],
            failed: [],
            participants: currentParticipants,
          },
        } as never;
      }
      return { data: {} } as never;
    });

    render(<ConversaGroupsView />);

    // Verifica que com 2 instâncias conectadas, o modal Criar Grupo mostra o seletor de instância
    fireEvent.click(await screen.findByTestId("conversa-groups-new-btn"));
    const modal = await screen.findByRole("dialog");
    expect(within(modal).getByRole("heading", { name: "Criar Grupo" })).toBeInTheDocument();
    expect(within(modal).getByText("Instância WhatsApp")).toBeInTheDocument();
    fireEvent.click(within(modal).getByRole("button", { name: /Cancelar/i }));

    // Abre o Drawer Ficha do Grupo
    const openFichaBtn = await screen.findByRole("button", {
      name: "Alternar painel da Ficha do Grupo",
    });
    fireEvent.click(openFichaBtn);

    const participantsSection = await screen.findByTestId("group-ficha-participants");
    fireEvent.click(within(participantsSection).getByTestId("group-ficha-add-participants-btn"));

    // Maria (já membro) deve estar oculta; apenas Pedro Novo disponível
    await waitFor(() => {
      expect(
        within(participantsSection).getByTestId("group-participant-candidate-5531999220003")
      ).toBeInTheDocument();
    });
    expect(
      within(participantsSection).queryByTestId("group-participant-candidate-5531999110001")
    ).toBeNull();

    // Seleciona Pedro Novo e testa primeiro erro 403 (não-admin)
    fireEvent.click(
      within(participantsSection).getByTestId("group-participant-candidate-5531999220003")
    );
    await waitFor(() => {
      expect(
        within(participantsSection).getByTestId("group-participant-selected-chips")
      ).toHaveTextContent("Pedro Novo");
    });

    simulateForbidden = true;
    fireEvent.click(within(participantsSection).getByTestId("group-ficha-confirm-add-btn"));
    const addErr = await within(participantsSection).findByTestId(
      "group-ficha-add-participants-error"
    );
    expect(addErr).toHaveTextContent("administrador deste grupo");

    // Retenta com permissão -> sucesso atualizando a lista de participantes
    simulateForbidden = false;
    fireEvent.click(within(participantsSection).getByTestId("group-ficha-confirm-add-btn"));
    await waitFor(() => {
      expect(within(participantsSection).getByText("Pedro Novo")).toBeInTheDocument();
    });
  });
});
