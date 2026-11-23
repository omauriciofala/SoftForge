import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PROFILE_SUB_NAV } from "@/features/profile/meta";
import { ProfileView } from "@/features/profile/ProfileView";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockNavigate = vi.fn();
let mockPathname = "/perfil";
let mockSegments = ["perfil"];

vi.mock("@/features/auth/AuthContext", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/features/auth/AuthContext")>();
  const authValue = {
    user: {
      id: "user-owner-1",
      email: "owner@softforge.local",
      full_name: "Maurício Owner",
      avatar_url: null,
      preferred_font_scale: "",
      is_active: true,
      is_superuser: false,
      created_at: "2026-11-20T12:00:00Z",
    },
    isLoading: false,
    login: vi.fn(),
    logout: vi.fn(),
    refreshUser: vi.fn().mockResolvedValue(undefined),
    updateUser: vi.fn(),
  };
  return {
    ...actual,
    useAuth: () => authValue,
    useOptionalAuth: () => authValue,
  };
});

vi.mock("@/features/workspaces/WorkspaceContext", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/features/workspaces/WorkspaceContext")>();
  const wsValue = {
    workspaces: [
      {
        id: "ws-1",
        name: "Workspace Teste",
        slug: "teste",
        owner_id: "user-owner-1",
        role: "owner" as const,
        created_at: "2026-11-20T12:00:00Z",
      },
    ],
    activeWorkspace: {
      id: "ws-1",
      name: "Workspace Teste",
      slug: "teste",
      owner_id: "user-owner-1",
      role: "owner" as const,
      created_at: "2026-11-20T12:00:00Z",
    },
    isLoading: false,
    hasInitialized: true,
    setActiveWorkspace: vi.fn(),
    createWorkspace: vi.fn(),
    refreshWorkspaces: vi.fn().mockResolvedValue(undefined),
  };
  return {
    ...actual,
    useWorkspaces: () => wsValue,
    useOptionalWorkspaces: () => wsValue,
  };
});

vi.mock("@/core/theme", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/core/theme")>();
  return {
    ...actual,
    useTheme: () => ({
      activeTheme: null,
      systemThemes: [],
      isLoading: false,
      isThemeReady: true,
      refreshTheme: vi.fn().mockResolvedValue(undefined),
      updateTheme: vi.fn().mockResolvedValue(undefined),
    }),
  };
});

vi.mock("@/core/router", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/core/router")>();
  return {
    ...actual,
    useRouter: () => ({
      pathname: mockPathname,
      search: "",
      hash: "",
      segments: mockSegments,
      navigate: mockNavigate,
    }),
  };
});

