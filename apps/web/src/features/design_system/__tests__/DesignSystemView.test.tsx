import { fireEvent, render, screen } from "@testing-library/react";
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
let mockSegments: string[] = ["design", "design-md"];

vi.mock("@/core/router", () => ({
  useRouter: () => ({
    pathname: `/${mockSegments.join("/")}`,
    search: "",
    segments: mockSegments,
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

describe("DesignSystemView — Vitrine limpa e sem poluição textual", () => {
  beforeEach(() => {
    mockNavigate.mockReset();
    mockSegments = ["design", "design-md"];
  });

  it("exibe apenas o documento DESIGN.md direto em /design/design-md, sem cards introdutórios, DO/DON'T, wireframe duplicado ou engrenagem (#155)", () => {
    render(<DesignSystemView />);

    expect(screen.getAllByText("DESIGN.md").length).toBeGreaterThanOrEqual(1);
    expect(
      screen.getByText(/SoftForge — Design System & UI\/UX Specification/i)
    ).toBeInTheDocument();
    expect(screen.queryByText(/Opções do Tema & White-Labeling por Tenant/i)).toBeNull();
    expect(screen.queryByText(/Você está aqui/i)).toBeNull();
    expect(screen.queryByText(/Padrão Canônico Obrigatório/i)).toBeNull();
    expect(screen.queryByText(/Wireframe & Cotas do Esqueleto/i)).toBeNull();
    expect(screen.queryByText(/ZONA 1\.1 • BRAND/i)).toBeNull();
    expect(screen.queryByRole("button", { name: /Copiar DESIGN\.md/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /Configurações do Slice/i })).toBeNull();
  });

  it("renderiza /design/botoes-acoes sem 'Regra Pétrea', sem frases tutoriais e com rótulos enxutos de 1 palavra PT-BR", () => {
    mockSegments = ["design", "botoes-acoes"];
    render(<DesignSystemView />);

    expect(screen.getByText("Botões (<Button />)")).toBeInTheDocument();
    expect(screen.getByText("Menu Kebab (<ActionMenu />)")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Primária" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Secundária" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Auxiliar" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Discreta" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Excluir" })).toBeInTheDocument();

    expect(screen.queryByText(/Regra Pétrea/i)).toBeNull();
    expect(screen.queryByText(/Clique no botão Kebab/i)).toBeNull();
    expect(screen.queryByText(/Observe que cada item/i)).toBeNull();
    expect(screen.queryByText(/\(Default\)/i)).toBeNull();
    expect(screen.queryByText(/\(Outline\)/i)).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Ações" }));
    expect(screen.getByRole("button", { name: "Visualizar" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Editar" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Anexos" })).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Excluir" })).toHaveLength(2);
    fireEvent.click(screen.getByRole("button", { name: "Visualizar" }));
    expect(screen.getByText("Visualizar")).toBeInTheDocument();
  });

  it("remove avisos 'Regra Pétrea', etiquetas soltas e caixas DO/DON'T em /design/cores-tokens e /design/formularios-inputs", () => {
    mockSegments = ["design", "cores-tokens"];
    const { unmount } = render(<DesignSystemView />);

    expect(screen.getByText("Tokens Semânticos")).toBeInTheDocument();
    expect(screen.queryByText(/Regra Pétrea/i)).toBeNull();
    expect(screen.queryByText(/Uso Exclusivo sob Pedido Explícito/i)).toBeNull();
    unmount();

    mockSegments = ["design", "formularios-inputs"];
    render(<DesignSystemView />);

    expect(screen.queryByText(/Regra Pétrea/i)).toBeNull();
    expect(screen.queryByText(/Proibido/i)).toBeNull();
    expect(screen.queryByText(/Botão \(×\) automático/i)).toBeNull();
    expect(screen.queryByText(/border-destructive/i)).toBeNull();
    expect(screen.queryByText(/Padrão Canônico Obrigatório/i)).toBeNull();
  });
});
