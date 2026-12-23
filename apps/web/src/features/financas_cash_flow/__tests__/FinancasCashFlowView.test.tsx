import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FinancasCashFlowView } from "../FinancasCashFlowView";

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

vi.mock("@/core/router", () => ({
  useRouter: () => ({ navigate: vi.fn(), segments: ["fin", "fluxo"], path: "/fin/fluxo" }),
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

const CASH_FLOW_PAYLOAD = {
  rows: [
    {
      uid: "cf-1",
      movement_date: "2026-12-10",
      regime: "realized",
      status_label: "Realizado",
      direction: "in",
      description: "Recebimento Contrato",
      code: "CR-001",
      document_number: "NF-10",
      party_name: "Cliente Beta",
      category_name: "Receitas",
      cost_center_name: "Matriz",
      account_name: "Banco Itaú",
      payment_method_name: "PIX",
      amount: 1500,
      running_balance: 2500,
    },
  ],
  daily_summary: [
    {
      date: "2026-12-10",
      inflows: 1500,
      outflows: 500,
      net: 1000,
      closing_balance: 2500,
    },
  ],
  metrics: {
    opening_balance: 1000,
    realized_inflows: 1500,
    realized_outflows: 500,
    projected_inflows: 0,
    projected_outflows: 0,
    total_inflows: 1500,
    total_outflows: 500,
    net_result: 1000,
    realized_net_result: 1000,
    closing_realized_balance: 2500,
    closing_projected_balance: 2500,
    movements_count: 1,
  },
  deps: {
    accounts: [{ id: "acc-1", name: "Banco Itaú", account_type_label: "Conta Corrente" }],
    categories: [{ id: "cat-1", code: "1.1", name: "Receitas", level: 1 }],
    cost_centers: [{ id: "cc-1", code: "CC-1", name: "Matriz" }],
  },
  filters: {
    date_from: "2026-12-01",
    date_to: "2026-12-31",
  },
};

describe("FinancasCashFlowView (/fin/fluxo)", () => {
  beforeEach(() => {
    window.history.pushState({}, "", "/fin/fluxo");
    window.localStorage.clear();
    mockGet.mockReset();
    mockGet.mockResolvedValue({ data: CASH_FLOW_PAYLOAD });
  });

  afterEach(() => {
    cleanup();
  });

  it("compacta Data e colunas curtas com w-px whitespace-nowrap nos modos Analítico e Diário", async () => {
    render(<FinancasCashFlowView />);

    await waitFor(() => {
      expect(screen.getByText("Recebimento Contrato")).toBeInTheDocument();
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

    // Modo Analítico (padrão)
    assertWidths(
      ["Data", "Regime / Status", "Conta / Carteira", "Valor (R$)", "Saldo Acumulado"],
      ["Descrição & Código", "Favorecido / Cliente", "Categoria & Centro de Custo"]
    );

    // Alternar para Evolução Diária
    fireEvent.click(screen.getByRole("button", { name: /Evolução Diária/i }));

    assertWidths(
      ["Data"],
      [
        "Entradas do Dia (+)",
        "Saídas do Dia (-)",
        "Resultado do Dia",
        "Saldo Final Acumulado",
      ]
    );
  });
});
