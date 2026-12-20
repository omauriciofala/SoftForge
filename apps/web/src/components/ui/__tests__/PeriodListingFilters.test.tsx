import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  PeriodListingFilters,
  canStepPeriod,
  formatDateBrShort,
  formatPeriodDisplayLabel,
  matchesIsoDatePeriod,
  resolvePeriodBounds,
  stepPeriodValue,
} from "../period-listing-filters";

describe("<PeriodListingFilters /> — Componente Canônico de Filtros com Período", () => {
  afterEach(() => {
    cleanup();
  });

  it("exibe menu vertical estilo Conta Azul (8 opções sem grade de meses), navega setas e gerencia filtros/totalizadores clicáveis", () => {
    const onPeriodChange = vi.fn();
    const onSearchChange = vi.fn();
    const onSearchSubmit = vi.fn();
    const onClearChip = vi.fn();
    const onClearAll = vi.fn();
    const onTotalClick = vi.fn();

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
          {
            key: "backlog",
            label: "Backlog",
            value: 4,
            onClick: onTotalClick,
            active: true,
          },
          {
            key: "total",
            label: "Total no período",
            value: 4,
            highlight: true,
            tooltip: "Soma do período",
          },
        ]}
      />
    );

    expect(screen.getByTestId("period-selector-trigger")).toHaveTextContent(
      "Outubro de 2026"
    );

    const prevBtn = screen.getByRole("button", { name: "Período anterior" });
    const nextBtn = screen.getByRole("button", { name: "Próximo período" });
    expect(prevBtn).not.toBeDisabled();
    expect(nextBtn).not.toBeDisabled();

    fireEvent.click(prevBtn);
    expect(onPeriodChange).toHaveBeenCalledWith("2026-09");

    fireEvent.click(nextBtn);
    expect(onPeriodChange).toHaveBeenCalledWith("2026-11");

    // Menu vertical com as 8 opções canônicas e sem grade de meses ("Out", "Jan", etc.)
    fireEvent.click(screen.getByTestId("period-selector-trigger"));
    const menu = screen.getByTestId("period-selector-menu");
    expect(menu).toBeInTheDocument();
    for (const label of [
      "Hoje",
      "Esta semana",
      "Este mês",
      "Este ano",
      "Últimos 30 dias",
      "Últimos 12 meses",
      "Todo o período",
      "Período personalizado",
    ]) {
      expect(screen.getByRole("button", { name: label })).toBeInTheDocument();
    }
    expect(screen.queryByRole("button", { name: "Out" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Jan" })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Todo o período" }));
    expect(onPeriodChange).toHaveBeenCalledWith("all");

    fireEvent.click(screen.getByRole("button", { name: "Pesquisar" }));
    expect(onSearchSubmit).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: "Mais filtros" }));
    expect(screen.getByText("Conteúdo avançado")).toBeInTheDocument();

    fireEvent.click(
      screen.getByRole("button", { name: "Remover filtro Prioridade: Alta" })
    );
    expect(onClearChip).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getAllByRole("button", { name: "Limpar filtros" })[0]);
    expect(onClearAll).toHaveBeenCalledTimes(1);

    const backlogBtn = screen.getByRole("button", { name: /Backlog/i });
    expect(backlogBtn).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(backlogBtn);
    expect(onTotalClick).toHaveBeenCalledTimes(1);

    expect(screen.getByText("Total no período")).toBeInTheDocument();
    const colBtn = screen.getByRole("button", {
      name: "Selecionar colunas da grade",
    });
    expect(colBtn.closest("div")?.parentElement?.className).toContain("lg:h-9");
  });

  it("desabilita setas < e > nos modos não escalonáveis e habilita em Dia, Semana, Mês e Ano", () => {
    const onPeriodChange = vi.fn();

    for (const p of [
      "last_30_days",
      "last_12_months",
      "all",
      "2026-12-01..2026-12-15",
    ]) {
      const { unmount } = render(
        <PeriodListingFilters
          period={p}
          onPeriodChange={onPeriodChange}
          searchValue=""
          onSearchChange={() => {}}
          showColumnSelector={false}
        />
      );
      expect(screen.getByRole("button", { name: "Período anterior" })).toBeDisabled();
      expect(screen.getByRole("button", { name: "Próximo período" })).toBeDisabled();
      unmount();
    }

    expect(canStepPeriod("2026-12-20")).toBe(true);
    expect(canStepPeriod("week:2026-12-14")).toBe(true);
    expect(canStepPeriod("2026-12")).toBe(true);
    expect(canStepPeriod("2026")).toBe(true);
    expect(canStepPeriod("last_30_days")).toBe(false);
    expect(canStepPeriod("last_12_months")).toBe(false);
    expect(canStepPeriod("all")).toBe(false);
    expect(canStepPeriod("2026-12-01..2026-12-15")).toBe(false);

    expect(stepPeriodValue("2026-12-20", -1)).toBe("2026-12-19");
    expect(stepPeriodValue("2026-12-20", 1)).toBe("2026-12-21");
    expect(stepPeriodValue("week:2026-12-14", -1)).toBe("week:2026-12-07");
    expect(stepPeriodValue("week:2026-12-14", 1)).toBe("week:2026-12-21");
    expect(stepPeriodValue("2026-12", 1)).toBe("2027-01");
    expect(stepPeriodValue("2026", -1)).toBe("2025");
    expect(stepPeriodValue("last_30_days", -1)).toBe("last_30_days");
  });

  it("suporta Período personalizado por digitação MaskedInput, validação e 2 cliques no mini calendário", () => {
    const onPeriodChange = vi.fn();

    render(
      <PeriodListingFilters
        period="2026-10"
        onPeriodChange={onPeriodChange}
        searchValue=""
        onSearchChange={() => {}}
        showColumnSelector={false}
      />
    );

    // Abrir Período personalizado
    fireEvent.click(screen.getByTestId("period-selector-trigger"));
    fireEvent.click(screen.getByRole("button", { name: "Período personalizado" }));
    expect(screen.getByTestId("period-custom-panel")).toBeInTheDocument();

    const startInput = screen.getByLabelText("Data inicial");
    const endInput = screen.getByLabelText("Data final");
    expect(startInput).toHaveValue("01/10/2026");
    expect(endInput).toHaveValue("31/10/2026");

    // Zero <input type="date"> nativo
    expect(document.querySelector('input[type="date"]')).toBeNull();

    // Validação de data inválida
    fireEvent.change(startInput, { target: { value: "31/02/2026" } });
    fireEvent.click(screen.getByRole("button", { name: "Filtrar" }));
    expect(screen.getByRole("alert")).toHaveTextContent("datas válidas");
    expect(onPeriodChange).not.toHaveBeenCalled();

    // Validação de intervalo invertido digitado
    fireEvent.change(startInput, { target: { value: "20/10/2026" } });
    fireEvent.change(endInput, { target: { value: "10/10/2026" } });
    fireEvent.click(screen.getByRole("button", { name: "Filtrar" }));
    expect(screen.getByRole("alert")).toHaveTextContent("menor ou igual");
    expect(onPeriodChange).not.toHaveBeenCalled();

    // Seleção por 2 cliques no mini calendário com inversão automática (15 -> 05)
    fireEvent.click(screen.getByRole("button", { name: "15/10/2026" }));
    fireEvent.click(screen.getByRole("button", { name: "05/10/2026" }));
    expect(startInput).toHaveValue("05/10/2026");
    expect(endInput).toHaveValue("15/10/2026");

    fireEvent.click(screen.getByRole("button", { name: "Filtrar" }));
    expect(onPeriodChange).toHaveBeenCalledWith("2026-10-05..2026-10-15");
    expect(screen.queryByTestId("period-custom-panel")).toBeNull();
  });

  it("formata rótulos (Hoje, Esta semana ISO, intervalos) e filtra datas localmente em todos os modos", () => {
    const refSunday = new Date(2026, 11, 20); // domingo 20/12/2026

    expect(formatPeriodDisplayLabel("2026-12-20", refSunday)).toBe("Hoje");
    expect(formatPeriodDisplayLabel("2026-12-19", refSunday)).toBe("19/12/2026");
    expect(formatPeriodDisplayLabel("week:2026-12-14", refSunday)).toBe("Esta semana");
    expect(formatPeriodDisplayLabel("week:2026-12-07", refSunday)).toBe(
      "07/12/2026 a 13/12/2026"
    );
    expect(formatPeriodDisplayLabel("last_30_days", refSunday)).toBe("Últimos 30 dias");
    expect(formatPeriodDisplayLabel("last_12_months", refSunday)).toBe("Últimos 12 meses");
    expect(formatPeriodDisplayLabel("2026-12-01..2026-12-15", refSunday)).toBe(
      "01/12/2026 a 15/12/2026"
    );
    expect(formatPeriodDisplayLabel("2026-12-10..2026-12-10", refSunday)).toBe(
      "10/12/2026"
    );

    expect(resolvePeriodBounds("last_30_days", refSunday)).toEqual({
      start: "2026-11-21",
      end: "2026-12-20",
    });
    expect(resolvePeriodBounds("last_12_months", refSunday)).toEqual({
      start: "2025-12-20",
      end: "2026-12-20",
    });
    expect(resolvePeriodBounds("last_12_months", new Date(2024, 1, 29))).toEqual({
      start: "2023-02-28",
      end: "2024-02-29",
    });
    expect(resolvePeriodBounds("week:2026-12-16", refSunday)).toEqual({
      start: "2026-12-14",
      end: "2026-12-20",
    });

    expect(matchesIsoDatePeriod("2026-10-24T12:00:00Z", "2026-10", refSunday)).toBe(true);
    expect(matchesIsoDatePeriod("2026-11-24T12:00:00Z", "2026-10", refSunday)).toBe(false);
    expect(matchesIsoDatePeriod("2026-12-14T00:00:00Z", "week:2026-12-14", refSunday)).toBe(true);
    expect(matchesIsoDatePeriod("2026-12-20T23:59:59Z", "week:2026-12-14", refSunday)).toBe(true);
    expect(matchesIsoDatePeriod("2026-12-13T23:59:59Z", "week:2026-12-14", refSunday)).toBe(false);
    expect(matchesIsoDatePeriod("2026-11-21", "last_30_days", refSunday)).toBe(true);
    expect(matchesIsoDatePeriod("2026-11-20", "last_30_days", refSunday)).toBe(false);
    expect(matchesIsoDatePeriod("2026-12-10", "2026-12-05..2026-12-15", refSunday)).toBe(true);
    expect(matchesIsoDatePeriod("2026-12-16", "2026-12-05..2026-12-15", refSunday)).toBe(false);
    expect(formatDateBrShort("2026-11-24T12:00:00Z")).toBe("24/11/2026");
  });
});
