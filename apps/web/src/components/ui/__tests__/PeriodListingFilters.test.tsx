import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  PeriodListingFilters,
  formatDateBrShort,
  matchesIsoDatePeriod,
} from "../period-listing-filters";

describe("<PeriodListingFilters /> — Componente Canônico de Filtros com Período", () => {
  afterEach(() => {
    cleanup();
  });

  it("alterna períodos via setas/atalhos, gerencia popover Mais filtros, chips e totalizadores", () => {
    const onPeriodChange = vi.fn();
    const onSearchChange = vi.fn();
    const onSearchSubmit = vi.fn();
    const onClearChip = vi.fn();
    const onClearAll = vi.fn();

    render(
      <PeriodListingFilters
        tableKey="/design/tabelas-grids"
        period="2026-10"
        onPeriodChange={onPeriodChange}
        searchValue="fibra"
        onSearchChange={onSearchChange}
        onSearchSubmit={onSearchSubmit}
        hasMoreFiltersActive={true}
        onClearAllFilters={onClearAll}
        chips={[
          { key: "priority", label: "Prioridade: Alta", onClear: onClearChip },
        ]}
        moreFiltersContent={<div>Conteúdo avançado</div>}
        totals={[
          { key: "backlog", label: "Backlog", value: 4 },
          { key: "total", label: "Total no período", value: 4, highlight: true, tooltip: "Soma do período" },
        ]}
      />
    );

    expect(screen.getByTestId("period-selector-trigger")).toHaveTextContent(
      "Outubro de 2026"
    );

    fireEvent.click(screen.getByRole("button", { name: "Período anterior" }));
    expect(onPeriodChange).toHaveBeenCalledWith("2026-09");

    fireEvent.click(screen.getByRole("button", { name: "Próximo período" }));
    expect(onPeriodChange).toHaveBeenCalledWith("2026-11");

    fireEvent.click(screen.getByTestId("period-selector-trigger"));
    fireEvent.click(screen.getByRole("button", { name: "Todo o período" }));
    expect(onPeriodChange).toHaveBeenCalledWith("all");

    fireEvent.click(screen.getByRole("button", { name: "Pesquisar" }));
    expect(onSearchSubmit).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: "Mais filtros" }));
    expect(screen.getByText("Conteúdo avançado")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Remover filtro Prioridade: Alta" }));
    expect(onClearChip).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getAllByRole("button", { name: "Limpar filtros" })[0]);
    expect(onClearAll).toHaveBeenCalledTimes(1);

    expect(screen.getByText("Backlog")).toBeInTheDocument();
    expect(screen.getByText("Total no período")).toBeInTheDocument();
    const colBtn = screen.getByRole("button", { name: "Selecionar colunas da grade" });
    expect(colBtn.closest("div")?.parentElement?.className).toContain("lg:h-9");
    expect(matchesIsoDatePeriod("2026-10-24T12:00:00Z", "2026-10")).toBe(true);
    expect(matchesIsoDatePeriod("2026-11-24T12:00:00Z", "2026-10")).toBe(false);
    expect(formatDateBrShort("2026-11-24T12:00:00Z")).toBe("24/11/2026");
  });
});
