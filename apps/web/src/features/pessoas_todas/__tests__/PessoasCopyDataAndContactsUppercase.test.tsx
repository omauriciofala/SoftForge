import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { PessoasDirectoryEngine } from "../PessoasDirectoryEngine";
import { PersonFormModal } from "../components/PersonFormModal";
import {
  formatCollaboratorsContactBlocks,
  formatPersonCredentialsCopyText,
  type PessoasBootstrapResponse,
  type PessoasPerson,
} from "../pessoasApi";

const mockWs = {
  id: "ws-pes-copy-1",
  name: "Workspace Pessoas",
  slug: "ws-pessoas",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-11-01T00:00:00Z",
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
    pathname: "/pes/colab",
    search: "",
    segments: ["pes", "colab"],
    navigate: vi.fn(),
  }),
}));

function makePerson(overrides: Partial<PessoasPerson> = {}): PessoasPerson {
  return {
    id: "pes-1",
    workspace_id: mockWs.id,
    code: 101,
    name: "João da Silva",
    profile_name: "João Silva",
    doc_num: "12345678900",
    person_type: "PF",
    status: "active",
    register_date: "2026-11-01",
    pf_rg: "12.345.678-9",
    pf_birth_date: null,
    pf_gender: null,
    mother_name: "Maria de Lourdes",
    father_name: null,
    place_of_birth: null,
    education_level: null,
    marital_status: null,
    pj_state_number: null,
    pj_city_number: null,
    pj_foundation_date: null,
    pj_cnae: null,
    ct_main_email: "joao@exemplo.com",
    ct_website_url: null,
    ct_mobile_phone: "11988887777",
    ct_whatsapp_phone: "11999998888",
    ct_landline_phone: "1133334444",
    addr_postcode: null,
    addr_street: null,
    addr_number: null,
    addr_complement: null,
    addr_neighborhood: null,
    addr_city: "São Paulo",
    addr_state: "SP",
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
    is_contact: true,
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
    ...overrides,
  };
}

function buildBootstrap(persons: PessoasPerson[]): PessoasBootstrapResponse {
  return {
    kpis: {
      total_active: persons.length,
      total_trashed: 0,
      pf_count: persons.length,
      pj_count: 0,
      nd_count: 0,
      customers_count: persons.filter((p) => p.is_customer).length,
      suppliers_count: 0,
      employees_count: persons.filter((p) => p.is_employee).length,
      users_count: 0,
      contacts_count: persons.filter((p) => p.is_contact).length,
      groups_count: 0,
      whatsapp_linked_count: 0,
      financas_linked_count: 0,
    },
    persons,
    groups: [],
    education_levels: [],
    marital_statuses: [],
  };
}

