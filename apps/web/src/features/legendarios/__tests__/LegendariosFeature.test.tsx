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
      setHost("dev2-sf.redepronta.com", "https:");
      expect(resolveLegendariosOriginFromWindow()).toBe(
        "https://dev2-valedasmesas.agy1.redepronta.com/dashboard"
      );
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
    const spyBases = vi.spyOn(legendariosApi, "listBases").mockResolvedValue({
      active_base_id: "base-vdm",
      bases: [
        {
          id: "base-vdm",
          workspace_id: "ws-vdm",
          nome: "Vale das Mesas",
          slug: "valedasmesas",
          cidade: "Ipatinga",
          uf: "MG",
          domains: ["valedasmesas.com", "dev2.valedasmesas.com"],
          ativo: true,
          is_default: true,
          pessoas_count: 1667,
          eventos_count: 22,
          patches_pendentes_count: 0,
        },
      ],
    });

    render(<LegendariosView hideSliceSettings />);

    await waitFor(() => {
      expect(screen.getByText("1667")).toBeInTheDocument();
    });
    expect(spyCfg).toHaveBeenCalledWith("ws-vdm");
    expect(spyDash).toHaveBeenCalledWith("valedasmesas");
    expect(spyRep).toHaveBeenCalledWith("valedasmesas");
    expect(spyPatches).toHaveBeenCalledWith("valedasmesas");
    expect(spyBases).toHaveBeenCalledWith("valedasmesas");
    expect(screen.getByText("Legendários — Vale das Mesas")).toBeInTheDocument();
    expect(screen.getByText("22")).toBeInTheDocument();
    expect(screen.getByText("11")).toBeInTheDocument();
  });

  it("permite alternar Base no seletor e criar nova Base na aba Bases", async () => {
    mockWorkspaceState.workspaces = [WS_RDP];
    vi.spyOn(legendariosApi, "getSliceSettings").mockResolvedValue({ is_enabled: true });
    vi.spyOn(legendariosApi, "getDashboard").mockResolvedValue({ dashboardModules: {} });
    const spyRep = vi
      .spyOn(legendariosApi, "getReportsSummary")
      .mockResolvedValueOnce({
        totalEventos: 22,
        totalLegendarios: 1667,
        totalServos: 11,
        totalConfirmacoesGeral: 14,
        totalComIgreja: 500,
        totalSemIgreja: 1167,
      })
      .mockResolvedValueOnce({
        totalEventos: 3,
        totalLegendarios: 45,
        totalServos: 4,
        totalConfirmacoesGeral: 10,
        totalComIgreja: 30,
        totalSemIgreja: 15,
      });
    vi.spyOn(legendariosApi, "getPatchesPayload").mockResolvedValue({
      meusPatches: { resumo: { total_patches: 0, total_servicos: 0, total_validados: 0 } },
      gerenciamento: { pendentesValidacao: [] },
    });
    vi.spyOn(legendariosApi, "listBases").mockResolvedValue({
      active_base_id: "base-vdm",
      bases: [
        {
          id: "base-vdm",
          workspace_id: "ws-rdp",
          nome: "Vale das Mesas",
          slug: "valedasmesas",
          cidade: "Ipatinga",
          uf: "MG",
          domains: ["dev2.valedasmesas.com"],
          ativo: true,
          is_default: true,
          pessoas_count: 1667,
          eventos_count: 22,
          patches_pendentes_count: 0,
        },
        {
          id: "base-bh",
          workspace_id: "ws-rdp",
          nome: "Belo Horizonte",
          slug: "bh",
          cidade: "Belo Horizonte",
          uf: "MG",
          domains: ["bh.valedasmesas.com"],
          ativo: true,
          is_default: false,
          pessoas_count: 45,
          eventos_count: 3,
          patches_pendentes_count: 0,
        },
      ],
    });
    const spyCreateBase = vi.spyOn(legendariosApi, "createBase").mockResolvedValue({
      message: "Base criada com sucesso!",
      base: {
        id: "base-betim",
        workspace_id: "ws-rdp",
        nome: "Betim",
        slug: "betim",
        cidade: "Betim",
        uf: "MG",
        domains: ["betim.valedasmesas.com"],
        ativo: true,
        is_default: false,
        pessoas_count: 0,
        eventos_count: 0,
        patches_pendentes_count: 0,
      },
    });

    render(<LegendariosView hideSliceSettings />);

    await waitFor(() => {
      expect(screen.getByText("Legendários — Vale das Mesas")).toBeInTheDocument();
    });

    const baseSelect = screen.getByLabelText("Selecionar Base Legendários");
    fireEvent.change(baseSelect, { target: { value: "base-bh" } });

    await waitFor(() => {
      expect(spyRep).toHaveBeenCalledWith("rdp", "base-bh");
      expect(screen.getByText("Legendários — Belo Horizonte")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Bases/i }));
    fireEvent.click(screen.getByRole("button", { name: /Nova Base/i }));

    fireEvent.change(screen.getByPlaceholderText("Ex.: Vale das Mesas"), {
      target: { value: "Betim" },
    });
    fireEvent.change(screen.getByPlaceholderText("valedasmesas.com, dev2.valedasmesas.com"), {
      target: { value: "betim.valedasmesas.com" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^Salvar$/i }));

    await waitFor(() => {
      expect(spyCreateBase).toHaveBeenCalledWith(
        expect.objectContaining({
          nome: "Betim",
          domains: ["betim.valedasmesas.com"],
        }),
        "rdp"
      );
    });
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
