import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { FinancasEntriesView } from "../FinancasEntriesView";

const mockGet = vi.fn();
const mockPost = vi.fn();
const mockPatch = vi.fn();
const mockDelete = vi.fn();

vi.mock("@/lib/api-client", () => ({
  AXIOS_INSTANCE: {
    get: (...args: any[]) => mockGet(...args),
    post: (...args: any[]) => mockPost(...args),
    patch: (...args: any[]) => mockPatch(...args),
    delete: (...args: any[]) => mockDelete(...args),
  },
}));

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({
    activeWorkspace: { id: "ws-1", name: "SoftForge" },
  }),
  useOptionalWorkspaces: () => ({
    activeWorkspace: { id: "ws-1", name: "SoftForge" },
  }),
}));

vi.mock("@/features/storage/EntityAttachments", () => ({
  EntityAttachments: () => <div>Anexos Mock</div>,
}));

const MOCK_DEPS = {
  accounts: [
    { id: "acc-1", name: "Conta Principal" },
    { id: "acc-2", name: "Reserva" },
  ],
  categories: [
    {
      id: "cat-1",
      code: "2.1",
      name: "Energia",
      full_path: "Despesas › Energia",
      has_children: false,
    },
  ],
  cost_centers: [{ id: "cc-1", code: "CC-1", name: "Matriz" }],
  parties: [{ id: "par-1", name: "CEMIG", trade_name: "CEMIG" }],
  payment_methods: [{ id: "pm-1", name: "PIX" }],
};

const MOCK_ROWS = [
  {
    settlement_id: "s-1",
    entry_id: "e-1",
    code: "CP-001",
    entry_type: "payable",
    direction: "out",
    settlement_kind: "partial",
    settlement_kind_label: "Parcial",
    settlement_sequence: "1/2",
    movement_date: "2026-12-18",
    due_date: "2026-12-20",
    competence_date: "2026-12-01",
    description: "Conta de Luz",
    document_ref: "NF-123",
    document_number: "NF-123",
    party_id: "par-1",
    party_name: "CEMIG",
    account_id: "acc-1",
    account_name: "Conta Principal",
    counterpart_account_id: null,
    counterpart_account_name: null,
    category_id: "cat-1",
    category_name: "2.1 - Energia",
    cost_center_id: "cc-1",
    cost_center_name: "CC-1 - Matriz",
    payment_method_id: "pm-1",
    payment_method_name: "PIX",
    principal_amount: 150.0,
    interest_amount: 5.0,
    discount_amount: 0.0,
    fee_amount: 0.0,
    amount: 155.0,
    running_balance: -155.0,
    entry_original_amount: 350.5,
    entry_paid_amount: 155.0,
    entry_balance_amount: 200.5,
    entry_status: "partial",
    observations: "Primeira parte via PIX",
    entry_observations: "Referente ao escritório",
    allocations_count: 1,
  },
  {
    settlement_id: "s-2",
    entry_id: "e-2",
    code: "TRF-001-S",
    entry_type: "transfer_out",
    direction: "out",
    settlement_kind: "transfer",
    settlement_kind_label: "Transferência",
    settlement_sequence: null,
    movement_date: "2026-12-10",
    due_date: "2026-12-10",
    competence_date: "2026-12-10",
    description: "Aporte reserva",
    document_ref: "TRF-001",
    document_number: "TRF-001",
    party_id: null,
    party_name: "Para: Reserva",
    account_id: "acc-1",
    account_name: "Conta Principal",
    counterpart_account_id: "acc-2",
    counterpart_account_name: "Reserva",
    category_id: null,
    category_name: null,
    cost_center_id: null,
    cost_center_name: null,
    payment_method_id: null,
    payment_method_name: null,
    principal_amount: 1000.0,
    interest_amount: 0.0,
    discount_amount: 0.0,
    fee_amount: 0.0,
    amount: 1000.0,
    running_balance: 0.0,
    entry_original_amount: 1000.0,
    entry_paid_amount: 1000.0,
    entry_balance_amount: 0,
    entry_status: "paid",
    observations: null,
    entry_observations: null,
    allocations_count: 0,
  },
];

const MOCK_METRICS = {
  total_count: 2,
  total_inflows: 0,
  total_outflows: 155,
  net_result: -155,
  total_transfers: 1000,
  transfers_included_in_balance: false,
};

