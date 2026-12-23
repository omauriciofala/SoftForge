import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { computeResolvedColumns } from "@/components/ui/column-selector";
import {
  FinancasEntriesWorkspace,
  SUMMARY_MAX_CHARS,
  truncateSummaryText,
} from "../FinancasEntriesShared";

const mockGet = vi.fn();
const mockPost = vi.fn();
const mockPatch = vi.fn();

vi.mock("@/lib/api-client", () => ({
  AXIOS_INSTANCE: {
    get: (...args: any[]) => mockGet(...args),
    post: (...args: any[]) => mockPost(...args),
    patch: (...args: any[]) => mockPatch(...args),
    put: vi.fn(),
    delete: vi.fn(),
  },
}));

vi.mock("@/features/storage/EntityAttachments", () => ({
  EntityAttachments: ({ title }: { title?: string }) => (
    <div data-testid="entity-attachments-mock">{title || "Anexos"}</div>
  ),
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
    mockPost.mockReset();
    mockPatch.mockReset();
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

  it("trunca textos no helper truncateSummaryText exatamente no limite de 55 caracteres", () => {
    expect(SUMMARY_MAX_CHARS).toBe(55);
    expect(truncateSummaryText("")).toBe("");
    expect(truncateSummaryText(null)).toBe("");
    expect(truncateSummaryText(undefined)).toBe("");
    expect(truncateSummaryText("  Texto curto  ")).toBe("Texto curto");

    const exact55 = "A".repeat(55);
    expect(truncateSummaryText(exact55)).toBe(exact55);

    const exact56 = `${"B".repeat(55)}C`;
    expect(truncateSummaryText(exact56)).toBe(`${"B".repeat(55)}...`);

    const trailingSpaceAt55 = `${"D".repeat(53)}  EFGH`;
    expect(truncateSummaryText(trailingSpaceAt55)).toBe(`${"D".repeat(53)}...`);
  });

  it("trunca descrição e classificação longas em 55 caracteres mantendo rateios e proteção contra quebra", async () => {
    window.history.pushState({}, "", "/fin/pagar");

    const longDescription =
      "Pagamento referente ao contrato anual de link dedicado de fibra óptica redundante";
    const longCategory = "Serviços de Telecomunicações e Conectividade Corporativa";
    const longCostCenter = "Matriz Administrativa Nacional";
    const fullClassification = `${longCategory} • ${longCostCenter}`;
    const longPartyName =
      "Companhia Brasileira de Telecomunicações e Serviços Integrados Ltda";

    mockGet.mockResolvedValueOnce({
      data: {
        rows: [
          {
            id: "entry-long-1",
            code: "CP-202612-LONG01",
            description: longDescription,
            external_source: null,
            installment_number: 1,
            installment_total: 1,
            due_date: "2026-12-22",
            last_settlement_date: "2026-12-20",
            party_name: longPartyName,
            party_document: "12.345.678/0001-99",
            category_name: longCategory,
            cost_center_name: longCostCenter,
            original_amount: 6085.03,
            paid_amount: 6085.03,
            balance_amount: 0,
            fee_amount: 12.5,
            status: "paid",
            is_overdue: false,
            allocations: [
              { category_name: longCategory, cost_center_name: longCostCenter, amount: 4000 },
              { category_name: "Infraestrutura", cost_center_name: "Filial", amount: 2085.03 },
            ],
          },
        ],
        metrics: { ...EMPTY_METRICS, total_count: 1, total_amount: 6085.03, paid_count: 1, paid_amount: 6085.03 },
        deps: EMPTY_DEPS,
      },
    });

    render(<FinancasEntriesWorkspace entryType="payable" />);

    const expectedDesc = `${longDescription.slice(0, 55).trimEnd()}...`;
    const expectedClass = `${fullClassification.slice(0, 55).trimEnd()}...`;

    await waitFor(() => {
      expect(screen.getByText(expectedDesc)).toBeTruthy();
    });

    const table = screen.getByRole("table");
    const headers = within(table).getAllByRole("columnheader");
    for (const th of headers) {
      expect(th.className).toContain("whitespace-nowrap");
    }

    const descEl = within(table).getByText(expectedDesc);
    expect(descEl.className).toContain("whitespace-nowrap");
    expect(descEl.getAttribute("title")).toBe(longDescription);

    const rateioBadge = within(table).getByText("(+1 rateios)");
    const classEl = rateioBadge.parentElement;
    expect(classEl?.textContent).toContain(expectedClass);
    expect(classEl?.className).toContain("whitespace-nowrap");
    expect(classEl?.getAttribute("title")).toBe(
      `${longCategory}: R$ 4.000,00 | Infraestrutura: R$ 2.085,03`
    );

    const partyEl = within(table).getByText(longPartyName);
    expect(partyEl.className).toContain("truncate");
    expect(partyEl.getAttribute("title")).toBe(longPartyName);

    const docEl = within(table).getByText("12.345.678/0001-99");
    expect(docEl.className).toContain("whitespace-nowrap");

    const rows = within(table).getAllByRole("row");
    const dataCells = within(rows[1]).getAllByRole("cell");
    // Valor Original (3), Pago (4), Saldo Aberto (5), Ações (7)
    expect(dataCells[3].className).toContain("whitespace-nowrap");
    expect(dataCells[3].className).toContain("tabular-nums");
    expect(dataCells[4].className).toContain("whitespace-nowrap");
    expect(dataCells[4].className).toContain("tabular-nums");
    expect(dataCells[5].className).toContain("whitespace-nowrap");
    expect(dataCells[5].className).toContain("tabular-nums");
    expect(dataCells[7].className).toContain("whitespace-nowrap");

    const feeEl = within(table).getByText("Taxa: R$ 12,50");
    expect(feeEl.className).toContain("whitespace-nowrap");
  });

  it("abre automaticamente o formulário de novo título quando URL contém ?action=new e limpa o parâmetro", async () => {
    window.history.pushState({}, "", "/fin/receber?action=new");
    mockGet.mockResolvedValueOnce({
      data: {
        rows: [],
        metrics: EMPTY_METRICS,
        deps: EMPTY_DEPS,
      },
    });

    render(<FinancasEntriesWorkspace entryType="receivable" />);

    await waitFor(() => {
      expect(screen.getByText(/Novo Lançamento de Contas a Receber/i)).toBeTruthy();
    });
    expect(window.location.search).toBe("");
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("Informações do lançamento")).toBeTruthy();
    expect(within(dialog).getByText("Classificação e Rateio")).toBeTruthy();
    expect(within(dialog).getByText("Pagamento e Recorrência")).toBeTruthy();
    expect(within(dialog).getByText("Observações e Anexos")).toBeTruthy();
  });

  it("abre modal Tela Cheia de Novo Lançamento com Data de Competência, Observações e fluxo Salvar e criar outro", async () => {
    window.history.pushState({}, "", "/fin/pagar");

    mockGet.mockResolvedValue({
      data: {
        rows: [],
        metrics: EMPTY_METRICS,
        deps: {
          accounts: [{ id: "acc-1", name: "Caixa", account_type_label: "Caixa", is_default: true }],
          categories: [{ id: "cat-1", code: "3.1.01", name: "Aluguel", category_type: "expense" }],
          cost_centers: [{ id: "cc-1", code: "CC-01", name: "Matriz" }],
          parties: [{ id: "party-1", display_name: "Imobiliária Central" }],
          payment_methods: [{ id: "pm-1", name: "PIX" }],
        },
      },
    });
    mockPost.mockResolvedValueOnce({
      data: { message: "Título registrado com sucesso." },
    });

    render(<FinancasEntriesWorkspace entryType="payable" />);

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Nova Conta a Pagar/i })).toBeTruthy();
    });

    fireEvent.click(screen.getByRole("button", { name: /Nova Conta a Pagar/i }));

    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("Novo Lançamento de Contas a Pagar")).toBeTruthy();
    expect(within(dialog).getByText("Informações do lançamento")).toBeTruthy();
    expect(within(dialog).getByText("Classificação e Rateio")).toBeTruthy();
    expect(within(dialog).getByText("Pagamento e Recorrência")).toBeTruthy();
    expect(within(dialog).getByText("Observações e Anexos")).toBeTruthy();

    const descInput = within(dialog).getByLabelText("Descrição do Lançamento") as HTMLInputElement;
    const amountInput = within(dialog).getByLabelText("Valor (R$)") as HTMLInputElement;
    const compInput = within(dialog).getByLabelText("Data de Competência") as HTMLInputElement;
    const obsInput = within(dialog).getByLabelText("Observações") as HTMLTextAreaElement;

    fireEvent.change(descInput, { target: { value: "Internet Matriz" } });
    fireEvent.change(amountInput, { target: { value: "350,00" } });
    fireEvent.change(compInput, { target: { value: "01/12/2026" } });
    fireEvent.change(obsInput, { target: { value: "Contrato fibra mensal" } });

    fireEvent.click(within(dialog).getByRole("button", { name: "Criar e adicionar outro" }));

    await waitFor(() => {
      expect(mockPost).toHaveBeenCalledTimes(1);
    });
    expect(mockPost).toHaveBeenCalledWith(
      "/api/v1/workspaces/ws-fin-1/financas/entries",
      expect.objectContaining({
        entry_type: "payable",
        description: "Internet Matriz",
        original_amount: 350,
        competence_date: "2026-12-01",
        observations: "Contrato fibra mensal",
      })
    );

    await waitFor(() => {
      expect(within(dialog).getByRole("status").textContent).toContain("Título registrado com sucesso.");
    });
    expect(descInput.value).toBe("");
    expect(amountInput.value).toBe("");
    expect(obsInput.value).toBe("");
  });

  it("abre modal de edição ao clicar na descrição da tabela preenchido com Competência, Observações e Anexos", async () => {
    window.history.pushState({}, "", "/fin/pagar");

    mockGet.mockResolvedValueOnce({
      data: {
        rows: [
          {
            id: "entry-edit-1",
            code: "CP-202612-EDIT01",
            description: "Aluguel Dezembro",
            due_date: "2026-12-15",
            competence_date: "2026-12-01",
            observations: "Referente ao imóvel da sede",
            party_name: "Imobiliária Central",
            category_name: "Aluguel",
            cost_center_name: "Matriz",
            original_amount: 3500,
            paid_amount: 0,
            balance_amount: 3500,
            fee_amount: 0,
            status: "pending",
            is_overdue: false,
            allocations: [],
          },
        ],
        metrics: { ...EMPTY_METRICS, total_count: 1, total_amount: 3500 },
        deps: EMPTY_DEPS,
      },
    });

    render(<FinancasEntriesWorkspace entryType="payable" />);

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Aluguel Dezembro" })).toBeTruthy();
    });

    fireEvent.click(screen.getByRole("button", { name: "Aluguel Dezembro" }));

    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("Editar Título Financeiro")).toBeTruthy();
    expect((within(dialog).getByLabelText("Descrição do Lançamento") as HTMLInputElement).value).toBe(
      "Aluguel Dezembro"
    );
    expect((within(dialog).getByLabelText("Data de Competência") as HTMLInputElement).value).toBe(
      "01/12/2026"
    );
    expect((within(dialog).getByLabelText("Observações") as HTMLTextAreaElement).value).toBe(
      "Referente ao imóvel da sede"
    );
    expect(within(dialog).getByTestId("entity-attachments-mock")).toBeTruthy();
    expect(within(dialog).queryByRole("button", { name: "Criar e adicionar outro" })).toBeNull();
  });

  it("abre modal Registrar Baixa ao clicar em Baixar e exibe erro da API dentro do modal", async () => {
    window.history.pushState({}, "", "/fin/pagar");

    mockGet.mockResolvedValueOnce({
      data: {
        rows: [
          {
            id: "entry-settle-1",
            code: "CP-202612-SET01",
            description: "Fatura Energia",
            due_date: "2026-12-20",
            account_id: "acc-1",
            party_name: "Equatorial",
            category_name: "Energia",
            original_amount: 420,
            paid_amount: 0,
            balance_amount: 420,
            fee_amount: 0,
            status: "pending",
            is_overdue: false,
            allocations: [],
          },
        ],
        metrics: { ...EMPTY_METRICS, total_count: 1, total_amount: 420 },
        deps: {
          accounts: [{ id: "acc-1", name: "Banco X", account_type_label: "Conta Corrente", is_default: true }],
          categories: [],
          cost_centers: [],
          parties: [],
          payment_methods: [{ id: "pm-1", name: "PIX" }],
        },
      },
    });
    mockPost.mockRejectedValueOnce({
      response: { data: { detail: "Saldo insuficiente na conta selecionada." } },
    });

    render(<FinancasEntriesWorkspace entryType="payable" />);

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /^Baixar$/i })).toBeTruthy();
    });

    fireEvent.click(screen.getByRole("button", { name: /^Baixar$/i }));

    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText(/Registrar Baixa — Fatura Energia/i)).toBeTruthy();

    fireEvent.click(within(dialog).getByRole("button", { name: /Confirmar Baixa no Caixa/i }));

    await waitFor(() => {
      expect(within(dialog).getByRole("alert").textContent).toContain(
        "Saldo insuficiente na conta selecionada."
      );
    });
    expect(screen.getByRole("dialog")).toBeTruthy();
  });

  it("pesquisa Fornecedor / Favorecido direto na base de Pessoas nos Filtros Avançados e exibe chip", async () => {
    window.history.pushState({}, "", "/fin/pagar");

    mockGet.mockImplementation((url: string, config?: any) => {
      if (url === "/api/v1/workspaces/ws-fin-1/financas/parties") {
        return Promise.resolve({
          data: [
            {
              id: "person-sabino-1",
              person_id: "person-sabino-1",
              party_id: null,
              source: "person",
              name: "Sabino Transportes",
              display_name: "Sabino Transportes",
              document: "33.291.380/0001-01",
              is_supplier: false,
              is_customer: false,
            },
          ],
        });
      }
      void config;
      return Promise.resolve({
        data: {
          rows: [],
          metrics: EMPTY_METRICS,
          deps: EMPTY_DEPS,
        },
      });
    });

    render(<FinancasEntriesWorkspace entryType="payable" />);

    await waitFor(() => {
      expect(mockGet).toHaveBeenCalledWith(
        expect.stringContaining("/api/v1/workspaces/ws-fin-1/financas/entries")
      );
    });

    fireEvent.click(screen.getByRole("button", { name: /Mais filtros/i }));
    fireEvent.click(screen.getByText("Todos os fornecedores"));

    const searchInput = screen.getByPlaceholderText("Buscar em Pessoas (nome ou CPF/CNPJ)...");
    fireEvent.change(searchInput, { target: { value: "Sabino" } });

    await waitFor(() => {
      expect(mockGet).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-fin-1/financas/parties",
        expect.objectContaining({ params: { q: "Sabino" } })
      );
    });

    const option = await screen.findByText("Sabino Transportes");
    fireEvent.click(option);

    await waitFor(() => {
      expect(mockGet).toHaveBeenCalledWith(
        expect.stringContaining("party_id=person-sabino-1")
      );
    });

    expect(screen.getByText("Fornecedor: Sabino Transportes")).toBeInTheDocument();
  });

  it("compacta Vencimento e colunas curtas com w-px whitespace-nowrap mantendo Resumo de Lançamento e Fornecedor fluidas", async () => {
    window.history.pushState({}, "", "/fin/pagar");

    mockGet.mockResolvedValueOnce({
      data: {
        rows: [
          {
            id: "entry-w-1",
            code: "CP-202612-000001",
            description: "Link Dedicado Fibra",
            due_date: "2026-12-10",
            last_settlement_date: null,
            party_name: "Operadora Telecom",
            category_name: "Internet",
            cost_center_name: "Matriz",
            original_amount: 800,
            paid_amount: 0,
            balance_amount: 800,
            fee_amount: 0,
            status: "pending",
            is_overdue: false,
            allocations: [],
          },
        ],
        metrics: { ...EMPTY_METRICS, total_count: 1, total_amount: 800 },
        deps: EMPTY_DEPS,
      },
    });

    render(<FinancasEntriesWorkspace entryType="payable" />);

    await waitFor(() => {
      expect(screen.getByText("Link Dedicado Fibra")).toBeInTheDocument();
    });

    const table = screen.getByRole("table");
    const ths = within(table).getAllByRole("columnheader");
    const tds = within(within(table).getAllByRole("row")[1]).getAllByRole("cell");
    const labels = ths.map((th) => th.textContent?.trim() || "");

    for (const label of ["Vencimento", "Valor Original", "Pago", "Saldo Aberto", "Situação", "Ações"]) {
      const idx = labels.indexOf(label);
      expect(idx, `coluna compacta ${label}`).toBeGreaterThanOrEqual(0);
      expect(ths[idx].className).toContain("w-px");
      expect(ths[idx].className).toContain("whitespace-nowrap");
      expect(tds[idx].className).toContain("w-px");
      expect(tds[idx].className).toContain("whitespace-nowrap");
    }

    for (const label of ["Resumo de Lançamento", "Fornecedor"]) {
      const idx = labels.indexOf(label);
      expect(idx, `coluna fluida ${label}`).toBeGreaterThanOrEqual(0);
      expect(ths[idx].className).not.toContain("w-px");
      expect(tds[idx].className).not.toContain("w-px");
    }
  });

  it("exibe aba Lançamentos dentro de Editar Título com resumo, grid, nova baixa inline, edição e estorno, mantendo Baixar rápido", async () => {
    window.history.pushState({}, "", "/fin/pagar");
    const confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(true);
    const mockDelete = vi.fn().mockResolvedValue({ data: { status: "ok", message: "Estornado" } });
    const apiModule = await import("@/lib/api-client");
    (apiModule.AXIOS_INSTANCE as any).delete = mockDelete;

    const titleRow = {
      id: "entry-tab-1",
      code: "CP-202612-1000",
      entry_type: "payable",
      description: "Serviço Anual",
      document_number: "NF-500",
      due_date: "2026-12-20",
      competence_date: "2026-12-01",
      party_name: "Fornecedor XYZ",
      original_amount: 1000,
      paid_amount: 500,
      balance_amount: 500,
      fee_amount: 0,
      status: "partial",
      is_overdue: false,
      allocations: [],
      settlements: [
        {
          id: "settle-1",
          entry_id: "entry-tab-1",
          account_id: "acc-1",
          account_name: "Conta Itaú",
          payment_method_id: "pm-1",
          payment_method_name: "PIX",
          settlement_date: "2026-12-10",
          principal_amount: 500,
          interest_amount: 0,
          discount_amount: 0,
          fee_amount: 0,
          net_amount: 500,
          document_ref: "PIX-001",
          observations: "Primeira metade",
        },
      ],
    };

    const depsWithAcc = {
      ...EMPTY_DEPS,
      accounts: [{ id: "acc-1", name: "Conta Itaú", account_type_label: "Conta Corrente", is_default: true }],
      payment_methods: [{ id: "pm-1", name: "PIX" }],
    };

    mockGet.mockImplementation((url: string) => {
      if (url === "/api/v1/workspaces/ws-fin-1/financas/entries/entry-tab-1") {
        return Promise.resolve({ data: { entry: titleRow, deps: depsWithAcc } });
      }
      return Promise.resolve({
        data: {
          rows: [titleRow],
          metrics: { ...EMPTY_METRICS, total_count: 1, total_amount: 1000 },
          deps: depsWithAcc,
        },
      });
    });
    mockPost.mockResolvedValue({ data: { status: "ok", message: "Baixa registrada" } });
    mockPatch.mockResolvedValue({ data: { status: "ok", message: "Lançamento atualizado" } });

    try {
      render(<FinancasEntriesWorkspace entryType="payable" />);

      await waitFor(() => {
        expect(screen.getByText("Serviço Anual")).toBeInTheDocument();
      });

      // Botão Baixar rápido continua abrindo o modal rápido separado
      fireEvent.click(screen.getByRole("button", { name: /^Baixar$/i }));
      expect(screen.getByText(/Registrar Baixa — Serviço Anual/i)).toBeInTheDocument();
      fireEvent.click(screen.getByRole("button", { name: "Cancelar" }));

      // Clicar na descrição abre Editar Título com as 2 abas
      fireEvent.click(screen.getByText("Serviço Anual"));
      expect(screen.getByRole("tab", { name: "Dados do Título" })).toBeInTheDocument();
      const settlementsTab = screen.getByRole("tab", { name: "Lançamentos (1)" });
      fireEvent.click(settlementsTab);

      await waitFor(() => {
        expect(within(screen.getByRole("dialog")).getByText("Valor Original")).toBeInTheDocument();
      });
      expect(screen.getByText("PIX-001 • Primeira metade")).toBeInTheDocument();

      // Abrir formulário inline para nova baixa (+ Novo Lançamento)
      fireEvent.click(screen.getByRole("button", { name: /Novo Lançamento/i }));
      const inlineForm = screen.getByTestId("title-settlement-inline-form");
      expect(within(inlineForm).getByText("Registrar nova baixa")).toBeInTheDocument();
      fireEvent.click(within(inlineForm).getByRole("button", { name: /^Salvar$/i }));
      await waitFor(() => {
        expect(mockPost).toHaveBeenCalledWith(
          "/api/v1/workspaces/ws-fin-1/financas/entries/entry-tab-1/settlements",
          expect.objectContaining({ account_id: "acc-1", principal_amount: 500 })
        );
      });

      // Editar baixa existente pelo menu de ações da grid
      const dialog = screen.getByRole("dialog");
      const innerTable = within(dialog).getByRole("table");
      fireEvent.click(
        within(within(innerTable).getAllByRole("row")[1]).getByRole("button", { name: /Ações/i })
      );
      fireEvent.click(screen.getByText("Editar"));
      const editForm = await screen.findByTestId("title-settlement-inline-form");
      expect(within(editForm).getByText("Editar lançamento")).toBeInTheDocument();
      fireEvent.click(within(editForm).getByRole("button", { name: /^Salvar$/i }));
      await waitFor(() => {
        expect(mockPatch).toHaveBeenCalledWith(
          "/api/v1/workspaces/ws-fin-1/financas/settlements/settle-1",
          expect.objectContaining({ account_id: "acc-1", principal_amount: 500 })
        );
      });

      // Estornar baixa pelo menu de ações da grid
      fireEvent.click(
        within(within(innerTable).getAllByRole("row")[1]).getByRole("button", { name: /Ações/i })
      );
      fireEvent.click(screen.getByText("Estornar"));
      await waitFor(() => {
        expect(mockDelete).toHaveBeenCalledWith(
          "/api/v1/workspaces/ws-fin-1/financas/settlements/settle-1"
        );
      });
    } finally {
      confirmSpy.mockRestore();
    }
  });
});