describe("Q5C-4A3 — Copiar Dados de Credenciais e Contatos em MAIÚSCULAS", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("formata bloco de colaborador e contato mantendo rótulos vazios sem travessão", () => {
    const fullEmployee = makePerson();
    expect(formatPersonCredentialsCopyText(fullEmployee, "employee")).toBe(
      [
        "*DADOS DO COLABORADOR:*",
        "NOME: JOÃO DA SILVA",
        "TEL.: (11) 99999-8888",
        "CPF: 123.456.789-00",
        "RG: 12.345.678-9",
        "MÃE: MARIA DE LOURDES",
      ].join("\n")
    );

    const partialContact = makePerson({
      name: "ana beatriz",
      ct_whatsapp_phone: null,
      ct_mobile_phone: null,
      ct_landline_phone: "1132109876",
      doc_num: null,
      pf_rg: "",
      mother_name: null,
    });
    expect(formatPersonCredentialsCopyText(partialContact, "contact")).toBe(
      [
        "*DADOS DO CONTATO:*",
        "NOME: ANA BEATRIZ",
        "TEL.: (11) 3210-9876",
        "CPF:",
        "RG:",
        "MÃE:",
      ].join("\n")
    );
  });

  it("suporta modo simples vs expandido e concatena múltiplos colaboradores na ordem recebida", () => {
    const colabA = makePerson({
      id: "c-a",
      name: "antonio reis ribeiro dos santos",
      ct_whatsapp_phone: "9193423126",
      doc_num: "42621429220",
      pf_rg: "2498332 pc-pa",
      mother_name: "djanira ribeiro dos santos",
    });
    const colabB = makePerson({
      id: "c-b",
      name: "maria conceição",
      ct_whatsapp_phone: null,
      ct_mobile_phone: "99988887777",
      doc_num: null,
      pf_rg: null,
      mother_name: null,
    });

    expect(formatPersonCredentialsCopyText(colabA, "employee", "simple")).toBe(
      [
        "*DADOS DO COLABORADOR:*",
        "NOME: ANTONIO REIS RIBEIRO DOS SANTOS",
        "TEL.: (91) 9342-3126",
        "CPF: 426.214.292-20",
      ].join("\n")
    );

    expect(formatPersonCredentialsCopyText(colabA, "employee", "expanded")).toBe(
      [
        "*DADOS DO COLABORADOR:*",
        "NOME: ANTONIO REIS RIBEIRO DOS SANTOS",
        "TEL.: (91) 9342-3126",
        "CPF: 426.214.292-20",
        "RG: 2498332 PC-PA",
        "MÃE: DJANIRA RIBEIRO DOS SANTOS",
      ].join("\n")
    );

    expect(formatCollaboratorsContactBlocks([colabB, colabA], "simple")).toBe(
      [
        "*DADOS DO COLABORADOR:*",
        "NOME: MARIA CONCEIÇÃO",
        "TEL.: (99) 98888-7777",
        "CPF:",
        "",
        "*DADOS DO COLABORADOR:*",
        "NOME: ANTONIO REIS RIBEIRO DOS SANTOS",
        "TEL.: (91) 9342-3126",
        "CPF: 426.214.292-20",
      ].join("\n")
    );
  });

  it("abre a janela de dados de acesso em 'Copiar Dados' de Colaboradores, com Curto marcado e Completo como opção", async () => {
    const user = userEvent.setup();
    const writeTextMock = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: writeTextMock },
      configurable: true,
    });

    const emp = makePerson();
    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({
      data: buildBootstrap([emp]),
    } as never);

    render(<PessoasDirectoryEngine presetRole="employee" />);
    await screen.findByText("JOÃO DA SILVA");

    const actionTrigger = screen.getByTitle("Ações de JOÃO DA SILVA");
    await user.click(actionTrigger);

    const copyItem = await screen.findByText("Copiar Dados");
    await user.click(copyItem);

    const dialog = await screen.findByRole("dialog");
    expect(writeTextMock).not.toHaveBeenCalled();
    expect(within(dialog).getByRole("radio", { name: "Curto" })).toBeChecked();
    expect(within(dialog).getByRole("link", { name: "WhatsApp" })).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Copiar" }));
    expect(writeTextMock).toHaveBeenLastCalledWith(
      [
        "*DADOS DO COLABORADOR:*",
        "NOME: JOÃO DA SILVA",
        "TEL.: (11) 99999-8888",
        "CPF: 123.456.789-00",
      ].join("\n")
    );

    await user.click(within(dialog).getByRole("radio", { name: "Completo" }));
    await user.click(within(dialog).getByRole("button", { name: "Copiar" }));

    await waitFor(() => {
      expect(writeTextMock).toHaveBeenLastCalledWith(
        [
          "*DADOS DO COLABORADOR:*",
          "NOME: JOÃO DA SILVA",
          "TEL.: (11) 99999-8888",
          "CPF: 123.456.789-00",
          "RG: 12.345.678-9",
          "MÃE: MARIA DE LOURDES",
        ].join("\n")
      );
    });
  });

  it("não exibe 'Copiar Dados' em Clientes", async () => {
    const user = userEvent.setup();
    const cust = makePerson({
      id: "pes-cust",
      name: "Cliente Padrão",
      is_customer: true,
      is_employee: false,
      is_contact: false,
    });
    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({
      data: buildBootstrap([cust]),
    } as never);

    render(<PessoasDirectoryEngine presetRole="customer" />);
    await screen.findByText("CLIENTE PADRÃO");

    await user.click(screen.getByTitle("Ações de CLIENTE PADRÃO"));
    expect(await screen.findByText("Editar Cadastro")).toBeInTheDocument();
    expect(screen.queryByText("Copiar Dados")).not.toBeInTheDocument();
  });

  it("exibe nomes e profile_name em MAIÚSCULAS em Contatos e copia com cabeçalho de contato", async () => {
    const user = userEvent.setup();
    const writeTextMock = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: writeTextMock },
      configurable: true,
    });

    const contact = makePerson({
      id: "pes-cont",
      name: "carlos eduardo",
      profile_name: "carlinhos",
      is_employee: false,
      is_contact: true,
    });
    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({
      data: buildBootstrap([contact]),
    } as never);

    render(<PessoasDirectoryEngine presetRole="contact" />);
    expect(await screen.findByText("CARLOS EDUARDO")).toBeInTheDocument();
    expect(screen.getByText("CARLINHOS")).toBeInTheDocument();

    await user.click(screen.getByTitle("Ações de CARLOS EDUARDO"));
    await user.click(await screen.findByText("Copiar Dados"));

    await waitFor(() => {
      expect(writeTextMock).toHaveBeenCalledWith(
        expect.stringContaining("*DADOS DO CONTATO:*\nNOME: CARLOS EDUARDO")
      );
    });
  });

  it("exibe botão Copiar Dados no rodapé do PersonFormModal em edição e normaliza Contato em MAIÚSCULAS ao salvar", async () => {
    const user = userEvent.setup();
    const writeTextMock = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: writeTextMock },
      configurable: true,
    });

    const contact = makePerson({
      id: "pes-cont-edit",
      name: "José Pereira",
      profile_name: "Zé",
      is_employee: false,
      is_contact: true,
    });

    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({ data: [] } as never);
    const putSpy = vi.spyOn(AXIOS_INSTANCE, "put").mockResolvedValue({
      data: { ...contact, name: "JOSÉ PEREIRA", profile_name: "ZÉ" },
    } as never);

    render(
      <PersonFormModal
        open
        workspaceId={mockWs.id}
        person={contact}
        presetRole="contact"
        onClose={vi.fn()}
      />
    );

    const copyBtn = await screen.findByRole("button", { name: /Copiar Dados/i });
    await user.click(copyBtn);

    await waitFor(() => {
      expect(writeTextMock).toHaveBeenCalledWith(
        expect.stringContaining("*DADOS DO CONTATO:*\nNOME: JOSÉ PEREIRA")
      );
    });

    await user.click(screen.getByRole("button", { name: /Salvar/i }));

    await waitFor(() => {
      expect(putSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${mockWs.id}/pessoas/items/pes-cont-edit`,
        expect.objectContaining({
          name: "JOSÉ PEREIRA",
          profile_name: "ZÉ",
        })
      );
    });
  });

  it("oferece as mesmas opções na ficha do colaborador, sem fechar a ficha com Esc", async () => {
    const user = userEvent.setup();
    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({ data: [] } as never);
    const onClose = vi.fn();
    render(
      <PersonFormModal
        open
        workspaceId={mockWs.id}
        person={makePerson()}
        presetRole="employee"
        onClose={onClose}
      />
    );

    await user.click(await screen.findByRole("button", { name: /Copiar Dados/i }));
    expect(screen.getByRole("radio", { name: "Curto" })).toBeChecked();
    expect(screen.getByRole("link", { name: "WhatsApp" })).toBeInTheDocument();

    await user.keyboard("{Escape}");
    expect(screen.queryByRole("radio", { name: "Curto" })).toBeNull();
    expect(onClose).not.toHaveBeenCalled();
  });

  it("exibe CAIXA ALTA na digitação e normaliza nome, apelido, mãe e pai em qualquer papel ao salvar", async () => {
    const user = userEvent.setup();
    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({ data: [] } as never);
    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({
      data: makePerson({
        id: "pes-cust-new",
        name: "JOÃO DA CONCEIÇÃO",
        profile_name: "JOÃOZINHO",
        mother_name: "MARIA DE NAZARÉ",
        father_name: "JOSÉ ANTÔNIO",
        is_employee: false,
        is_contact: false,
        is_customer: true,
      }),
    } as never);

    render(
      <PersonFormModal
        open
        workspaceId={mockWs.id}
        person={null}
        presetRole="customer"
        onClose={vi.fn()}
      />
    );

    const nameInput = await screen.findByPlaceholderText(
      "Nome civil completo ou razão social da empresa"
    );
    const profileInput = screen.getByPlaceholderText("Nome usual, comercial ou apelido");
    expect(nameInput).toHaveClass("uppercase");
    expect(profileInput).toHaveClass("uppercase");

    await user.type(nameInput, "  joão   da conceição ");
    await user.type(profileInput, "joãozinho");

    await user.click(screen.getByRole("button", { name: /2\. Documentos/i }));
    const motherInput = await screen.findByPlaceholderText("Nome completo da mãe");
    const fatherInput = screen.getByPlaceholderText("Nome completo do pai");
    expect(motherInput).toHaveClass("uppercase");
    expect(fatherInput).toHaveClass("uppercase");

    await user.type(motherInput, "maria de nazaré");
    await user.type(fatherInput, "josé antônio");
    await user.tab();

    expect(motherInput).toHaveValue("MARIA DE NAZARÉ");
    expect(fatherInput).toHaveValue("JOSÉ ANTÔNIO");

    await user.click(screen.getByRole("button", { name: /Salvar/i }));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${mockWs.id}/pessoas/items`,
        expect.objectContaining({
          name: "JOÃO DA CONCEIÇÃO",
          profile_name: "JOÃOZINHO",
          mother_name: "MARIA DE NAZARÉ",
          father_name: "JOSÉ ANTÔNIO",
        })
      );
    });
  });
});
