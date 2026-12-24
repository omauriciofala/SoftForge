import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { User } from "../AuthContext";
import type { Workspace } from "../../workspaces/WorkspaceContext";

const mockLogout = vi.fn().mockResolvedValue(undefined);
const mockAuthState: { user: User | null } = {
  user: null,
};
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

import { AuthenticatedShell, resolveCarrozOriginFromWindow } from "@/App";

describe("AuthenticatedShell — Bloqueio de acesso ao SoftForge para contas exclusivas Carroz", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockAuthState.user = {
      id: "u-1",
      email: "vendedor@carroz.dev",
      full_name: "Vendedor Carroz",
      is_active: true,
      is_superuser: false,
      created_at: "2026-12-16T10:00:00Z",
    };
    mockWorkspaceState.hasInitialized = true;
    mockWorkspaceState.isLoading = false;
    mockWorkspaceState.workspaces = [];
  });

  afterEach(() => {
    cleanup();
  });

  it("exibe tela dedicada PT-BR quando todos os workspaces do usuário não-superuser são restritos a Carroz", () => {
    mockWorkspaceState.workspaces = [
      {
        id: "ws-1",
        name: "Prime Motors",
        slug: "prime-motors",
        owner_id: "owner-1",
        role: "member",
        allowed_modules: ["carroz"],
        created_at: "2026-12-16T10:00:00Z",
      },
    ];

    render(<AuthenticatedShell onOpenDocs={vi.fn()} />);

    expect(screen.getByText("Acesso restrito ao módulo Carroz")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Abrir Carroz/i })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Sair \/ Trocar conta/i }));
    expect(mockLogout).toHaveBeenCalledTimes(1);
  });

  it("não bloqueia superuser mesmo que todos os workspaces tenham allowed_modules=['carroz']", () => {
    mockAuthState.user = {
      ...mockAuthState.user!,
      is_superuser: true,
    };
    mockWorkspaceState.workspaces = [
      {
        id: "ws-1",
        name: "Prime Motors",
        slug: "prime-motors",
        owner_id: "owner-1",
        role: "member",
        allowed_modules: ["carroz"],
        created_at: "2026-12-16T10:00:00Z",
      },
    ];

    render(<AuthenticatedShell onOpenDocs={vi.fn()} />);

    expect(screen.queryByText("Acesso restrito ao módulo Carroz")).not.toBeInTheDocument();
    expect(screen.getByText("Iniciando SoftForge...")).toBeInTheDocument();
  });

  it("não bloqueia quando ao menos um workspace é owner ou possui allowed_modules=null", () => {
    mockWorkspaceState.workspaces = [
      {
        id: "ws-1",
        name: "Loja A",
        slug: "loja-a",
        owner_id: "owner-1",
        role: "member",
        allowed_modules: ["carroz"],
        created_at: "2026-12-16T10:00:00Z",
      },
      {
        id: "ws-2",
        name: "Loja B",
        slug: "loja-b",
        owner_id: "u-1",
        role: "owner",
        allowed_modules: ["carroz"],
        created_at: "2026-12-16T10:00:00Z",
      },
    ];

    render(<AuthenticatedShell onOpenDocs={vi.fn()} />);
    expect(screen.queryByText("Acesso restrito ao módulo Carroz")).not.toBeInTheDocument();
  });

  it("resolve corretamente a origem do Carroz para ambientes dev-sf, sf, dev-* e localhost", () => {
    const originalLocation = window.location;
    const setHost = (hostname: string, protocol = "https:") => {
      Object.defineProperty(window, "location", {
        configurable: true,
        value: { hostname, protocol, href: `${protocol}//${hostname}/` },
      });
    };

    try {
      setHost("dev2-sf.redepronta.com", "https:");
      expect(resolveCarrozOriginFromWindow()).toBe("https://dev2-carroz.redepronta.com");

      setHost("dev-sf.redepronta.com", "https:");
      expect(resolveCarrozOriginFromWindow()).toBe("https://dev2-carroz.redepronta.com");

      setHost("sf.redepronta.com", "https:");
      expect(resolveCarrozOriginFromWindow()).toBe("https://carroz.redepronta.com");

      setHost("dev-app.exemplo.com", "https:");
      expect(resolveCarrozOriginFromWindow()).toBe("https://dev2-carroz.app.exemplo.com");

      setHost("localhost", "http:");
      expect(resolveCarrozOriginFromWindow()).toBe("http://localhost:5175");

      setHost("exemplo.com", "https:");
      expect(resolveCarrozOriginFromWindow()).toBe("https://carroz.exemplo.com");
    } finally {
      Object.defineProperty(window, "location", {
        configurable: true,
        value: originalLocation,
      });
    }
  });
});
