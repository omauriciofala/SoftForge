import { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconArrowDownLeft,
  IconArrowUpRight,
  IconArrowsLeftRight,
  IconBarcode,
  IconBuildingStore,
  IconBuildingWarehouse,
  IconCheck,
  IconCopy,
  IconEye,
  IconPackages,
  IconPlus,
  IconRefresh,
  IconX,
} from "@tabler/icons-react";
import { useRouter } from "@/core/router";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { ActionMenu, ActionMenuDivider, ActionMenuItem } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { DataTableCard } from "@/components/ui/data-table-card";
import { EmptyState } from "@/components/ui/empty-state";
import { KpiCard, KpiGrid } from "@/components/ui/kpi-card";
import { ListingFilters } from "@/components/ui/listing-filters";
import { ListingHeader } from "@/components/ui/listing-header";
import { SearchableSelect } from "@/components/ui/searchable-select";
import {
  EMPTY_SUPRIMENTOS_KPIS,
  SuprimentosBalanceRow,
  SuprimentosBootstrapResponse,
  fetchSuprimentosBootstrap,
  formatCurrencyBRL,
  formatDepotFilterOptionLabel,
  formatPhysicalDepotLabel,
  formatQty,
} from "./suprimentosApi";

export const FEATURE_META = {
  id: "suprimentos_saldos",
  appId: "suprimentos",
  slug: "saldos",
  aliases: ["stock_list", "saldos-de-estoque", "estoque"],
  label: "Saldos de Estoque",
  icon: IconBuildingStore,
  category: "addon" as const,
  order: 10,
  showInSidebar: true,
};

