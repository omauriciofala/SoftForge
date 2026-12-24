import React from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/core/i18n";
import { RouterProvider } from "@/core/router";
import { carrozApi, getCarrozStorefrontUrl } from "../carrozApi";
import { CarrozView } from "../CarrozView";
import { VehicleFormDrawer } from "../components/VehicleFormDrawer";
import { SLICE_SETTINGS } from "../settings";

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

describe("Carroz — App Interno SoftForge (sf-design) e Moderação Global SaaS", () => {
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

  it("exibe aba Moderação Global apenas para superuser no App Carroz interno e permite suspender revenda", async () => {
    mockAuthState.user = {
      id: "admin-1",
      full_name: "Superadmin SoftForge",
      email: "admin@sf.redepronta.com",
      is_superuser: true,
    };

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
    vi.spyOn(carrozApi, "listVehicles").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listLeads").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listProposals").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listSales").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listExternalSources").mockResolvedValue([]);
    vi.spyOn(carrozApi, "adminListStores").mockResolvedValue([
      {
        id: "st-2",
        workspace_id: "ws-carroz-2",
        name: "Auto Sul",
        slug: "auto-sul",
        city: "Curitiba",
        state: "PR",
        status: "active",
        is_marketplace_visible: true,
        vehicles_total: 12,
        available_total: 8,
        created_at: "2026-12-14T10:00:00Z",
      },
    ]);

    renderWithProviders(<CarrozView />, "/carroz/painel");

    const modTab = await screen.findByRole("button", { name: "Moderação" });
    fireEvent.click(modTab);

    await waitFor(() => {
      expect(screen.getByText("Auto Sul")).toBeInTheDocument();
      expect(screen.getByText("/auto-sul")).toBeInTheDocument();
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
      expect(screen.getByText(/HONDA CIVIC TOURING/)).toBeInTheDocument();
    });
    expect(screen.getByText("Disponível")).toBeInTheDocument();

    // Garante que o item de menu público "Vitrine" foi removido das ações do veículo
    const actionTriggers = screen.getAllByRole("button");
    const menuTrigger = actionTriggers[actionTriggers.length - 1];
    fireEvent.click(menuTrigger);
    expect(screen.queryByText("Vitrine")).not.toBeInTheDocument();

    // Aba Loja não exibe mais o toggle público de marketplace
    fireEvent.click(screen.getByRole("button", { name: "Loja" }));
    expect(screen.queryByText("Exibir no marketplace geral")).not.toBeInTheDocument();
  });

  it("VehicleFormDrawer prefere photo.url autenticado em vez de photo.public_url", async () => {
    vi.spyOn(carrozApi, "getFipeBrands").mockResolvedValue([]);

    renderWithProviders(
      <VehicleFormDrawer
        open={true}
        workspaceId="ws-carroz-1"
        vehicle={{
          id: "veh-1",
          workspace_id: "ws-carroz-1",
          store_id: "st-1",
          slug: "honda-civic-2021",
          status: "available",
          vehicle_type: "carros",
          brand: "Honda",
          model: "Civic",
          manufacture_year: 2021,
          model_year: 2021,
          mileage_km: 41000,
          asking_price_cents: 14500000,
          acquisition_cost_cents: 12800000,
          preparation_costs_cents: 200000,
          total_cost_cents: 13000000,
          estimated_net_margin_cents: 1500000,
          photos: [
            {
              id: "ph-1",
              vehicle_id: "veh-1",
              stored_file_id: "sf-1",
              sort_order: 0,
              is_cover: true,
              url: "/api/v1/workspaces/ws-carroz-1/files/sf-1/content",
              public_url: "/api/v1/public/carroz/photos/ph-1",
              created_at: "2026-12-14T10:00:00Z",
            },
          ],
          created_at: "2026-12-14T10:00:00Z",
          updated_at: "2026-12-14T10:00:00Z",
        }}
        onClose={vi.fn()}
        onSaved={vi.fn()}
      />
    );

    const img = await screen.findByAltText("Foto do veículo");
    expect(img).toHaveAttribute("src", "/api/v1/workspaces/ws-carroz-1/files/sf-1/content");

    const brandInput = screen.getByPlaceholderText("TOYOTA") as HTMLInputElement;
    const modelInput = screen.getByPlaceholderText("COROLLA") as HTMLInputElement;
    const versionInput = screen.getByPlaceholderText("XEI 2.0 FLEX") as HTMLInputElement;
    expect(brandInput.value).toBe("HONDA");
    expect(modelInput.value).toBe("CIVIC");

    fireEvent.change(brandInput, { target: { value: "Fiat" } });
    fireEvent.change(modelInput, { target: { value: "Cronos Drive" } });
    fireEvent.change(versionInput, { target: { value: "1.3 flex" } });
    expect(brandInput.value).toBe("FIAT");
    expect(modelInput.value).toBe("CRONOS DRIVE");
    expect(versionInput.value).toBe("1.3 FLEX");
  });

  it("VehicleFormDrawer realiza fluxo FIPE em 4 passos (Marca -> Modelo -> Ano -> Detalhes)", async () => {
    vi.spyOn(carrozApi, "getFipeBrands").mockResolvedValue([{ nome: "Fiat", valor: "21" }]);
    const modelsSpy = vi
      .spyOn(carrozApi, "getFipeModels")
      .mockResolvedValue([{ modelo: "Palio 1.0 Economy Fire Flex", valor: "4828" }]);
    const yearsSpy = vi
      .spyOn(carrozApi, "getFipeYears")
      .mockResolvedValue([{ nome: "2009 Flex", valor: "2009-5" }]);
    const detailsSpy = vi.spyOn(carrozApi, "getFipeDetails").mockResolvedValue({
      valor: "R$ 23.697,00",
      marca: "Fiat",
      modelo: "Palio 1.0 Economy Fire Flex",
      ano_modelo: 2009,
      combustivel: "Flex",
      codigo_fipe: "001267-0",
      mes_referencia: "dezembro de 2026",
      price_cents: 2369700,
      source: "parallelum",
    });

    renderWithProviders(
      <VehicleFormDrawer
        open={true}
        workspaceId="ws-carroz-1"
        vehicle={null}
        onClose={vi.fn()}
        onSaved={vi.fn()}
      />
    );

    const brandTrigger = await screen.findByText("Marca FIPE...");
    fireEvent.click(brandTrigger);
    fireEvent.click(await screen.findByText("FIAT"));
    await waitFor(() => expect(modelsSpy).toHaveBeenCalledWith("carros", "21"));

    fireEvent.click(await screen.findByText("Modelo FIPE..."));
    fireEvent.click(await screen.findByText("PALIO 1.0 ECONOMY FIRE FLEX"));
    await waitFor(() => expect(yearsSpy).toHaveBeenCalledWith("carros", "21", "4828"));

    fireEvent.click(await screen.findByText("Ano FIPE..."));
    fireEvent.click(await screen.findByText("2009 Flex"));
    await waitFor(() => expect(detailsSpy).toHaveBeenCalledWith("carros", "21", "4828", "2009-5"));

    await waitFor(() => {
      expect(screen.getByDisplayValue("001267-0")).toBeInTheDocument();
      expect(screen.getByText(/23\.697,00/)).toBeInTheDocument();
    });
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
      expect(screen.getByText(/VOLKSWAGEN POLO/)).toBeInTheDocument();
      expect(screen.getByText(/TOYOTA HILUX/)).toBeInTheDocument();
    });

    // Filtro de origem no Estoque
    fireEvent.click(screen.getByRole("button", { name: "Estoque Próprio" }));
    expect(screen.getByText(/VOLKSWAGEN POLO/)).toBeInTheDocument();
    expect(screen.queryByText(/TOYOTA HILUX/)).not.toBeInTheDocument();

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

  it("exibe telemetria viva, polling silencioso de 5s, desabilita sync em curso e aciona Cancelar / Destravar", async () => {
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
    vi.spyOn(carrozApi, "listVehicles").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listLeads").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listProposals").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listSales").mockResolvedValue([]);

    let pollCount = 0;
    const listExtSpy = vi.spyOn(carrozApi, "listExternalSources").mockImplementation(async () => {
      pollCount += 1;
      const progress = pollCount >= 2 ? 9 : 4;
      return [
        {
          id: "ext-live-1",
          workspace_id: "ws-carroz-1",
          store_id: "st-1",
          source_url: "https://pcarveiculos.com.br/Veiculos",
          platform_hint: "autocerto",
          name: "PCar Ao Vivo",
          sync_status: "running",
          sync_engine: "worker_http",
          sync_stage: "Coletando catálogo HTTP",
          sync_progress_current: progress,
          sync_progress_total: 12,
          sync_started_at: new Date().toISOString(),
          vehicles_count: 10,
          auto_sync_daily: false,
          agent_profile: "agy",
          created_at: "2026-12-18T10:00:00Z",
          updated_at: "2026-12-18T10:01:00Z",
        },
      ];
    });
    const cancelSpy = vi.spyOn(carrozApi, "cancelExternalSourceSync").mockResolvedValue({
      cancelled_dev_task_code: null,
      message: "Sincronização cancelada manualmente pelo operador.",
      source: {
        id: "ext-live-1",
        workspace_id: "ws-carroz-1",
        store_id: "st-1",
        source_url: "https://pcarveiculos.com.br/Veiculos",
        platform_hint: "autocerto",
        name: "PCar Ao Vivo",
        sync_status: "error",
        sync_engine: "worker_http",
        sync_error: "Cancelado manualmente pelo operador.",
        vehicles_count: 10,
        auto_sync_daily: false,
        agent_profile: "agy",
        created_at: "2026-12-18T10:00:00Z",
        updated_at: "2026-12-18T10:02:00Z",
      },
    });

    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      renderWithProviders(<CarrozView />, "/carroz/painel");
      const extTabs = await screen.findAllByRole("button", { name: "Vitrines Externas" });
      fireEvent.click(extTabs[0]);

      await waitFor(() => {
        expect(screen.getByText(/4\/12/)).toBeInTheDocument();
        expect(screen.getByText(/Motor: Worker HTTP/i)).toBeInTheDocument();
      });
      const callsBeforePoll = listExtSpy.mock.calls.length;

      await act(async () => {
        await vi.advanceTimersByTimeAsync(5100);
      });

      await waitFor(() => {
        expect(listExtSpy.mock.calls.length).toBeGreaterThan(callsBeforePoll);
        expect(screen.getByText(/9\/12/)).toBeInTheDocument();
      });

      // Abre menu kebab da linha e confirma item desabilitado + Cancelar / Destravar
      const row = screen.getByText("PCar Ao Vivo").closest("tr");
      expect(row).not.toBeNull();
      const rowButtons = row!.querySelectorAll("button");
      const kebabBtn = rowButtons[rowButtons.length - 1];
      fireEvent.click(kebabBtn);

      const inProgressItem = await screen.findByRole("button", { name: /Sincronização em curso/i });
      expect(inProgressItem).toBeDisabled();

      const cancelItem = screen.getByRole("button", { name: /Cancelar \/ Destravar/i });
      fireEvent.click(cancelItem);

      await waitFor(() => {
        expect(cancelSpy).toHaveBeenCalledWith("ws-carroz-1", "ext-live-1");
      });
    } finally {
      vi.useRealTimers();
    }
  });

  it("permite alternar Estoque Próprio em Vitrines Externas, classifica veículo próprio sincronizado e oculta bloco parceiro em Leads", async () => {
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
        id: "veh-own-sync",
        workspace_id: "ws-carroz-1",
        store_id: "st-1",
        slug: "honda-hrv-2022",
        status: "available",
        vehicle_type: "carros",
        brand: "Honda",
        model: "HR-V",
        manufacture_year: 2022,
        model_year: 2022,
        mileage_km: 24000,
        asking_price_cents: 13490000,
        acquisition_cost_cents: 11500000,
        preparation_costs_cents: 0,
        total_cost_cents: 11500000,
        estimated_net_margin_cents: 1990000,
        is_own_stock: true,
        external_source_id: "src-zuc",
        external_source_summary: {
          id: "src-zuc",
          name: "Zucatelli Veículos",
          source_url: "https://zucatelliveiculos.com.br",
          platform_hint: "autocerto",
          is_own_stock: true,
        },
        photos: [],
        created_at: "2026-12-18T10:00:00Z",
        updated_at: "2026-12-18T10:00:00Z",
      },
      {
        id: "veh-partner",
        workspace_id: "ws-carroz-1",
        store_id: "st-1",
        slug: "toyota-corolla-2023",
        status: "available",
        vehicle_type: "carros",
        brand: "Toyota",
        model: "Corolla",
        manufacture_year: 2023,
        model_year: 2023,
        mileage_km: 31000,
        asking_price_cents: 14000000,
        acquisition_cost_cents: 0,
        preparation_costs_cents: 0,
        total_cost_cents: 0,
        estimated_net_margin_cents: 14000000,
        is_own_stock: false,
        external_source_id: "src-par",
        external_source_summary: {
          id: "src-par",
          name: "Garagem Parceira",
          source_url: "https://parceira.example.com",
          platform_hint: "generic",
          is_own_stock: false,
        },
        photos: [],
        created_at: "2026-12-18T10:00:00Z",
        updated_at: "2026-12-18T10:00:00Z",
      },
    ]);

    vi.spyOn(carrozApi, "listExternalSources").mockResolvedValue([
      {
        id: "src-zuc",
        workspace_id: "ws-carroz-1",
        store_id: "st-1",
        source_url: "https://zucatelliveiculos.com.br",
        platform_hint: "autocerto",
        name: "Zucatelli Veículos",
        sync_status: "synced",
        vehicles_count: 1,
        is_own_stock: false,
        auto_sync_daily: true,
        agent_profile: "agy",
        created_at: "2026-12-18T10:00:00Z",
        updated_at: "2026-12-18T10:00:00Z",
      },
    ]);

    const updateExtSpy = vi.spyOn(carrozApi, "updateExternalSource").mockResolvedValue({
      id: "src-zuc",
      workspace_id: "ws-carroz-1",
      store_id: "st-1",
      source_url: "https://zucatelliveiculos.com.br",
      platform_hint: "autocerto",
      name: "Zucatelli Veículos",
      sync_status: "synced",
      vehicles_count: 1,
      is_own_stock: true,
      auto_sync_daily: true,
      agent_profile: "agy",
      created_at: "2026-12-18T10:00:00Z",
      updated_at: "2026-12-18T10:00:00Z",
    });

    vi.spyOn(carrozApi, "listLeads").mockResolvedValue([
      {
        id: "lead-own-sync",
        workspace_id: "ws-carroz-1",
        store_id: "st-1",
        vehicle_id: "veh-own-sync",
        vehicle_label: "Honda HR-V 2022",
        external_source_summary: {
          id: "src-zuc",
          name: "Zucatelli Veículos",
          source_url: "https://zucatelliveiculos.com.br",
          platform_hint: "autocerto",
          is_own_stock: true,
        },
        name: "Lucas Comprador",
        phone: "99977776666",
        source: "storefront",
        stage: "new",
        created_at: "2026-12-18T10:00:00Z",
        updated_at: "2026-12-18T10:00:00Z",
      },
    ]);
    vi.spyOn(carrozApi, "listProposals").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listSales").mockResolvedValue([]);

    renderWithProviders(<CarrozView />, "/carroz/painel");

    await waitFor(() => {
      expect(screen.getByText(/HONDA HR-V/)).toBeInTheDocument();
      expect(screen.getByText(/TOYOTA COROLLA/)).toBeInTheDocument();
    });

    // Filtro Estoque Próprio inclui veículo da vitrine própria e exclui parceiro
    fireEvent.click(screen.getByRole("button", { name: "Estoque Próprio" }));
    expect(screen.getByText(/HONDA HR-V/)).toBeInTheDocument();
    expect(screen.queryByText(/TOYOTA COROLLA/)).not.toBeInTheDocument();

    // Filtro Vitrines Externas exibe apenas parceiro
    const extFilterBtn = screen
      .getAllByRole("button", { name: "Vitrines Externas" })
      .find((btn) => !btn.className.includes("rounded px-2.5"));
    expect(extFilterBtn).toBeDefined();
    fireEvent.click(extFilterBtn!);
    expect(screen.getByText(/TOYOTA COROLLA/)).toBeInTheDocument();
    expect(screen.queryByText(/HONDA HR-V/)).not.toBeInTheDocument();

    // Aba Leads não exibe bloco "Garagem de Origem" para veículo de vitrine própria
    fireEvent.click(screen.getByRole("button", { name: "Leads" }));
    await waitFor(() => {
      expect(screen.getByText("Lucas Comprador")).toBeInTheDocument();
    });
    expect(screen.queryByText(/Garagem de Origem:/i)).not.toBeInTheDocument();

    // Aba Vitrines Externas alterna switch Estoque Próprio
    const vitrinesTabBtn = screen
      .getAllByRole("button", { name: "Vitrines Externas" })
      .find((btn) => btn.className.includes("rounded px-2.5"));
    fireEvent.click(vitrinesTabBtn!);

    const toggleSwitch = await screen.findByRole("switch", {
      name: /Estoque Próprio Zucatelli Veículos/i,
    });
    fireEvent.click(toggleSwitch);

    await waitFor(() => {
      expect(updateExtSpy).toHaveBeenCalledWith("ws-carroz-1", "src-zuc", {
        is_own_stock: true,
      });
    });
  });

  it("permite configurar feed oficial XML/JSON, testar prévia sem gravar e salvar feed_url com Sync Diário", async () => {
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
    vi.spyOn(carrozApi, "listVehicles").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listLeads").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listProposals").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listSales").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listExternalSources").mockResolvedValue([
      {
        id: "src-meta-waf",
        workspace_id: "ws-carroz-1",
        store_id: "st-1",
        source_url: "https://www.metaveiculositz.com.br/multipla",
        feed_url: null,
        platform_hint: "multipla",
        name: "Meta Veículos",
        sync_status: "blocked_waf",
        sync_error: "AWS WAF",
        vehicles_count: 13,
        auto_sync_daily: false,
        agent_profile: "agy",
        created_at: "2026-12-15T10:00:00Z",
        updated_at: "2026-12-17T10:00:00Z",
      },
    ]);

    const testFeedSpy = vi.spyOn(carrozApi, "testExternalSourceFeed").mockResolvedValue({
      feed_url: "https://integracao.example-feeds.com.br/meta.xml",
      detected_format: "xml_feed",
      vehicles_found: 21,
      vehicles_with_photos: 21,
      total_photos: 148,
      store_name: "Meta Veículos",
      sample: [
        {
          external_id: "8405081",
          brand: "VOLKSWAGEN",
          model: "NIVUS",
          version: "Comfortline",
          model_year: 2026,
          asking_price_cents: 13490000,
          mileage_km: 12500,
          photos_count: 8,
        },
      ],
      warning: null,
    });
    const updateExtSpy = vi.spyOn(carrozApi, "updateExternalSource").mockResolvedValue({
      id: "src-meta-waf",
      workspace_id: "ws-carroz-1",
      store_id: "st-1",
      source_url: "https://www.metaveiculositz.com.br/multipla",
      feed_url: "https://integracao.example-feeds.com.br/meta.xml",
      platform_hint: "multipla",
      name: "Meta Veículos",
      sync_status: "pending",
      vehicles_count: 13,
      auto_sync_daily: true,
      agent_profile: "agy",
      created_at: "2026-12-15T10:00:00Z",
      updated_at: "2026-12-20T11:00:00Z",
    });

    renderWithProviders(<CarrozView />, "/carroz/painel");
    const extTabs = await screen.findAllByRole("button", { name: "Vitrines Externas" });
    fireEvent.click(extTabs[0]);

    await waitFor(() => {
      expect(screen.getByText("Meta Veículos")).toBeInTheDocument();
    });

    const row = screen.getByText("Meta Veículos").closest("tr");
    expect(row).not.toBeNull();
    const rowButtons = row!.querySelectorAll("button");
    fireEvent.click(rowButtons[rowButtons.length - 1]);

    const feedMenuItem = await screen.findByRole("button", {
      name: /Configurar Feed \(XML\/JSON\)/i,
    });
    fireEvent.click(feedMenuItem);

    const feedInput = await screen.findByLabelText(/URL do Feed Oficial/i);
    fireEvent.change(feedInput, {
      target: { value: "https://integracao.example-feeds.com.br/meta.xml" },
    });

    fireEvent.click(screen.getByRole("button", { name: /Testar Feed/i }));
    await waitFor(() => {
      expect(testFeedSpy).toHaveBeenCalledWith("ws-carroz-1", "src-meta-waf", {
        feed_url: "https://integracao.example-feeds.com.br/meta.xml",
      });
      expect(screen.getByText(/21 veículo\(s\)/i)).toBeInTheDocument();
      expect(screen.getByText(/VOLKSWAGEN NIVUS Comfortline/i)).toBeInTheDocument();
    });

    fireEvent.click(
      screen.getByRole("switch", { name: /Ativar sincronização diária automática do feed/i })
    );
    fireEvent.click(screen.getByRole("button", { name: /^Salvar$/i }));

    await waitFor(() => {
      expect(updateExtSpy).toHaveBeenCalledWith("ws-carroz-1", "src-meta-waf", {
        feed_url: "https://integracao.example-feeds.com.br/meta.xml",
        auto_sync_daily: true,
      });
    });
  });

  it("permite colar HTML copiado do F12 na Importação Assistida e exibir retorno determinístico imediato", async () => {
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
    vi.spyOn(carrozApi, "listVehicles").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listLeads").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listProposals").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listSales").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listExternalSources").mockResolvedValue([
      {
        id: "src-meta-f12",
        workspace_id: "ws-carroz-1",
        store_id: "st-1",
        source_url: "https://www.metaveiculositz.com.br/multipla",
        platform_hint: "multipla",
        name: "Meta Veículos",
        sync_status: "blocked_waf",
        sync_error: "AWS WAF",
        vehicles_count: 13,
        auto_sync_daily: false,
        agent_profile: "agy",
        created_at: "2026-12-15T10:00:00Z",
        updated_at: "2026-12-17T10:00:00Z",
      },
    ]);

    const assistedSpy = vi.spyOn(carrozApi, "assistedImportExternalSource").mockResolvedValue({
      dispatch_status: "completed_deterministic",
      sync_engine: "assisted",
      vehicles_processed: 21,
      marked_sold: 1,
      photos_added: 12,
      message: "Importação concluída: 21 veículo(s) processado(s), 12 foto(s) baixada(s) e 1 baixa(s) conciliada(s).",
      source: {
        id: "src-meta-f12",
        workspace_id: "ws-carroz-1",
        store_id: "st-1",
        source_url: "https://www.metaveiculositz.com.br/multipla",
        platform_hint: "multipla",
        name: "Meta Veículos",
        sync_status: "synced",
        vehicles_count: 21,
        auto_sync_daily: false,
        agent_profile: "agy",
        created_at: "2026-12-15T10:00:00Z",
        updated_at: "2026-12-20T14:50:00Z",
      },
    });

    renderWithProviders(<CarrozView />, "/carroz/painel");
    const extTabs = await screen.findAllByRole("button", { name: "Vitrines Externas" });
    fireEvent.click(extTabs[0]);

    const row = (await screen.findByText("Meta Veículos")).closest("tr");
    expect(row).not.toBeNull();
    const rowButtons = row!.querySelectorAll("button");
    fireEvent.click(rowButtons[rowButtons.length - 1]);

    const assistedMenuItem = await screen.findByRole("button", {
      name: /Importação Assistida/i,
    });
    fireEvent.click(assistedMenuItem);

    const htmlInput = await screen.findByLabelText(/Conteúdo HTML \(F12\)/i);
    const sampleHtml = '<html lang="pt-BR"><body><div data-id="8405081" data-description="VW Nivus"></div></body></html>';
    fireEvent.change(htmlInput, { target: { value: sampleHtml } });

    fireEvent.click(screen.getByRole("button", { name: /^Importar$/i }));

    await waitFor(() => {
      expect(assistedSpy).toHaveBeenCalledWith("ws-carroz-1", "src-meta-f12", {
        raw_content: sampleHtml,
        agent_profile: "agy",
      });
      expect(
        screen.getByText(/Importação concluída: 21 veículo\(s\) processado\(s\)/i)
      ).toBeInTheDocument();
    });
  });

  it("resolve URL da vitrine por ambiente e exibe link para o Carroz no cabeçalho e no Drawer de configurações", async () => {
    expect(getCarrozStorefrontUrl("dev2-sf.redepronta.com")).toBe(
      "https://dev2-carroz.redepronta.com"
    );
    expect(getCarrozStorefrontUrl("dev-sf.redepronta.com")).toBe(
      "https://dev2-carroz.redepronta.com"
    );
    expect(getCarrozStorefrontUrl("sf.redepronta.com")).toBe("https://carroz.redepronta.com");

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
    vi.spyOn(carrozApi, "listVehicles").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listExternalSources").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listLeads").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listProposals").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listSales").mockResolvedValue([]);

    renderWithProviders(<CarrozView />, "/carroz/painel");

    const headerLink = await screen.findByRole("link", { name: /Abrir Vitrine Carroz/i });
    expect(headerLink).toHaveAttribute("href", "https://carroz.redepronta.com");
    expect(headerLink).toHaveAttribute("target", "_blank");

    // Card no Drawer (engrenagem)
    cleanup();
    const copySpy = vi.fn().mockResolvedValue(undefined);
    const block = SLICE_SETTINGS.renderTopBlocks?.({
      sliceId: "carroz",
      sliceLabel: "Carroz",
      sliceSlug: "carroz/painel",
      workspaceId: "ws-carroz-1",
      workspaceName: "Prime Motors",
      workspaceSlug: "prime-motors",
      userRole: "owner",
      customParams: {},
      setCustomParams: vi.fn(),
      saving: false,
      activeCustomModalKey: null,
      openCustomModal: vi.fn(),
      closeModal: vi.fn(),
      openParametersModal: vi.fn(),
      closeDrawer: vi.fn(),
      navigate: vi.fn(),
      persistSettingsAndCloseModal: vi.fn().mockResolvedValue(undefined),
      copyToClipboard: copySpy,
    });
    renderWithProviders(<>{block}</>, "/carroz/painel");

    expect(screen.getByText("Vitrine / Marketplace Carroz")).toBeInTheDocument();
    const drawerOpenLink = screen.getByRole("link", { name: /^Abrir$/i });
    expect(drawerOpenLink).toHaveAttribute("href", "https://carroz.redepronta.com");
    expect(drawerOpenLink).toHaveAttribute("target", "_blank");

    fireEvent.click(screen.getByRole("button", { name: /Copiar link/i }));
    expect(copySpy).toHaveBeenCalledWith("https://carroz.redepronta.com", "Link do Carroz");
  });

  it("cadastra Vitrine OLX Regional (Imperatriz/MA) e envia lote multi-página na Importação OLX", async () => {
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
    vi.spyOn(carrozApi, "listVehicles").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listExternalSources").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listLeads").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listProposals").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listSales").mockResolvedValue([]);

    const createdOlxSource = {
      id: "src-olx-itz",
      workspace_id: "ws-carroz-1",
      store_id: "st-1",
      source_url:
        "https://www.olx.com.br/autos-e-pecas/carros-vans-e-utilitarios/estado-ma/regiao-de-imperatriz/imperatriz?f=p",
      platform_hint: "olx",
      name: "OLX — Imperatriz (MA)",
      city: "Imperatriz",
      state: "MA",
      olx_seller_filter: "private",
      sync_status: "pending" as const,
      vehicles_count: 0,
      is_own_stock: false,
      auto_sync_daily: false,
      agent_profile: "agy" as const,
      created_at: "2026-12-20T19:30:00Z",
      updated_at: "2026-12-20T19:30:00Z",
    };
    const createOlxSpy = vi
      .spyOn(carrozApi, "createExternalSource")
      .mockResolvedValue(createdOlxSource);
    const assistedOlxSpy = vi
      .spyOn(carrozApi, "assistedImportExternalSource")
      .mockResolvedValue({
        dispatch_status: "completed_deterministic",
        sync_engine: "assisted",
        vehicles_processed: 8,
        marked_sold: 0,
        photos_added: 24,
        filtered_professional: 3,
        filtered_out_of_region: 1,
        filtered_duplicates: 2,
        message:
          "Importação OLX concluída (2 página(s)): 8 particular(es) importado(s), 24 foto(s) e 0 baixa(s) conciliada(s).",
        source: { ...createdOlxSource, sync_status: "synced", vehicles_count: 8 },
      });

    renderWithProviders(<CarrozView />, "/carroz/painel");
    const extTabs = await screen.findAllByRole("button", { name: "Vitrines Externas" });
    fireEvent.click(extTabs[0]);

    fireEvent.click(await screen.findByRole("button", { name: /Vitrine OLX/i }));
    const urlInput = await screen.findByLabelText(/URL OLX filtrada/i);
    expect(urlInput).toHaveValue(
      "https://www.olx.com.br/autos-e-pecas/carros-vans-e-utilitarios/estado-ma/regiao-de-imperatriz/imperatriz?f=p"
    );

    fireEvent.click(screen.getByRole("button", { name: /^Salvar$/i }));

    await waitFor(() => {
      expect(createOlxSpy).toHaveBeenCalledWith(
        "ws-carroz-1",
        expect.objectContaining({
          platform_hint: "olx",
          city: "Imperatriz",
          state: "MA",
          olx_seller_filter: "private",
          is_own_stock: false,
          auto_sync_daily: false,
          dispatch_now: false,
        })
      );
    });

    // Modal Importação OLX (Multi-Página) abre automaticamente após criar
    const textInput = await screen.findByLabelText(/Conteúdo Snippet \(JSON\)/i);
    expect(screen.getByRole("button", { name: /Copiar Snippet/i })).toBeInTheDocument();

    const p1 = '{"source":"olx_next_data","ads":[{"listId":1,"title":"HB20"}]}';
    const p2 = '{"source":"olx_next_data","ads":[{"listId":2,"title":"Onix"}]}';
    fireEvent.change(textInput, { target: { value: p1 } });
    fireEvent.click(screen.getByRole("button", { name: /\+ Página/i }));
    expect(screen.getByText(/Pág\. 1/i)).toBeInTheDocument();

    fireEvent.change(textInput, { target: { value: p2 } });
    fireEvent.click(screen.getByRole("button", { name: /^Importar$/i }));

    await waitFor(() => {
      expect(assistedOlxSpy).toHaveBeenCalledWith("ws-carroz-1", "src-olx-itz", {
        raw_contents: [p1, p2],
        agent_profile: "agy",
      });
      expect(screen.getByText(/Importação OLX concluída \(2 página\(s\)\)/i)).toBeInTheDocument();
    });
  });

  it("captura text/html automaticamente no Ctrl+V, aceita upload de arquivo e exibe diagnóstico completed_empty na modal OLX", async () => {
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
    vi.spyOn(carrozApi, "listVehicles").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listLeads").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listProposals").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listSales").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listExternalSources").mockResolvedValue([
      {
        id: "src-olx-itz",
        workspace_id: "ws-carroz-1",
        store_id: "st-1",
        source_url:
          "https://www.olx.com.br/autos-e-pecas/carros-vans-e-utilitarios/estado-ma/regiao-de-imperatriz/imperatriz?f=p",
        platform_hint: "olx",
        name: "OLX — Imperatriz (MA)",
        city: "Imperatriz",
        state: "MA",
        olx_seller_filter: "private",
        sync_status: "pending" as const,
        vehicles_count: 0,
        is_own_stock: false,
        auto_sync_daily: false,
        agent_profile: "agy" as const,
        created_at: "2026-12-21T08:00:00Z",
        updated_at: "2026-12-21T08:00:00Z",
      },
    ]);

    const assistedSpy = vi
      .spyOn(carrozApi, "assistedImportExternalSource")
      .mockResolvedValue({
        dispatch_status: "completed_empty",
        sync_engine: "assisted",
        vehicles_processed: 0,
        marked_sold: 0,
        photos_added: 0,
        filtered_professional: 4,
        filtered_out_of_region: 2,
        filtered_duplicates: 0,
        message:
          "Nenhum veículo importado (Lidos: 6 · Profissionais: 4 · Fora da região: 2 · Duplicados de garagens: 0).",
        source: {
          id: "src-olx-itz",
          workspace_id: "ws-carroz-1",
          store_id: "st-1",
          source_url:
            "https://www.olx.com.br/autos-e-pecas/carros-vans-e-utilitarios/estado-ma/regiao-de-imperatriz/imperatriz?f=p",
          platform_hint: "olx",
          name: "OLX — Imperatriz (MA)",
          sync_status: "synced",
          vehicles_count: 0,
          auto_sync_daily: false,
          agent_profile: "agy",
          created_at: "2026-12-21T08:00:00Z",
          updated_at: "2026-12-21T08:30:00Z",
        },
      });

    renderWithProviders(<CarrozView />, "/carroz/painel");
    const extTabs = await screen.findAllByRole("button", { name: "Vitrines Externas" });
    fireEvent.click(extTabs[0]);

    const row = (await screen.findByText("OLX — Imperatriz (MA)")).closest("tr");
    expect(row).not.toBeNull();
    const rowButtons = row!.querySelectorAll("button");
    fireEvent.click(rowButtons[rowButtons.length - 1]);

    fireEvent.click(await screen.findByRole("button", { name: /Importar OLX \(Assistida\)/i }));

    const textInput = (await screen.findByLabelText(/Conteúdo Snippet/i)) as HTMLTextAreaElement;
    const richHtml = `<section class="olx-adcard"><a href="https://ma.olx.com.br/autos-e-pecas/onix-12345678">${"x".repeat(
      260
    )}</a><span>R$ 65.000</span><span>Imperatriz, Centro</span></section>`;

    fireEvent.paste(textInput, {
      clipboardData: {
        getData: (fmt: string) => (fmt === "text/html" ? richHtml : "Onix R$ 65.000"),
      },
    });

    await waitFor(() => {
      expect(textInput.value).toBe(richHtml);
      expect(screen.getByText(/HTML rico capturado no Ctrl\+V/i)).toBeInTheDocument();
    });

    // Upload de arquivo .html adiciona na fila de páginas
    const fileInput = screen.getByLabelText(
      /Selecionar arquivos HTML ou JSON da OLX/i
    ) as HTMLInputElement;
    const htmlFileContent =
      '<html><body><a href="https://ma.olx.com.br/autos-e-pecas/hb20-87654321">HB20</a> R$ 58.000 Imperatriz</body></html>';
    const htmlFile = new File([htmlFileContent], "olx-p2.html", { type: "text/html" });
    Object.defineProperty(htmlFile, "text", {
      value: vi.fn().mockResolvedValue(htmlFileContent),
    });
    fireEvent.change(fileInput, { target: { files: [htmlFile] } });

    await waitFor(() => {
      expect(screen.getByText(/Pág\. 1/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /^Importar$/i }));

    await waitFor(() => {
      expect(assistedSpy).toHaveBeenCalledWith("ws-carroz-1", "src-olx-itz", {
        raw_contents: [htmlFileContent, richHtml],
        agent_profile: "agy",
      });
      // Modal permanece aberto exibindo o diagnóstico quando 0 veículos foram mantidos
      expect(screen.getByText(/Nenhum veículo importado \(Lidos: 6/i)).toBeInTheDocument();
    });
  });

  it("exibe link Abrir na OLX e contato WhatsApp capturado no Estoque, Leads e Propostas", async () => {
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
        id: "veh-olx-99",
        workspace_id: "ws-carroz-1",
        store_id: "st-1",
        slug: "toyota-corolla-xei-2021",
        status: "available",
        vehicle_type: "carros",
        brand: "TOYOTA",
        model: "COROLLA",
        version: "XEi 2.0",
        manufacture_year: 2021,
        model_year: 2021,
        mileage_km: 45000,
        asking_price_cents: 11800000,
        acquisition_cost_cents: 0,
        preparation_costs_cents: 0,
        total_cost_cents: 0,
        estimated_net_margin_cents: 11800000,
        is_own_stock: false,
        external_source_id: "src-olx-itz",
        external_url: "https://ma.olx.com.br/regiao-de-imperatriz/corolla-1560999001",
        external_seller_name: "Carlos Silva",
        external_seller_contact: "(99) 98123-4567",
        external_seller_type: "private",
        external_location: "Imperatriz · Centro",
        external_source_summary: {
          id: "src-olx-itz",
          name: "OLX — Imperatriz (MA)",
          source_url:
            "https://www.olx.com.br/autos-e-pecas/carros-vans-e-utilitarios/estado-ma/regiao-de-imperatriz/imperatriz?f=p",
          platform_hint: "olx",
          is_own_stock: false,
        },
        photos: [],
        created_at: "2026-12-21T10:00:00Z",
        updated_at: "2026-12-21T10:00:00Z",
      },
    ]);
    vi.spyOn(carrozApi, "listLeads").mockResolvedValue([
      {
        id: "lead-olx-1",
        workspace_id: "ws-carroz-1",
        store_id: "st-1",
        vehicle_id: "veh-olx-99",
        vehicle_label: "TOYOTA COROLLA XEI 2021",
        vehicle_external_url:
          "https://ma.olx.com.br/regiao-de-imperatriz/corolla-1560999001",
        vehicle_external_seller_name: "Carlos Silva",
        vehicle_external_seller_contact: "(99) 98123-4567",
        vehicle_external_seller_type: "private",
        vehicle_external_location: "Imperatriz · Centro",
        name: "Comprador Interessado",
        phone: "99988887777",
        source: "marketplace",
        stage: "new",
        created_at: "2026-12-21T11:00:00Z",
        updated_at: "2026-12-21T11:00:00Z",
      },
    ]);
    vi.spyOn(carrozApi, "listProposals").mockResolvedValue([
      {
        id: "prop-olx-1",
        workspace_id: "ws-carroz-1",
        store_id: "st-1",
        vehicle_id: "veh-olx-99",
        vehicle_label: "TOYOTA COROLLA XEI 2021",
        vehicle_external_url:
          "https://ma.olx.com.br/regiao-de-imperatriz/corolla-1560999001",
        vehicle_external_seller_name: "Carlos Silva",
        vehicle_external_seller_contact: "(99) 98123-4567",
        vehicle_external_seller_type: "private",
        vehicle_external_location: "Imperatriz · Centro",
        lead_name: "Comprador Interessado",
        offered_price_cents: 11400000,
        financing_requested: false,
        has_trade_in: false,
        status: "pending",
        created_at: "2026-12-21T11:10:00Z",
        updated_at: "2026-12-21T11:10:00Z",
      },
    ]);
    vi.spyOn(carrozApi, "listSales").mockResolvedValue([]);
    vi.spyOn(carrozApi, "listExternalSources").mockResolvedValue([]);

    renderWithProviders(<CarrozView />, "/carroz/painel");

    const olxLinkStock = await screen.findByRole("link", { name: /Abrir na OLX/i });
    expect(olxLinkStock).toHaveAttribute(
      "href",
      "https://ma.olx.com.br/regiao-de-imperatriz/corolla-1560999001"
    );
    const waLinkStock = screen.getByRole("link", { name: /\(99\) 98123-4567/i });
    expect(waLinkStock).toHaveAttribute("href", "https://wa.me/5599981234567");

    // No Estoque, veículo OLX NÃO exibe ação "Vender"
    const stockRow = screen.getByText(/TOYOTA COROLLA XEI 2\.0/i).closest("tr");
    expect(stockRow).not.toBeNull();
    const stockRowBtns = stockRow!.querySelectorAll("button");
    fireEvent.click(stockRowBtns[stockRowBtns.length - 1]);
    expect(screen.queryByText(/^Vender$/)).not.toBeInTheDocument();

    // Leads
    fireEvent.click(screen.getAllByRole("button", { name: "Leads" })[0]);
    expect(await screen.findByText(/OLX · Particular — Carlos Silva/i)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Abrir na OLX/i })).toHaveAttribute(
      "href",
      "https://ma.olx.com.br/regiao-de-imperatriz/corolla-1560999001"
    );
    expect(screen.getByRole("link", { name: /\(99\) 98123-4567/i })).toHaveAttribute(
      "href",
      "https://wa.me/5599981234567"
    );

    // Propostas
    fireEvent.click(screen.getAllByRole("button", { name: "Propostas" })[0]);
    expect(await screen.findByText(/OLX · Particular — Carlos Silva/i)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Abrir na OLX/i })).toHaveAttribute(
      "href",
      "https://ma.olx.com.br/regiao-de-imperatriz/corolla-1560999001"
    );
    // Em Propostas, veículo OLX também NÃO exibe ação "Vender"
    const propRow = screen.getByText(/OLX · Particular — Carlos Silva/i).closest("tr");
    expect(propRow).not.toBeNull();
    const propRowBtns = propRow!.querySelectorAll("button");
    fireEvent.click(propRowBtns[propRowBtns.length - 1]);
    expect(screen.queryByText(/^Vender$/)).not.toBeInTheDocument();
  });
});
