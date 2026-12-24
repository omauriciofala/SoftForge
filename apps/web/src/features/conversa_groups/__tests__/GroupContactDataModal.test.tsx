import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ConversaGroupsView } from "@/features/conversa_groups/ConversaGroupsView";
import { mergeGeneratedContactBlock } from "@/features/conversa_groups/components/GroupContactDataModal";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockWs = {
  id: "ws-grp-contact-1",
  name: "Workspace Grupos",
  slug: "ws-grupos",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-12-23T10:00:00Z",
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
        created_at: "2026-12-23T00:00:00Z",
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

const SAMPLE_PERSONS = [
  {
    id: "col-1",
    workspace_id: mockWs.id,
    code: 101,
    name: "ANTÔNIO REIS RIBEIRO DOS SANTOS",
    profile_name: "ANTÔNIO",
    doc_num: "42621429220",
    person_type: "PF",
    status: "active",
    register_date: "2026-12-01",
    pf_rg: "2498332 PC-PA",
    pf_birth_date: null,
    pf_gender: null,
    mother_name: "DJANIRA RIBEIRO DOS SANTOS",
    father_name: null,
    place_of_birth: null,
    education_level: null,
    marital_status: null,
    pj_state_number: null,
    pj_city_number: null,
    pj_foundation_date: null,
    pj_cnae: null,
    ct_main_email: "antonio@exemplo.com",
    ct_website_url: null,
    ct_mobile_phone: "9193423126",
    ct_whatsapp_phone: "9193423126",
    ct_landline_phone: null,
    addr_postcode: null,
    addr_street: null,
    addr_number: null,
    addr_complement: null,
    addr_neighborhood: null,
    addr_city: "BELÉM",
    addr_state: "PA",
    addr_ibge_code: null,
    is_customer: false,
    is_supplier: false,
    is_employee: true,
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
    created_at: "2026-12-01T00:00:00Z",
    updated_at: "2026-12-01T00:00:00Z",
  },
  {
    id: "col-2",
    workspace_id: mockWs.id,
    code: 102,
    name: "JOÃO DA CONCEIÇÃO",
    profile_name: "JOÃO",
    doc_num: "11122233344",
    person_type: "PF",
    status: "active",
    register_date: "2026-12-01",
    pf_rg: "998877 SSP-MA",
    pf_birth_date: null,
    pf_gender: null,
    mother_name: "MARIA DA CONCEIÇÃO",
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
    ct_mobile_phone: "99988887777",
    ct_whatsapp_phone: null,
    ct_landline_phone: null,
    addr_postcode: null,
    addr_street: null,
    addr_number: null,
    addr_complement: null,
    addr_neighborhood: null,
    addr_city: "AÇAILÂNDIA",
    addr_state: "MA",
    addr_ibge_code: null,
    is_customer: false,
    is_supplier: false,
    is_employee: true,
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
    created_at: "2026-12-01T00:00:00Z",
    updated_at: "2026-12-01T00:00:00Z",
  },
  {
    id: "out-3",
    workspace_id: mockWs.id,
    code: 103,
    name: "CARLOS TERCEIRIZADO",
    profile_name: "CARLOS",
    doc_num: "55566677788",
    person_type: "PF",
    status: "active",
    register_date: "2026-12-01",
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
    ct_mobile_phone: "11977776666",
    ct_whatsapp_phone: null,
    ct_landline_phone: null,
    addr_postcode: null,
    addr_street: null,
    addr_number: null,
    addr_complement: null,
    addr_neighborhood: null,
    addr_city: "SÃO PAULO",
    addr_state: "SP",
    addr_ibge_code: null,
    is_customer: false,
    is_supplier: false,
    is_employee: false,
    is_outsourced: true,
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
    created_at: "2026-12-01T00:00:00Z",
    updated_at: "2026-12-01T00:00:00Z",
  },
];

function setupGroupsMocks(groupOverride: Record<string, unknown> = {}) {
  const groupItem = {
    id: "grp-1",
    workspace_id: mockWs.id,
    group_jid: "120363420947227490@g.us",
    instance_name: "M&M Representações",
    subject: "OBRA NORTE - OPERAÇÃO",
    slug: "obra-norte-operacao",
    participant_count: 15,
    is_monitored: true,
    is_announce: false,
    me_is_admin: true,
    is_participant: true,
    can_send_messages: true,
    unread_count: 0,
    last_message_preview: "Bom dia equipe",
    last_message_at: "2026-12-23T09:00:00Z",
    created_at: "2026-12-23T08:00:00Z",
    updated_at: "2026-12-23T09:00:00Z",
    ...groupOverride,
  };

  vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
    if (url.endsWith("/conversa/groups")) {
      return { data: [groupItem] } as never;
    }
    if (url.includes(`/conversa/groups/${groupItem.id}/messages`)) {
      return { data: [] } as never;
    }
    if (url.includes(`/conversa/groups/${groupItem.id}/participants`)) {
      return { data: [] } as never;
    }
    if (url.includes("/pessoas/list")) {
      return { data: SAMPLE_PERSONS } as never;
    }
    if (url.endsWith("/whatsapp/instances")) {
      return {
        data: [{ id: "inst-1", name: "M&M Representações", status: "connected", is_active: true }],
      } as never;
    }
    if (url.includes("/conversa/favorites")) {
      return { data: [] } as never;
    }
    return { data: [] } as never;
  });

  return groupItem;
}

