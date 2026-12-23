import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FinancasStatementView } from "../FinancasStatementView";

const mockGet = vi.fn();
const mockPost = vi.fn();

vi.mock("@/lib/api-client", () => ({
  AXIOS_INSTANCE: {
    get: (...args: any[]) => mockGet(...args),
    post: (...args: any[]) => mockPost(...args),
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

vi.mock("@/features/storage/EntityAttachments", () => ({
  EntityAttachments: ({ title }: { title?: string }) => (
    <div data-testid="entity-attachments-mock">{title || "Anexos"}</div>
  ),
}));

const STATEMENT_PAYLOAD = {
  rows: [],
  metrics: {
    opening_balance: 1000,
    total_inflows: 0,
    total_outflows: 0,
    net_period: 0,
    closing_balance: 1000,
    total_movements: 0,
  },
  deps: {
    accounts: [
      { id: "acc-1", name: "Banco Itaú", account_type_label: "Conta Corrente" },
      { id: "acc-2", name: "Caixa Interno", account_type_label: "Caixa" },
    ],
    categories: [
      { id: "cat-in", code: "1.1", name: "Receitas", category_type: "income" },
      { id: "cat-out", code: "3.1", name: "Despesas", category_type: "expense" },
    ],
    cost_centers: [{ id: "cc-1", code: "CC-01", name: "Matriz" }],
    payment_methods: [{ id: "pm-1", name: "PIX" }],
  },
};

describe("FinancasStatementView (Modals de Transferência e Movimentação Avulsa)", () => {
  beforeEach(() => {
    window.history.pushState({}, "", "/fin/extrato");
    window.localStorage.clear();
    mockGet.mockReset();
    mockPost.mockReset();
    mockGet.mockResolvedValue({ data: STATEMENT_PAYLOAD });
  });

  afterEach(() => {
    cleanup();
  });

  it("abre modal de Transferência, valida contas iguais e envia POST quando válido", async () => {
    mockPost.mockResolvedValueOnce({
      data: { message: "Transferência realizada com sucesso!" },
    });

    render(<FinancasStatementView />);

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Transferência/i })).toBeTruthy();
    });

    fireEvent.click(screen.getByRole("button", { name: /Transferência/i }));

    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("Transferência entre Contas / Carteiras")).toBeTruthy();

    // Troca Conta de Destino para a mesma da origem (acc-1 -> Banco Itaú)
    const comboboxes = within(dialog).getAllByRole("combobox");
    fireEvent.click(comboboxes[1]);
    fireEvent.click(within(dialog).getByRole("button", { name: /Banco Itaú/i }));

    const amountInput = within(dialog).getByLabelText("Valor (R$)") as HTMLInputElement;
    fireEvent.change(amountInput, { target: { value: "500,00" } });

    fireEvent.click(within(dialog).getByRole("button", { name: /^Transferir$/i }));

    await waitFor(() => {
      expect(within(dialog).getByRole("alert").textContent).toContain(
        "Selecione contas de origem e destino diferentes."
      );
    });
    expect(mockPost).not.toHaveBeenCalled();

    // Seleciona conta de destino diferente (Caixa Interno)
    fireEvent.click(comboboxes[1]);
    fireEvent.click(within(dialog).getByRole("button", { name: /Caixa Interno/i }));

    fireEvent.click(within(dialog).getByRole("button", { name: /^Transferir$/i }));

    await waitFor(() => {
      expect(mockPost).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-fin-1/financas/accounts/transfer",
        expect.objectContaining({
          from_account_id: "acc-1",
          to_account_id: "acc-2",
          amount: 500,
        })
      );
    });

    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
  });

  it("abre modals de Entrada Avulsa e Saída Avulsa, envia POST e fecha em sucesso", async () => {
    mockPost.mockResolvedValue({
      data: { message: "Movimentação registrada com sucesso!" },
    });

    render(<FinancasStatementView />);

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Entrada Avulsa/i })).toBeTruthy();
    });

    // Entrada Avulsa
    fireEvent.click(screen.getByRole("button", { name: /Entrada Avulsa/i }));
    let dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("Registrar Entrada Avulsa em Conta / Caixa")).toBeTruthy();

    fireEvent.change(within(dialog).getByLabelText("Descrição"), {
      target: { value: "Rendimento CDB" },
    });
    fireEvent.change(within(dialog).getByLabelText("Valor (R$)"), {
      target: { value: "120,50" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: /Confirmar no Extrato/i }));

    await waitFor(() => {
      expect(mockPost).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-fin-1/financas/statement/direct-movement",
        expect.objectContaining({
          direction: "in",
          account_id: "acc-1",
          description: "Rendimento CDB",
          amount: 120.5,
        })
      );
    });

    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });

    // Saída Avulsa
    fireEvent.click(screen.getByRole("button", { name: /Saída Avulsa/i }));
    dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("Registrar Saída Avulsa de Conta / Caixa")).toBeTruthy();

    fireEvent.change(within(dialog).getByLabelText("Descrição"), {
      target: { value: "Tarifa Bancária" },
    });
    fireEvent.change(within(dialog).getByLabelText("Valor (R$)"), {
      target: { value: "35,00" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: /Confirmar no Extrato/i }));

    await waitFor(() => {
      expect(mockPost).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-fin-1/financas/statement/direct-movement",
        expect.objectContaining({
          direction: "out",
          account_id: "acc-1",
          description: "Tarifa Bancária",
          amount: 35,
        })
      );
    });

    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
  });

  it("compacta Data da Baixa e colunas curtas com w-px whitespace-nowrap mantendo colunas textuais fluidas", async () => {
    mockGet.mockResolvedValueOnce({
      data: {
        ...STATEMENT_PAYLOAD,
        rows: [
          {
            settlement_id: "stmt-1",
            entry_id: "entry-1",
            movement_date: "2026-12-10",
            account_name: "Banco Itaú",
            payment_method_name: "PIX",
            description: "Pagamento Fornecedor",
            code: "CP-001",
            document_ref: "NF-99",
            party_name: "Fornecedor Alpha",
            category_name: "Despesas",
            cost_center_name: "Matriz",
            direction: "out",
            amount: 250,
            fee_amount: 0,
            running_balance: 750,
            allocations: [],
          },
        ],
      },
    });

    render(<FinancasStatementView />);

    await waitFor(() => {
      expect(screen.getByText("Pagamento Fornecedor")).toBeTruthy();
    });

    const table = screen.getByRole("table");
    const ths = within(table).getAllByRole("columnheader");
    const tds = within(within(table).getAllByRole("row")[1]).getAllByRole("cell");
    const labels = ths.map((th) => th.textContent?.trim() || "");

    for (const label of [
      "Data da Baixa",
      "Conta / Carteira",
      "Valor Efetivado",
      "Saldo Após Mov.",
      "Ações",
    ]) {
      const idx = labels.indexOf(label);
      expect(idx, `coluna compacta ${label}`).toBeGreaterThanOrEqual(0);
      expect(ths[idx].className).toContain("w-px");
      expect(ths[idx].className).toContain("whitespace-nowrap");
      expect(tds[idx].className).toContain("w-px");
      expect(tds[idx].className).toContain("whitespace-nowrap");
    }

    for (const label of [
      "Histórico & Documento",
      "Favorecido / Origem",
      "Classificação",
    ]) {
      const idx = labels.indexOf(label);
      expect(idx, `coluna fluida ${label}`).toBeGreaterThanOrEqual(0);
      expect(ths[idx].className).not.toContain("w-px");
      expect(tds[idx].className).not.toContain("w-px");
    }
  });
});
