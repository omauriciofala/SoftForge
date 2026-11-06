import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconAlertTriangle,
  IconCheck,
  IconClipboardList,
  IconEdit,
  IconPlus,
  IconRefresh,
  IconTrash,
  IconX,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { ActionMenu, ActionMenuDivider, ActionMenuItem } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard } from "@/components/ui/data-table-card";
import { EmptyState } from "@/components/ui/empty-state";
import { KpiCard, KpiGrid } from "@/components/ui/kpi-card";
import { ListingFilters } from "@/components/ui/listing-filters";
import { ListingHeader } from "@/components/ui/listing-header";
import { MaskedInput } from "@/components/ui/masked-input";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import {
  SuprimentosBootstrapResponse,
  SuprimentosInventory,
  SuprimentosInventorySnapshotRow,
  brDateToIso,
  fetchSuprimentosBootstrap,
  formatQty,
  isoToBrDate,
} from "../suprimentos_saldos/suprimentosApi";

export const FEATURE_META = {
  id: "suprimentos_inventario",
  appId: "suprimentos",
  slug: "inventario",
  aliases: ["stock_inventory", "balanco", "inventario-depositos"],
  label: "Inventário de Depósitos",
  icon: IconClipboardList,
  category: "addon" as const,
  order: 30,
  showInSidebar: true,
};

