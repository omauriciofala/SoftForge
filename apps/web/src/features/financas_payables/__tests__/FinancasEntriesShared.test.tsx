import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { computeResolvedColumns } from "@/components/ui/column-selector";
import { FinancasEntriesWorkspace } from "../FinancasEntriesShared";

const mockGet = vi.fn();

vi.mock("@/lib/api-client", () => ({
  AXIOS_INSTANCE: {
    get: (...args: any[]) => mockGet(...args),
    post: vi.fn(),
    patch: vi.fn(),
    put: vi.fn(),
    delete: vi.fn(),
  },
}));

vi.mock("@/features/workspaces/WorkspaceContext", () => {
  const ctx = {
    activeWorkspace: {
      id: "ws-fin-1",
      name: "Workspace Teste",
      slug: "ws-teste",
      role: "owner",
    },
  };
  return {
    useWorkspaces: () => ctx,
    useOptionalWorkspaces: () => ctx,
  };
});

const EMPTY_METRICS = {
  total_count: 0,
  total_amount: 0,
  open_count: 0,
  open_amount: 0,
  overdue_count: 0,
  overdue_amount: 0,
  due_today_count: 0,
  due_today_amount: 0,
  paid_count: 0,
  paid_amount: 0,
};

const EMPTY_DEPS = {
  accounts: [],
  categories: [],
  cost_centers: [],
  parties: [],
  payment_methods: [],
};