describe("ProfileView (/perfil) — Sub-Sidebar (Perfil, Endereço e Segurança)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockNavigate.mockReset();
    mockPathname = "/perfil";
    mockSegments = ["perfil"];
  });

  afterEach(() => {
    cleanup();
  });

  it("declara PROFILE_SUB_NAV com grupo Minha Conta e 3 itens em ordem (dados, endereco, seguranca)", () => {
    expect(PROFILE_SUB_NAV).toHaveLength(1);
    expect(PROFILE_SUB_NAV[0].label).toBe("Minha Conta");
    expect(PROFILE_SUB_NAV[0].items.map((item) => ({ id: item.id, title: item.title }))).toEqual([
      { id: "dados", title: "Perfil" },
      { id: "endereco", title: "Endereço" },
      { id: "seguranca", title: "Segurança" },
    ]);
  });

  it("abre Perfil por padrão em /perfil sem ícone de engrenagem, sem SliceSettingsDrawer e sem space-y-6 na raiz", () => {
    const { container } = render(<ProfileView />);

    expect(screen.getByText("Dados Pessoais & Foto de Perfil")).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Alterar Senha" })).toBeNull();

    expect(screen.queryByRole("button", { name: /Configurações do Slice/i })).toBeNull();
    expect(screen.queryByRole("dialog", { name: /Painel de Operações/i })).toBeNull();

    const rootEl = container.firstElementChild;
    expect(rootEl?.className || "").not.toContain("space-y-6");
  });

  it("renderiza /perfil/endereco com busca CEP BrasilAPI, salvamento em Pessoas e link condicional Abrir em Pessoas", async () => {
    mockPathname = "/perfil/endereco";
    mockSegments = ["perfil", "endereco"];

    const getSpy = vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/pessoas/me/address")) {
        return {
          data: {
            person_id: "person-1",
            person_code: 101,
            person_name: "Maurício Owner",
            workspace_id: "ws-1",
            can_open_in_pessoas: true,
            addr_postcode: "",
            addr_street: "",
            addr_number: "",
            addr_complement: "",
            addr_neighborhood: "",
            addr_city: "",
            addr_state: "",
            addr_ibge_code: null,
          },
        } as never;
      }
      if (url.includes("/brasilapi/cep/30140071")) {
        return {
          data: {
            cep: "30140-071",
            street: "Avenida Brasil",
            neighborhood: "Funcionários",
            city: "Belo Horizonte",
            state: "MG",
          },
        } as never;
      }
      return { data: {} } as never;
    });

    const patchSpy = vi.spyOn(AXIOS_INSTANCE, "patch").mockResolvedValue({
      data: {
        person_id: "person-1",
        person_code: 101,
        person_name: "Maurício Owner",
        workspace_id: "ws-1",
        can_open_in_pessoas: true,
        addr_postcode: "30140-071",
        addr_street: "Avenida Brasil",
        addr_number: "1000",
        addr_complement: "Sala 12",
        addr_neighborhood: "Funcionários",
        addr_city: "Belo Horizonte",
        addr_state: "MG",
        addr_ibge_code: null,
      },
    } as never);

    render(<ProfileView />);

    expect(await screen.findByText("#101 — Maurício Owner")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Abrir em Pessoas/i })).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("CEP"), { target: { value: "30140071" } });
    fireEvent.click(screen.getByRole("button", { name: /Buscar CEP/i }));

    await waitFor(() => {
      expect(getSpy).toHaveBeenCalledWith("/api/v1/brasilapi/cep/30140071");
      expect((screen.getByLabelText("Logradouro") as HTMLInputElement).value).toBe(
        "Avenida Brasil"
      );
      expect((screen.getByLabelText("Cidade") as HTMLInputElement).value).toBe("Belo Horizonte");
      expect((screen.getByLabelText("UF") as HTMLInputElement).value).toBe("MG");
    });

    fireEvent.change(screen.getByLabelText("Número"), { target: { value: "1000" } });
    fireEvent.change(screen.getByLabelText("Complemento"), { target: { value: "Sala 12" } });
    fireEvent.click(screen.getByRole("button", { name: "Salvar" }));

    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/pessoas/me/address",
        expect.objectContaining({
          addr_postcode: "30140-071",
          addr_street: "Avenida Brasil",
          addr_number: "1000",
          addr_city: "Belo Horizonte",
          addr_state: "MG",
        })
      );
    });

    // Quando can_open_in_pessoas=false (ex.: Viewer sem acesso à listagem Pessoas), oculta o link
    cleanup();
    getSpy.mockImplementationOnce(async () => ({
      data: {
        person_id: "person-2",
        person_code: 102,
        person_name: "Convidado Viewer",
        workspace_id: "ws-1",
        can_open_in_pessoas: false,
        addr_postcode: null,
        addr_street: null,
        addr_number: null,
        addr_complement: null,
        addr_neighborhood: null,
        addr_city: null,
        addr_state: null,
        addr_ibge_code: null,
      },
    }) as never);

    render(<ProfileView />);
    expect(await screen.findByText("#102 — Convidado Viewer")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Abrir em Pessoas/i })).toBeNull();
  });

  it("renderiza /perfil/seguranca com Alterar Senha, resumo OAuth/sessões e ação Encerrar outras sessões", async () => {
    mockPathname = "/perfil/seguranca";
    mockSegments = ["perfil", "seguranca"];

    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({
      data: {
        email: "owner@softforge.local",
        has_password: true,
        oauth_providers: ["google"],
        active_sessions_count: 3,
      },
    } as never);

    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({
      data: {
        revoked_count: 2,
        active_sessions_count: 1,
        message: "2 outra(s) sessão(ões) encerrada(s) com sucesso.",
      },
    } as never);

    render(<ProfileView />);

    expect(screen.getByRole("heading", { name: "Alterar Senha" })).toBeInTheDocument();
    expect(await screen.findByText("Google")).toBeInTheDocument();
    expect(screen.getByTestId("profile-active-sessions-count").textContent).toBe("3");

    const revokeBtn = screen.getByRole("button", { name: /Encerrar outras sessões/i });
    expect(revokeBtn).not.toBeDisabled();
    fireEvent.click(revokeBtn);

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/auth/me/sessions/revoke-others",
        expect.any(Object)
      );
      expect(screen.getByTestId("profile-active-sessions-count").textContent).toBe("1");
      expect(
        screen.getByText("2 outra(s) sessão(ões) encerrada(s) com sucesso.")
      ).toBeInTheDocument();
    });
  });
});