export function SuprimentosSaldosView() {
  const { activeWorkspace } = useWorkspaces();
  const { navigate } = useRouter();

  const [data, setData] = useState<SuprimentosBootstrapResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");
  const [depotFilter, setDepotFilter] = useState("all");
  const [tabFilter, setTabFilter] = useState<"all" | "negative" | "ram">("all");
  const [copiedCode, setCopiedCode] = useState<string | null>(null);
  const [selectedRow, setSelectedRow] = useState<SuprimentosBalanceRow | null>(null);

  const loadData = useCallback(async () => {
    if (!activeWorkspace?.id) return;
    setLoading(true);
    try {
      const res = await fetchSuprimentosBootstrap(activeWorkspace.id);
      setData(res);
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace?.id]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const kpis = data?.kpis || EMPTY_SUPRIMENTOS_KPIS;
  const depots = data?.depots || [];
  const balances = data?.balances || [];

  const matchingDepotIds = useMemo(() => {
    if (depotFilter === "all") return null;
    const ids = new Set<string>([depotFilter]);
    let added = true;
    while (added) {
      added = false;
      for (const d of depots) {
        if (d.parent_id && ids.has(d.parent_id) && !ids.has(d.id)) {
          ids.add(d.id);
          added = true;
        }
      }
    }
    return ids;
  }, [depotFilter, depots]);

  const filteredRows = useMemo(() => {
    const q = search.trim().toLowerCase();
    return balances
      .map((row) => {
        if (!matchingDepotIds) return row;
        const matchingItems = row.depot_breakdown.filter((d) => matchingDepotIds.has(d.depot_id));
        return {
          ...row,
          total_entries: matchingItems.reduce((acc, d) => acc + d.entries_qty, 0),
          total_exits: matchingItems.reduce((acc, d) => acc + d.exits_qty, 0),
          total_balance: matchingItems.reduce((acc, d) => acc + d.balance_qty, 0),
          applied_ram_qty: matchingItems.reduce((acc, d) => acc + d.applied_ram_qty, 0),
        };
      })
      .filter((row) => {
        if (tabFilter === "negative" && row.total_balance >= 0) return false;
        if (tabFilter === "ram" && row.applied_ram_qty <= 0) return false;
        if (
          matchingDepotIds &&
          row.total_entries === 0 &&
          row.total_exits === 0 &&
          row.total_balance === 0
        ) {
          return false;
        }
        if (!q) return true;
        return (
          row.name.toLowerCase().includes(q) ||
          row.code.toLowerCase().includes(q) ||
          (row.code_own || "").toLowerCase().includes(q) ||
          (row.department_name || "").toLowerCase().includes(q)
        );
      });
  }, [balances, matchingDepotIds, tabFilter, search]);

  const handleCopyCode = (code: string) => {
    navigator.clipboard.writeText(code);
    setCopiedCode(code);
    setTimeout(() => setCopiedCode(null), 2200);
  };

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Saldos de Estoque"
        subtitle="Saldos físicos consolidados por depósito e almoxarifado."
        count={filteredRows.length}
        countLabel="materiais"
        actions={
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={loadData}
              disabled={loading}
              title="Atualizar saldos"
            >
              <IconRefresh size={15} className={loading ? "animate-spin" : ""} />
              <span>Atualizar</span>
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => navigate("/app/suprimentos/materiais")}
            >
              <IconPackages size={15} />
              <span>Catálogo de Materiais</span>
            </Button>
            <Button
              type="button"
              size="sm"
              onClick={() => navigate("/app/suprimentos/movimentacoes")}
            >
              <IconPlus size={15} />
              <span>Nova Movimentação</span>
            </Button>
          </div>
        }
      />

      {copiedCode && (
        <div className="rounded-md border border-emerald-500/40 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-700 dark:text-emerald-300 flex items-center gap-2">
          <IconCheck size={14} />
          <span>
            Código <strong>{copiedCode}</strong> copiado para a área de transferência.
          </span>
        </div>
      )}

      <KpiGrid cols={4}>
        <KpiCard
          label="Total de Materiais"
          value={kpis.total_materials}
          icon={<IconPackages size={18} />}
          variant="default"
        />
        <KpiCard
          label="Total de Entradas"
          value={formatQty(kpis.total_entries)}
          icon={<IconArrowDownLeft size={18} />}
          variant="info"
        />
        <KpiCard
          label="Total de Saídas"
          value={formatQty(kpis.total_exits)}
          icon={<IconArrowUpRight size={18} />}
          variant="danger"
        />
        <KpiCard
          label="Saldo Geral Líquido"
          value={formatQty(kpis.total_balance)}
          icon={<IconCheck size={18} />}
          variant="success"
        />
      </KpiGrid>

      <ListingFilters
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Buscar por código SKU, código próprio ou descrição..."
        onReset={() => {
          setSearch("");
          setDepotFilter("all");
          setTabFilter("all");
        }}
      >
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-md border border-border bg-muted/30 p-0.5 text-xs">
            <button
              type="button"
              onClick={() => setTabFilter("all")}
              className={`px-2.5 py-1 rounded font-medium transition-colors ${
                tabFilter === "all"
                  ? "bg-background text-primary shadow-2xs"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              Todos os Materiais
            </button>
            <button
              type="button"
              onClick={() => setTabFilter("negative")}
              className={`px-2.5 py-1 rounded font-medium transition-colors ${
                tabFilter === "negative"
                  ? "bg-background text-destructive shadow-2xs"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              Saldo Negativo ({kpis.negative_balance_count})
            </button>
            <button
              type="button"
              onClick={() => setTabFilter("ram")}
              className={`px-2.5 py-1 rounded font-medium transition-colors ${
                tabFilter === "ram"
                  ? "bg-background text-primary shadow-2xs"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              Aplicados no RAM
            </button>
          </div>

          <div className="w-64">
            <SearchableSelect
              value={depotFilter}
              onChange={(val) => setDepotFilter(val || "all")}
              placeholder="Todos os Depósitos"
              options={[
                { value: "all", label: "Todos os Depósitos" },
                ...depots.map((d) => ({
                  value: d.id,
                  label: formatDepotFilterOptionLabel(d),
                })),
              ]}
            />
          </div>
        </div>
      </ListingFilters>

      <DataTableCard>
        {filteredRows.length === 0 ? (
          <EmptyState
            icon={<IconBuildingStore size={28} />}
            title="Nenhum saldo de material encontrado"
            description="Cadastre depósitos físicos no Menu Drawer, adicione materiais ao catálogo e registre movimentações de entrada."
            action={
              <div className="flex items-center gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => navigate("/app/suprimentos/depositos")}
                >
                  <IconBuildingWarehouse size={15} />
                  <span>Cadastrar Depósito</span>
                </Button>
                <Button
                  type="button"
                  size="sm"
                  onClick={() => navigate("/app/suprimentos/materiais")}
                >
                  <IconPlus size={15} />
                  <span>Cadastrar Material</span>
                </Button>
              </div>
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left border-collapse">
              <thead className="bg-muted/40 text-muted-foreground font-semibold border-b border-border">
                <tr>
                  <th className="py-2.5 px-3 w-12 text-center">Ações</th>
                  <th className="py-2.5 px-3 w-36">Código SKU</th>
                  <th className="py-2.5 px-3">Material / Descrição</th>
                  <th className="py-2.5 px-3 w-44">Departamento</th>
                  <th className="py-2.5 px-3 w-16 text-center">UN</th>
                  <th className="py-2.5 px-3 w-28 text-right">Entradas</th>
                  <th className="py-2.5 px-3 w-28 text-right">Saídas</th>
                  <th className="py-2.5 px-3 w-32 text-right">Saldo Físico</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filteredRows.map((row) => {
                  const isNeg = row.total_balance < 0;
                  const isBelowMin = row.min_stock > 0 && row.total_balance < row.min_stock;
                  return (
                    <tr
                      key={row.material_id}
                      className="hover:bg-muted/30 transition-colors"
                    >
                      <td className="py-2 px-3 text-center">
                        <ActionMenu align="left">
                          <ActionMenuItem
                            icon={<IconEye size={14} />}
                            onClick={() => setSelectedRow(row)}
                          >
                            Saldos por Depósito
                          </ActionMenuItem>
                          <ActionMenuItem
                            icon={<IconArrowsLeftRight size={14} />}
                            onClick={() => navigate("/app/suprimentos/movimentacoes")}
                          >
                            Ver Movimentações
                          </ActionMenuItem>
                          {row.has_serial_number && (
                            <ActionMenuItem
                              icon={<IconBarcode size={14} />}
                              onClick={() => navigate("/app/suprimentos/seriais")}
                            >
                              Ver Seriais
                            </ActionMenuItem>
                          )}
                          <ActionMenuDivider />
                          <ActionMenuItem
                            icon={<IconCopy size={14} />}
                            onClick={() => handleCopyCode(row.code)}
                          >
                            Copiar Código
                          </ActionMenuItem>
                        </ActionMenu>
                      </td>
                      <td className="py-2 px-3 font-mono font-semibold text-foreground">
                        <div className="flex items-center gap-1.5">
                          <span>{row.code}</span>
                          {row.has_serial_number && (
                            <span
                              title="Controla Número de Série"
                              className="text-primary"
                            >
                              <IconBarcode size={13} />
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="py-2 px-3">
                        <div className="font-medium text-foreground">{row.name}</div>
                        <div className="text-[11px] text-muted-foreground flex items-center gap-3">
                          {row.short_name && <span>{row.short_name}</span>}
                          <span>Custo: {formatCurrencyBRL(row.unit_cost)}</span>
                          {row.min_stock > 0 && (
                            <span>Mín: {formatQty(row.min_stock)}</span>
                          )}
                        </div>
                      </td>
                      <td className="py-2 px-3 text-muted-foreground">
                        {row.department_name || "—"}
                      </td>
                      <td className="py-2 px-3 text-center font-mono">
                        {row.unit_symbol}
                      </td>
                      <td className="py-2 px-3 text-right font-mono text-sky-600 dark:text-sky-400">
                        +{formatQty(row.total_entries)}
                      </td>
                      <td className="py-2 px-3 text-right font-mono text-rose-600 dark:text-rose-400">
                        -{formatQty(row.total_exits)}
                      </td>
                      <td className="py-2 px-3 text-right font-mono font-bold">
                        <span
                          className={`inline-flex items-center justify-end gap-1.5 ${
                            isNeg
                              ? "text-destructive"
                              : isBelowMin
                                ? "text-amber-600 dark:text-amber-400"
                                : "text-emerald-600 dark:text-emerald-400"
                          }`}
                        >
                          <span
                            className={`h-2 w-2 rounded-full ${
                              isNeg
                                ? "bg-destructive"
                                : isBelowMin
                                  ? "bg-amber-500"
                                  : "bg-emerald-500"
                            }`}
                          />
                          {formatQty(row.total_balance)}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </DataTableCard>

      {/* Modal de Detalhamento de Saldo por Depósito */}
      {selectedRow && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 m-0 z-50 flex items-center justify-center bg-black/50 p-4"
        >
          <div className="w-full max-w-xl rounded-xl border border-border bg-card text-card-foreground shadow-xl overflow-hidden">
            <div className="flex items-center justify-between border-b border-border px-5 py-3.5 bg-muted/20">
              <div>
                <h3 className="text-sm font-bold text-foreground">
                  Posição por Depósito — {selectedRow.code}
                </h3>
                <p className="text-[11px] text-muted-foreground">{selectedRow.name}</p>
              </div>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setSelectedRow(null)}
                className="h-7 w-7 p-0"
              >
                <IconX size={15} />
              </Button>
            </div>
            <div className="p-5 space-y-4 text-xs">
              {selectedRow.depot_breakdown.length === 0 ? (
                <p className="text-muted-foreground text-center py-6">
                  Nenhuma movimentação registrada em depósitos para este material.
                </p>
              ) : (
                <table className="w-full text-xs border-collapse">
                  <thead className="border-b border-border text-muted-foreground">
                    <tr>
                      <th className="py-2 text-left">Depósito Físico</th>
                      <th className="py-2 text-right">Entradas</th>
                      <th className="py-2 text-right">Saídas</th>
                      <th className="py-2 text-right">Aplicado RAM</th>
                      <th className="py-2 text-right">Saldo Atual</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {selectedRow.depot_breakdown.map((dbItem) => (
                      <tr key={dbItem.depot_id}>
                        <td className="py-2 font-medium">
                          {formatPhysicalDepotLabel({
                            code: dbItem.depot_code,
                            name: dbItem.depot_name,
                          })}
                        </td>
                        <td className="py-2 text-right font-mono">
                          +{formatQty(dbItem.entries_qty)}
                        </td>
                        <td className="py-2 text-right font-mono">
                          -{formatQty(dbItem.exits_qty)}
                        </td>
                        <td className="py-2 text-right font-mono">
                          {formatQty(dbItem.applied_ram_qty)}
                        </td>
                        <td className="py-2 text-right font-mono font-bold">
                          {formatQty(dbItem.balance_qty)} {selectedRow.unit_symbol}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              <div className="flex justify-end pt-2 border-t border-border">
                <Button type="button" size="sm" onClick={() => setSelectedRow(null)}>
                  Fechar
                </Button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default SuprimentosSaldosView;
