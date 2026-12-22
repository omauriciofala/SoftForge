import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { User } from "@/features/auth/AuthContext";
import type { Workspace } from "@/features/workspaces/WorkspaceContext";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockLogout = vi.fn().mockResolvedValue(undefined);
const mockSetActiveWorkspace = vi.fn();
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
      setActiveWorkspace: mockSetActiveWorkspace,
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

vi.mock("@/core/router", async () => {
  const actual = await vi.importActual<typeof import("@/core/router")>("@/core/router");
  return {
    ...actual,
    useRouter: () => ({
      pathname: "/home/inicio",
      segments: ["home", "inicio"],
      navigate: vi.fn(),
    }),
  };
});

import { AuthenticatedShell, resolveLegendariosOriginFromWindow } from "@/App";
import { StartpageView } from "@/features/startpage/StartpageView";
import { legendariosApi } from "../legendariosApi";
import { LegendariosView } from "../LegendariosView";

const WS_VALE: Workspace = {
  id: "ws-vdm",
  name: "Vale das Mesas",
  slug: "valedasmesas",
  owner_id: "owner-1",
  role: "owner",
  allowed_modules: null,
  created_at: "2026-12-20T10:00:00Z",
};

const WS_RDP: Workspace = {
  id: "ws-rdp",
  name: "Rede Pronta",
  slug: "rdp",
  owner_id: "owner-1",
  role: "owner",
  allowed_modules: null,
  created_at: "2026-12-20T10:00:00Z",
};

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
    vi.restoreAllMocks();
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

  it("renderiza KPIs e envia workspace_slug do workspace ativo no LegendariosView", async () => {
    mockWorkspaceState.workspaces = [WS_VALE];
    const spyCfg = vi
      .spyOn(legendariosApi, "getSliceSettings")
      .mockResolvedValue({ is_enabled: true });
    const spyDash = vi
      .spyOn(legendariosApi, "getDashboard")
      .mockResolvedValue({ dashboardModules: {} });
    const spyRep = vi.spyOn(legendariosApi, "getReportsSummary").mockResolvedValue({
      totalEventos: 22,
      totalLegendarios: 1667,
      totalServos: 11,
      totalConfirmacoesGeral: 14,
      totalComIgreja: 500,
      totalSemIgreja: 1167,
    });
    const spyPatches = vi.spyOn(legendariosApi, "getPatchesPayload").mockResolvedValue({
      meusPatches: { resumo: { total_patches: 0, total_servicos: 0, total_validados: 0 } },
      gerenciamento: { pendentesValidacao: [] },
    });

    render(<LegendariosView hideSliceSettings />);

    await waitFor(() => {
      expect(screen.getByText("1667")).toBeInTheDocument();
    });
    expect(spyCfg).toHaveBeenCalledWith("ws-vdm");
    expect(spyDash).toHaveBeenCalledWith("valedasmesas");
    expect(spyRep).toHaveBeenCalledWith("valedasmesas");
    expect(spyPatches).toHaveBeenCalledWith("valedasmesas");
    expect(screen.getByText("Legendários — Vale das Mesas")).toBeInTheDocument();
    expect(screen.getByText("22")).toBeInTheDocument();
    expect(screen.getByText("11")).toBeInTheDocument();
  });

  it("exibe estado amigável para owner quando desabilitado, permite ativar e trocar de workspace", async () => {
    mockWorkspaceState.workspaces = [WS_RDP, WS_VALE];
    const spyCfg = vi
      .spyOn(legendariosApi, "getSliceSettings")
      .mockResolvedValueOnce({ is_enabled: false })
      .mockResolvedValueOnce({ is_enabled: true });
    const spyEnable = vi
      .spyOn(legendariosApi, "enableSlice")
      .mockResolvedValue({ is_enabled: true });
    const spyDash = vi
      .spyOn(legendariosApi, "getDashboard")
      .mockResolvedValue({ dashboardModules: {} });
    vi.spyOn(legendariosApi, "getReportsSummary").mockResolvedValue({
      totalEventos: 5,
      totalLegendarios: 120,
      totalServos: 3,
      totalConfirmacoesGeral: 2,
      totalComIgreja: 80,
      totalSemIgreja: 40,
    });
    vi.spyOn(legendariosApi, "getPatchesPayload").mockResolvedValue({
      meusPatches: { resumo: { total_patches: 0, total_servicos: 0, total_validados: 0 } },
      gerenciamento: { pendentesValidacao: [] },
    });

    render(<LegendariosView hideSliceSettings />);

    await waitFor(() => {
      expect(
        screen.getByText("Módulo Legendários desabilitado neste workspace")
      ).toBeInTheDocument();
    });
    expect(spyDash).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: /Trocar para Vale das Mesas/i }));
    expect(mockSetActiveWorkspace).toHaveBeenCalledWith(WS_VALE);

    fireEvent.click(screen.getByRole("button", { name: /Ativar Legendários neste workspace/i }));
    await waitFor(() => {
      expect(spyEnable).toHaveBeenCalledWith("ws-rdp");
      expect(spyCfg).toHaveBeenCalledTimes(2);
      expect(spyDash).toHaveBeenCalledWith("rdp");
    });
  });

  it("oculta botão de ativação para member quando módulo está desabilitado", async () => {
    mockWorkspaceState.workspaces = [{ ...WS_RDP, role: "member" }, WS_VALE];
    vi.spyOn(legendariosApi, "getSliceSettings").mockResolvedValue({ is_enabled: false });
    const spyDash = vi.spyOn(legendariosApi, "getDashboard");

    render(<LegendariosView hideSliceSettings />);

    await waitFor(() => {
      expect(
        screen.getByText("Módulo Legendários desabilitado neste workspace")
      ).toBeInTheDocument();
    });
    expect(spyDash).not.toHaveBeenCalled();
    expect(
      screen.queryByRole("button", { name: /Ativar Legendários neste workspace/i })
    ).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Trocar para Vale das Mesas/i })).toBeInTheDocument();
  });

  it("oculta tile Legendários na Startpage quando is_enabled=false mesmo para owner", async () => {
    mockWorkspaceState.workspaces = [WS_RDP];
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/slices")) {
        return { data: [{ slice_id: "legendarios", is_enabled: false }] } as never;
      }
      return { data: [] } as never;
    });

    render(<StartpageView />);

    await waitFor(() => {
      expect(AXIOS_INSTANCE.get).toHaveBeenCalledWith("/api/v1/workspaces/ws-rdp/slices");
    });
    expect(screen.queryByText("Legendários")).not.toBeInTheDocument();
  });
});
