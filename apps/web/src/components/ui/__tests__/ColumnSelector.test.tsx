import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { ColumnSelector } from "@/components/ui/column-selector";

describe("ColumnSelector (28x28px canonical trigger)", () => {
  afterEach(() => {
    cleanup();
  });

  it("renderiza botão gatilho 28x28px (h-7 w-7) com shrink-0, ícone 15px e abre o seletor ao clicar", () => {
    render(<ColumnSelector tableKey="/design/tabelas-grids" />);

    const trigger = screen.getByRole("button", {
      name: "Selecionar colunas da grade",
    });

    expect(trigger).toBeInTheDocument();
    expect(trigger.className).toContain("h-7");
    expect(trigger.className).toContain("w-7");
    expect(trigger.className).toContain("shrink-0");
    expect(trigger.className).not.toContain("h-8");
    expect(trigger.className).not.toContain("w-8");
    expect(trigger.className).not.toContain("h-9");
    expect(trigger.className).not.toContain("w-9");

    const svg = trigger.querySelector("svg");
    expect(svg).not.toBeNull();
    expect(svg?.getAttribute("width")).toBe("15");
    expect(svg?.getAttribute("height")).toBe("15");

    fireEvent.click(trigger);

    expect(
      screen.getByRole("dialog", { name: "Configuração de colunas da tabela" })
    ).toBeInTheDocument();
  });
});
