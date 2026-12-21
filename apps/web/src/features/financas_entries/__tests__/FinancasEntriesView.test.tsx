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
    { id: "cat-1", code: "2.1", name: "Energia", full_path: "Despesas › Energia", has_children: false },
  ],
  cost_centers: [{ id: "cc-1", code: "CC-1", name: "Matriz" }],
  parties: [{ id: "par-1", name: "CEMIG", trade_name: "CEMIG" }],
  payment_methods: [],
};

const MOCK_ROWS = [
  {
    id: "e-1",
    code: "CP-001",
    entry_type: "payable",
    description: "Conta de Luz",
    document_number: "NF-123",
    party_name: "CEMIG",
    account_id: "acc-1",
    account_name: "Conta Principal",
    category_name: "Energia",
    cost_center_name: "Matriz",
    competence_date: "2026-12-01",
    due_date: "2026-12-20",
    original_amount: 350.5,
    paid_amount: 0,
    balance_amount: 350.5,
    status: "pending",
    is_overdue: false,
    is_due_today: false,
    last_settlement_date: null,
    recurrence_type: "installment",
    installment_number: 1,
    installment_total: 3,
    allocations_count: 1,
    observations: "Referente ao escritório",
  },
  {
    id: "e-2",
    code: "TRF-001-S",
    entry_type: "transfer_out",
    description: "Aporte reserva",
    document_number: "TRF-001",
    party_name: "Para: Reserva",
    account_id: "acc-1",
    account_name: "Conta Principal",
    counterpart_account_id: "acc-2",
    counterpart_account_name: "Reserva",
    competence_date: "2026-12-10",
    due_date: "2026-12-10",
    original_amount: 1000.0,
    paid_amount: 1000.0,
    balance_amount: 0,
    status: "paid",
    is_overdue: false,
    is_due_today: false,
    last_settlement_date: "2026-12-10",
    recurrence_type: "single",
    installment_number: 1,
    installment_total: 1,
    allocations_count: 0,
    observations: null,
  },
];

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
        metrics: {},
        filters: {},
      },
    });
  });

  it("renderiza cabeçalho operacional, 5 abas, sem botão Importar e sem barra de totais", async () => {
    render(<FinancasEntriesView />);

    await waitFor(() => {
      expect(screen.getByText("Conta de Luz")).toBeInTheDocument();
    });

    expect(screen.getByRole("button", { name: /Adicionar/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Nova Despesa" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Nova Receita" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Nova Transferência" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Imprimir" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Exportar CSV" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Importar/i })).not.toBeInTheDocument();

    const tablist = screen.getByRole("tablist", { name: "Tipos de lançamentos" });
    expect(within(tablist).getByRole("tab", { name: "Todos" })).toBeInTheDocument();
    expect(within(tablist).getByRole("tab", { name: "Receitas" })).toBeInTheDocument();
    expect(within(tablist).getByRole("tab", { name: "Despesas" })).toBeInTheDocument();
    expect(within(tablist).getByRole("tab", { name: "Transferências" })).toBeInTheDocument();
    expect(within(tablist).getByRole("tab", { name: "Recorrentes" })).toBeInTheDocument();

    // Transferência consolidada origem -> destino
    expect(screen.getByText("Conta Principal → Reserva")).toBeInTheDocument();
    // Sufixo discreto de parcela 1/3
    expect(screen.getByText("(1/3)")).toBeInTheDocument();

    // Troca de aba chama backend com entry_type correto
    fireEvent.click(within(tablist).getByRole("tab", { name: "Transferências" }));
    await waitFor(() => {
      expect(mockGet).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/financas/entries",
        expect.objectContaining({
          params: expect.objectContaining({ entry_type: "transfers" }),
        })
      );
    });

    fireEvent.click(within(tablist).getByRole("tab", { name: "Recorrentes" }));
    await waitFor(() => {
      expect(mockGet).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/financas/entries",
        expect.objectContaining({
          params: expect.objectContaining({ entry_type: "recurring" }),
        })
      );
    });
  });

  it("toggle Detalhar exibe e oculta colunas extras na tabela", async () => {
    render(<FinancasEntriesView />);

    await waitFor(() => {
      expect(screen.getByText("Conta de Luz")).toBeInTheDocument();
    });

    expect(screen.queryByRole("columnheader", { name: "Competência" })).not.toBeInTheDocument();
    expect(screen.queryByRole("columnheader", { name: "Observações" })).not.toBeInTheDocument();

    const toggle = screen.getByRole("switch", { name: "Detalhar" });
    fireEvent.click(toggle);

    expect(screen.getByRole("columnheader", { name: "Categoria / Centro de Custo" })).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Competência" })).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Documento" })).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Pagamento" })).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Observações" })).toBeInTheDocument();
    expect(screen.getByText("NF-123")).toBeInTheDocument();
    expect(screen.getByText("Referente ao escritório")).toBeInTheDocument();
  });

  it("abre modais inline de Nova Despesa, Edição, Baixa e Transferência", async () => {
    render(<FinancasEntriesView />);

    await waitFor(() => {
      expect(screen.getByText("Conta de Luz")).toBeInTheDocument();
    });

    // Nova Despesa
    fireEvent.click(screen.getByRole("button", { name: "Nova Despesa" }));
    expect(screen.getByText("Preencha os dados financeiros do lançamento.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Cancelar" }));

    // Editar ao clicar na descrição
    fireEvent.click(screen.getByText("Conta de Luz"));
    expect(screen.getByText("Editar Despesa")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Cancelar" }));

    // Registrar Baixa
    fireEvent.click(screen.getByRole("button", { name: "Registrar baixa Conta de Luz" }));
    expect(screen.getByText("Confirmar Baixa")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Cancelar" }));

    // Nova Transferência
    fireEvent.click(screen.getByRole("button", { name: "Nova Transferência" }));
    expect(screen.getByText("Nova Transferência entre Contas")).toBeInTheDocument();
  });
});
