import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { generateBlueprintTsx } from "@/features/design_system/tsxCodegen";
import { VisualStageBuilder } from "@/features/design_system/VisualStageBuilder";

const mockGet = vi.fn();
const mockPost = vi.fn();
const mockPut = vi.fn();
const mockNavigate = vi.fn();

vi.mock("@/lib/api-client", () => ({
  AXIOS_INSTANCE: {
    get: (...args: unknown[]) => mockGet(...args),
    post: (...args: unknown[]) => mockPost(...args),
    put: (...args: unknown[]) => mockPut(...args),
  },
}));

vi.mock("@/core/router", () => ({
  useRouter: () => ({
    pathname: "/d/sf-design/palco",
    search: "",
    segments: ["d", "sf-design", "palco"],
    navigate: mockNavigate,
  }),
}));

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useOptionalWorkspaces: () => ({
    activeWorkspace: { id: "ws-1", name: "Rede Pronta" },
  }),
}));

describe("Fase 3 (45X-Y3X) — tsxCodegen e VisualStageBuilder", () => {
  beforeEach(() => {
    mockGet.mockReset();
    mockPost.mockReset();
    mockPut.mockReset();
    mockNavigate.mockReset();
  });

  it("gera código TSX limpo e determinístico com imports exatos de @/components/ui/*", () => {
    const code = generateBlueprintTsx({
      componentName: "FrotasView",
      title: "Gestão de Frotas",
      subtitle: "Indicadores e listagem de veículos.",
      nodes: [
        {
          id: "n1",
          component: "KpiCard",
          colSpan: 4,
          props: { label: "Veículos", value: "48", variant: "success" },
        },
        {
          id: "n2",
          component: "Button",
          colSpan: 4,
          props: { label: "Novo", variant: "default", size: "sm" },
        },
      ],
    });

    expect(code).toContain('import { Button } from "@/components/ui/button";');
    expect(code).toContain('import { KpiCard } from "@/components/ui/kpi-card";');
    expect(code).toContain('import { PageHeader } from "@/components/ui/page-header";');
    expect(code).toContain("export const FrotasView: React.FC = () => {");
    expect(code).toContain('className="grid grid-cols-12 gap-4"');
    expect(code).toContain('className="col-span-12 md:col-span-4"');
    expect(code).not.toContain("dnd-kit");
  });

  it("adiciona componente no palco Grid 12, altera col-span e salva Blueprint BP-0001", async () => {
    mockGet.mockResolvedValue({ data: [] });
    mockPost.mockResolvedValueOnce({
      data: {
        id: "bp-id-1",
        code: "BP-0001",
        name: "Painel Operacional",
        target_feature: "painel_operacional",
        layout_json: [],
        generated_tsx: "",
      },
    });

    render(<VisualStageBuilder />);

    expect(screen.getByTestId("visual-stage-builder")).toBeInTheDocument();

    // Adiciona um botão da paleta e altera largura no inspetor para 6 cols
    fireEvent.click(screen.getByTestId("palette-add-Button"));
    fireEvent.click(screen.getByTestId("inspector-span-6"));

    // Salva Blueprint BP-0001
    fireEvent.click(screen.getByTestId("stage-save-blueprint-btn"));

    await waitFor(() => {
      expect(mockPost).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/design-studio/blueprints",
        expect.objectContaining({
          name: "Painel Operacional",
          design_system: "sf-design",
        })
      );
    });

    expect(await screen.findByTestId("stage-blueprint-code")).toHaveTextContent("BP-0001");
  });
});