export function SuprimentosInventarioView() {
  const { activeWorkspace } = useWorkspaces();

  const [data, setData] = useState<SuprimentosBootstrapResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<"ALL" | "IN_PROGRESS" | "CLOSED">("ALL");
  const [feedback, setFeedback] = useState<{ type: "success" | "error"; text: string } | null>(
    null
  );

  // Modal de abertura de inventário
  const [createOpen, setCreateOpen] = useState(false);
  const [depotId, setDepotId] = useState("");
  const [responsibleId, setResponsibleId] = useState("");
  const [invDateBr, setInvDateBr] = useState(() =>
    isoToBrDate(new Date().toISOString().slice(0, 10))
  );
  const [isUnified, setIsUnified] = useState(false);
  const [notes, setNotes] = useState("");
  const [saving, setSaving] = useState(false);

  // Modal de contagem e fechamento
  const [countingInv, setCountingInv] = useState<SuprimentosInventory | null>(null);
  const [countedRows, setCountedRows] = useState<SuprimentosInventorySnapshotRow[]>([]);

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

  const inventories = data?.inventories || [];
  const depots = data?.depots || [];
  const persons = data?.persons || [];

  const filteredInventories = useMemo(() => {
    const q = search.trim().toLowerCase();
    return inventories.filter((inv) => {
      if (statusFilter !== "ALL" && inv.status !== statusFilter) return false;
      if (!q) return true;
      return (
        inv.protocol.toLowerCase().includes(q) ||
        inv.depot_name.toLowerCase().includes(q) ||
        (inv.responsible_person_name || "").toLowerCase().includes(q)
      );
    });
  }, [inventories, statusFilter, search]);

  const handleCreateInventory = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace?.id || !depotId) {
      setFeedback({ type: "error", text: "Selecione o depósito a ser inventariado." });
      return;
    }
    setSaving(true);
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/inventories`,
        {
          depot_id: depotId,
          responsible_person_id: responsibleId || null,
          inventory_date: brDateToIso(invDateBr) || new Date().toISOString().slice(0, 10),
          is_unified: isUnified,
          notes: notes.trim() || null,
        }
      );
      setCreateOpen(false);
      setFeedback({ type: "success", text: "Inventário aberto com snapshot de saldos atuais." });
      await loadData();
    } catch (err: any) {
      setFeedback({
        type: "error",
        text: err?.response?.data?.detail || "Erro ao abrir inventário.",
      });
    } finally {
      setSaving(false);
    }
  };

  const handleSaveCount = async (closeAndAdjust: boolean) => {
    if (!activeWorkspace?.id || !countingInv) return;
    setSaving(true);
    try {
      await AXIOS_INSTANCE.put(
        `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/inventories/${countingInv.id}/count`,
        {
          items: countedRows.map((r) => ({
            material_id: r.material_id,
            counted_qty: Number(r.counted_qty || 0),
          })),
          close_and_adjust: closeAndAdjust,
          notes: countingInv.notes,
        }
      );
      setCountingInv(null);
      setFeedback({
        type: "success",
        text: closeAndAdjust
          ? "Inventário encerrado e divergências ajustadas no saldo do depósito."
          : "Contagem parcial salva com sucesso.",
      });
      await loadData();
    } catch {
      setFeedback({ type: "error", text: "Erro ao salvar contagem do inventário." });
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteInventory = async (inv: SuprimentosInventory) => {
    if (!activeWorkspace?.id) return;
    await AXIOS_INSTANCE.delete(
      `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/inventories/${inv.id}`
    );
    await loadData();
  };

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Inventário de Depósitos"
        subtitle="Balanço físico, contagem cega e ajuste de divergências."
        count={filteredInventories.length}
        countLabel="inventários"
        actions={
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={loadData}
              disabled={loading}
            >
              <IconRefresh size={15} className={loading ? "animate-spin" : ""} />
              <span>Atualizar</span>
            </Button>
            <Button
              type="button"
              size="sm"
              onClick={() => {
                setDepotId(depots[0]?.id || "");
                setResponsibleId("");
                setNotes("");
                setCreateOpen(true);
              }}
            >
              <IconPlus size={15} />
              <span>Novo Inventário</span>
            </Button>
          </div>
        }
      />

      {feedback && (
        <div
          className={`rounded-md border px-3 py-2 text-xs flex items-center justify-between ${
            feedback.type === "success"
              ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
              : "border-destructive/40 bg-destructive/10 text-destructive"
          }`}
        >
          <span>{feedback.text}</span>
          <button type="button" onClick={() => setFeedback(null)}>
            <IconX size={14} />
          </button>
        </div>
      )}

      <KpiGrid cols={4}>
        <KpiCard
          label="Total de Inventários"
          value={inventories.length}
          icon={<IconClipboardList size={18} />}
          variant="default"
        />
        <KpiCard
          label="Em Contagem (Abertos)"
          value={inventories.filter((i) => i.status === "IN_PROGRESS").length}
          icon={<IconEdit size={18} />}
          variant="info"
        />
        <KpiCard
          label="Encerrados / Conciliados"
          value={inventories.filter((i) => i.status === "CLOSED").length}
          icon={<IconCheck size={18} />}
          variant="success"
        />
        <KpiCard
          label="Com Divergências"
          value={inventories.filter((i) => i.divergent_items > 0).length}
          icon={<IconAlertTriangle size={18} />}
          variant="danger"
        />
      </KpiGrid>

      <ListingFilters
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Buscar por protocolo, depósito ou responsável..."
        onReset={() => {
          setSearch("");
          setStatusFilter("ALL");
        }}
      >
        <div className="inline-flex rounded-md border border-border bg-muted/30 p-0.5 text-xs">
          {[
            { id: "ALL", label: "Todos" },
            { id: "IN_PROGRESS", label: "Em Andamento" },
            { id: "CLOSED", label: "Encerrados" },
          ].map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setStatusFilter(t.id as "ALL" | "IN_PROGRESS" | "CLOSED")}
              className={`px-2.5 py-1 rounded font-medium transition-colors ${
                statusFilter === t.id
                  ? "bg-background text-primary shadow-2xs"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>
      </ListingFilters>

      <DataTableCard>
        {filteredInventories.length === 0 ? (
          <EmptyState
            icon={<IconClipboardList size={28} />}
            title="Nenhum inventário encontrado"
            description="Abra um inventário para realizar a conferência física de saldos de um depósito."
            action={
              <Button
                type="button"
                size="sm"
                onClick={() => {
                  setDepotId(depots[0]?.id || "");
                  setCreateOpen(true);
                }}
              >
                <IconPlus size={15} />
                <span>Abrir Inventário</span>
              </Button>
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left border-collapse">
              <thead className="bg-muted/40 text-muted-foreground font-semibold border-b border-border">
                <tr>
                  <th className="py-2.5 px-3 w-12 text-center">Ações</th>
                  <th className="py-2.5 px-3 w-28">Protocolo</th>
                  <th className="py-2.5 px-3 w-28">Data</th>
                  <th className="py-2.5 px-3">Depósito Inventariado</th>
                  <th className="py-2.5 px-3">Responsável</th>
                  <th className="py-2.5 px-3 w-28 text-center">Itens Contados</th>
                  <th className="py-2.5 px-3 w-28 text-center">Divergências</th>
                  <th className="py-2.5 px-3 w-32">Situação</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filteredInventories.map((inv) => (
                  <tr key={inv.id} className="hover:bg-muted/30 transition-colors">
                    <td className="py-2 px-3 text-center">
                      <ActionMenu align="left">
                        <ActionMenuItem
                          icon={<IconEdit size={14} />}
                          onClick={() => {
                            setCountingInv(inv);
                            setCountedRows(inv.items_snapshot || []);
                          }}
                        >
                          {inv.status === "CLOSED" ? "Ver Conferência" : "Lançar Contagem"}
                        </ActionMenuItem>
                        <ActionMenuDivider />
                        <ActionMenuItem
                          icon={<IconTrash size={14} />}
                          variant="danger"
                          onClick={() => handleDeleteInventory(inv)}
                        >
                          Excluir Inventário
                        </ActionMenuItem>
                      </ActionMenu>
                    </td>
                    <td className="py-2 px-3 font-mono font-semibold">{inv.protocol}</td>
                    <td className="py-2 px-3 font-mono">{isoToBrDate(inv.inventory_date)}</td>
                    <td className="py-2 px-3 font-medium">
                      {inv.depot_code} — {inv.depot_name}
                    </td>
                    <td className="py-2 px-3 text-muted-foreground">
                      {inv.responsible_person_name || "—"}
                    </td>
                    <td className="py-2 px-3 text-center font-mono">
                      {inv.material_counted} / {inv.material_total}
                    </td>
                    <td className="py-2 px-3 text-center font-mono font-bold">
                      <span
                        className={
                          inv.divergent_items > 0
                            ? "text-destructive"
                            : "text-emerald-600 dark:text-emerald-400"
                        }
                      >
                        {inv.divergent_items}
                      </span>
                    </td>
                    <td className="py-2 px-3">
                      <span className="inline-flex items-center gap-1.5 font-medium">
                        <span
                          className={`h-2 w-2 rounded-full ${
                            inv.status === "CLOSED" ? "bg-emerald-500" : "bg-amber-500"
                          }`}
                        />
                        {inv.status === "CLOSED" ? "Encerrado" : "Em Contagem"}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </DataTableCard>

      {/* Modal Abrir Inventário */}
      {createOpen && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 m-0 z-50 flex items-center justify-center bg-black/50 p-4"
        >
          <form
            onSubmit={handleCreateInventory}
            className="w-full max-w-md rounded-xl border border-border bg-card text-card-foreground shadow-xl overflow-hidden"
          >
            <div className="flex items-center justify-between border-b border-border px-5 py-3.5 bg-muted/20">
              <h3 className="text-sm font-bold">Abrir Novo Inventário</h3>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setCreateOpen(false)}
                className="h-7 w-7 p-0"
              >
                <IconX size={15} />
              </Button>
            </div>
            <div className="p-5 space-y-3.5 text-xs">
              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">Depósito Físico *</label>
                <SearchableSelect
                  value={depotId}
                  onChange={setDepotId}
                  placeholder="Selecione o depósito..."
                  options={depots.map((d) => ({
                    value: d.id,
                    label: `${d.code} — ${d.name}`,
                  }))}
                />
              </div>
              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">Responsável pela Conferência</label>
                <SearchableSelect
                  value={responsibleId}
                  onChange={setResponsibleId}
                  placeholder="Opcional..."
                  options={[
                    { value: "", label: "— Nenhum —" },
                    ...persons.map((p) => ({
                      value: p.id,
                      label: `#${p.code} ${p.name}`,
                    })),
                  ]}
                />
              </div>
              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">Data do Balanço (DD/MM/AAAA)</label>
                <MaskedInput
                  mask="date"
                  value={invDateBr}
                  onChange={(e) => setInvDateBr(e.target.value)}
                  placeholder="DD/MM/AAAA"
                />
              </div>
              <div className="flex items-center justify-between rounded-lg border border-border p-2.5">
                <div>
                  <div className="font-semibold">Inventário Unificado</div>
                  <div className="text-[11px] text-muted-foreground">
                    Consolidar sub-depósitos vinculados
                  </div>
                </div>
                <Switch checked={isUnified} onCheckedChange={setIsUnified} />
              </div>
              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">Observações</label>
                <ClearableInput
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  onClear={() => setNotes("")}
                  placeholder="Motivo ou escopo do inventário..."
                />
              </div>
            </div>
            <div className="flex justify-end gap-2 border-t border-border px-5 py-3 bg-muted/20">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setCreateOpen(false)}
              >
                Cancelar
              </Button>
              <Button type="submit" size="sm" disabled={saving}>
                {saving ? "Abrindo..." : "Iniciar Contagem"}
              </Button>
            </div>
          </form>
        </div>
      )}

      {/* Modal de Contagem Física */}
      {countingInv && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 m-0 z-50 flex items-center justify-center bg-black/50 p-4"
        >
          <div className="w-full max-w-2xl rounded-xl border border-border bg-card text-card-foreground shadow-xl overflow-hidden">
            <div className="flex items-center justify-between border-b border-border px-5 py-3.5 bg-muted/20">
              <div>
                <h3 className="text-sm font-bold">
                  Contagem de Inventário — {countingInv.protocol}
                </h3>
                <p className="text-[11px] text-muted-foreground">
                  {countingInv.depot_code} — {countingInv.depot_name}
                </p>
              </div>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setCountingInv(null)}
                className="h-7 w-7 p-0"
              >
                <IconX size={15} />
              </Button>
            </div>
            <div className="p-5 max-h-[65vh] overflow-y-auto text-xs">
              {countedRows.length === 0 ? (
                <p className="text-muted-foreground text-center py-6">
                  Nenhum material ativo encontrado no catálogo no momento da abertura.
                </p>
              ) : (
                <table className="w-full text-xs border-collapse">
                  <thead className="border-b border-border text-muted-foreground">
                    <tr>
                      <th className="py-2 text-left">Material</th>
                      <th className="py-2 text-right w-28">Saldo Sistema</th>
                      <th className="py-2 text-right w-32">Contagem Física</th>
                      <th className="py-2 text-right w-28">Divergência</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {countedRows.map((r, idx) => {
                      const diff = Number(r.counted_qty || 0) - Number(r.expected_qty || 0);
                      return (
                        <tr key={r.material_id}>
                          <td className="py-2 font-medium">
                            {r.code} — {r.name}
                          </td>
                          <td className="py-2 text-right font-mono">
                            {formatQty(r.expected_qty)}
                          </td>
                          <td className="py-2 text-right">
                            <ClearableInput
                              type="number"
                              step="0.01"
                              disabled={countingInv.status === "CLOSED"}
                              value={String(r.counted_qty)}
                              onChange={(e) => {
                                const val = Number(e.target.value || 0);
                                setCountedRows((prev) =>
                                  prev.map((item, i) =>
                                    i === idx
                                      ? {
                                          ...item,
                                          counted_qty: val,
                                          difference_qty: val - item.expected_qty,
                                        }
                                      : item
                                  )
                                );
                              }}
                              className="h-7 text-right font-mono"
                            />
                          </td>
                          <td
                            className={`py-2 text-right font-mono font-bold ${
                              diff === 0
                                ? "text-muted-foreground"
                                : diff > 0
                                  ? "text-emerald-600"
                                  : "text-destructive"
                            }`}
                          >
                            {diff > 0 ? `+${formatQty(diff)}` : formatQty(diff)}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              )}
            </div>
            <div className="flex items-center justify-end gap-2 border-t border-border px-5 py-3 bg-muted/20">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setCountingInv(null)}
              >
                Fechar
              </Button>
              {countingInv.status !== "CLOSED" && (
                <>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={saving}
                    onClick={() => handleSaveCount(false)}
                  >
                    Salvar Parcial
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    disabled={saving}
                    onClick={() => handleSaveCount(true)}
                  >
                    Encerrar e Ajustar Saldos
                  </Button>
                </>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default SuprimentosInventarioView;