describe("FinancasEntriesWorkspace (Resumo de Lançamento e prefixo PG:)", () => {
  beforeEach(() => {
    window.localStorage.clear();
    mockGet.mockReset();
  });

  afterEach(() => {
    cleanup();
  });

  it("renderiza tabela de Contas a Pagar (/fin/pagar) com 8 colunas, Resumo de Lançamento limpo, rateios e PG:", async () => {
    window.history.pushState({}, "", "/fin/pagar");

    mockGet.mockResolvedValueOnce({
      data: {
        rows: [
          {
            id: "entry-1",
            code: "CP-202612-8AFA54",
            description: "Conta de Energia Sede",
            external_source: "conta_azul",
            installment_number: 2,
            installment_total: 12,
            due_date: "2026-12-10",
            last_settlement_date: "2026-12-01",
            party_name: "Equatorial Energia",
            party_document: "01.234.567/0001-89",
            category_code: "3.1.02",
            category_name: "Energia Elétrica",
            cost_center_code: "CC-01",
            cost_center_name: "Matriz",
            original_amount: 1200,
            paid_amount: 1200,
            balance_amount: 0,
            fee_amount: 0,
            status: "paid",
            is_overdue: false,
            allocations: [],
          },
          {
            id: "entry-2",
            code: "CP-202612-111111",
            description: "Aluguel Dezembro",
            external_source: null,
            installment_number: 1,
            installment_total: 1,
            due_date: "2026-12-15",
            last_settlement_date: null,
            party_name: "Imobiliária Central",
            category_code: "3.1.01",
            category_name: "Aluguel",
            cost_center_code: null,
            cost_center_name: null,
            original_amount: 3500,
            paid_amount: 0,
            balance_amount: 3500,
            fee_amount: 0,
            status: "pending",
            is_overdue: false,
            allocations: [],
          },
          {
            id: "entry-3",
            code: "CP-202612-222222",
            description: "Serviços Compartilhados",
            external_source: null,
            installment_number: 1,
            installment_total: 1,
            due_date: "2026-12-20",
            last_settlement_date: null,
            party_name: "Consultoria Alpha",
            category_name: "Serviços de TI",
            cost_center_name: "Operações",
            original_amount: 1000,
            paid_amount: 0,
            balance_amount: 1000,
            fee_amount: 0,
            status: "pending",
            is_overdue: false,
            allocations: [
              { category_name: "Serviços de TI", cost_center_name: "Operações", amount: 600 },
              { category_name: "Infraestrutura", cost_center_name: "Matriz", amount: 400 },
            ],
          },
        ],
        metrics: { ...EMPTY_METRICS, total_count: 3, total_amount: 5700 },
        deps: EMPTY_DEPS,
      },
    });

    render(<FinancasEntriesWorkspace entryType="payable" />);

    await waitFor(() => {
      expect(screen.getByText("Conta de Energia Sede")).toBeTruthy();
    });

    const table = screen.getByRole("table");
    const headers = within(table)
      .getAllByRole("columnheader")
      .map((th) => th.textContent?.trim());

    expect(headers).toHaveLength(8);
    expect(headers).toContain("Resumo de Lançamento");
    expect(headers).toContain("Fornecedor");
    expect(headers).not.toContain("Descrição & Código");
    expect(headers).not.toContain("Classificação");

    expect(within(table).getByText("Energia Elétrica • Matriz")).toBeTruthy();
    expect(within(table).getByText("PG: 01/12/2026")).toBeTruthy();
    expect(within(table).queryByText(/Baixa:/i)).toBeNull();

    expect(within(table).queryByText(/CP-202612-8AFA54/)).toBeNull();
    expect(within(table).queryByText(/Conta Azul/i)).toBeNull();
    expect(within(table).queryByText(/3\.1\.02/)).toBeNull();
    expect(within(table).queryByText(/CC-01/)).toBeNull();
    expect(within(table).queryByText(/Parcela 2\/12/i)).toBeNull();

    const aluguelSummary = within(table).getByText("Aluguel");
    expect(aluguelSummary.textContent?.trim()).toBe("Aluguel");
    expect(aluguelSummary.textContent).not.toContain("•");

    const rateioBadge = within(table).getByText("(+1 rateios)");
    expect(rateioBadge.parentElement?.getAttribute("title")).toBe(
      "Serviços de TI: R$ 600,00 | Infraestrutura: R$ 400,00"
    );
  });

  it("renderiza Contas a Receber (/fin/receber) sem Classificação e com prefixo PG:", async () => {
    window.history.pushState({}, "", "/fin/receber");

    mockGet.mockResolvedValueOnce({
      data: {
        rows: [
          {
            id: "rec-1",
            code: "CR-202612-999999",
            description: "Mensalidade Contrato X",
            external_source: "conta_azul",
            installment_number: 1,
            installment_total: 1,
            due_date: "2026-12-05",
            last_settlement_date: "2026-12-05",
            party_name: "Cliente Beta",
            category_code: "1.1.01",
            category_name: "Mensalidades",
            cost_center_code: "CC-02",
            cost_center_name: "Comercial",
            original_amount: 2500,
            paid_amount: 2500,
            balance_amount: 0,
            fee_amount: 0,
            status: "paid",
            is_overdue: false,
            allocations: [],
          },
        ],
        metrics: { ...EMPTY_METRICS, total_count: 1, total_amount: 2500, paid_count: 1, paid_amount: 2500 },
        deps: EMPTY_DEPS,
      },
    });

    render(<FinancasEntriesWorkspace entryType="receivable" />);

    await waitFor(() => {
      expect(screen.getByText("Mensalidade Contrato X")).toBeTruthy();
    });

    const table = screen.getByRole("table");
    const headers = within(table)
      .getAllByRole("columnheader")
      .map((th) => th.textContent?.trim());

    expect(headers).toHaveLength(8);
    expect(headers).toContain("Resumo de Lançamento");
    expect(headers).toContain("Cliente");
    expect(headers).not.toContain("Classificação");
    expect(within(table).getByText("Mensalidades • Comercial")).toBeTruthy();
    expect(within(table).getByText("PG: 05/12/2026")).toBeTruthy();
    expect(within(table).queryByText(/Baixa:/i)).toBeNull();
    expect(within(table).queryByText(/REC:/i)).toBeNull();
    expect(within(table).queryByText(/CR-202612-999999/)).toBeNull();
  });

  it("define colunas padrão atualizadas no column-selector para /fin/pagar e /fin/receber", () => {
    for (const route of ["/fin/pagar", "/fin/receber"]) {
      const cols = computeResolvedColumns(route);
      expect(cols).toHaveLength(8);
      expect(cols.some((c) => c.id === "resumo-de-lancamento" && c.label === "Resumo de Lançamento")).toBe(true);
      expect(cols.some((c) => c.id === "descricao-codigo")).toBe(false);
      expect(cols.some((c) => c.id === "classificacao")).toBe(false);
    }
  });
});
