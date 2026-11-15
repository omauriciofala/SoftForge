import React, { useEffect, useMemo, useState } from "react";
import {
  IconArrowsSort,
  IconCheck,
  IconClipboardList,
  IconSearch,
  IconSortAscending,
  IconSortDescending,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { ColumnSelector } from "@/components/ui/column-selector";
import { ConfigurableTable } from "@/components/ui/data-table-card";
import { Modal } from "@/components/ui/modal";
import {
  SuprimentosInventory,
  SuprimentosInventorySnapshotRow,
  formatPhysicalDepotLabel,
  formatQty,
  isoToBrDate,
} from "../../suprimentos_saldos/suprimentosApi";
import { INV_COUNT_MODAL_TABLE_KEY, type CountSortField } from "../justificationUtils";

interface InventoryCountModalProps {
  inventory: SuprimentosInventory | null;
  rows: SuprimentosInventorySnapshotRow[];
  setRows: React.Dispatch<React.SetStateAction<SuprimentosInventorySnapshotRow[]>>;
  saving: boolean;
  onClose: () => void;
  onSave: (closeInventory: boolean) => void;
}

export function InventoryCountModal({
  inventory,
  rows,
  setRows,
  saving,
  onClose,
  onSave,
}: InventoryCountModalProps) {
  const [search, setSearch] = useState("");
  const [itemFilter, setItemFilter] = useState<"ALL" | "WITH_BALANCE" | "DIVERGENT">("ALL");
  const [sortField, setSortField] = useState<CountSortField>("requester_code");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("asc");

  useEffect(() => {
    if (inventory?.id) {
      setSearch("");
      setItemFilter("ALL");
      setSortField("requester_code");
      setSortDir("asc");
    }
  }, [inventory?.id]);

  const rowsWithBalanceCount = useMemo(
    () =>
      rows.filter(
        (r) =>
          Math.abs(Number(r.expected_qty || 0)) > 1e-6 ||
          Math.abs(Number(r.requester_qty || 0)) > 1e-6 ||
          Math.abs(Number(r.counted_qty || 0)) > 1e-6
      ).length,
    [rows]
  );

  const divergentRowsCount = useMemo(
    () =>
      rows.filter(
        (r) =>
          Math.abs(Number(r.counted_qty || 0) - Number(r.expected_qty || 0)) > 1e-6 ||
          Math.abs(Number(r.counted_qty || 0) - Number(r.requester_qty || 0)) > 1e-6
      ).length,
    [rows]
  );

  const filteredRows = useMemo(() => {
    const q = search.trim().toLowerCase();
    const filtered = rows.filter((r) => {
      const diffSys = Number(r.counted_qty || 0) - Number(r.expected_qty || 0);
      const diffReq = Number(r.counted_qty || 0) - Number(r.requester_qty || 0);
      if (
        itemFilter === "WITH_BALANCE" &&
        Math.abs(Number(r.expected_qty || 0)) <= 1e-6 &&
        Math.abs(Number(r.requester_qty || 0)) <= 1e-6 &&
        Math.abs(Number(r.counted_qty || 0)) <= 1e-6
      ) {
        return false;
      }
      if (
        itemFilter === "DIVERGENT" &&
        Math.abs(diffSys) <= 1e-6 &&
        Math.abs(diffReq) <= 1e-6
      ) {
        return false;
      }
      if (!q) return true;
      return (
        String(r.code || "")
          .toLowerCase()
          .includes(q) ||
        String(r.requester_code || "")
          .toLowerCase()
          .includes(q) ||
        String(r.name || "")
          .toLowerCase()
          .includes(q)
      );
    });
    const dir = sortDir === "asc" ? 1 : -1;
    const compareReqCode = (
      a: SuprimentosInventorySnapshotRow,
      b: SuprimentosInventorySnapshotRow
    ) => {
      const aCode = String(a.requester_code || "").trim();
      const bCode = String(b.requester_code || "").trim();
      if (!aCode && bCode) return 1;
      if (aCode && !bCode) return -1;
      const cmp = aCode.localeCompare(bCode, "pt-BR", { numeric: true, sensitivity: "base" });
      if (cmp !== 0) return cmp;
      return String(a.code || "").localeCompare(String(b.code || ""), "pt-BR", {
        numeric: true,
        sensitivity: "base",
      });
    };
    return [...filtered].sort((a, b) => {
      if (sortField === "requester_code") {
        return compareReqCode(a, b) * dir;
      }
      if (sortField === "code") {
        const cmp = String(a.code || "").localeCompare(String(b.code || ""), "pt-BR", {
          numeric: true,
          sensitivity: "base",
        });
        return cmp !== 0 ? cmp * dir : compareReqCode(a, b);
      }
      if (sortField === "name") {
        const cmp = String(a.name || "").localeCompare(String(b.name || ""), "pt-BR", {
          numeric: true,
          sensitivity: "base",
        });
        return cmp !== 0 ? cmp * dir : compareReqCode(a, b);
      }
      if (sortField === "has_serial_number") {
        const cmp = Number(Boolean(a.has_serial_number)) - Number(Boolean(b.has_serial_number));
        return cmp !== 0 ? cmp * dir : compareReqCode(a, b);
      }
      const getNum = (row: SuprimentosInventorySnapshotRow) => {
        if (sortField === "expected_qty") return Number(row.expected_qty || 0);
        if (sortField === "requester_qty") return Number(row.requester_qty || 0);
        if (sortField === "counted_qty") return Number(row.counted_qty || 0);
        if (sortField === "difference_qty") {
          return Number(row.counted_qty || 0) - Number(row.expected_qty || 0);
        }
        return Number(row.counted_qty || 0) - Number(row.requester_qty || 0);
      };
      const diff = getNum(a) - getNum(b);
      return Math.abs(diff) > 1e-6 ? diff * dir : compareReqCode(a, b);
    });
  }, [rows, search, itemFilter, sortField, sortDir]);

  const toggleSort = (field: CountSortField) => {
    if (sortField === field) {
      setSortDir((prev) => (prev === "asc" ? "desc" : "asc"));
    } else {
      setSortField(field);
      setSortDir("asc");
    }
  };

  return (
    <Modal
      open={Boolean(inventory)}
      onClose={onClose}
      size="full"
      allowFullscreenToggle
      icon={<IconClipboardList size={18} />}
      title={
        inventory
          ? `${
              inventory.status === "CLOSED"
                ? "1. Contagem (Conferência)"
                : "1. Contagem de Inventário"
            } — ${inventory.protocol}`
          : ""
      }
      subtitle={
        inventory
          ? `${formatPhysicalDepotLabel({
              code: inventory.depot_code,
              name: inventory.depot_name,
            })}${
              inventory.requester_person_name
                ? ` • Solicitante: ${inventory.requester_person_name}`
                : ""
            } • Data: ${isoToBrDate(inventory.inventory_date)}${
              inventory.responsible_person_name
                ? ` • Responsável: ${inventory.responsible_person_name}`
                : ""
            }`
          : ""
      }
      subHeader={
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2.5">
            <div className="w-72 sm:w-80">
              <ClearableInput
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                onClear={() => setSearch("")}
                leftIcon={<IconSearch size={14} />}
                placeholder="Buscar por código, Cód. Solicitante ou nome..."
                className="h-8 text-xs"
              />
            </div>

            <div className="inline-flex rounded-md border border-border bg-muted/30 p-0.5 text-xs">
              {[
                { id: "ALL", label: `Todos (${rows.length})` },
                { id: "WITH_BALANCE", label: `Com Saldo (${rowsWithBalanceCount})` },
                { id: "DIVERGENT", label: `Divergentes (${divergentRowsCount})` },
              ].map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() =>
                    setItemFilter(tab.id as "ALL" | "WITH_BALANCE" | "DIVERGENT")
                  }
                  className={`px-2.5 py-1 rounded font-medium transition-colors ${
                    itemFilter === tab.id
                      ? "bg-background text-primary shadow-2xs"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-4 text-xs">
            <div className="flex items-center gap-1.5 text-muted-foreground">
              <span>Catálogo:</span>
              <strong className="font-mono text-foreground">{rows.length}</strong>
            </div>
            <div className="flex items-center gap-1.5 text-muted-foreground">
              <span>Com Saldo:</span>
              <strong className="font-mono text-foreground">{rowsWithBalanceCount}</strong>
            </div>
            <div className="flex items-center gap-1.5 text-muted-foreground">
              <span>Divergências:</span>
              <strong
                className={`font-mono ${
                  divergentRowsCount > 0
                    ? "text-destructive"
                    : "text-emerald-600 dark:text-emerald-400"
                }`}
              >
                {divergentRowsCount}
              </strong>
            </div>
            <ColumnSelector tableKey={INV_COUNT_MODAL_TABLE_KEY} />
          </div>
        </div>
      }
      bodyClassName="p-0"
      footer={
        inventory ? (
          <>
            <div className="text-xs text-muted-foreground">
              Exibindo{" "}
              <strong className="font-mono text-foreground">{filteredRows.length}</strong> de{" "}
              <strong className="font-mono text-foreground">{rows.length}</strong> materiais
              {divergentRowsCount > 0 ? (
                <span className="ml-2 text-destructive font-medium">
                  • {divergentRowsCount} item(ns) com divergência de saldo
                </span>
              ) : (
                <span className="ml-2 text-emerald-600 dark:text-emerald-400 font-medium">
                  • Sem divergências pendentes
                </span>
              )}
            </div>

            <div className="flex items-center gap-2">
              <Button type="button" variant="outline" size="sm" onClick={onClose}>
                Fechar
              </Button>
              {inventory.status !== "CLOSED" && (
                <>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={saving}
                    onClick={() => onSave(false)}
                  >
                    {saving ? "Salvando..." : "Salvar"}
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    disabled={saving}
                    onClick={() => onSave(true)}
                  >
                    <IconCheck size={15} />
                    <span>Concluir Contagem</span>
                  </Button>
                </>
              )}
            </div>
          </>
        ) : null
      }
    >
      {rows.length === 0 ? (
        <div className="p-10 text-center text-muted-foreground">
          Nenhum material ativo encontrado no catálogo no momento da abertura.
        </div>
      ) : filteredRows.length === 0 ? (
        <div className="p-10 text-center space-y-2">
          <p className="text-muted-foreground">
            Nenhum material corresponde ao filtro ou busca atual.
          </p>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => {
              setSearch("");
              setItemFilter("ALL");
            }}
          >
            Limpar Filtro
          </Button>
        </div>
      ) : (
        <ConfigurableTable tableKey={INV_COUNT_MODAL_TABLE_KEY}>
          <table className="w-full text-xs border-collapse sf-canonical-table">
            <thead className="sticky top-0 z-10 bg-muted/95 backdrop-blur border-b border-border text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
              <tr>
                <th className="py-2.5 px-4 text-left w-28 whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => toggleSort("code")}
                    className="inline-flex items-center gap-1 uppercase hover:text-foreground transition-colors"
                  >
                    <span>SKU</span>
                    {sortField === "code" ? (
                      sortDir === "asc" ? (
                        <IconSortAscending size={13} className="text-primary" />
                      ) : (
                        <IconSortDescending size={13} className="text-primary" />
                      )
                    ) : (
                      <IconArrowsSort size={12} className="opacity-50" />
                    )}
                  </button>
                </th>
                <th className="py-2.5 px-4 text-left w-36 whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => toggleSort("requester_code")}
                    className="inline-flex items-center gap-1 uppercase hover:text-foreground transition-colors"
                  >
                    <span>Cód. Solicitante</span>
                    {sortField === "requester_code" ? (
                      sortDir === "asc" ? (
                        <IconSortAscending size={13} className="text-primary" />
                      ) : (
                        <IconSortDescending size={13} className="text-primary" />
                      )
                    ) : (
                      <IconArrowsSort size={12} className="opacity-50" />
                    )}
                  </button>
                </th>
                <th className="py-2.5 px-4 text-left whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => toggleSort("name")}
                    className="inline-flex items-center gap-1 uppercase hover:text-foreground transition-colors"
                  >
                    <span>Material</span>
                    {sortField === "name" ? (
                      sortDir === "asc" ? (
                        <IconSortAscending size={13} className="text-primary" />
                      ) : (
                        <IconSortDescending size={13} className="text-primary" />
                      )
                    ) : (
                      <IconArrowsSort size={12} className="opacity-50" />
                    )}
                  </button>
                </th>
                <th className="py-2.5 px-4 text-center w-32 whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => toggleSort("has_serial_number")}
                    className="inline-flex items-center gap-1 uppercase hover:text-foreground transition-colors"
                  >
                    <span>Controle</span>
                    {sortField === "has_serial_number" ? (
                      sortDir === "asc" ? (
                        <IconSortAscending size={13} className="text-primary" />
                      ) : (
                        <IconSortDescending size={13} className="text-primary" />
                      )
                    ) : (
                      <IconArrowsSort size={12} className="opacity-50" />
                    )}
                  </button>
                </th>
                <th className="py-2.5 px-4 text-right w-32 whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => toggleSort("expected_qty")}
                    className="inline-flex items-center justify-end gap-1 uppercase hover:text-foreground transition-colors ml-auto"
                  >
                    <span>Saldo Sistema</span>
                    {sortField === "expected_qty" ? (
                      sortDir === "asc" ? (
                        <IconSortAscending size={13} className="text-primary" />
                      ) : (
                        <IconSortDescending size={13} className="text-primary" />
                      )
                    ) : (
                      <IconArrowsSort size={12} className="opacity-50" />
                    )}
                  </button>
                </th>
                <th className="py-2.5 px-4 text-right w-36 whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => toggleSort("requester_qty")}
                    className="inline-flex items-center justify-end gap-1 uppercase hover:text-foreground transition-colors ml-auto"
                  >
                    <span>Saldo Solicitante</span>
                    {sortField === "requester_qty" ? (
                      sortDir === "asc" ? (
                        <IconSortAscending size={13} className="text-primary" />
                      ) : (
                        <IconSortDescending size={13} className="text-primary" />
                      )
                    ) : (
                      <IconArrowsSort size={12} className="opacity-50" />
                    )}
                  </button>
                </th>
                <th className="py-2.5 px-4 text-right w-44 whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => toggleSort("counted_qty")}
                    className="inline-flex items-center justify-end gap-1 uppercase hover:text-foreground transition-colors ml-auto"
                  >
                    <span>Contagem Física</span>
                    {sortField === "counted_qty" ? (
                      sortDir === "asc" ? (
                        <IconSortAscending size={13} className="text-primary" />
                      ) : (
                        <IconSortDescending size={13} className="text-primary" />
                      )
                    ) : (
                      <IconArrowsSort size={12} className="opacity-50" />
                    )}
                  </button>
                </th>
                <th className="py-2.5 px-4 text-right w-32 whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => toggleSort("difference_qty")}
                    className="inline-flex items-center justify-end gap-1 uppercase hover:text-foreground transition-colors ml-auto"
                  >
                    <span>Dif. Sistema</span>
                    {sortField === "difference_qty" ? (
                      sortDir === "asc" ? (
                        <IconSortAscending size={13} className="text-primary" />
                      ) : (
                        <IconSortDescending size={13} className="text-primary" />
                      )
                    ) : (
                      <IconArrowsSort size={12} className="opacity-50" />
                    )}
                  </button>
                </th>
                <th className="py-2.5 px-4 text-right w-36 whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => toggleSort("requester_difference_qty")}
                    className="inline-flex items-center justify-end gap-1 uppercase hover:text-foreground transition-colors ml-auto"
                  >
                    <span>Dif. Solicitante</span>
                    {sortField === "requester_difference_qty" ? (
                      sortDir === "asc" ? (
                        <IconSortAscending size={13} className="text-primary" />
                      ) : (
                        <IconSortDescending size={13} className="text-primary" />
                      )
                    ) : (
                      <IconArrowsSort size={12} className="opacity-50" />
                    )}
                  </button>
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {filteredRows.map((r) => {
                const reqQty = Number(r.requester_qty || 0);
                const diffSys = Number(r.counted_qty || 0) - Number(r.expected_qty || 0);
                const diffReq = Number(r.counted_qty || 0) - reqQty;
                return (
                  <tr key={r.material_id} className="hover:bg-muted/40 transition-colors">
                    <td className="py-2 px-4 font-mono font-semibold text-primary whitespace-nowrap">
                      {r.code}
                    </td>
                    <td className="py-2 px-4 font-mono text-muted-foreground whitespace-nowrap">
                      {r.requester_code || "—"}
                    </td>
                    <td className="py-2 px-4 font-medium text-foreground whitespace-nowrap">
                      {r.name}
                    </td>
                    <td className="py-2 px-4 text-center text-muted-foreground whitespace-nowrap">
                      {r.has_serial_number ? "Serializado" : "Quantidade"}
                    </td>
                    <td className="py-2 px-4 text-right font-mono whitespace-nowrap">
                      {formatQty(r.expected_qty)}
                    </td>
                    <td className="py-2 px-4 text-right font-mono whitespace-nowrap">
                      {formatQty(reqQty)}
                    </td>
                    <td className="py-2 px-4 text-right whitespace-nowrap">
                      <div className="inline-block w-36">
                        <ClearableInput
                          type="number"
                          step="0.01"
                          disabled={inventory?.status === "CLOSED"}
                          value={String(r.counted_qty)}
                          onChange={(e) => {
                            const val = Number(e.target.value || 0);
                            setRows((prev) =>
                              prev.map((item) =>
                                item.material_id === r.material_id
                                  ? {
                                      ...item,
                                      counted_qty: val,
                                      difference_qty: val - item.expected_qty,
                                      requester_difference_qty:
                                        val - Number(item.requester_qty || 0),
                                    }
                                  : item
                              )
                            );
                          }}
                          className="h-7 text-right font-mono"
                        />
                      </div>
                    </td>
                    <td
                      className={`py-2 px-4 text-right font-mono font-bold whitespace-nowrap ${
                        Math.abs(diffSys) <= 1e-6
                          ? "text-muted-foreground"
                          : diffSys > 0
                            ? "text-emerald-600 dark:text-emerald-400"
                            : "text-destructive"
                      }`}
                    >
                      {diffSys > 0 ? `+${formatQty(diffSys)}` : formatQty(diffSys)}
                    </td>
                    <td
                      className={`py-2 px-4 text-right font-mono font-bold whitespace-nowrap ${
                        Math.abs(diffReq) <= 1e-6
                          ? "text-muted-foreground"
                          : diffReq > 0
                            ? "text-emerald-600 dark:text-emerald-400"
                            : "text-destructive"
                      }`}
                    >
                      {diffReq > 0 ? `+${formatQty(diffReq)}` : formatQty(diffReq)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </ConfigurableTable>
      )}
    </Modal>
  );
}
