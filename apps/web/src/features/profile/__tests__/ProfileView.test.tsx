import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ProfileView } from "@/features/profile/ProfileView";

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
      pathname: "/perfil",
      search: "",
      hash: "",
      segments: ["perfil"],
      navigate: vi.fn(),
    }),
  };
});

describe("ProfileView (/perfil) — Sem ícone de engrenagem e sem SliceSettingsDrawer", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    cleanup();
  });

  it("não renderiza o botão de engrenagem nem o SliceSettingsDrawer mesmo quando o usuário é owner e remove space-y-6 da raiz", () => {
    const { container } = render(<ProfileView />);

    expect(screen.getByText("Dados Pessoais & Foto de Perfil")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Alterar Senha" })).toBeTruthy();

    expect(screen.queryByRole("button", { name: /Configurações do Slice/i })).toBeNull();
    expect(screen.queryByRole("dialog", { name: /Painel de Operações/i })).toBeNull();

    const rootEl = container.firstElementChild;
    expect(rootEl?.className || "").not.toContain("space-y-6");
  });
});
