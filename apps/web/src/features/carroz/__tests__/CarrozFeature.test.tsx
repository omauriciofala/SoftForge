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

    renderWithProviders(<CarrozView />, "/carroz/painel");

    await waitFor(() => {
      expect(screen.getByText(/Honda Civic Touring/)).toBeInTheDocument();
    });
    expect(screen.getByText("Disponível")).toBeInTheDocument();
  });
});
