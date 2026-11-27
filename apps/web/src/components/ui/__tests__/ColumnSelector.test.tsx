import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { ColumnSelector, resetTableColumnsState } from "@/components/ui/column-selector";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";

describe("ColumnSelector (28x28px canonical trigger)", () => {
  afterEach(() => {
    cleanup();
    resetTableColumnsState("/design/tabelas-grids");
    resetTableColumnsState("portal-show-all-demo");
    resetTableColumnsState("empty-preserve-demo");
  });

  it("renderiza botão gatilho 28x28px (h-7 w-7) com shrink-0, ícone 15px e abre o seletor em Portal ao clicar", () => {
    const { container } = render(<ColumnSelector tableKey="/design/tabelas-grids" />);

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

    const dialog = screen.getByRole("dialog", {
      name: "Configuração de colunas da tabela",
    });
    expect(dialog).toBeInTheDocument();
    expect(dialog.className).toContain("fixed");
    expect(container.contains(dialog)).toBe(false);
    expect(document.body.contains(dialog)).toBe(true);
  });

  it("exibe ação rápida 'Mostrar todas' preservando a ordem atual e preserva colunas no estado vazio", () => {
    const DemoGrid = ({ empty }: { empty: boolean }) => (
      <div>
        <ColumnSelector tableKey="portal-show-all-demo" />
        <DataTableCard tableKey="portal-show-all-demo">
          {!empty && (
            <table>
              <thead>
                <tr>
                  <th>Ações</th>
                  <th>Código</th>
                  <th>Título</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>-</td>
                  <td>T-1</td>
                  <td>Item 1</td>
                  <td>Ativo</td>
                </tr>
              </tbody>
            </table>
          )}
          {empty && <EmptyState title="Sem dados" />}
        </DataTableCard>
      </div>
    );

    const { rerender } = render(<DemoGrid empty={false} />);

    const trigger = screen.getByRole("button", {
      name: "Selecionar colunas da grade",
    });
    fireEvent.click(trigger);

    const dialog = screen.getByRole("dialog", {
      name: "Configuração de colunas da tabela",
    });

    // Move "Status" (índice 3) para cima -> ordem: Ações, Código, Status, Título
    fireEvent.click(within(dialog).getByRole("button", { name: "Mover Status para cima" }));
    // Oculta "Título"
    fireEvent.click(within(dialog).getByLabelText("Título"));
    expect(screen.queryByRole("columnheader", { name: "Título" })).toBeNull();

    // Ação rápida "Mostrar todas" reexibe "Título" preservando a ordem customizada (Status antes de Título)
    const showAllBtn = within(dialog).getByRole("button", { name: "Mostrar todas" });
    fireEvent.click(showAllBtn);
    const headers = screen.getAllByRole("columnheader").map((h) => h.textContent?.trim());
    expect(headers).toEqual(["Ações", "Código", "Status", "Título"]);

    // Quando a tabela sai do DOM no estado vazio, ColumnSelector permanece visível
    rerender(<DemoGrid empty={true} />);
    expect(screen.getByText("Sem dados")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Selecionar colunas da grade" })
    ).toBeInTheDocument();
  });
});
