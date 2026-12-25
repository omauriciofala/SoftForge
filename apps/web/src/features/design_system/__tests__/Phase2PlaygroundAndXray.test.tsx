import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ComponentPlaygroundPanel } from "@/features/design_system/ComponentPlaygroundPanel";
import { DesignXrayPanel } from "@/features/design_system/DesignXrayPanel";

const mockGet = vi.fn();
const mockPost = vi.fn();
const mockNavigate = vi.fn();

vi.mock("@/lib/api-client", () => ({
  AXIOS_INSTANCE: {
    get: (...args: unknown[]) => mockGet(...args),
    post: (...args: unknown[]) => mockPost(...args),
  },
}));

vi.mock("@/core/router", () => ({
  useRouter: () => ({
    pathname: "/d/sf-design/raio-x",
    search: "",
    segments: ["d", "sf-design", "raio-x"],
    navigate: mockNavigate,
  }),
}));

describe("Fase 2 (XKE-3QD) — ComponentPlaygroundPanel e DesignXrayPanel", () => {
  beforeEach(() => {
    mockGet.mockReset();
    mockPost.mockReset();
    mockNavigate.mockReset();
  });

  it("renderiza registry.json com hash SHA-256, salva variante e carrega aba Código (.tsx)", async () => {
    mockPost.mockResolvedValueOnce({
      data: { ok: true, slug: "acao-rapida", commit_sha: "abc1234" },
    });
    mockGet.mockResolvedValueOnce({
      data: {
        ok: true,
        file: "src/components/ui/button.tsx",
        content: "export const Button = () => null;",
        sha256: "3fc6e8b5",
      },
    });

    render(<ComponentPlaygroundPanel />);

    expect(screen.getByTestId("component-playground-panel")).toBeInTheDocument();
    expect(screen.getByTestId("playground-component-hash")).toHaveTextContent(/^sha256:/);

    fireEvent.change(screen.getByTestId("playground-preset-name-input"), {
      target: { value: "Ação Rápida" },
    });
    fireEvent.click(screen.getByTestId("playground-save-preset-btn"));

    await waitFor(() => {
      expect(mockPost).toHaveBeenCalledWith(
        "/api/v1/design-mode/registry-preset",
        expect.objectContaining({ kind: "preset", component_name: "Button", name: "Ação Rápida" })
      );
    });

    fireEvent.click(screen.getByRole("button", { name: "Código" }));
    await waitFor(() => {
      expect(mockGet).toHaveBeenCalledWith(
        "/api/v1/design-mode/component-source",
        expect.objectContaining({ params: { file: "src/components/ui/button.tsx" } })
      );
    });
    expect(screen.getByTestId("playground-code-tab")).toBeInTheDocument();
  });

  it("renderiza métricas do Raio-X AST e dispara codemod em lote para itens diretos", async () => {
    mockGet.mockResolvedValue({
      data: {
        ok: true,
        scannedFiles: 42,
        summary: {
          canonicalCount: 180,
          legacyCount: 20,
          directLegacyCount: 15,
          complexLegacyCount: 5,
          violationCount: 2,
          adoptionRate: 90,
        },
        components: [
          {
            name: "Button",
            file: "src/components/ui/button.tsx",
            category: "acoes",
            version: "1.0.0",
            sha256: "3fc6e8b561cb58d0",
            enforced: true,
            canonicalCount: 180,
            legacyCount: 15,
            directCount: 15,
            complexCount: 0,
            adoptionRate: 92.3,
          },
        ],
        legacyItems: [
          {
            id: "src/features/demo/DemoView.tsx:12:4:input",
            file: "src/features/demo/DemoView.tsx",
            line: 12,
            column: 4,
            loc: "src/features/demo/DemoView.tsx:12:4",
            tag: "input",
            suggestedComponent: "ClearableInput",
            classification: "direto",
            reason: "Input textual compatível.",
            snippet: "<input value={q} />",
          },
        ],
        violations: [
          {
            id: "v1",
            rule: "slash_synonym",
            severity: "warning",
            file: "src/features/demo/DemoView.tsx",
            line: 8,
            loc: "src/features/demo/DemoView.tsx:8:4",
            text: "Login / E-mail",
            message: 'Texto com barra de sinônimo (" / "): "Login / E-mail".',
          },
        ],
      },
    });
    mockPost.mockResolvedValueOnce({
      data: { ok: true, diff: "-<input />\n+<ClearableInput />", swapped_count: 1, commit_sha: "def5678" },
    });

    render(<DesignXrayPanel />);

    await waitFor(() => {
      expect(screen.getByText("90%")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Legado" }));
    const checkbox = screen.getByLabelText("Selecionar src/features/demo/DemoView.tsx:12:4");
    fireEvent.click(checkbox);
    fireEvent.click(screen.getByTestId("xray-apply-swap-btn"));

    await waitFor(() => {
      expect(mockPost).toHaveBeenCalledWith(
        "/api/v1/design-mode/codemod-swap",
        expect.objectContaining({
          dry_run: false,
          items: [
            {
              loc: "src/features/demo/DemoView.tsx:12:4",
              targetComponent: "ClearableInput",
            },
          ],
        })
      );
    });

    fireEvent.click(screen.getByRole("button", { name: "Desvios" }));
    expect(screen.getByText(/barra de sinônimo/i)).toBeInTheDocument();
  });
});
