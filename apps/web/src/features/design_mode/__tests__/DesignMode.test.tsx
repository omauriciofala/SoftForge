import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { DesignModeRoot } from "../DesignModeProvider";

vi.mock("@/lib/api-client", () => ({
  AXIOS_INSTANCE: {
    get: vi.fn(),
    post: vi.fn(),
  },
}));

describe("DesignModeRoot", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(AXIOS_INSTANCE.get).mockResolvedValue({
      data: {
        enabled: true,
        bridge_online: true,
        head_sha: "abc1234",
        head_subject: "ui(design): teste",
        can_revert: true,
      },
    });
  });

  it("renderiza barra flutuante e bloqueia edição de dado dinâmico com aviso de cadeado", async () => {
    const onClose = vi.fn();
    render(
      <div>
        <main>
          <span
            data-sf-loc="src/features/demo/DemoView.tsx:12:6"
            data-sf-dynamic="true"
          >
            João Silva
          </span>
        </main>
        <DesignModeRoot active={true} onClose={onClose} />
      </div>
    );

    expect(screen.getByTestId("design-mode-floating-bar")).toBeInTheDocument();
    expect(screen.getByTestId("design-mode-pending-count")).toHaveTextContent("0");
    expect(screen.getByTestId("design-mode-save-btn")).toBeDisabled();

    const dynEl = screen.getByText("João Silva");
    fireEvent.doubleClick(dynEl);

    await waitFor(() => {
      expect(screen.getByTestId("design-mode-toast")).toHaveTextContent(
        "Dado dinâmico da API"
      );
    });
    expect(screen.getByTestId("design-mode-pending-count")).toHaveTextContent("0");
  });

  it("permite editar textos pela Grade de Textos com preview 0ms e descartar restaurando o DOM", async () => {
    const onClose = vi.fn();
    render(
      <div>
        <main>
          <h1 data-sf-loc="src/features/demo/DemoView.tsx:20:4">Título Original</h1>
        </main>
        <DesignModeRoot active={true} onClose={onClose} />
      </div>
    );

    const gridBtn = screen.getByRole("button", { name: /Textos/i });
    fireEvent.click(gridBtn);

    expect(screen.getByTestId("design-mode-text-grid-drawer")).toBeInTheDocument();
    const input = screen.getByLabelText("Editar Título Original");
    fireEvent.change(input, { target: { value: "Título Atualizado" } });

    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "Título Atualizado"
    );
    expect(screen.getByTestId("design-mode-pending-count")).toHaveTextContent("1");
    expect(screen.getByTestId("design-mode-save-btn")).not.toBeDisabled();

    const discardBtn = screen.getByRole("button", { name: /Descartar/i });
    fireEvent.click(discardBtn);

    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "Título Original"
    );
    expect(screen.getByTestId("design-mode-pending-count")).toHaveTextContent("0");
  });
});
