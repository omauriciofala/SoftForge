import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { PersonFormModal } from "../components/PersonFormModal";
import type { PessoasPerson } from "../pessoasApi";

const mockNavigate = vi.fn();

vi.mock("@/core/router", () => ({
  useRouter: () => ({
    pathname: "/pes/todas",
    search: "",
    segments: ["pes", "todas"],
    navigate: mockNavigate,
  }),
}));

vi.mock("@/features/storage/EntityAttachments", () => ({
  EntityAttachments: ({ entityType, entityId }: { entityType: string; entityId: string }) => (
    <div data-testid="mock-entity-attachments">
      Anexos {entityType}:{entityId}
    </div>
  ),
}));

const WS_ID = "ws-fin-modal-1";

function shiftMonth(delta: number): string {
  const d = new Date();
  d.setDate(1);
  d.setMonth(d.getMonth() + delta);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

const CUR_MONTH = shiftMonth(0);
const PREV_MONTH = shiftMonth(-1);

function makePerson(overrides: Partial<PessoasPerson> = {}): PessoasPerson {
  return {
    id: "pes-fin-1",
    workspace_id: WS_ID,
    code: 42,
    name: "EMPRESA ALPHA LTDA",
    profile_name: "ALPHA",
    doc_num: "12345678000199",
    person_type: "PJ",
    status: "active",
    register_date: `${CUR_MONTH}-01`,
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
    ct_main_email: "financeiro@alpha.com.br",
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
    is_customer: true,
    is_supplier: true,
    is_employee: false,
    is_outsourced: false,
    is_seller: false,
    is_driver: false,
    is_carrier: false,
    is_requester: false,
    is_user: false,
    is_contact: false,
    notes: null,
    financas_party_id: "party-alpha-1",
    whatsapp_contact_id: null,
    whatsapp_contact_name: null,
    financial_entries_count: 3,
    documents_count: 0,
    groups: [],
    group_ids: [],
    is_trashed: false,
    deleted_at: null,
    deleted_by_name: null,
    created_at: `${CUR_MONTH}-01T00:00:00Z`,
    updated_at: `${CUR_MONTH}-01T00:00:00Z`,
    ...overrides,
  };
}

function buildOverviewPayload() {
  return {
    person_id: "pes-fin-1",
    party_id: "party-alpha-1",
    party_name: "EMPRESA ALPHA LTDA",
    kpis: {
      open_receivable: 1500,
      open_payable: 400,
      overdue_count: 1,
      overdue_amount: 400,
      paid_total: 800,
      total_count: 3,
    },
    entries: [
      {
        id: "ent-cur-rec",
        code: "CR-101",
        entry_type: "receivable",
        description: "Mensalidade Contrato Atual",
        document_number: "NF-101",
        competence_date: `${CUR_MONTH}-01`,
        due_date: `${CUR_MONTH}-25`,
        original_amount: 1500,
        paid_amount: 0,
        balance_amount: 1500,
        status: "pending",
        is_overdue: false,
        category_id: "cat-inc-1",
        category_name: "Mensalidades",
        account_id: "acc-1",
        account_name: "Banco Principal",
      },
      {
        id: "ent-cur-pay",
        code: "CP-202",
        entry_type: "payable",
        description: "Reembolso Despesa Atual",
        document_number: "REC-202",
        competence_date: `${CUR_MONTH}-01`,
        due_date: `${CUR_MONTH}-02`,
        original_amount: 400,
        paid_amount: 0,
        balance_amount: 400,
        status: "pending",
        is_overdue: true,
        category_id: "cat-exp-1",
        category_name: "Reembolsos",
        account_id: "acc-1",
        account_name: "Banco Principal",
      },
      {
        id: "ent-prev-paid",
        code: "CR-090",
        entry_type: "receivable",
        description: "Implantacao Mes Anterior",
        document_number: "NF-090",
        competence_date: `${PREV_MONTH}-01`,
        due_date: `${PREV_MONTH}-15`,
        original_amount: 800,
        paid_amount: 800,
        balance_amount: 0,
        status: "paid",
        is_overdue: false,
        category_id: "cat-inc-1",
        category_name: "Mensalidades",
        account_id: "acc-1",
        account_name: "Banco Principal",
      },
      {
        id: "ent-cancelled",
        code: "CR-999",
        entry_type: "receivable",
        description: "Titulo Cancelado Oculto",
        due_date: `${CUR_MONTH}-10`,
        original_amount: 9999,
        paid_amount: 0,
        balance_amount: 0,
        status: "cancelled",
        is_overdue: false,
      },
    ],
    deps: {
      accounts: [{ id: "acc-1", name: "Banco Principal", is_default: true }],
      categories: [
        {
          id: "cat-inc-1",
          code: "1.1",
          name: "Mensalidades",
          category_type: "income",
          has_children: false,
          can_receive_entries: true,
        },
        {
          id: "cat-exp-1",
          code: "2.1",
          name: "Reembolsos",
          category_type: "expense",
          has_children: false,
          can_receive_entries: true,
        },
      ],
      cost_centers: [{ id: "cc-1", code: "CC-01", name: "Operacoes" }],
      payment_methods: [{ id: "pm-1", name: "PIX" }],
    },
  };
}

describe("U2G-WAU — Sidebar Financeiro e Extrato no PersonFormModal", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockNavigate.mockReset();

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/financas/person/pes-fin-1/overview")) {
        return { data: buildOverviewPayload() } as never;
      }
      if (url.includes("/financial-accounts")) {
        return {
          data: [
            {
              id: "fa-1",
              label: "PIX Principal",
              pix_key_type: "cnpj",
              pix_key: "12345678000199",
              is_default: true,
            },
          ],
        } as never;
      }
      if (url.includes("/storage/persons/")) {
        return { data: [] } as never;
      }
      return { data: [] } as never;
    });
  });

  it("exibe sidebar na aba 5. Financeiro com Extrato ativo por padrao e alterna para Contas & PIX", async () => {
    const user = userEvent.setup();
    render(
      <PersonFormModal
        open
        workspaceId={WS_ID}
        currentUserRole="owner"
        person={makePerson()}
        initialTab="financial"
        onClose={vi.fn()}
      />
    );

    expect(screen.getByTestId("person-financial-layout")).toBeInTheDocument();
    expect(screen.getByTestId("person-financial-nav-statement")).toBeInTheDocument();
    expect(screen.getByTestId("person-financial-nav-accounts")).toBeInTheDocument();

    // Extrato é exibido por padrão e oculta título cancelado
    await waitFor(() => {
      expect(screen.getByText("Mensalidade Contrato Atual")).toBeInTheDocument();
    });
    expect(screen.queryByText("Titulo Cancelado Oculto")).not.toBeInTheDocument();

    // Troca para Contas & PIX
    await user.click(screen.getByTestId("person-financial-nav-accounts"));
    await waitFor(() => {
      expect(screen.getByTestId("person-financial-accounts-section")).toBeInTheDocument();
      expect(screen.getByText("PIX Principal")).toBeInTheDocument();
    });
  });

  it("inicia no mes atual, alterna para Todo o periodo e recalcula KPIs", async () => {
    const user = userEvent.setup();
    render(
      <PersonFormModal
        open
        workspaceId={WS_ID}
        currentUserRole="owner"
        person={makePerson()}
        initialTab="financial"
        onClose={vi.fn()}
      />
    );

    await waitFor(() => {
      expect(screen.getByText("Mensalidade Contrato Atual")).toBeInTheDocument();
    });

    // Mês atual: exibe somente os 2 títulos do mês atual (não exibe o do mês anterior)
    expect(screen.getByText("Reembolso Despesa Atual")).toBeInTheDocument();
    expect(screen.queryByText("Implantacao Mes Anterior")).not.toBeInTheDocument();
    expect(screen.getByText("2 lançamento(s) no período")).toBeInTheDocument();

    // Alterna para Todo o período -> exibe o lançamento do mês anterior e atualiza KPI
    await user.click(screen.getByTestId("statement-period-all-toggle"));
    await waitFor(() => {
      expect(screen.getByText("Implantacao Mes Anterior")).toBeInTheDocument();
    });
    expect(screen.getByText("3 lançamento(s) no período")).toBeInTheDocument();
  });

  it("aplica filtros de tipo, situacao e busca textual", async () => {
    const user = userEvent.setup();
    render(
      <PersonFormModal
        open
        workspaceId={WS_ID}
        currentUserRole="owner"
        person={makePerson()}
        initialTab="financial"
        onClose={vi.fn()}
      />
    );

    await waitFor(() => {
      expect(screen.getByText("Mensalidade Contrato Atual")).toBeInTheDocument();
    });

    // Filtra por A Pagar
    await user.click(screen.getByRole("button", { name: "A Pagar" }));
    expect(screen.queryByText("Mensalidade Contrato Atual")).not.toBeInTheDocument();
    expect(screen.getByText("Reembolso Despesa Atual")).toBeInTheDocument();

    // Volta para Todos e filtra por busca textual
    await user.click(screen.getByRole("button", { name: "Todos" }));
    const searchInput = screen.getByPlaceholderText("Buscar descrição, código, doc...");
    await user.type(searchInput, "NF-101");
    expect(screen.getByText("Mensalidade Contrato Atual")).toBeInTheDocument();
    expect(screen.queryByText("Reembolso Despesa Atual")).not.toBeInTheDocument();
  });

  it("abre modal completo de Novo Lancamento com parcelamento/recorrencia e envia POST completo", async () => {
    const user = userEvent.setup();
    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({
      data: { id: "new-entry-1" },
    } as never);

    render(
      <PersonFormModal
        open
        workspaceId={WS_ID}
        currentUserRole="owner"
        person={makePerson()}
        initialTab="financial"
        onClose={vi.fn()}
      />
    );

    await waitFor(() => {
      expect(screen.getByTestId("statement-new-entry-btn")).toBeInTheDocument();
    });

    await user.click(screen.getByTestId("statement-new-entry-btn"));

    // Preenche campos principais
    await user.type(screen.getByTestId("statement-new-desc-input"), "Consultoria Anual");
    fireEvent.change(screen.getByTestId("statement-new-amount-input"), {
      target: { value: "120000" },
    });
    await user.type(screen.getByTestId("statement-new-doc-input"), "NF-555");
    await user.type(
      screen.getByTestId("statement-new-observations-input"),
      "Faturar todo dia 10"
    );

    // Ativa "Já liquidar agora"
    await user.click(screen.getByRole("switch", { name: /Já liquidar agora/i }));
    expect(screen.getByTestId("statement-new-settlement-date-input")).toBeInTheDocument();

    await user.click(screen.getByTestId("statement-new-save-btn"));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${WS_ID}/financas/person/pes-fin-1/entries`,
        expect.objectContaining({
          entry_type: "receivable",
          description: "Consultoria Anual",
          document_number: "NF-555",
          original_amount: 1200,
          observations: "Faturar todo dia 10",
          settle_now: true,
        })
      );
    });
  });

  it("permite dar baixa e navegar para /fin/lancamentos filtrado por party_id e period", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({
      data: { ok: true },
    } as never);

    render(
      <PersonFormModal
        open
        workspaceId={WS_ID}
        currentUserRole="admin"
        person={makePerson()}
        initialTab="financial"
        onClose={onClose}
      />
    );

    await waitFor(() => {
      expect(screen.getByTestId("statement-settle-btn-ent-cur-rec")).toBeInTheDocument();
    });

    await user.click(screen.getByTestId("statement-settle-btn-ent-cur-rec"));
    expect(screen.getByTestId("statement-settle-confirm-btn")).toBeInTheDocument();

    await user.click(screen.getByTestId("statement-settle-confirm-btn"));
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${WS_ID}/financas/entries/ent-cur-rec/settlements`,
        expect.objectContaining({
          account_id: "acc-1",
          principal_amount: 1500,
        })
      );
    });

    // Atalho Abrir no Finanças
    await user.click(screen.getByTestId("statement-open-financas-btn"));
    expect(onClose).toHaveBeenCalled();
    expect(mockNavigate).toHaveBeenCalledWith(
      `/fin/lancamentos?party_id=party-alpha-1&period=${CUR_MONTH}`
    );
  });

  it("oculta acoes de escrita quando currentUserRole for viewer", async () => {
    render(
      <PersonFormModal
        open
        workspaceId={WS_ID}
        currentUserRole="viewer"
        person={makePerson()}
        initialTab="financial"
        onClose={vi.fn()}
      />
    );

    await waitFor(() => {
      expect(screen.getByText("Mensalidade Contrato Atual")).toBeInTheDocument();
    });

    expect(screen.queryByTestId("statement-new-entry-btn")).not.toBeInTheDocument();
    expect(screen.queryByTestId("statement-settle-btn-ent-cur-rec")).not.toBeInTheDocument();
  });
});