describe("HHG-WF6 — Menu + extensível nos Grupos e Modal Dados de Contato", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    Element.prototype.scrollIntoView = vi.fn();
  });

  afterEach(() => {
    cleanup();
  });

  it("preserva texto livre antes/depois e detecta edição manual interna no helper mergeGeneratedContactBlock", () => {
    const gen1 = "*DADOS DO COLABORADOR:*\nNOME: A";
    const gen2 = "*DADOS DO COLABORADOR:*\nNOME: A\n\n*DADOS DO COLABORADOR:*\nNOME: B";

    // Texto livre antes e depois preservado ao atualizar seleção
    const withSurrounding = `Seguem os dados para liberação:\n\n${gen1}\n\nObrigado!`;
    const merged = mergeGeneratedContactBlock(withSurrounding, gen1, gen2);
    expect(merged.conflict).toBe(false);
    expect(merged.text).toBe(`Seguem os dados para liberação:\n\n${gen2}\n\nObrigado!`);

    // Edição manual dentro do bloco gerado dispara conflito sem sobrescrever
    const editedInside = `Seguem:\n\n*DADOS DO COLABORADOR:*\nNOME: A EDITADO`;
    const conflictRes = mergeGeneratedContactBlock(editedInside, gen1, gen2);
    expect(conflictRes.conflict).toBe(true);
    expect(conflictRes.text).toBe(editedInside);
  });

  it("exibe botão + à esquerda de Encerrar (e no menu mobile), oculta sem permissão de envio e exibe em Pastas Favoritas", async () => {
    const user = userEvent.setup();
    setupGroupsMocks();

    render(<ConversaGroupsView />);
    const plusBtn = await screen.findByTestId("group-quick-actions-plus-btn");
    const closeBtn = screen.getByRole("button", { name: /Encerrar/i });

    // Botão + aparece imediatamente à esquerda de Encerrar no DOM
    expect(
      plusBtn.compareDocumentPosition(closeBtn) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();

    // Menu mobile [⋮] contém Dados de Contato
    const mobileMenuContainer = screen.getByTestId("groups-mobile-header-menu");
    await user.click(within(mobileMenuContainer).getByRole("button", { name: "Ações do grupo" }));
    expect(await screen.findByText("Dados de Contato")).toBeInTheDocument();
    await user.keyboard("{Escape}");

    // Sem permissão de envio -> botão + oculto e ausente no menu mobile
    cleanup();
    setupGroupsMocks({
      is_announce: true,
      me_is_admin: false,
      can_send_messages: false,
      send_restriction_reason: "admins_only",
    });
    render(<ConversaGroupsView />);
    await screen.findByTestId("group-send-restricted-banner");
    expect(screen.queryByTestId("group-quick-actions-plus-btn")).toBeNull();

    // Pasta favorita (sem botão Encerrar) -> botão + permanece à esquerda de Ficha
    cleanup();
    setupGroupsMocks({ favorite_folder_id: "fav-folder-1" });
    render(<ConversaGroupsView />);
    const favPlusBtn = await screen.findByTestId("group-quick-actions-plus-btn");
    const fichaBtn = screen.getByRole("button", { name: "Alternar painel da Ficha do Grupo" });
    expect(screen.queryByRole("button", { name: /Encerrar/i })).toBeNull();
    expect(
      favPlusBtn.compareDocumentPosition(fichaBtn) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();
  });

  it("permite busca sem acento, filtro de terceirizados, seleção ordenada Simples/Expandido, edição no blob e envio no grupo ou rascunho", async () => {
    const user = userEvent.setup();
    setupGroupsMocks();
    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({ data: { id: "m-new" } } as never);

    render(<ConversaGroupsView />);

    // Abrir menu + -> Dados de Contato
    await user.click(await screen.findByTestId("group-quick-actions-plus-btn"));
    await user.click(await screen.findByText("Dados de Contato"));

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("ANTÔNIO REIS RIBEIRO DOS SANTOS")).toBeInTheDocument();
    expect(within(dialog).getByText("JOÃO DA CONCEIÇÃO")).toBeInTheDocument();
    // Terceirizado oculto por padrão
    expect(within(dialog).queryByText("CARLOS TERCEIRIZADO")).toBeNull();

    // Ativar Incluir terceirizados -> aparece
    await user.click(within(dialog).getByLabelText("Incluir terceirizados"));
    expect(within(dialog).getByText("CARLOS TERCEIRIZADO")).toBeInTheDocument();

    // Busca sem acento/cedilha encontra JOÃO DA CONCEIÇÃO
    const searchInput = within(dialog).getByLabelText(
      "Buscar colaborador por nome, CPF ou telefone"
    );
    await user.type(searchInput, "joao conceicao");
    expect(within(dialog).getByText("JOÃO DA CONCEIÇÃO")).toBeInTheDocument();
    expect(within(dialog).queryByText("ANTÔNIO REIS RIBEIRO DOS SANTOS")).toBeNull();

    // Marcar JOÃO primeiro, limpar busca e marcar ANTÔNIO segundo (ordem preservada: JOÃO -> ANTÔNIO)
    await user.click(within(dialog).getByText("JOÃO DA CONCEIÇÃO"));
    await user.clear(searchInput);
    await user.click(within(dialog).getByText("ANTÔNIO REIS RIBEIRO DOS SANTOS"));

    const textarea = within(dialog).getByTestId("contact-data-blob-textarea") as HTMLTextAreaElement;
    // Padrão é Simples (sem RG e MÃE) na ordem selecionada
    expect(textarea.value).toBe(
      [
        "*DADOS DO COLABORADOR:*",
        "NOME: JOÃO DA CONCEIÇÃO",
        "TEL.: (99) 98888-7777",
        "CPF: 111.222.333-44",
        "",
        "*DADOS DO COLABORADOR:*",
        "NOME: ANTÔNIO REIS RIBEIRO DOS SANTOS",
        "TEL.: (91) 9342-3126",
        "CPF: 426.214.292-20",
      ].join("\n")
    );

    // Acrescenta texto livre antes e depois e alterna para Expandido -> preserva textos externos
    const withNotes = `Favor liberar entrada:\n\n${textarea.value}\n\nObrigado!`;
    fireEvent.change(textarea, { target: { value: withNotes } });
    await user.click(within(dialog).getByRole("button", { name: "Expandido" }));

    expect(textarea.value).toContain("Favor liberar entrada:");
    expect(textarea.value).toContain("RG: 2498332 PC-PA");
    expect(textarea.value).toContain("MÃE: DJANIRA RIBEIRO DOS SANTOS");
    expect(textarea.value).toContain("Obrigado!");

    // Edita manualmente dentro do bloco -> exibe aviso com "Atualizar dados" sem sobrescrever
    fireEvent.change(textarea, { target: { value: "Texto alterado manualmente no miolo" } });
    await user.click(within(dialog).getByRole("button", { name: "Simples" }));
    expect(within(dialog).getByTestId("contact-data-sync-conflict")).toBeInTheDocument();
    expect(textarea.value).toBe("Texto alterado manualmente no miolo");

    // Clicar em "Atualizar dados" reaplica a seleção atual
    await user.click(within(dialog).getByRole("button", { name: "Atualizar dados" }));
    expect(within(dialog).queryByTestId("contact-data-sync-conflict")).toBeNull();
    expect(textarea.value).toContain("NOME: JOÃO DA CONCEIÇÃO");
    expect(textarea.value).not.toContain("RG:");

    // Enviar diretamente no grupo dispara POST com payload esperado
    await user.click(within(dialog).getByTestId("contact-data-send-group-btn"));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${mockWs.id}/conversa/groups/grp-1/messages`,
        expect.objectContaining({
          body: expect.stringContaining("*DADOS DO COLABORADOR:*\nNOME: JOÃO DA CONCEIÇÃO"),
          message_type: "text",
        })
      );
    });

    // Reabrir modal e testar "Inserir no rascunho"
    await user.click(screen.getByTestId("group-quick-actions-plus-btn"));
    await user.click(await screen.findByText("Dados de Contato"));
    const dialog2 = await screen.findByRole("dialog");
    await user.click(within(dialog2).getByText("ANTÔNIO REIS RIBEIRO DOS SANTOS"));
    await user.click(within(dialog2).getByTestId("contact-data-insert-draft-btn"));

    await waitFor(() => {
      const composerInput = document.querySelector("textarea") as HTMLTextAreaElement | null;
      expect(composerInput?.value).toContain("NOME: ANTÔNIO REIS RIBEIRO DOS SANTOS");
    });
  });
});
