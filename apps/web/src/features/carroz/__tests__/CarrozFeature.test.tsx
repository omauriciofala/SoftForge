import React from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/core/i18n";
import { RouterProvider } from "@/core/router";
import { carrozApi, isCarrozHostname, type CarrozPublicVehicleDetailResponse } from "../carrozApi";
import { CarrozView } from "../CarrozView";
import { PublicCarrozPortalPage } from "../PublicCarrozPortalPage";

const mockAuthState: {
  user: { id: string; full_name: string; email: string; is_superuser: boolean } | null;
} = {
  user: {
    id: "user-1",
    full_name: "Carlos Revenda",
    email: "carlos@carroz.dev",
    is_superuser: false,
  },
};

const mockWorkspace = {
  id: "ws-carroz-1",
  name: "Prime Motors",
  slug: "prime-motors",
  owner_id: "user-1",
  role: "owner" as const,
  created_at: "2026-12-14T10:00:00Z",
};

vi.mock("@/features/auth/AuthContext", () => ({
  useAuth: () => ({
    user: mockAuthState.user,
    isLoading: false,
    login: vi.fn(),
    logout: vi.fn(),
    refreshUser: vi.fn(),
  }),
  AuthProvider: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}));

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({
    activeWorkspace: mockWorkspace,
    workspaces: [mockWorkspace],
    isLoading: false,
    hasInitialized: true,
    setActiveWorkspace: vi.fn(),
    createWorkspace: vi.fn(),
    refreshWorkspaces: vi.fn(),
  }),
  useOptionalWorkspaces: () => ({
    activeWorkspace: mockWorkspace,
    workspaces: [mockWorkspace],
    isLoading: false,
    hasInitialized: true,
    setActiveWorkspace: vi.fn(),
    createWorkspace: vi.fn(),
    refreshWorkspaces: vi.fn(),
  }),
}));

function renderWithProviders(ui: React.ReactNode, initialPath = "/") {
  window.history.replaceState({}, "", initialPath);
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <I18nProvider>
        <RouterProvider>{ui}</RouterProvider>
      </I18nProvider>
    </QueryClientProvider>
  );
}

