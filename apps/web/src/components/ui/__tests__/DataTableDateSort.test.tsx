import * as React from "react";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ColumnSelector, resetTableColumnsState } from "@/components/ui/column-selector";
import {
  ConfigurableTable,
  DataTableCard,
  nextDateSortState,
  parseDateSortTimestamp,
  type DataTableSortState,
} from "@/components/ui/data-table-card";

function getBodyRowIds(container: HTMLElement): string[] {
  return Array.from(container.querySelectorAll("tbody tr")).map(
    (tr) => tr.getAttribute("data-row-id") ?? tr.textContent?.trim() ?? ""
  );
}

describe("DataTableCard — Ordenação Canônica de Colunas de Data", () => {
  afterEach(() => {
    cleanup();
    resetTableColumnsState("date-sort-columns-reorder");
    resetTableColumnsState("date-sort-configurable");
  });

  describe("parseDateSortTimestamp", () => {
    it("interpreta formatos BR, curto com horário e ISO corretamente", () => {
      expect(parseDateSortTimestamp("15/12/2026")).toBe(Date.UTC(2026, 11, 15, 0, 0, 0));
      expect(parseDateSortTimestamp("15/12/2026 08:30")).toBe(Date.UTC(2026, 11, 15, 8, 30, 0));
      expect(parseDateSortTimestamp("15/12/2026 08:30:45")).toBe(
        Date.UTC(2026, 11, 15, 8, 30, 45)
      );
      expect(parseDateSortTimestamp("15/12/26 - 08:30")).toBe(
        Date.UTC(2026, 11, 15, 8, 30, 0)
      );
      expect(parseDateSortTimestamp("2026-12-15")).toBe(Date.UTC(2026, 11, 15, 0, 0, 0));
      expect(parseDateSortTimestamp("2026-12-15T14:20:05Z")).toBe(
        Date.UTC(2026, 11, 15, 14, 20, 5)
      );
    });

    it("extrai sempre a data principal em células compostas", () => {
      expect(parseDateSortTimestamp("15/12/2026 Baixa: 10/12/2026")).toBe(
        Date.UTC(2026, 11, 15, 0, 0, 0)
      );
    });

    it("retorna null para vazios, placeholders e datas inválidas", () => {
      expect(parseDateSortTimestamp("")).toBeNull();
      expect(parseDateSortTimestamp("  ")).toBeNull();
      expect(parseDateSortTimestamp("--")).toBeNull();
      expect(parseDateSortTimestamp("—")).toBeNull();
      expect(parseDateSortTimestamp("N/A")).toBeNull();
      expect(parseDateSortTimestamp("Sem prazo")).toBeNull();
      expect(parseDateSortTimestamp("32/13/2026")).toBeNull();
    });
  });

  describe("nextDateSortState", () => {
    it("segue o ciclo null -> desc -> asc -> null e reinicia em desc ao trocar de coluna", () => {
      const s1 = nextDateSortState(null, "vencimento");
      expect(s1).toEqual({ columnId: "vencimento", direction: "desc" });

      const s2 = nextDateSortState(s1, "vencimento");
      expect(s2).toEqual({ columnId: "vencimento", direction: "asc" });

      const s3 = nextDateSortState(s2, "vencimento");
      expect(s3).toBeNull();

      const other = nextDateSortState(s2, "pagamento");
      expect(other).toEqual({ columnId: "pagamento", direction: "desc" });
    });
  });

  it("detecta automaticamente colunas de data por rótulo e célula sem falso positivo", () => {
    const { container } = render(
      <DataTableCard>
        <table>
          <thead>
            <tr>
              <th>Ações</th>
              <th>Descrição</th>
              <th>Valor</th>
              <th>Atualizados</th>
              <th>Vencimento</th>
              <th>Data</th>
              <th>Prazo</th>
              <th>Data da Baixa</th>
              <th>Data &amp; Horário</th>
              <th>Atualizado em</th>
              <th>Registro</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>-</td>
              <td>Item A</td>
              <td>R$ 100,00</td>
              <td>14</td>
              <td>10/12/2026</td>
              <td>01/12/2026</td>
              <td>--</td>
              <td>05/12/2026</td>
              <td>05/12/2026 09:00:00</td>
              <td>05/12/2026</td>
              <td>20/11/2026</td>
            </tr>
          </tbody>
        </table>
      </DataTableCard>
    );

    const sortableIds = Array.from(container.querySelectorAll("button[data-sf-sort-trigger]")).map(
      (btn) => btn.getAttribute("data-sf-sort-trigger")
    );
    expect(sortableIds).toEqual([
      "vencimento",
      "data",
      "prazo",
      "data-da-baixa",
      "data-horario",
      "atualizado-em",
      "registro",
    ]);

    expect(container.querySelectorAll('th[aria-sort="none"]').length).toBe(7);
    expect(container.querySelector('button[data-sf-sort-trigger="acoes"]')).toBeNull();
    expect(container.querySelector('button[data-sf-sort-trigger="descricao"]')).toBeNull();
    expect(container.querySelector('button[data-sf-sort-trigger="valor"]')).toBeNull();
    expect(container.querySelector('button[data-sf-sort-trigger="atualizados"]')).toBeNull();
  });

  it("respeita overrides data-sortable='false', data-col-type='date' e data-sort-value", () => {
    const { container } = render(
      <DataTableCard>
        <table>
          <thead>
            <tr>
              <th data-sortable="false">Vencimento</th>
              <th data-col-type="date">Ciclo</th>
              <th>Descrição</th>
            </tr>
          </thead>
          <tbody>
            <tr data-row-id="r1">
              <td>10/12/2026</td>
              <td data-sort-value="2026-03-01">Março</td>
              <td>A</td>
            </tr>
            <tr data-row-id="r2">
              <td>20/12/2026</td>
              <td data-sort-value="2026-11-01">Novembro</td>
              <td>B</td>
            </tr>
            <tr data-row-id="r3">
              <td>05/12/2026</td>
              <td data-sort-value="2026-01-01">Janeiro</td>
              <td>C</td>
            </tr>
          </tbody>
        </table>
      </DataTableCard>
    );

    expect(container.querySelector('button[data-sf-sort-trigger="vencimento"]')).toBeNull();
    const cicloBtn = container.querySelector('button[data-sf-sort-trigger="ciclo"]')!;
    expect(cicloBtn).not.toBeNull();

    fireEvent.click(cicloBtn);
    expect(getBodyRowIds(container)).toEqual(["r2", "r1", "r3"]);

    fireEvent.click(cicloBtn);
    expect(getBodyRowIds(container)).toEqual(["r3", "r1", "r2"]);

    fireEvent.click(cicloBtn);
    expect(getBodyRowIds(container)).toEqual(["r1", "r2", "r3"]);
  });

  it("executa ciclo desc -> asc -> padrão com vazios sempre no final e respeita data principal", () => {
    const { container } = render(
      <DataTableCard>
        <table>
          <thead>
            <tr>
              <th>Vencimento</th>
              <th>Título</th>
            </tr>
          </thead>
          <tbody>
            <tr data-row-id="mid">
              <td>
                <div>15/12/2026</div>
                <div>Baixa: 01/12/2026</div>
              </td>
              <td>Meio</td>
            </tr>
            <tr data-row-id="empty-1">
              <td>--</td>
              <td>Sem data 1</td>
            </tr>
            <tr data-row-id="newest">
              <td>
                <div>28/12/2026</div>
                <div>Baixa: 02/12/2026</div>
              </td>
              <td>Mais recente</td>
            </tr>
            <tr data-row-id="empty-2">
              <td>—</td>
              <td>Sem data 2</td>
            </tr>
            <tr data-row-id="oldest">
              <td>
                <div>05/12/2026</div>
                <div>Baixa: 29/12/2026</div>
              </td>
              <td>Mais antiga</td>
            </tr>
          </tbody>
        </table>
      </DataTableCard>
    );

    const header = screen.getByRole("columnheader", { name: "Vencimento" });
    const trigger = within(header).getByRole("button");

    expect(header.getAttribute("aria-sort")).toBe("none");

    // 1º clique -> Decrescente (mais recente primeiro; vazios no final)
    fireEvent.click(trigger);
    expect(header.getAttribute("aria-sort")).toBe("descending");
    expect(getBodyRowIds(container)).toEqual([
      "newest",
      "mid",
      "oldest",
      "empty-1",
      "empty-2",
    ]);

    // 2º clique -> Crescente (mais antiga primeiro; vazios continuam no final)
    fireEvent.click(trigger);
    expect(header.getAttribute("aria-sort")).toBe("ascending");
    expect(getBodyRowIds(container)).toEqual([
      "oldest",
      "mid",
      "newest",
      "empty-1",
      "empty-2",
    ]);

    // 3º clique -> Restaura ordem original
    fireEvent.click(trigger);
    expect(header.getAttribute("aria-sort")).toBe("none");
    expect(getBodyRowIds(container)).toEqual([
      "mid",
      "empty-1",
      "newest",
      "empty-2",
      "oldest",
    ]);
  });

  it("permite alternar entre duas colunas de data na mesma grid e ordena horários", () => {
    const { container } = render(
      <DataTableCard>
        <table>
          <thead>
            <tr>
              <th>Data</th>
              <th>Pagamento</th>
              <th>Item</th>
            </tr>
          </thead>
          <tbody>
            <tr data-row-id="a">
              <td>10/12/2026 08:00:00</td>
              <td>20/12/2026</td>
              <td>A</td>
            </tr>
            <tr data-row-id="b">
              <td>10/12/2026 14:30:00</td>
              <td>05/12/2026</td>
              <td>B</td>
            </tr>
            <tr data-row-id="c">
              <td>10/12/2026 09:15:00</td>
              <td>15/12/2026</td>
              <td>C</td>
            </tr>
          </tbody>
        </table>
      </DataTableCard>
    );

    const dataTh = screen.getByRole("columnheader", { name: "Data" });
    const pagTh = screen.getByRole("columnheader", { name: "Pagamento" });

    fireEvent.click(within(dataTh).getByRole("button"));
    expect(dataTh.getAttribute("aria-sort")).toBe("descending");
    expect(pagTh.getAttribute("aria-sort")).toBe("none");
    expect(getBodyRowIds(container)).toEqual(["b", "c", "a"]);

    // Clicar em Pagamento inicia em desc nela e limpa Data
    fireEvent.click(within(pagTh).getByRole("button"));
    expect(dataTh.getAttribute("aria-sort")).toBe("none");
    expect(pagTh.getAttribute("aria-sort")).toBe("descending");
    expect(getBodyRowIds(container)).toEqual(["a", "c", "b"]);
  });

  it("mantém agrupamentos React.Fragment unidos durante a ordenação", () => {
    const { container } = render(
      <DataTableCard>
        <table>
          <thead>
            <tr>
              <th>Data</th>
              <th>Descrição</th>
            </tr>
          </thead>
          <tbody>
            <React.Fragment>
              <tr data-row-id="m1">
                <td>01/12/2026</td>
                <td>Master 1</td>
              </tr>
              <tr data-row-id="c1">
                <td colSpan={2}>Detalhe do Master 1</td>
              </tr>
            </React.Fragment>
            <React.Fragment>
              <tr data-row-id="m2">
                <td>20/12/2026</td>
                <td>Master 2</td>
              </tr>
              <tr data-row-id="c2">
                <td colSpan={2}>Detalhe do Master 2</td>
              </tr>
            </React.Fragment>
          </tbody>
        </table>
      </DataTableCard>
    );

    fireEvent.click(screen.getByRole("button", { name: "Data" }));
    expect(getBodyRowIds(container)).toEqual(["m2", "c2", "m1", "c1"]);
  });

  it("mantém compatibilidade ao reordenar e ocultar colunas via ColumnSelector", () => {
    const { container } = render(
      <div>
        <ColumnSelector tableKey="date-sort-columns-reorder" />
        <DataTableCard tableKey="date-sort-columns-reorder">
          <table>
            <thead>
              <tr>
                <th>Ações</th>
                <th>Descrição</th>
                <th>Vencimento</th>
              </tr>
            </thead>
            <tbody>
              <tr data-row-id="r1">
                <td>-</td>
                <td>Primeiro</td>
                <td>12/12/2026</td>
              </tr>
              <tr data-row-id="r2">
                <td>-</td>
                <td>Segundo</td>
                <td>25/12/2026</td>
              </tr>
              <tr data-row-id="r3">
                <td>-</td>
                <td>Terceiro</td>
                <td>02/12/2026</td>
              </tr>
            </tbody>
          </table>
        </DataTableCard>
      </div>
    );

    fireEvent.click(screen.getByRole("button", { name: "Selecionar colunas da grade" }));
    const dialog = screen.getByRole("dialog", { name: "Configuração de colunas da tabela" });
    // Move "Vencimento" para antes de "Descrição" e oculta "Descrição"
    fireEvent.click(within(dialog).getByRole("button", { name: "Mover Vencimento para cima" }));
    fireEvent.click(within(dialog).getByLabelText("Descrição"));

    expect(screen.queryByRole("columnheader", { name: "Descrição" })).toBeNull();

    const vencTh = screen.getByRole("columnheader", { name: "Vencimento" });
    fireEvent.click(within(vencTh).getByRole("button"));
    expect(getBodyRowIds(container)).toEqual(["r2", "r1", "r3"]);

    fireEvent.click(within(vencTh).getByRole("button"));
    expect(getBodyRowIds(container)).toEqual(["r3", "r1", "r2"]);
  });

  it("respeita o modo controlado (sort + onSortChange) sem reordenar o DOM internamente", () => {
    const onSortChange = vi.fn();

    const ControlledGrid: React.FC = () => {
      const [sort, setSort] = React.useState<DataTableSortState | null>(null);
      return (
        <DataTableCard
          sort={sort}
          onSortChange={(next) => {
            onSortChange(next);
            setSort(next);
          }}
        >
          <table>
            <thead>
              <tr>
                <th>Data</th>
                <th>Item</th>
              </tr>
            </thead>
            <tbody>
              <tr data-row-id="keep-1">
                <td>01/12/2026</td>
                <td>Um</td>
              </tr>
              <tr data-row-id="keep-2">
                <td>29/12/2026</td>
                <td>Dois</td>
              </tr>
            </tbody>
          </table>
        </DataTableCard>
      );
    };

    const { container } = render(<ControlledGrid />);
    const header = screen.getByRole("columnheader", { name: "Data" });
    const trigger = within(header).getByRole("button");

    fireEvent.click(trigger);
    expect(onSortChange).toHaveBeenNthCalledWith(1, { columnId: "data", direction: "desc" });
    expect(header.getAttribute("aria-sort")).toBe("descending");
    expect(getBodyRowIds(container)).toEqual(["keep-1", "keep-2"]);

    fireEvent.click(trigger);
    expect(onSortChange).toHaveBeenNthCalledWith(2, { columnId: "data", direction: "asc" });
    expect(header.getAttribute("aria-sort")).toBe("ascending");
    expect(getBodyRowIds(container)).toEqual(["keep-1", "keep-2"]);

    fireEvent.click(trigger);
    expect(onSortChange).toHaveBeenNthCalledWith(3, null);
    expect(header.getAttribute("aria-sort")).toBe("none");
  });

  it("funciona também em <ConfigurableTable />", () => {
    const { container } = render(
      <ConfigurableTable tableKey="date-sort-configurable">
        <table>
          <thead>
            <tr>
              <th>Data</th>
              <th>Registro</th>
            </tr>
          </thead>
          <tbody>
            <tr data-row-id="a">
              <td>05/01/2026</td>
              <td>A</td>
            </tr>
            <tr data-row-id="b">
              <td>18/01/2026</td>
              <td>B</td>
            </tr>
          </tbody>
        </table>
      </ConfigurableTable>
    );

    fireEvent.click(screen.getByRole("button", { name: "Data" }));
    expect(getBodyRowIds(container)).toEqual(["b", "a"]);
  });
});