describe("FinancasEntriesView (/fin/lancamentos)", () => {
  beforeEach(() => {
    mockGet.mockReset();
    mockPost.mockReset();
    mockPatch.mockReset();
    mockDelete.mockReset();
    mockGet.mockResolvedValue({
      data: {
        rows: MOCK_ROWS,
        deps: MOCK_DEPS,
        metrics: MOCK_METRICS,
        filters: {},
      },
    });
    mockPost.mockResolvedValue({ data: { status: "ok", message: "OK" } });
    mockPatch.mockResolvedValue({ data: { status: "ok" } });
    mockDelete.mockResolvedValue({ data: { status: "ok", message: "Estornado" } });
    vi.spyOn(window, "confirm").mockReturnValue(true);
  });

  it("usa PeriodListingFilters (sem barra de totais), 4 abas e exibe Data sem Baixa/Vencimento no modo compacto", async () => {
    render(<FinancasEntriesView />);

    await waitFor(() => {
      expect(screen.getByText("Conta de Luz")).toBeInTheDocument();
    });

    expect(screen.getByTestId("period-listing-filters")).toBeInTheDocument();
    expect(screen.getByText("Data da movimentação")).toBeInTheDocument();

    // 4 abas sem Recorrentes
    const tablist = screen.getByRole("tablist", { name: "Tipos de lançamentos" });
    expect(within(tablist).getByRole("tab", { name: "Todos" })).toBeInTheDocument();
    expect(within(tablist).getByRole("tab", { name: "Receitas" })).toBeInTheDocument();
    expect(within(tablist).getByRole("tab", { name: "Despesas" })).toBeInTheDocument();
    expect(within(tablist).getByRole("tab", { name: "Transferências" })).toBeInTheDocument();
    expect(within(tablist).queryByRole("tab", { name: "Recorrentes" })).not.toBeInTheDocument();

    // Modo compacto: Data presente; Baixa, Vencimento e Situação ausentes
    expect(screen.getByRole("columnheader", { name: "Data" })).toBeInTheDocument();
    expect(screen.queryByRole("columnheader", { name: "Baixa" })).not.toBeInTheDocument();
    expect(screen.queryByRole("columnheader", { name: "Vencimento" })).not.toBeInTheDocument();
    expect(screen.queryByRole("columnheader", { name: "Situação" })).not.toBeInTheDocument();

    // Transferência consolidada; sequência de baixa parcial oculta fora do modo Detalhar
    expect(screen.getByText("Conta Principal → Reserva")).toBeInTheDocument();
    expect(screen.queryByText("(1/2)")).not.toBeInTheDocument();

    // Presets e Período personalizado no seletor de data
    fireEvent.click(screen.getByTestId("period-selector-trigger"));
    const menu = screen.getByTestId("period-selector-menu");
    expect(within(menu).getByText("Hoje")).toBeInTheDocument();
    expect(within(menu).getByText("Últimos 30 dias")).toBeInTheDocument();
    expect(within(menu).getByText("Período personalizado")).toBeInTheDocument();

    fireEvent.click(within(menu).getByText("Últimos 30 dias"));
    await waitFor(() => {
      expect(mockGet).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/financas/settlements",
        expect.objectContaining({
          params: expect.objectContaining({ period: "last_30_days" }),
        })
      );
    });

    // Troca de aba envia tab=transfers
    fireEvent.click(within(tablist).getByRole("tab", { name: "Transferências" }));
    await waitFor(() => {
      expect(mockGet).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/financas/settlements",
        expect.objectContaining({
          params: expect.objectContaining({ tab: "transfers" }),
        })
      );
    });
  });

  it("filtra por Tipo de Baixa em Mais filtros e expande colunas extras no toggle Detalhar", async () => {
    render(<FinancasEntriesView />);

    await waitFor(() => {
      expect(screen.getByText("Conta de Luz")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Mais filtros/i }));
    const tipoBaixaSelect = screen.getByLabelText("Tipo de Baixa");
    expect(within(tipoBaixaSelect).queryByRole("option", { name: /Avulso/i })).not.toBeInTheDocument();
    fireEvent.change(tipoBaixaSelect, {
      target: { value: "partial" },
    });

    await waitFor(() => {
      expect(mockGet).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/financas/settlements",
        expect.objectContaining({
          params: expect.objectContaining({ settlement_kind: "partial" }),
        })
      );
    });

    const detailToggle = screen.getByRole("switch", { name: "Detalhar" });
    fireEvent.click(detailToggle);

    const headersAfterDetail = screen
      .getAllByRole("columnheader")
      .map((th) => th.textContent?.trim());
    const contaIdx = headersAfterDetail.indexOf("Conta");
    expect(contaIdx).toBeGreaterThanOrEqual(0);
    expect(headersAfterDetail[contaIdx + 1]).toBe("Baixa");
    expect(screen.getByText("(1/2)")).toBeInTheDocument();

    expect(
      screen.getByRole("columnheader", { name: "Categoria / Centro de Custo" })
    ).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "Forma de Pagamento" })
    ).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "Título / Vencimento" })
    ).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Observações" })).toBeInTheDocument();
    expect(screen.getByText("PIX")).toBeInTheDocument();
    expect(screen.getByText("NF-123")).toBeInTheDocument();
    expect(screen.getByText(/Venc\. 20\/12\/2026/)).toBeInTheDocument();
    expect(screen.getByText("Primeira parte via PIX")).toBeInTheDocument();

    fireEvent.click(detailToggle);
    expect(screen.queryByRole("columnheader", { name: "Baixa" })).not.toBeInTheDocument();
    expect(screen.queryByText("(1/2)")).not.toBeInTheDocument();
  });

  it("cria lançamento direto via /statement/direct-movement, edita título de origem e estorna baixa", async () => {
    render(<FinancasEntriesView />);

    await waitFor(() => {
      expect(screen.getByText("Conta de Luz")).toBeInTheDocument();
    });

    // + Adicionar -> Nova Despesa (título quitado na conta)
    fireEvent.click(screen.getByRole("button", { name: /Adicionar/i }));
    fireEvent.click(screen.getByRole("menuitem", { name: /Nova Despesa/i }));
    expect(screen.getByText("Nova Despesa (título quitado na conta)")).toBeInTheDocument();

    fireEvent.change(screen.getByPlaceholderText(/Tarifa bancária/i), {
      target: { value: "Tarifa Bancária" },
    });
    const dialog = screen.getByRole("dialog");
    const inputs = dialog.querySelectorAll("input");
    fireEvent.change(inputs[1], { target: { value: "50,00" } });

    fireEvent.click(within(dialog).getByRole("button", { name: /^Salvar$/i }));
    await waitFor(() => {
      expect(mockPost).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/financas/statement/direct-movement",
        expect.objectContaining({
          direction: "out",
          account_id: "acc-1",
          amount: 50,
          description: "Tarifa Bancária",
        })
      );
    });

    // Clicar na descrição abre o modal unificado do Título na aba Dados do Título
    mockGet.mockImplementation((url: string) => {
      if (url === "/api/v1/workspaces/ws-1/financas/entries/e-1") {
        return Promise.resolve({
          data: {
            entry: {
              id: "e-1",
              code: "CP-001",
              entry_type: "payable",
              description: "Conta de Luz",
              document_number: "NF-123",
              due_date: "2026-12-20",
              competence_date: "2026-12-01",
              original_amount: 350.5,
              paid_amount: 155.0,
              balance_amount: 200.5,
              status: "partial",
              account_id: "acc-1",
              party_id: "par-1",
              party_name: "CEMIG",
              category_id: "cat-1",
              cost_center_id: "cc-1",
              observations: "Referente ao escritório",
              settlements: [
                {
                  id: "s-1",
                  entry_id: "e-1",
                  account_id: "acc-1",
                  account_name: "Conta Principal",
                  payment_method_id: "pm-1",
                  payment_method_name: "PIX",
                  settlement_date: "2026-12-18",
                  principal_amount: 150.0,
                  interest_amount: 5.0,
                  discount_amount: 0.0,
                  fee_amount: 0.0,
                  net_amount: 155.0,
                  document_ref: "NF-123",
                  observations: "Primeira parte via PIX",
                },
              ],
            },
            deps: MOCK_DEPS,
          },
        });
      }
      return Promise.resolve({
        data: {
          rows: MOCK_ROWS,
          deps: MOCK_DEPS,
          metrics: {},
          filters: {},
        },
      });
    });

    fireEvent.click(screen.getByText("Conta de Luz"));
    await waitFor(() => {
      expect(screen.getByText(/Editar Título Financeiro/i)).toBeInTheDocument();
    });
    expect(screen.getByRole("tab", { name: "Dados do Título" })).toHaveAttribute(
      "aria-selected",
      "true"
    );
    expect(screen.getByRole("tab", { name: "Lançamentos (1)" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /^Salvar$/i }));
    await waitFor(() => {
      expect(mockPatch).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/financas/entries/e-1",
        expect.objectContaining({ description: "Conta de Luz" })
      );
    });

    // Fechar modal e testar "Editar lançamento" no menu kebab -> abre direto na aba Lançamentos
    fireEvent.click(screen.getByRole("button", { name: "Cancelar" }));
    const rows = screen.getAllByRole("row");
    const firstDataRow = rows[1];
    fireEvent.click(within(firstDataRow).getByRole("button", { name: /Ações/i }));
    fireEvent.click(screen.getByText("Editar lançamento"));

    await waitFor(() => {
      expect(screen.getByRole("tab", { name: "Lançamentos (1)" })).toHaveAttribute(
        "aria-selected",
        "true"
      );
    });
    await waitFor(() => {
      expect(screen.getByTestId("title-settlement-inline-form")).toBeInTheDocument();
    });
    fireEvent.click(within(screen.getByTestId("title-settlement-inline-form")).getByRole("button", { name: /^Salvar$/i }));
    await waitFor(() => {
      expect(mockPatch).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/financas/settlements/s-1",
        expect.objectContaining({ account_id: "acc-1", principal_amount: 150 })
      );
    });
    fireEvent.click(screen.getAllByRole("button", { name: "Fechar" })[0]);

    // Estornar baixa via ActionMenu na primeira linha
    fireEvent.click(within(firstDataRow).getByRole("button", { name: /Ações/i }));
    fireEvent.click(screen.getByText("Estornar baixa"));
    await waitFor(() => {
      expect(mockDelete).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/financas/settlements/s-1"
      );
    });
  });

  it("busca cadastros em Pessoas via /financas/parties no filtro Todos clientes/fornecedores", async () => {
    mockGet.mockImplementation((url: string, config?: any) => {
      if (url === "/api/v1/workspaces/ws-1/financas/parties") {
        return Promise.resolve({
          data: [
            {
              id: "person-maria-1",
              person_id: "person-maria-1",
              party_id: null,
              source: "person",
              name: "Maria Oliveira",
              display_name: "Maria Oliveira",
              document: "123.456.789-01",
              is_customer: true,
              is_supplier: false,
            },
          ],
        });
      }
      void config;
      return Promise.resolve({
        data: {
          rows: MOCK_ROWS,
          deps: MOCK_DEPS,
          metrics: {},
          filters: {},
        },
      });
    });

    render(<FinancasEntriesView />);

    await waitFor(() => {
      expect(screen.getByText("Conta de Luz")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Mais filtros/i }));
    fireEvent.click(screen.getByText("Todos clientes/fornecedores"));

    const searchInput = screen.getByPlaceholderText("Buscar em Pessoas (nome ou CPF/CNPJ)...");
    fireEvent.change(searchInput, { target: { value: "Maria" } });

    await waitFor(() => {
      expect(mockGet).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/financas/parties",
        expect.objectContaining({ params: { q: "Maria" } })
      );
    });

    const mariaOption = await screen.findByText("Maria Oliveira");
    fireEvent.click(mariaOption);

    await waitFor(() => {
      expect(mockGet).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/financas/settlements",
        expect.objectContaining({
          params: expect.objectContaining({ party_id: "person-maria-1" }),
        })
      );
    });
  });

  it("exibe coluna Saldo visível por padrão (incluindo '—' para null) e barra de resumo no rodapé", async () => {
    render(<FinancasEntriesView />);

    await waitFor(() => {
      expect(screen.getByText("Conta de Luz")).toBeInTheDocument();
    });

    // Coluna Saldo visível sem ligar Detalhar
    expect(screen.getByRole("columnheader", { name: "Saldo" })).toBeInTheDocument();
    const dataRows = screen.getAllByRole("row");
    expect(within(dataRows[1]).getByText("R$ -155,00")).toBeInTheDocument();
    expect(within(dataRows[2]).getByText("R$ 0,00")).toBeInTheDocument();

    // Barra de resumo no rodapé com contagem, Entradas, Saídas, Transferências informativas e Saldo
    const summaryBar = screen.getByTestId("lancamentos-summary-bar");
    expect(within(summaryBar).getByText("2 lançamentos")).toBeInTheDocument();
    expect(within(summaryBar).getByText("Entradas")).toBeInTheDocument();
    expect(within(summaryBar).getByText("+ R$ 0,00")).toBeInTheDocument();
    expect(within(summaryBar).getByText("Saídas")).toBeInTheDocument();
    expect(within(summaryBar).getByText("- R$ 155,00")).toBeInTheDocument();
    expect(within(summaryBar).getByText("Transferências")).toBeInTheDocument();
    expect(within(summaryBar).getByText("R$ 1.000,00")).toBeInTheDocument();
    expect(within(summaryBar).getByText("Saldo")).toBeInTheDocument();
    expect(within(summaryBar).getByText("R$ -155,00")).toBeInTheDocument();

    // Quando running_balance é null (ex.: aba Transferências sem conta filtrada), exibe "—"
    mockGet.mockResolvedValueOnce({
      data: {
        rows: [{ ...MOCK_ROWS[1], running_balance: null }],
        deps: MOCK_DEPS,
        metrics: {
          total_count: 1,
          total_inflows: 0,
          total_outflows: 0,
          net_result: 0,
          total_transfers: 1000,
          transfers_included_in_balance: false,
        },
        filters: {},
      },
    });
    const tablist = screen.getByRole("tablist", { name: "Tipos de lançamentos" });
    fireEvent.click(within(tablist).getByRole("tab", { name: "Transferências" }));
    await waitFor(() => {
      const updatedRows = screen.getAllByRole("row");
      expect(within(updatedRows[1]).getByText("—")).toBeInTheDocument();
    });
    const updatedSummary = screen.getByTestId("lancamentos-summary-bar");
    expect(within(updatedSummary).getByText("1 lançamento")).toBeInTheDocument();
    expect(within(updatedSummary).getByText("Transferências")).toBeInTheDocument();
  });

  it("oculta Transferências informativas no rodapé ao filtrar conta específica e quando total_transfers=0", async () => {
    render(<FinancasEntriesView />);

    await waitFor(() => {
      expect(screen.getByTestId("lancamentos-summary-bar")).toBeInTheDocument();
    });
    expect(
      within(screen.getByTestId("lancamentos-summary-bar")).getByText("Transferências")
    ).toBeInTheDocument();

    // Filtrando uma conta específica
    mockGet.mockResolvedValueOnce({
      data: {
        rows: [
          { ...MOCK_ROWS[0], running_balance: -1155.0 },
          { ...MOCK_ROWS[1], running_balance: -1000.0 },
        ],
        deps: MOCK_DEPS,
        metrics: {
          total_count: 2,
          total_inflows: 0,
          total_outflows: 1155,
          net_result: -1155,
          total_transfers: 0,
          transfers_included_in_balance: true,
        },
        filters: {},
      },
    });
    fireEvent.change(screen.getByLabelText("Conta ou Cartão"), {
      target: { value: "acc-1" },
    });
    await waitFor(() => {
      const bar = screen.getByTestId("lancamentos-summary-bar");
      expect(within(bar).getByText("R$ -1.155,00")).toBeInTheDocument();
      expect(within(bar).queryByText("Transferências")).not.toBeInTheDocument();
    });

    // Voltando para Todas as contas com total_transfers=0
    mockGet.mockResolvedValueOnce({
      data: {
        rows: [MOCK_ROWS[0]],
        deps: MOCK_DEPS,
        metrics: {
          total_count: 1,
          total_inflows: 0,
          total_outflows: 155,
          net_result: -155,
          total_transfers: 0,
          transfers_included_in_balance: false,
        },
        filters: {},
      },
    });
    fireEvent.change(screen.getByLabelText("Conta ou Cartão"), {
      target: { value: "" },
    });
    await waitFor(() => {
      const bar = screen.getByTestId("lancamentos-summary-bar");
      expect(within(bar).getByText("1 lançamento")).toBeInTheDocument();
      expect(within(bar).queryByText("Transferências")).not.toBeInTheDocument();
    });
  });

  it("inclui coluna Saldo após Valor na exportação CSV", async () => {
    let capturedBlob: Blob | null = null;
    const origCreateObjectURL = URL.createObjectURL;
    const origRevokeObjectURL = URL.revokeObjectURL;
    URL.createObjectURL = vi.fn((blob: Blob) => {
      capturedBlob = blob;
      return "blob:mock-csv";
    });
    URL.revokeObjectURL = vi.fn();
    const clickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => undefined);

    mockGet.mockResolvedValueOnce({
      data: {
        rows: [MOCK_ROWS[0], { ...MOCK_ROWS[1], running_balance: null }],
        deps: MOCK_DEPS,
        metrics: MOCK_METRICS,
        filters: {},
      },
    });

    try {
      render(<FinancasEntriesView />);
      await waitFor(() => {
        expect(screen.getByText("Conta de Luz")).toBeInTheDocument();
      });

      fireEvent.click(screen.getByRole("button", { name: "Exportar CSV" }));
      expect(capturedBlob).not.toBeNull();
      const csvText = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result || ""));
        reader.onerror = () => reject(reader.error);
        reader.readAsText(capturedBlob as Blob);
      });
      const lines = csvText.replace(/^\uFEFF/, "").split("\n");
      expect(lines[0]).toContain('"Valor";"Saldo";"Categoria"');
      expect(lines[1]).toContain('"155,00";"-155,00"');
      expect(lines[2]).toContain('"1.000,00";""');
    } finally {
      URL.createObjectURL = origCreateObjectURL;
      URL.revokeObjectURL = origRevokeObjectURL;
      clickSpy.mockRestore();
    }
  });

  it("desabilita o botão Imprimir quando não há lançamentos filtrados", async () => {
    mockGet.mockResolvedValueOnce({
      data: {
        rows: [],
        deps: MOCK_DEPS,
        metrics: {},
        filters: {},
      },
    });

    render(<FinancasEntriesView />);

    await waitFor(() => {
      expect(screen.getByText("Nenhum lançamento encontrado")).toBeInTheDocument();
    });

    const printBtn = screen.getByRole("button", { name: "Imprimir" });
    expect(printBtn).toBeDisabled();
    expect(printBtn).toHaveAttribute("title", "Nenhum lançamento para imprimir");
  });

  it("gera relatório PDF com os filtros ativos e abre em nova aba sem chamar window.print()", async () => {
    const printSpy = vi.spyOn(window, "print").mockImplementation(() => {});
    const fakePopup = {
      closed: false,
      location: { href: "" },
      close: vi.fn(),
    } as unknown as Window;
    const openSpy = vi.spyOn(window, "open").mockReturnValue(fakePopup);
    const origCreateObjectURL = URL.createObjectURL;
    const origRevokeObjectURL = URL.revokeObjectURL;
    const createObjectUrlSpy = vi.fn(() => "blob:mock-pdf");
    const revokeSpy = vi.fn();
    URL.createObjectURL = createObjectUrlSpy;
    URL.revokeObjectURL = revokeSpy;

    try {
      mockGet.mockImplementation((url: string, config?: any) => {
        if (url === "/api/v1/workspaces/ws-1/financas/settlements/report.pdf") {
          void config;
          return Promise.resolve({
            data: new Blob(["%PDF-1.4 mock"], { type: "application/pdf" }),
          });
        }
        return Promise.resolve({
          data: {
            rows: MOCK_ROWS,
            deps: MOCK_DEPS,
            metrics: {},
            filters: {},
          },
        });
      });

      render(<FinancasEntriesView />);

      await waitFor(() => {
        expect(screen.getByText("Conta de Luz")).toBeInTheDocument();
      });

      // Aplica filtros: aba Despesas + Conta Principal + busca "Luz"
      const tablist = screen.getByRole("tablist", { name: "Tipos de lançamentos" });
      fireEvent.click(within(tablist).getByRole("tab", { name: "Despesas" }));
      fireEvent.change(screen.getByLabelText("Conta ou Cartão"), {
        target: { value: "acc-1" },
      });
      const searchInput = screen.getByPlaceholderText(
        "Descrição, código, documento ou favorecido"
      );
      fireEvent.change(searchInput, { target: { value: "Luz" } });
      fireEvent.click(screen.getByRole("button", { name: "Pesquisar" }));

      await waitFor(() => {
        expect(mockGet).toHaveBeenCalledWith(
          "/api/v1/workspaces/ws-1/financas/settlements",
          expect.objectContaining({
            params: expect.objectContaining({
              tab: "payable",
              account_id: "acc-1",
              q: "Luz",
            }),
          })
        );
      });

      const printBtn = screen.getByRole("button", { name: "Imprimir" });
      expect(printBtn).not.toBeDisabled();
      fireEvent.click(printBtn);

      await waitFor(() => {
        expect(mockGet).toHaveBeenCalledWith(
          "/api/v1/workspaces/ws-1/financas/settlements/report.pdf",
          expect.objectContaining({
            responseType: "blob",
            params: expect.objectContaining({
              tab: "payable",
              account_id: "acc-1",
              q: "Luz",
            }),
          })
        );
      });

      expect(printSpy).not.toHaveBeenCalled();
      expect(openSpy).toHaveBeenCalledWith("", "_blank");
      expect(createObjectUrlSpy).toHaveBeenCalledTimes(1);
      expect(fakePopup.location.href).toBe("blob:mock-pdf");
      expect(fakePopup.close).not.toHaveBeenCalled();
    } finally {
      URL.createObjectURL = origCreateObjectURL;
      URL.revokeObjectURL = origRevokeObjectURL;
      printSpy.mockRestore();
      openSpy.mockRestore();
    }
  });

  it("fecha a aba pré-aberta e exibe mensagem de erro se falhar ao gerar o PDF", async () => {
    const fakePopup = {
      closed: false,
      location: { href: "" },
      close: vi.fn(),
    } as unknown as Window;
    const openSpy = vi.spyOn(window, "open").mockReturnValue(fakePopup);

    try {
      mockGet.mockImplementation((url: string) => {
        if (url === "/api/v1/workspaces/ws-1/financas/settlements/report.pdf") {
          return Promise.reject({
            response: { data: { detail: "Falha ao renderizar PDF" } },
          });
        }
        return Promise.resolve({
          data: {
            rows: MOCK_ROWS,
            deps: MOCK_DEPS,
            metrics: {},
            filters: {},
          },
        });
      });

      render(<FinancasEntriesView />);

      await waitFor(() => {
        expect(screen.getByText("Conta de Luz")).toBeInTheDocument();
      });

      fireEvent.click(screen.getByRole("button", { name: "Imprimir" }));

      await waitFor(() => {
        expect(screen.getByText("Falha ao renderizar PDF")).toBeInTheDocument();
      });
      expect(fakePopup.close).toHaveBeenCalledTimes(1);
    } finally {
      openSpy.mockRestore();
    }
  });

  it("compacta colunas curtas com w-px whitespace-nowrap e mantém colunas textuais fluidas nos modos compacto e Detalhar", async () => {
    render(<FinancasEntriesView />);

    await waitFor(() => {
      expect(screen.getByText("Conta de Luz")).toBeInTheDocument();
    });

    const assertWidths = (compactLabels: string[], fluidLabels: string[]) => {
      const table = screen.getByRole("table");
      const ths = within(table).getAllByRole("columnheader");
      const tds = within(within(table).getAllByRole("row")[1]).getAllByRole("cell");
      const labels = ths.map((th) => th.textContent?.trim() || "");

      for (const label of compactLabels) {
        const idx = labels.indexOf(label);
        expect(idx, `coluna compacta ${label}`).toBeGreaterThanOrEqual(0);
        expect(ths[idx].className).toContain("w-px");
        expect(ths[idx].className).toContain("whitespace-nowrap");
        expect(tds[idx].className).toContain("w-px");
        expect(tds[idx].className).toContain("whitespace-nowrap");
      }

      for (const label of fluidLabels) {
        const idx = labels.indexOf(label);
        expect(idx, `coluna fluida ${label}`).toBeGreaterThanOrEqual(0);
        expect(ths[idx].className).not.toContain("w-px");
        expect(tds[idx].className).not.toContain("w-px");
      }
    };

    assertWidths(
      ["Data", "Tipo", "Conta", "Valor", "Saldo", "Ações"],
      ["Descrição", "Cliente / Fornecedor"]
    );

    fireEvent.click(screen.getByRole("switch", { name: "Detalhar" }));

    assertWidths(
      [
        "Data",
        "Tipo",
        "Conta",
        "Baixa",
        "Forma de Pagamento",
        "Título / Vencimento",
        "Valor",
        "Saldo",
        "Ações",
      ],
      ["Descrição", "Cliente / Fornecedor", "Categoria / Centro de Custo", "Observações"]
    );
  });
});
