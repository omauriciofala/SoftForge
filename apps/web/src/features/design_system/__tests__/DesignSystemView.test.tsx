import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DesignSystemView } from "@/features/design_system/DesignSystemView";

const mockWs = {
  id: "ws-design-1",
  name: "Workspace Design",
  slug: "ws-design",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-11-01T00:00:00Z",
};

const mockNavigate = vi.fn();

vi.mock("@/core/router", () => ({
  useRouter: () => ({
    pathname: "/design/design-md",
    search: "",
    segments: ["design", "design-md"],
    navigate: mockNavigate,
  }),
}));

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({
    activeWorkspace: mockWs,
    workspaces: [mockWs],
  }),
  useOptionalWorkspaces: () => ({
    activeWorkspace: mockWs,
    workspaces: [mockWs],
  }),
}));

vi.mock("@/features/auth/AuthContext", () => ({
  useAuth: () => ({
    user: { id: "u-1", full_name: "Owner", email: "o@sf.com" },
  }),
}));

vi.mock("@/core/theme", () => ({
  useTheme: () => ({ activeTheme: null }),
}));

describe("Tarefa #155 — Topo exclusivamente informativo em /design/*", () => {
  beforeEach(() => {
    mockNavigate.mockReset();
  });

  it("renderiza a seção informativa de /design/design-md sem botão Copiar DESIGN.md e sem engrenagem mesmo para Owner", () => {
    render(<DesignSystemView />);

    expect(
      screen.getByText(/Opções do Tema & White-Labeling por Tenant/i)
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Copiar DESIGN\.md/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /Configurações do Slice/i })).toBeNull();
  });
});
