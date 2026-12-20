import React from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FinancasOverviewView } from "../FinancasOverviewView";

const mockGet = vi.fn();
const mockNavigate = vi.fn();

vi.mock("@/lib/api-client", () => ({
  AXIOS_INSTANCE: {
    get: (...args: any[]) => mockGet(...args),
  },
}));

vi.mock("@/core/router", () => ({
  useRouter: () => ({
    pathname: "/fin/inicio",
    search: "",
    segments: ["fin", "inicio"],
    navigate: mockNavigate,
  }),
}));

vi.mock("@/features/workspaces/WorkspaceContext", () => {
  const ctx = {
    activeWorkspace: {
      id: "ws-fin-ov-1",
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

const SAMPLE_OVERVIEW = {
  generated_at: "2026-12-20T15:00:00Z",
  receivable: {
    overdue: 231720.29,
    due_today: 0,
    rest_of_month: 500,
    overdue_count: 3,
    due_today_count: 0,
    rest_of_month_count: 2,
    today_iso: "2026-12-20",
    tomorrow_iso: "2026-12-21",
    month_end_iso: "2026-12-31",
  },
  payable: {
    overdue: 1088132.45,
    due_today: 2861,
    rest_of_month: 8470.05,
    overdue_count: 4,
    due_today_count: 1,
    rest_of_month_count: 2,
    today_iso: "2026-12-20",
    tomorrow_iso: "2026-12-21",
    month_end_iso: "2026-12-31",
  },
  accounts_total_balance: 15200.5,
  accounts: [
    {
      id: "acc-1",
      name: "MM_MERCADO_PAGO",
      account_type: "checking",
      account_type_label: "Conta corrente",
      current_balance: 10000,
      pending_outflows: 0,
      color: "#0ea5e9",
      is_default: true,
      status: true,
    },
    {
      id: "acc-2",
      name: "MFIBER_CORA",
      account_type: "checking",
      account_type_label: "Conta corrente",
      current_balance: 5200.5,
      pending_outflows: 0,
      color: "#ec4899",
      is_default: false,
      status: true,
    },
    {
      id: "acc-3",
      name: "CARTAO_CORA",
      account_type: "credit_card",
      account_type_label: "Cartão de crédito",
      current_balance: 0,
      pending_outflows: 4208.23,
      color: "#f43f5e",
      is_default: false,
      status: true,
    },
    {
      id: "acc-4",
      name: "CAIXA_ESPECIE",
      account_type: "cash",
      account_type_label: "Caixa físico",
      current_balance: 0,
      pending_outflows: 0,
      color: "#10b981",
      is_default: false,
      status: true,
    },
    {
      id: "acc-5",
      name: "CONTA_RESERVA",
      account_type: "savings",
      account_type_label: "Poupança",
      current_balance: 0,
      pending_outflows: 0,
      color: "#6366f1",
      is_default: false,
      status: true,
    },
  ],
  cash_flow_window: "7d",
  cash_flow_regime: "all",
  cash_flow_points: [
    { date: "2026-12-17", label: "17 dez", inflows: 0, outflows: 0, balance: 15200.5 },
    { date: "2026-12-18", label: "18 dez", inflows: 1000, outflows: 200, balance: 16000.5 },
    { date: "2026-12-19", label: "19 dez", inflows: 0, outflows: 0, balance: 16000.5 },
    { date: "2026-12-20", label: "20 dez", inflows: 500, outflows: 100, balance: 16400.5 },
    { date: "2026-12-21", label: "21 dez", inflows: 0, outflows: 0, balance: 16400.5 },
    { date: "2026-12-22", label: "22 dez", inflows: 0, outflows: 0, balance: 16400.5 },
    { date: "2026-12-23", label: "23 dez", inflows: 0, outflows: 0, balance: 16400.5 },
  ],
  revenue_window: "6m",
  revenue_points: [
    { key: "2026-07", label: "Jul/26", amount: 12000 },
    { key: "2026-08", label: "Ago/26", amount: 15000 },
    { key: "2026-09", label: "Set/26", amount: 9000 },
    { key: "2026-10", label: "Out/26", amount: 18500 },
    { key: "2026-11", label: "Nov/26", amount: 21000 },
    { key: "2026-12", label: "Dez/26", amount: 14000 },
  ],
};

function renderWithQuery(ui: React.ReactElement) {
  const qc = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
    },
  });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

describe("FinancasOverviewView (/fin/inicio)", () => {
  beforeEach(() => {
    window.localStorage.clear();
    mockGet.mockReset();
    mockNavigate.mockReset();
    mockGet.mockResolvedValue({ data: SAMPLE_OVERVIEW });
  });

  afterEach(() => {
    cleanup();
  });

  it("renderiza KPIs, contas financeiras com Carregar mais e os 2 gráficos SVG", async () => {
    renderWithQuery(<FinancasOverviewView />);

    expect(await screen.findByText(/231\.720,29/)).toBeInTheDocument();
    expect(screen.getByText(/1\.088\.132,45/)).toBeInTheDocument();
    expect(screen.getByTestId("accounts-total-balance").textContent).toContain("15.200,50");

    // Paginação: inicialmente 4 contas visíveis e botão Carregar mais
    expect(screen.getByText("MM_MERCADO_PAGO")).toBeInTheDocument();
    expect(screen.queryByText("CONTA_RESERVA")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Carregar mais" }));
    expect(screen.getByText("CONTA_RESERVA")).toBeInTheDocument();

    // Gráficos SVG renderizados
    expect(screen.getByRole("img", { name: "Gráfico de fluxo de caixa diário" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Gráfico de receitas e faturamento" })).toBeInTheDocument();
  });

  it("mascara valores ao ativar Ocultar valores e persiste no localStorage", async () => {
    renderWithQuery(<FinancasOverviewView />);
    await screen.findByText(/231\.720,29/);

    fireEvent.click(screen.getByRole("button", { name: /Ocultar valores/i }));

    expect(window.localStorage.getItem("softforge_financas_hide_values_ws-fin-ov-1")).toBe("1");
    expect(screen.getByTestId("accounts-total-balance").textContent).toBe("R$ •••••");
    expect(screen.getByRole("button", { name: /Mostrar valores/i })).toBeInTheDocument();
    expect(screen.queryByText(/231\.720,29/)).not.toBeInTheDocument();
  });

  it("alterna escopo no dropdown A receber e a pagar e dispara navegação correta", async () => {
    renderWithQuery(<FinancasOverviewView />);
    await screen.findByText(/231\.720,29/);

    const select = screen.getByLabelText("Filtrar visualização de contas");
    fireEvent.change(select, { target: { value: "receivable" } });
    expect(screen.getByText("A receber")).toBeInTheDocument();
    expect(screen.queryByText("A pagar")).not.toBeInTheDocument();

    fireEvent.change(select, { target: { value: "payable" } });
    expect(screen.getByText("A pagar")).toBeInTheDocument();
    expect(screen.queryByText("A receber")).not.toBeInTheDocument();

    fireEvent.change(select, { target: { value: "all" } });

    // Cliques de ação e navegação
    fireEvent.click(screen.getByRole("button", { name: /Nova receita/i }));
    expect(mockNavigate).toHaveBeenCalledWith("/fin/receber?action=new");

    fireEvent.click(screen.getByRole("button", { name: /Nova despesa/i }));
    expect(mockNavigate).toHaveBeenCalledWith("/fin/pagar?action=new");

    fireEvent.click(screen.getByRole("button", { name: /Relação de contas a receber\/pagar/i }));
    expect(mockNavigate).toHaveBeenCalledWith("/fin/fluxo");

    fireEvent.click(screen.getByText("MM_MERCADO_PAGO").closest("button")!);
    expect(mockNavigate).toHaveBeenCalledWith("/fin/extrato?account_id=acc-1");

    const overdueRecBtn = screen.getByText(/231\.720,29/).closest("button")!;
    fireEvent.click(overdueRecBtn);
    expect(mockNavigate).toHaveBeenCalledWith("/fin/receber?status_tab=overdue&period=all");
  });

  it("dispara refetch ao clicar em Atualizar gráfico", async () => {
    renderWithQuery(<FinancasOverviewView />);
    await screen.findByText(/231\.720,29/);
    expect(mockGet).toHaveBeenCalledTimes(1);

    const refreshButtons = screen.getAllByRole("button", { name: /Atualizar gráfico/i });
    fireEvent.click(refreshButtons[0]);

    await waitFor(() => {
      expect(mockGet).toHaveBeenCalledTimes(2);
    });
  });
});