describe("Carroz — White-label, Vitrine Suíça Monocromática e Painel Tabler", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockAuthState.user = {
      id: "user-1",
      full_name: "Carlos Revenda",
      email: "carlos@carroz.dev",
      is_superuser: false,
    };
  });

  afterEach(() => {
    cleanup();
  });

  it("identifica corretamente hostnames white-label carroz e dev-carroz", () => {
    expect(isCarrozHostname("carroz.redepronta.com")).toBe(true);
    expect(isCarrozHostname("dev-carroz.redepronta.com")).toBe(true);
    expect(isCarrozHostname("carroz.agy1.redepronta.com:443")).toBe(true);
    expect(isCarrozHostname("sf.redepronta.com")).toBe(false);
    expect(isCarrozHostname("dev-sf.redepronta.com")).toBe(false);
  });

  it("renderiza marketplace público na raiz e envia proposta na página do veículo", async () => {
    mockAuthState.user = null;

    vi.spyOn(carrozApi, "getPublicMarketplace").mockResolvedValue({
      total: 1,
      page: 1,
      page_size: 24,
      brands: ["Toyota"],
      states: ["MA"],
      items: [
        {
          id: "veh-1",
          slug: "toyota-corolla-2023",
          vehicle_type: "carros",
          brand: "Toyota",
          model: "Corolla",
          version: "XEi 2.0",
          manufacture_year: 2022,
          model_year: 2023,
          color: "Preto",
          fuel: "Flex",
          transmission: "Automático",
          mileage_km: 28000,
          fipe_price_cents: 13500000,
          asking_price_cents: 13200000,
          cover_photo_url: "/api/v1/public/carroz/photos/p1",
          store_name: "Prime Motors",
          store_slug: "prime-motors",
          store_city: "Imperatriz",
          store_state: "MA",
          store_whatsapp: "5599999998888",
        },
      ],
    });

    const detailPayload: CarrozPublicVehicleDetailResponse = {
      vehicle: {
        id: "veh-1",
        slug: "toyota-corolla-2023",
        vehicle_type: "carros",
        brand: "Toyota",
        model: "Corolla",
        version: "XEi 2.0",
        manufacture_year: 2022,
        model_year: 2023,
        color: "Preto",
        fuel: "Flex",
        transmission: "Automático",
        mileage_km: 28000,
        fipe_price_cents: 13500000,
        asking_price_cents: 13200000,
        cover_photo_url: "/api/v1/public/carroz/photos/p1",
        store_name: "Prime Motors",
        store_slug: "prime-motors",
        store_city: "Imperatriz",
        store_state: "MA",
        store_whatsapp: "5599999998888",
      },
      fipe_code: "002111-3",
      fipe_reference_month: "dezembro de 2026",
      description: "Único dono, revisões em concessionária.",
      photos: ["/api/v1/public/carroz/photos/p1"],
      store: {
        id: "st-1",
        name: "Prime Motors",
        slug: "prime-motors",
        whatsapp: "5599999998888",
        city: "Imperatriz",
        state: "MA",
        available_count: 1,
      },
    };

    const getVehicleSpy = vi
      .spyOn(carrozApi, "getPublicVehicle")
      .mockResolvedValue(detailPayload);
    const sendLeadSpy = vi
      .spyOn(carrozApi, "sendPublicLead")
      .mockResolvedValue({ lead_id: "lead-1" });

    renderWithProviders(<PublicCarrozPortalPage />, "/");

    await waitFor(() => {
      expect(screen.getByText(/Corolla/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/Prime Motors/i)).toBeInTheDocument();

    fireEvent.click(screen.getByText(/Corolla/i));

    await waitFor(() => {
      expect(getVehicleSpy).toHaveBeenCalledWith("prime-motors", "toyota-corolla-2023");
      expect(screen.getByText(/002111-3/)).toBeInTheDocument();
    });

    fireEvent.change(screen.getByPlaceholderText("Seu nome"), {
      target: { value: "João Silva" },
    });
    fireEvent.change(screen.getByPlaceholderText("(99) 99999-9999"), {
      target: { value: "99999998877" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Enviar" }));

    await waitFor(() => {
      expect(sendLeadSpy).toHaveBeenCalledTimes(1);
      expect(screen.getByText("Contato enviado")).toBeInTheDocument();
    });
  });

  it("renderiza painel Tabler CarrozView com estoque e margem", async () => {
    vi.spyOn(carrozApi, "getStore").mockResolvedValue({
      id: "st-1",
      workspace_id: "ws-carroz-1",
      name: "Prime Motors",
      slug: "prime-motors",
      status: "active",
      is_marketplace_visible: true,
      created_at: "2026-12-14T10:00:00Z",
      updated_at: "2026-12-14T10:00:00Z",
    });
    vi.spyOn(carrozApi, "listVehicles").mockResolvedValue([
      {
        id: "veh-1",
        workspace_id: "ws-carroz-1",
        store_id: "st-1",
        slug: "honda-civic-2021",
        status: "available",
        vehicle_type: "carros",
        brand: "Honda",
        model: "Civic",
        version: "Touring",
        manufacture_year: 2021,
        model_year: 2021,
        mileage_km: 41000,
        asking_price_cents: 14500000,
        acquisition_cost_cents: 12800000,
        preparation_costs_cents: 200000,
        total_cost_cents: 13000000,
        estimated_net_margin_cents: 1500000,
        photos: [],
        created_at: "2026-12-14T10:00:00Z",
        updated_at: "2026-12-14T10:00:00Z",
      },
    ]);
    vi.spyOn(carrozApi, "listLeads").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listProposals").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listSales").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listExternalSources").mockResolvedValue([]);

    renderWithProviders(<CarrozView />, "/carroz/painel");

    await waitFor(() => {
      expect(screen.getByText(/Honda Civic Touring/)).toBeInTheDocument();
    });
    expect(screen.getByText("Disponível")).toBeInTheDocument();
  });

  it("renderiza aba Vitrines Externas, cadastro em lote, Importação Assistida WAF e Garagem de Origem nos leads", async () => {
    vi.spyOn(carrozApi, "getStore").mockResolvedValue({
      id: "st-1",
      workspace_id: "ws-carroz-1",
      name: "Prime Motors",
      slug: "prime-motors",
      status: "active",
      is_marketplace_visible: true,
      created_at: "2026-12-14T10:00:00Z",
      updated_at: "2026-12-14T10:00:00Z",
    });

    vi.spyOn(carrozApi, "listVehicles").mockResolvedValue([
      {
        id: "veh-own",
        workspace_id: "ws-carroz-1",
        store_id: "st-1",
        slug: "vw-polo-2023",
        status: "available",
        vehicle_type: "carros",
        brand: "Volkswagen",
        model: "Polo",
        manufacture_year: 2023,
        model_year: 2023,
        mileage_km: 12000,
        asking_price_cents: 8500000,
        acquisition_cost_cents: 7600000,
        preparation_costs_cents: 0,
        total_cost_cents: 7600000,
        estimated_net_margin_cents: 900000,
        photos: [],
        created_at: "2026-12-14T10:00:00Z",
        updated_at: "2026-12-14T10:00:00Z",
      },
      {
        id: "veh-ext",
        workspace_id: "ws-carroz-1",
        store_id: "st-1",
        slug: "toyota-hilux-2024",
        status: "available",
        vehicle_type: "carros",
        brand: "Toyota",
        model: "Hilux",
        manufacture_year: 2024,
        model_year: 2024,
        mileage_km: 15000,
        asking_price_cents: 28900000,
        acquisition_cost_cents: 0,
        preparation_costs_cents: 0,
        total_cost_cents: 0,
        estimated_net_margin_cents: 28900000,
        external_source_id: "src-meta",
        external_url: "https://www.metaveiculositz.com.br/multipla/hilux",
        external_source_summary: {
          id: "src-meta",
          name: "Meta Veículos Parceira",
          whatsapp: "5599911112222",
          city: "Imperatriz",
          state: "MA",
          source_url: "https://www.metaveiculositz.com.br/multipla",
          platform_hint: "multipla",
        },
        photos: [],
        created_at: "2026-12-14T10:00:00Z",
        updated_at: "2026-12-14T10:00:00Z",
      },
    ]);

    vi.spyOn(carrozApi, "listExternalSources").mockResolvedValue([
      {
        id: "src-meta",
        workspace_id: "ws-carroz-1",
        store_id: "st-1",
        source_url: "https://www.metaveiculositz.com.br/multipla",
        platform_hint: "multipla",
        name: "Meta Veículos Parceira",
        whatsapp: "5599911112222",
        city: "Imperatriz",
        state: "MA",
        sync_status: "blocked_waf",
        sync_error: "Site protegido por AWS WAF challenge.",
        vehicles_count: 1,
        auto_sync_daily: false,
        agent_profile: "agy",
        last_dev_task_id: "task-1",
        last_dev_task_code: "MTR-001",
        created_at: "2026-12-15T10:00:00Z",
        updated_at: "2026-12-15T10:00:00Z",
      },
    ]);

    vi.spyOn(carrozApi, "listLeads").mockResolvedValue([
      {
        id: "lead-ext-1",
        workspace_id: "ws-carroz-1",
        store_id: "st-1",
        vehicle_id: "veh-ext",
        vehicle_label: "Toyota Hilux 2024",
        vehicle_external_url: "https://www.metaveiculositz.com.br/multipla/hilux",
        external_source_summary: {
          id: "src-meta",
          name: "Meta Veículos Parceira",
          whatsapp: "5599911112222",
          city: "Imperatriz",
          state: "MA",
          source_url: "https://www.metaveiculositz.com.br/multipla",
          platform_hint: "multipla",
        },
        name: "Marcos Interessado",
        phone: "99988770000",
        source: "storefront",
        stage: "new",
        created_at: "2026-12-15T10:00:00Z",
        updated_at: "2026-12-15T10:00:00Z",
      },
    ]);
    vi.spyOn(carrozApi, "listProposals").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listSales").mockResolvedValue([]);

    const batchSpy = vi.spyOn(carrozApi, "createExternalSourcesBatch").mockResolvedValue({
      created: [],
      skipped_urls: [],
      dispatched_task_codes: ["PCAR-01"],
    });

    renderWithProviders(<CarrozView />, "/carroz/painel");

    await waitFor(() => {
      expect(screen.getByText(/Volkswagen Polo/)).toBeInTheDocument();
      expect(screen.getByText(/Toyota Hilux/)).toBeInTheDocument();
    });

    // Filtro de origem no Estoque
    fireEvent.click(screen.getByRole("button", { name: "Estoque Próprio" }));
    expect(screen.getByText(/Volkswagen Polo/)).toBeInTheDocument();
    expect(screen.queryByText(/Toyota Hilux/)).not.toBeInTheDocument();

    // Aba Vitrines Externas + Bloqueada WAF + Cadastro em Lote
    const vitrinesTabBtn = screen
      .getAllByRole("button", { name: "Vitrines Externas" })
      .find((btn) => btn.className.includes("rounded px-2.5"));
    expect(vitrinesTabBtn).toBeDefined();
    fireEvent.click(vitrinesTabBtn!);

    await waitFor(() => {
      expect(screen.getByText("Meta Veículos Parceira")).toBeInTheDocument();
      expect(screen.getAllByText("Bloqueada WAF").length).toBeGreaterThan(0);
    });

    fireEvent.click(screen.getByRole("button", { name: /Adicionar URLs/i }));
    fireEvent.change(screen.getByPlaceholderText(/imperatrizveiculoss/i), {
      target: { value: "https://pcarveiculos.com.br/Veiculos" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Cadastrar e Captar/i }));

    await waitFor(() => {
      expect(batchSpy).toHaveBeenCalledWith("ws-carroz-1", {
        urls: ["https://pcarveiculos.com.br/Veiculos"],
        agent_profile: "agy",
        auto_sync_daily: false,
        dispatch_now: true,
      });
    });

    // Aba Leads exibindo Garagem de Origem privada
    fireEvent.click(screen.getByRole("button", { name: "Leads" }));
    await waitFor(() => {
      expect(screen.getByText(/Garagem de Origem: Meta Veículos Parceira/i)).toBeInTheDocument();
    });
  });
});
