import React from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DataTableCard } from "@/components/ui/data-table-card";
import { ListingFilters } from "@/components/ui/page-header";
import {
  ViewModeToggle,
  normalizeViewMode,
  usePersistedViewMode,
  type ViewMode,
} from "@/components/ui/view-mode-toggle";

const HookHarness: React.FC<{ storageKey: string; defaultMode?: ViewMode }> = ({
  storageKey,
  defaultMode = "grid",
}) => {
  const [mode, setMode] = usePersistedViewMode(storageKey, defaultMode);
  return (
    <div>
      <span data-testid="current-mode">{mode}</span>
      <ListingFilters
        tableKey="test-view-mode-grid"
        viewMode={mode}
        onViewModeChange={setMode}
      />
      {mode === "list" && (
        <DataTableCard tableKey="test-view-mode-grid">
          <table>
            <thead>
              <tr>
                <th>Ações</th>
                <th>Nome</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>-</td>
                <td>Item 1</td>
              </tr>
            </tbody>
          </table>
        </DataTableCard>
      )}
    </div>
  );
};

describe("<ViewModeToggle /> e <ListingFilters />", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    cleanup();
  });

  it("normaliza valores persistidos incluindo legado 'table'", () => {
    expect(normalizeViewMode("grid")).toBe("grid");
    expect(normalizeViewMode("list")).toBe("list");
    expect(normalizeViewMode("table")).toBe("list");
    expect(normalizeViewMode(null, "grid")).toBe("grid");
    expect(normalizeViewMode("unknown", "list")).toBe("list");
  });

  it("alterna entre Grade e Lista com aria-pressed acessível", () => {
    const onChange = vi.fn();
    render(<ViewModeToggle value="grid" onChange={onChange} />);

    const gridBtn = screen.getByRole("button", { name: "Grade" });
    const listBtn = screen.getByRole("button", { name: "Lista" });
    expect(gridBtn).toHaveAttribute("aria-pressed", "true");
    expect(listBtn).toHaveAttribute("aria-pressed", "false");

    fireEvent.click(listBtn);
    expect(onChange).toHaveBeenCalledWith("list");
  });

  it("persiste escolha no localStorage, aceita legado 'table' e oculta <ColumnSelector /> em modo Grade", () => {
    const key = "sf_test_view_mode";
    const { unmount } = render(<HookHarness storageKey={key} defaultMode="grid" />);

    expect(screen.getByTestId("current-mode")).toHaveTextContent("grid");
    expect(screen.queryByRole("button", { name: "Selecionar colunas da grade" })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Lista" }));
    expect(screen.getByTestId("current-mode")).toHaveTextContent("list");
    expect(window.localStorage.getItem(key)).toBe("list");
    expect(
      screen.getByRole("button", { name: "Selecionar colunas da grade" })
    ).toBeInTheDocument();

    unmount();

    window.localStorage.setItem(key, "table");
    render(<HookHarness storageKey={key} defaultMode="grid" />);
    expect(screen.getByTestId("current-mode")).toHaveTextContent("list");
    expect(
      screen.getByRole("button", { name: "Selecionar colunas da grade" })
    ).toBeInTheDocument();
  });
});
