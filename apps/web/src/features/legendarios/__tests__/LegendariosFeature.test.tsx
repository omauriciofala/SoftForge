import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { User } from "@/features/auth/AuthContext";
import type { Workspace } from "@/features/workspaces/WorkspaceContext";

const mockLogout = vi.fn().mockResolvedValue(undefined);
const mockAuthState: { user: User | null } = { user: null };
const mockWorkspaceState: {
  workspaces: Workspace[];
  hasInitialized: boolean;
  isLoading: boolean;
} = {
  workspaces: [],
  hasInitialized: true,
  isLoading: false,
};

vi.mock("@/features/auth/AuthContext", async () => {
  const actual = await vi.importActual<typeof import("@/features/auth/AuthContext")>(
    "@/features/auth/AuthContext"
  );
  return {
    ...actual,
    useAuth: () => ({
      user: mockAuthState.user,
      isLoading: false,
      login: vi.fn(),
      logout: mockLogout,
      refreshUser: vi.fn(),
      updateUser: vi.fn(),
    }),
  };
});

vi.mock("@/features/workspaces/WorkspaceContext", async () => {
  const actual = await vi.importActual<typeof import("@/features/workspaces/WorkspaceContext")>(
    "@/features/workspaces/WorkspaceContext"
  );
  return {
    ...actual,
    useWorkspaces: () => ({
      workspaces: mockWorkspaceState.workspaces,
      activeWorkspace: mockWorkspaceState.workspaces[0] ?? null,
      isLoading: mockWorkspaceState.isLoading,
      hasInitialized: mockWorkspaceState.hasInitialized,
      setActiveWorkspace: vi.fn(),
      createWorkspace: vi.fn(),
      refreshWorkspaces: vi.fn(),
    }),
  };
});

vi.mock("@/core/theme", async () => {
  const actual = await vi.importActual<typeof import("@/core/theme")>("@/core/theme");
  return {
    ...actual,
    useTheme: () => ({
      activeTheme: null,
      systemThemes: [],
      isLoading: false,
      isThemeReady: false,
      refreshTheme: vi.fn(),
      updateTheme: vi.fn(),
    }),
  };
});

import { AuthenticatedShell, resolveLegendariosOriginFromWindow } from "@/App";
import { legendariosApi } from "../legendariosApi";
import { LegendariosView } from "../LegendariosView";

describe("Legendários — App Interno e Guarda de Acesso", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockAuthState.user = {
      id: "u-leg-1",
      email: "membro@valedasmesas.com",
      full_name: "Membro Legendário",
      is_active: true,
      is_superuser: false,
      created_at: "2026-12-20T10:00:00Z",
    };
    mockWorkspaceState.hasInitialized = true;
    mockWorkspaceState.isLoading = false;
    mockWorkspaceState.workspaces = [];
  });

  afterEach(() => {
    cleanup();
  });

  it("bloqueia painel geral SoftForge para contas restritas ao módulo legendarios", () => {
    mockWorkspaceState.workspaces = [
      {
        id: "ws-vdm",
        name: "Vale das Mesas",
        slug: "valedasmesas",
        owner_id: "owner-1",
        role: "member",
        allowed_modules: ["legendarios"],
        created_at: "2026-12-20T10:00:00Z",
      },
    ];

    render(<AuthenticatedShell onOpenDocs={vi.fn()} />);

    expect(
      screen.getByText("Acesso restrito à Plataforma Bora Legendário")
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Abrir Bora Legendário/i })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Sair \/ Trocar conta/i }));
    expect(mockLogout).toHaveBeenCalledTimes(1);
  });

  it("resolve origem do portal Bora Legendário para dev-sf, sf e localhost", () => {
    const originalLocation = window.location;
    const setHost = (hostname: string, protocol = "https:") => {
      Object.defineProperty(window, "location", {
        configurable: true,
        value: { hostname, protocol, href: `${protocol}//${hostname}/` },
      });
    };

    try {
      setHost("dev-sf.redepronta.com", "https:");
      expect(resolveLegendariosOriginFromWindow()).toBe(
        "https://dev2-valedasmesas.agy1.redepronta.com/dashboard"
      );
      setHost("sf.redepronta.com", "https:");
      expect(resolveLegendariosOriginFromWindow()).toBe("https://valedasmesas.com/dashboard");
      setHost("localhost", "http:");
      expect(resolveLegendariosOriginFromWindow()).toBe("http://localhost:5173/dashboard");
    } finally {
      Object.defineProperty(window, "location", {
        configurable: true,
        value: originalLocation,
      });
    }
  });

  it("renderiza KPIs e consulta de base no LegendariosView", async () => {
    vi.spyOn(legendariosApi, "getDashboard").mockResolvedValue({ dashboardModules: {} });
    vi.spyOn(legendariosApi, "getReportsSummary").mockResolvedValue({
      totalEventos: 22,
      totalLegendarios: 1667,
      totalServos: 11,
      totalConfirmacoesGeral: 14,
      totalComIgreja: 500,
      totalSemIgreja: 1167,
    });
    vi.spyOn(legendariosApi, "getPatchesPayload").mockResolvedValue({
      meusPatches: { resumo: { total_patches: 0, total_servicos: 0, total_validados: 0 } },
      gerenciamento: { pendentesValidacao: [] },
    });

    render(<LegendariosView hideSliceSettings />);

    await waitFor(() => {
      expect(screen.getByText("1667")).toBeInTheDocument();
    });
    expect(screen.getByText("Legendários — Vale das Mesas")).toBeInTheDocument();
    expect(screen.getByText("22")).toBeInTheDocument();
    expect(screen.getByText("11")).toBeInTheDocument();
  });
});
