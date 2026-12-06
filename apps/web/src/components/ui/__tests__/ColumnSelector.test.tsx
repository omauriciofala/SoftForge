import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { IconRefresh } from "@tabler/icons-react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ActionMenu, ActionMenuItem } from "@/components/ui/action-menu";
import { ColumnSelector, resetTableColumnsState } from "@/components/ui/column-selector";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { ListingFilters } from "@/components/ui/page-header";
import { PeriodListingFilters } from "@/components/ui/period-listing-filters";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { ViewModeToggle } from "@/components/ui/view-mode-toggle";

describe("ColumnSelector & Filter Bar Height Uniformity (32px ListingFilters / 36px PeriodListingFilters)", () => {
  afterEach(() => {
    cleanup();
    resetTableColumnsState("/design/tabelas-grids");
    resetTableColumnsState("portal-show-all-demo");
    resetTableColumnsState("empty-preserve-demo");
    resetTableColumnsState("listing-filters-height-demo");
    resetTableColumnsState("period-filters-height-demo");
  });

  it("renderiza botão gatilho base 28x28px (h-7 w-7) com shrink-0, data-sf-column-selector-trigger e ícone 15px em Portal", () => {
    const { container } = render(<ColumnSelector tableKey="/design/tabelas-grids" />);

    const trigger = screen.getByRole("button", {
      name: "Selecionar colunas da grade",
    });

    expect(trigger).toBeInTheDocument();
    expect(trigger.className).toContain("h-7");
    expect(trigger.className).toContain("w-7");
    expect(trigger.className).toContain("shrink-0");
    expect(trigger.getAttribute("data-sf-column-selector-trigger")).toBe("true");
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

  it("uniformiza controles em <ListingFilters /> (32px / h-8) preservando h-9 fora dele e aplica h-9 w-9 em <PeriodListingFilters />", () => {
    const { container } = render(
      <div>
        <ListingFilters
          tabs={[
            { id: "all", label: "Todos", count: 10 },
            { id: "active", label: "Ativos", count: 8 },
          ]}
          activeTab="all"
          onTabChange={vi.fn()}
          searchValue=""
          onSearchChange={vi.fn()}
          viewMode="list"
          onViewModeChange={vi.fn()}
          tableKey="listing-filters-height-demo"
          rightSlot={
            <SearchableSelect
              options={[{ value: "a", label: "Opção A" }]}
              value=""
              onChange={vi.fn()}
              placeholder="Filtrar..."
            />
          }
          kebabMenu={
            <ActionMenu title="Ações dos filtros">
              <ActionMenuItem icon={<IconRefresh size={14} />} label="Atualizar" />
            </ActionMenu>
          }
        />
        <DataTableCard tableKey="listing-filters-height-demo">
          <table>
            <thead>
              <tr>
                <th>Ações</th>
                <th>Nome</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>
                  <ActionMenu title="Ações da linha">
                    <ActionMenuItem icon={<IconRefresh size={14} />} label="Atualizar" />
                  </ActionMenu>
                </td>
                <td>Item</td>
              </tr>
            </tbody>
          </table>
        </DataTableCard>
        <div data-testid="standalone-form-select">
          <SearchableSelect options={[{ value: "x", label: "X" }]} value="" onChange={vi.fn()} />
        </div>
        <ViewModeToggle value="list" onChange={vi.fn()} />
        <PeriodListingFilters
          period="all"
          onPeriodChange={vi.fn()}
          searchValue=""
          onSearchChange={vi.fn()}
          tableKey="period-filters-height-demo"
        />
        <DataTableCard tableKey="period-filters-height-demo">
          <table>
            <thead>
              <tr>
                <th>Data</th>
                <th>Descrição</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>06/12/2026</td>
                <td>Registro</td>
              </tr>
            </tbody>
          </table>
        </DataTableCard>
      </div>
    );

    const listingRoot = container.querySelector(".sf-listing-filters");
    expect(listingRoot).not.toBeNull();

    const searchInput = within(listingRoot as HTMLElement).getByPlaceholderText("Buscar registros...");
    expect(searchInput.className).toContain("h-8");

    const filterCombobox = within(listingRoot as HTMLElement).getByRole("combobox");
    expect(filterCombobox.getAttribute("data-sf-filter-control")).toBe("searchable-select");

    const filterKebab = within(listingRoot as HTMLElement).getByTitle("Ações dos filtros");
    expect(filterKebab.getAttribute("data-sf-action-menu-trigger")).toBe("true");

    const rowKebab = screen.getByTitle("Ações da linha");
    expect(rowKebab.className).toContain("h-7");
    expect(rowKebab.className).toContain("w-7");

    const standaloneCombobox = within(screen.getByTestId("standalone-form-select")).getByRole("combobox");
    expect(standaloneCombobox.className).toContain("h-9");

    const colTriggers = screen.getAllByRole("button", { name: "Selecionar colunas da grade" });
    expect(colTriggers).toHaveLength(2);
    expect(colTriggers[0].getAttribute("data-sf-column-selector-trigger")).toBe("true");
    expect(container.querySelector(".sf-period-listing-filters")).not.toBeNull();
    expect(colTriggers[1].className).toContain("h-9");
    expect(colTriggers[1].className).toContain("w-9");

    const viewToggleBtns = within(screen.getAllByRole("group", { name: "Modo de visualização" })[0]).getAllByRole("button");
    expect(viewToggleBtns[0].className).toContain("h-full");
    expect(viewToggleBtns[1].className).toContain("h-full");
  });
});
