import React, { useEffect, useMemo, useState } from "react";
import {
  IconArrowsSort,
  IconCheck,
  IconDatabaseImport,
  IconSearch,
  IconSortAscending,
  IconSortDescending,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { ColumnSelector } from "@/components/ui/column-selector";
import { ConfigurableTable } from "@/components/ui/data-table-card";
import { Modal } from "@/components/ui/modal";
import { Switch } from "@/components/ui/switch";
import {
  SuprimentosInventory,
  SuprimentosInventorySnapshotRow,
  formatPhysicalDepotLabel,
  isoToBrDate,
} from "../../suprimentos_saldos/suprimentosApi";
import { INV_REQ_MODAL_TABLE_KEY, type ReqSortField } from "../justificationUtils";

interface RequesterBalanceModalProps {
  inventory: SuprimentosInventory | null;
  rows: SuprimentosInventorySnapshotRow[];
  setRows: React.Dispatch<React.SetStateAction<SuprimentosInventorySnapshotRow[]>>;
  saving: boolean;
  onClose: () => void;
  onSave: () => void;
}

export function RequesterBalanceModal({
  inventory,
  rows,
  setRows,
  saving,
  onClose,
  onSave,
}: RequesterBalanceModalProps) {
  const [search, setSearch] = useState("");
  const [itemFilter, setItemFilter] = useState<"ALL" | "WITH_BALANCE">("ALL");
  const [hideZeroBalance, setHideZeroBalance] = useState(false);
  const [sortField, setSortField] = useState<ReqSortField>("requester_code");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("asc");

  useEffect(() => {
    if (inventory?.id) {
      setSearch("");
      setItemFilter("ALL");
      setHideZeroBalance(false);
      setSortField("requester_code");
      setSortDir("asc");
    }
  }, [inventory?.id]);

  const rowsWithBalanceCount = useMemo(
    () => rows.filter((r) => Math.abs(Number(r.requester_qty || 0)) > 1e-6).length,
    [rows]
  );

  const filteredRows = useMemo(() => {
    const q = search.trim().toLowerCase();
    const filtered = rows.filter((r) => {
      if (
        (hideZeroBalance || itemFilter === "WITH_BALANCE") &&
        Math.abs(Number(r.requester_qty || 0)) <= 1e-6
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
      const diff = Number(a.requester_qty || 0) - Number(b.requester_qty || 0);
      return Math.abs(diff) > 1e-6 ? diff * dir : compareReqCode(a, b);
    });
  }, [rows, search, itemFilter, hideZeroBalance, sortField, sortDir]);

  const toggleSort = (field: ReqSortField) => {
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
      icon={<IconDatabaseImport size={18} />}
      title={
        inventory ? `Saldo do Inventário (Solicitante) — ${inventory.protocol}` : ""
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
            } • Data: ${isoToBrDate(
              inventory.inventory_date
            )} • Alimente o saldo isolado informado pelo Solicitante`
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
                placeholder="Buscar por SKU, Cód. Solicitante ou nome..."
                className="h-8 text-xs"
              />
            </div>

            <div className="inline-flex rounded-md border border-border bg-muted/30 p-0.5 text-xs">
              {[
                { id: "ALL", label: `Todos (${rows.length})` },
                { id: "WITH_BALANCE", label: `Com Saldo (${rowsWithBalanceCount})` },
              ].map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => {
                    const nextTab = tab.id as "ALL" | "WITH_BALANCE";
                    setItemFilter(nextTab);
                    if (nextTab === "ALL") {
                      setHideZeroBalance(false);
                    }
                  }}
                  className={`px-2.5 py-1 rounded font-medium transition-colors ${
                    itemFilter === tab.id && !hideZeroBalance
                      ? "bg-background text-primary shadow-2xs"
                      : itemFilter === tab.id && tab.id === "WITH_BALANCE"
                        ? "bg-background text-primary shadow-2xs"
                        : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            <Switch
              size="sm"
              checked={hideZeroBalance}
              onCheckedChange={setHideZeroBalance}
              label="Ocultar saldo 0"
              className="items-center rounded-md border border-border bg-muted/20 px-2.5 py-1.5"
            />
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
            <ColumnSelector tableKey={INV_REQ_MODAL_TABLE_KEY} />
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
              <strong className="font-mono text-foreground">{rows.length}</strong> materiais •{" "}
              <strong className="font-mono text-foreground">{rowsWithBalanceCount}</strong>{" "}
              item(ns) com saldo informado pelo Solicitante
            </div>

            <div className="flex items-center gap-2">
              <Button type="button" variant="outline" size="sm" onClick={onClose}>
                Fechar
              </Button>
              <Button type="button" size="sm" disabled={saving} onClick={onSave}>
                <IconCheck size={15} />
                <span>{saving ? "Salvando..." : "Salvar"}</span>
              </Button>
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
              setHideZeroBalance(false);
            }}
          >
            Limpar Filtro
          </Button>
        </div>
      ) : (
        <ConfigurableTable tableKey={INV_REQ_MODAL_TABLE_KEY}>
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
                <th className="py-2.5 px-4 text-right w-44 whitespace-nowrap">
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
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {filteredRows.map((r) => (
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
                  <td className="py-2 px-4 text-right whitespace-nowrap">
                    <div className="inline-block w-36">
                      <ClearableInput
                        type="number"
                        step="0.01"
                        value={String(r.requester_qty ?? 0)}
                        onChange={(e) => {
                          const val = Number(e.target.value || 0);
                          setRows((prev) =>
                            prev.map((item) =>
                              item.material_id === r.material_id
                                ? {
                                    ...item,
                                    requester_qty: val,
                                    requester_difference_qty:
                                      Number(item.counted_qty || 0) - val,
                                  }
                                : item
                            )
                          );
                        }}
                        className="h-7 text-right font-mono"
                      />
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </ConfigurableTable>
      )}
    </Modal>
  );
}
