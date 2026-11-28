import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { PessoasDirectoryEngine } from "../PessoasDirectoryEngine";
import type { PessoasBootstrapResponse, PessoasPerson } from "../pessoasApi";

const mockWs = {
  id: "ws-pes-dir-1",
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
    pathname: "/pes/todas",
    search: "",
    segments: ["pes", "todas"],
    navigate: vi.fn(),
  }),
}));

function makePerson(index: number, trashed = false): PessoasPerson {
  return {
    id: `pes-${index}`,
    workspace_id: mockWs.id,
    code: 100 + index,
    name: `Pessoa Teste ${String(index).padStart(2, "0")}`,
    profile_name: `Perfil ${index}`,
    doc_num: "52998224725",
    person_type: index % 2 === 0 ? "PJ" : "PF",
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
    ct_main_email: `pessoa${index}@exemplo.com`,
    ct_website_url: null,
    ct_mobile_phone: null,
    ct_whatsapp_phone: null,
    ct_landline_phone: null,
    addr_postcode: null,
    addr_street: null,
    addr_number: null,
    addr_complement: null,
    addr_neighborhood: null,
    addr_city: "Belo Horizonte",
    addr_state: "MG",
    addr_ibge_code: null,
    is_customer: index % 2 === 1,
    is_supplier: index % 2 === 0,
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
    whatsapp_contact_id: null,
    whatsapp_contact_name: null,
    financial_entries_count: 0,
    documents_count: 0,
    groups: [],
    group_ids: [],
    is_trashed: trashed,
    deleted_at: trashed ? "2026-11-10T10:00:00Z" : null,
    deleted_by_name: trashed ? "Operador" : null,
    created_at: "2026-11-01T00:00:00Z",
    updated_at: "2026-11-01T00:00:00Z",
  };
}

function buildBootstrap(count = 23, trashed = false): PessoasBootstrapResponse {
  const persons = Array.from({ length: count }, (_, idx) => makePerson(idx + 1, trashed));
  return {
    kpis: {
      total_active: 23,
      total_trashed: 2,
      pf_count: 12,
      pj_count: 11,
      nd_count: 0,
      customers_count: 12,
      suppliers_count: 11,
      employees_count: 3,
      users_count: 2,
      contacts_count: 5,
      groups_count: 1,
      whatsapp_linked_count: 5,
      financas_linked_count: 4,
    },
    persons,
    groups: [],
    education_levels: [],
    marital_statuses: [],
  };
}

describe("TNG-FK7 — PessoasDirectoryEngine em conformidade DESIGN.md", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renderiza 4 KpiCards, abas Ativas/Lixeira, Ações na 1ª coluna à esquerda, paginação externa (>20 itens) e modais canônicos", async () => {
    const user = userEvent.setup();
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/pessoas/bootstrap?trashed=true")) {
        return { data: buildBootstrap(2, true) } as never;
      }
      if (url.includes("/pessoas/bootstrap")) {
        return { data: buildBootstrap(23, false) } as never;
      }
      if (url.includes("/dependencies")) {
        return {
          data: {
            person_id: "pes-1",
            person_name: "Pessoa Teste 01",
            can_hard_delete: true,
            restrictions: [],
            movable_resources: [{ key: "roles", label: "Papéis", count: 1 }],
          },
        } as never;
      }
      return { data: [] } as never;
    });

    vi.spyOn(AXIOS_INSTANCE, "post").mockImplementation(async (url: string) => {
      if (url.includes("/pessoas/invites")) {
        return {
          data: {
            id: "inv-1",
            token: "tok-abc",
            default_role: "customer",
            expires_at: "2026-11-29T00:00:00Z",
            registration_path: "/auto-cadastro/tok-abc",
          },
        } as never;
      }
      return { data: {} } as never;
    });

    const { rerender } = render(<PessoasDirectoryEngine inviteTriggerCounter={0} />);

    // 1. 4 KPIs canônicos + Abas Ativas/Lixeira
    expect(await screen.findByText("Pessoa Teste 01")).toBeInTheDocument();
    expect(screen.getByText("12 PF · 11 PJ")).toBeInTheDocument();
    expect(screen.getByText("Total")).toBeInTheDocument();
    expect(screen.getByText("Clientes")).toBeInTheDocument();
    expect(screen.getByText("Fornecedores")).toBeInTheDocument();
    expect(screen.getByText("Colaboradores")).toBeInTheDocument();

    expect(screen.getByRole("button", { name: /Ativas/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Lixeira/i })).toBeInTheDocument();

    // 2. Ações na 1ª coluna à esquerda
    const headers = screen.getAllByRole("columnheader");
    expect(headers[0]).toHaveAttribute("aria-label", "Ações");

    // 3. Paginação externa com >20 registros
    expect(screen.queryByText("Pessoa Teste 21")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Próxima" }));
    expect(await screen.findByText("Pessoa Teste 21")).toBeInTheDocument();

    // 4. Filtro + botão Limpar
    const searchInput = screen.getByPlaceholderText(
      "Buscar por nome, CPF/CNPJ, telefone, e-mail ou cidade..."
    );
    await user.type(searchInput, "Pessoa Teste 05");
    expect(await screen.findByText("Pessoa Teste 05")).toBeInTheDocument();
    const clearBtn = screen.getByRole("button", { name: "Limpar" });
    await user.click(clearBtn);
    expect(await screen.findByText("Pessoa Teste 01")).toBeInTheDocument();

    // 5. Modal Mover / Unificar via <Modal />
    await user.click(screen.getByRole("button", { name: "Ações de Pessoa Teste 01" }));
    await user.click(await screen.findByText("Mover / Unificar Recursos"));
    const moveDialog = await screen.findByRole("dialog");
    expect(within(moveDialog).getByText("Mover / Unificar Recursos de Pessoa")).toBeInTheDocument();
    await user.click(within(moveDialog).getByRole("button", { name: "Cancelar" }));

    // 6. Modal compartilhado AutoCadastroInviteModal via <Modal />
    rerender(<PessoasDirectoryEngine inviteTriggerCounter={1} />);
    await waitFor(() => {
      expect(screen.getByRole("dialog")).toBeInTheDocument();
    });
    expect(screen.getByText("Link de Auto-Cadastro")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Gerar Link" })).toBeInTheDocument();
  });
});
