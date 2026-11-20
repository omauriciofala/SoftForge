import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ConversaGroupsView } from "@/features/conversa_groups/ConversaGroupsView";
import { ConversaInboxView } from "@/features/conversa_inbox/ConversaInboxView";
import { PessoasTodasView } from "@/features/pessoas_todas/PessoasTodasView";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockWs = {
  id: "ws-ficha-person-1",
  name: "Workspace Ficha Pessoa",
  slug: "ws-ficha-person",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-11-01T00:00:00Z",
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

vi.mock("@/features/auth/AuthContext", async (importOriginal) => {
  const mod = (await importOriginal()) as Record<string, unknown>;
  const authMock = {
    user: {
      id: "u-1",
      email: "mauricio@redepronta.com",
      full_name: "Maurício Operador",
    },
  };
  return {
    ...mod,
    useAuth: () => authMock,
    useOptionalAuth: () => authMock,
  };
});

describe("Tarefas #184 & #185 — Acesso Direto à Pessoa na Ficha em Tela Cheia Fixa + Botão '+' no Composer", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockNavigate.mockReset();
  });

  it("abre Editar Pessoa em Tela Cheia fixa (sem botão Restaurar janela) ao clicar no nome da Pessoa na Ficha de /crm/inbox e atualiza Ficha + Header após salvar", async () => {
    const user = userEvent.setup();

    let personState = {
      id: "person-linked-1",
      workspace_id: mockWs.id,
      code: 42,
      name: "CONSTRUTORA NORTE LTDA",
      profile_name: "João Compras",
      doc_num: "12345678000199",
      person_type: "PJ" as const,
      status: "active" as const,
      register_date: "2026-11-01",
      pf_rg: null,
      pf_birth_date: null,
      pf_gender: null,
      mother_name: null,
      father_name: null,
      place_of_birth: null,
      education_level: null,
      marital_status: null,
      pj_state_number: null,
      pj_city_number: null,
      pj_foundation_date: null,
      pj_cnae: null,
      ct_main_email: "compras@norte.com.br",
      ct_website_url: null,
      ct_mobile_phone: "31999887766",
      ct_whatsapp_phone: "31999887766",
      ct_landline_phone: null,
      addr_postcode: null,
      addr_street: null,
      addr_number: null,
      addr_complement: null,
      addr_neighborhood: null,
      addr_city: "Belo Horizonte",
      addr_state: "MG",
      addr_ibge_code: null,
      is_customer: true,
      is_supplier: false,
      is_employee: false,
      is_outsourced: false,
      is_seller: false,
      is_driver: false,
      is_carrier: false,
      is_requester: false,
      is_user: false,
      is_contact: true,
      notes: null,
      financas_party_id: null,
      whatsapp_contact_id: "ct-linked-1",
      whatsapp_contact_name: "João Compras",
      financial_entries_count: 0,
      documents_count: 0,
      groups: [],
      group_ids: [],
      is_trashed: false,
      deleted_at: null,
      deleted_by_name: null,
      created_at: "2026-11-01T00:00:00Z",
      updated_at: "2026-11-01T00:00:00Z",
    };

    let contactState = {
      id: "ct-linked-1",
      name: personState.profile_name,
      name_source: "manual",
      phone: "5531999887766",
      wa_identity: "5531999887766@s.whatsapp.net",
      channel: "whatsapp",
      person_id: personState.id,
      person_name: personState.name,
      ficha: {},
    };

    const getSpy = vi
      .spyOn(AXIOS_INSTANCE, "get")
      .mockImplementation(async (url: string) => {
        if (url.includes("/conversa/threads") && !url.includes("/messages")) {
          return {
            data: [
              {
                id: "th-ficha-1",
                code: "CNV-FP01",
                workspace_id: mockWs.id,
                contact_id: contactState.id,
                contact_name: contactState.name,
                contact_wa_identity: contactState.wa_identity,
                contact_phone: contactState.phone,
                contact_person_id: contactState.person_id,
                contact_person_name: contactState.person_name,
                channel: "whatsapp",
                status: "open",
                unread_count: 0,
                is_test: false,
                ai_paused: false,
                window_open: true,
                started_at: "2026-11-20T10:00:00Z",
                closed_at: null,
              },
            ],
          };
        }
        if (url.includes("/conversa/threads/th-ficha-1/messages")) {
          return { data: [] };
        }
        if (url.includes("/conversa/contacts/ct-linked-1")) {
          return { data: contactState };
        }
        if (url.includes(`/pessoas/items/${personState.id}`)) {
          return { data: personState };
        }
        if (url.includes("/pessoas/groups")) {
          return { data: [] };
        }
        if (url.includes("/storage/persons/")) {
          return { data: [] };
        }
        return { data: [] };
      });

    const putSpy = vi
      .spyOn(AXIOS_INSTANCE, "put")
      .mockImplementation(async (url: string, body: any) => {
        if (url.includes(`/pessoas/items/${personState.id}`)) {
          personState = {
            ...personState,
            name: body.name,
            profile_name: body.profile_name,
          };
          contactState = {
            ...contactState,
            name: body.profile_name || body.name,
            person_name: body.name,
          };
          return { data: personState };
        }
        return { data: {} };
      });

    render(<ConversaInboxView />);

    await user.click(
      await screen.findByRole("button", { name: /Abrir Ficha de João Compras/i })
    );

    const fichaPersonBtn = await screen.findByTestId("inbox-ficha-person-name");
    expect(fichaPersonBtn.tagName).toBe("BUTTON");
    expect(fichaPersonBtn.textContent).toBe("CONSTRUTORA NORTE LTDA");
    expect(fichaPersonBtn.querySelector("svg")).toBeTruthy();

    await user.click(fichaPersonBtn);

    await waitFor(() => {
      expect(getSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${mockWs.id}/pessoas/items/${personState.id}`
      );
    });

    const dialog = await screen.findByRole("dialog");
    expect(
      within(dialog).getByText("Editar Pessoa — CONSTRUTORA NORTE LTDA")
    ).toBeTruthy();

    // Garante Tela Cheia fixa (w-screen h-screen) e ausência do botão "Restaurar janela"
    expect(dialog.querySelector(".w-screen.h-screen")).toBeTruthy();
    expect(
      within(dialog).queryByRole("button", { name: /Restaurar janela/i })
    ).toBeNull();
    expect(
      within(dialog).queryByRole("button", { name: /Expandir para Tela Cheia/i })
    ).toBeNull();

    const nameInput = within(dialog).getByPlaceholderText(
      "Nome civil completo ou razão social da empresa"
    ) as HTMLInputElement;
    const profileInput = within(dialog).getByPlaceholderText(
      "Nome usual, comercial ou apelido"
    ) as HTMLInputElement;

    await user.clear(nameInput);
    await user.type(nameInput, "CONSTRUTORA NORTE S.A.");
    await user.clear(profileInput);
    await user.type(profileInput, "João Diretoria");

    await user.click(within(dialog).getByRole("button", { name: /^Salvar$/i }));

    await waitFor(() => {
      expect(putSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${mockWs.id}/pessoas/items/${personState.id}`,
        expect.objectContaining({
          name: "CONSTRUTORA NORTE S.A.",
          profile_name: "João Diretoria",
        })
      );
    });

    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });

    expect((await screen.findByTestId("inbox-ficha-person-name")).textContent).toBe(
      "CONSTRUTORA NORTE S.A."
    );
    expect((await screen.findByTestId("inbox-header-person-name")).textContent).toBe(
      "CONSTRUTORA NORTE S.A."
    );
  });

  it("abre tanto Novo Cadastro de Pessoa quanto Editar Cadastro em Tela Cheia fixa em /pes/todas", async () => {
    const user = userEvent.setup();

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/pessoas/bootstrap")) {
        return {
          data: {
            kpis: {
              total_active: 1,
              total_trashed: 0,
              pf_count: 1,
              pj_count: 0,
              nd_count: 0,
              customers_count: 1,
              suppliers_count: 0,
              employees_count: 0,
              contacts_count: 0,
              users_count: 0,
              groups_count: 0,
              whatsapp_linked_count: 0,
              financas_linked_count: 0,
            },
            persons: [
              {
                id: "person-dir-1",
                workspace_id: mockWs.id,
                code: 7,
                name: "MARIA SILVA",
                profile_name: "Maria",
                doc_num: "12345678901",
                person_type: "PF",
                status: "active",
                register_date: "2026-11-01",
                pf_rg: null,
                pf_birth_date: null,
                pf_gender: null,
                mother_name: null,
                father_name: null,
                place_of_birth: null,
                education_level: null,
                marital_status: null,
                pj_state_number: null,
                pj_city_number: null,
                pj_foundation_date: null,
                pj_cnae: null,
                ct_main_email: null,
                ct_website_url: null,
                ct_mobile_phone: null,
                ct_whatsapp_phone: null,
                ct_landline_phone: null,
                addr_postcode: null,
                addr_street: null,
                addr_number: null,
                addr_complement: null,
                addr_neighborhood: null,
                addr_city: null,
                addr_state: null,
                addr_ibge_code: null,
                is_customer: true,
                is_supplier: false,
                is_employee: false,
                is_outsourced: false,
                is_seller: false,
                is_driver: false,
                is_carrier: false,
                is_requester: false,
                is_user: false,
                is_contact: false,
                notes: null,
                financas_party_id: null,
                whatsapp_contact_id: null,
                whatsapp_contact_name: null,
                financial_entries_count: 0,
                documents_count: 0,
                groups: [],
                group_ids: [],
                is_trashed: false,
                deleted_at: null,
                deleted_by_name: null,
                created_at: "2026-11-01T00:00:00Z",
                updated_at: "2026-11-01T00:00:00Z",
              },
            ],
            groups: [],
            education_levels: [],
            marital_statuses: [],
          },
        };
      }
      return { data: [] };
    });

    render(<PessoasTodasView />);

    await screen.findByText("MARIA SILVA");

    // 1. Nova Pessoa -> Tela Cheia fixa sem botão de restaurar
    await user.click(screen.getByRole("button", { name: /Nova Pessoa/i }));
    let dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Novo Cadastro de Pessoa (PF / PJ)")).toBeTruthy();
    expect(dialog.querySelector(".w-screen.h-screen")).toBeTruthy();
    expect(within(dialog).queryByRole("button", { name: /Restaurar janela/i })).toBeNull();
    await user.click(within(dialog).getByRole("button", { name: "Cancelar" }));

    // 2. Editar Cadastro -> Tela Cheia fixa sem botão de restaurar
    await user.click(screen.getByRole("button", { name: /Ações de MARIA SILVA/i }));
    await user.click(await screen.findByText("Editar Cadastro"));
    dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Editar Pessoa — MARIA SILVA")).toBeTruthy();
    expect(dialog.querySelector(".w-screen.h-screen")).toBeTruthy();
    expect(within(dialog).queryByRole("button", { name: /Restaurar janela/i })).toBeNull();
  });

  it("mantém apenas '+' e Microfone à esquerda no composer de /crm/inbox e /crm/grupos, abrindo barra horizontal flutuante acima", async () => {
    const user = userEvent.setup();

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/threads") && !url.includes("/messages")) {
        return {
          data: [
            {
              id: "th-plus-1",
              code: "CNV-PL01",
              workspace_id: mockWs.id,
              contact_id: "ct-plus-1",
              contact_name: "Ana Teste",
              contact_wa_identity: "5531911112222@s.whatsapp.net",
              contact_phone: "5531911112222",
              channel: "whatsapp",
              status: "open",
              unread_count: 0,
              is_test: false,
              ai_paused: false,
              window_open: true,
              started_at: "2026-11-20T10:00:00Z",
              closed_at: null,
            },
          ],
        };
      }
      if (url.includes("/conversa/groups") && !url.includes("/messages")) {
        return {
          data: [
            {
              id: "grp-plus-1",
              workspace_id: mockWs.id,
              group_jid: "120363999@g.us",
              instance_name: "Instância Principal",
              subject: "Grupo Obra Sul",
              participant_count: 8,
              is_monitored: true,
              unread_count: 0,
              last_message_at: "2026-11-20T10:00:00Z",
              last_message_preview: "Bom dia",
            },
          ],
        };
      }
      return { data: [] };
    });

    const { unmount } = render(<ConversaInboxView />);

    await screen.findByRole("textbox", { name: "Mensagem" });
    expect(screen.queryByRole("button", { name: "Anexar arquivo" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Escolher de Arquivos" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Compartilhar contato" })).toBeNull();
    expect(screen.getByRole("button", { name: "Gravar nota de voz" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Enviar" })).toBeTruthy();

    await user.click(screen.getByTestId("composer-more-options-btn"));
    const inboxBar = await screen.findByTestId("composer-more-options-bar");
    expect(within(inboxBar).getByText("Anexar")).toBeTruthy();
    expect(within(inboxBar).getByText("Arquivos")).toBeTruthy();
    expect(within(inboxBar).getByText("Contato")).toBeTruthy();

    // Clicar fora fecha a barra flutuante
    await user.click(screen.getByRole("textbox", { name: "Mensagem" }));
    await waitFor(() => {
      expect(screen.queryByTestId("composer-more-options-bar")).toBeNull();
    });

    // Reabre e aciona Contato -> fecha a barra e abre o modal de carimbo
    await user.click(screen.getByTestId("composer-more-options-btn"));
    await user.click(await screen.findByTestId("composer-share-contact-btn"));
    await waitFor(() => {
      expect(screen.queryByTestId("composer-more-options-bar")).toBeNull();
    });
    expect(await screen.findByRole("dialog")).toBeTruthy();
    unmount();

    // Mesma barra enxuta e flutuante em /crm/grupos
    render(<ConversaGroupsView />);
    await screen.findByRole("textbox", { name: "Mensagem" });
    expect(screen.queryByRole("button", { name: "Anexar arquivo" })).toBeNull();
    expect(screen.getByRole("button", { name: "Gravar nota de voz" })).toBeTruthy();

    await user.click(screen.getByTestId("composer-more-options-btn"));
    const groupBar = await screen.findByTestId("composer-more-options-bar");
    expect(within(groupBar).getByText("Anexar")).toBeTruthy();
    expect(within(groupBar).getByText("Arquivos")).toBeTruthy();
    expect(within(groupBar).getByText("Contato")).toBeTruthy();

    await user.keyboard("{Escape}");
    await waitFor(() => {
      expect(screen.queryByTestId("composer-more-options-bar")).toBeNull();
    });
  });
});
