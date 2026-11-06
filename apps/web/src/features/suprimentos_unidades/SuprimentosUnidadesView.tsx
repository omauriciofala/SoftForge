import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconCheck,
  IconEdit,
  IconPlus,
  IconRefresh,
  IconRulerMeasure,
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
import { Switch } from "@/components/ui/switch";
import {
  SuprimentosBootstrapResponse,
  SuprimentosUnit,
  fetchSuprimentosBootstrap,
} from "../suprimentos_saldos/suprimentosApi";

export const FEATURE_META = {
  id: "suprimentos_unidades",
  appId: "suprimentos",
  slug: "unidades",
  aliases: ["stock_units", "unidades-medida"],
  label: "Unidades de Medida",
  icon: IconRulerMeasure,
  category: "addon" as const,
  order: 110,
  showInSidebar: false,
};

export function SuprimentosUnidadesView() {
  const { activeWorkspace } = useWorkspaces();

  const [data, setData] = useState<SuprimentosBootstrapResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");

  const [modalOpen, setModalOpen] = useState(false);
  const [editingUnit, setEditingUnit] = useState<SuprimentosUnit | null>(null);
  const [symbol, setSymbol] = useState("");
  const [name, setName] = useState("");
  const [allowsFraction, setAllowsFraction] = useState(false);
  const [isActive, setIsActive] = useState(true);
  const [saving, setSaving] = useState(false);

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

  const units = data?.units || [];

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return units.filter((u) => {
      if (!q) return true;
      return (
        u.symbol.toLowerCase().includes(q) || u.name.toLowerCase().includes(q)
      );
    });
  }, [units, search]);

  const openModal = (u?: SuprimentosUnit) => {
    if (u) {
      setEditingUnit(u);
      setSymbol(u.symbol);
      setName(u.name);
      setAllowsFraction(u.allows_fraction);
      setIsActive(u.is_active);
    } else {
      setEditingUnit(null);
      setSymbol("");
      setName("");
      setAllowsFraction(false);
      setIsActive(true);
    }
    setModalOpen(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace?.id || !symbol.trim() || !name.trim()) return;
    setSaving(true);
    try {
      const payload = {
        symbol: symbol.trim().toUpperCase(),
        name: name.trim(),
        allows_fraction: allowsFraction,
        is_active: isActive,
      };
      if (editingUnit) {
        await AXIOS_INSTANCE.put(
          `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/units/${editingUnit.id}`,
          payload
        );
      } else {
        await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/units`,
          payload
        );
      }
      setModalOpen(false);
      await loadData();
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (u: SuprimentosUnit) => {
    if (!activeWorkspace?.id) return;
    await AXIOS_INSTANCE.delete(
      `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/units/${u.id}`
    );
    await loadData();
  };

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Unidades de Medida"
        subtitle="Unidades de medida com suporte a fracionamento no estoque."
        count={filtered.length}
        countLabel="unidades"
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
            <Button type="button" size="sm" onClick={() => openModal()}>
              <IconPlus size={15} />
              <span>Nova Unidade</span>
            </Button>
          </div>
        }
      />

      <KpiGrid cols={3}>
        <KpiCard
          label="Total de Unidades"
          value={units.length}
          icon={<IconRulerMeasure size={18} />}
          variant="default"
        />
        <KpiCard
          label="Aceitam Fração"
          value={units.filter((u) => u.allows_fraction).length}
          icon={<IconRulerMeasure size={18} />}
          variant="info"
        />
        <KpiCard
          label="Unidades Ativas"
          value={units.filter((u) => u.is_active).length}
          icon={<IconCheck size={18} />}
          variant="success"
        />
      </KpiGrid>

      <ListingFilters
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Buscar por sigla (UN, M, RL, CX) ou descrição..."
        onReset={() => setSearch("")}
      />

      <DataTableCard>
        {filtered.length === 0 ? (
          <EmptyState
            icon={<IconRulerMeasure size={28} />}
            title="Nenhuma unidade de medida encontrada"
            description="Cadastre siglas e unidades para catálogo de materiais e serviços."
            action={
              <Button type="button" size="sm" onClick={() => openModal()}>
                <IconPlus size={15} />
                <span>Nova Unidade</span>
              </Button>
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left border-collapse">
              <thead className="bg-muted/40 text-muted-foreground font-semibold border-b border-border">
                <tr>
                  <th className="py-2.5 px-3 w-12 text-center">Ações</th>
                  <th className="py-2.5 px-3 w-20">Cód.</th>
                  <th className="py-2.5 px-3 w-24">Sigla</th>
                  <th className="py-2.5 px-3">Descrição</th>
                  <th className="py-2.5 px-3 w-32 text-center">Fracionável</th>
                  <th className="py-2.5 px-3 w-28 text-center">Materiais</th>
                  <th className="py-2.5 px-3 w-28 text-center">Serviços</th>
                  <th className="py-2.5 px-3 w-28">Situação</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filtered.map((u) => (
                  <tr key={u.id} className="hover:bg-muted/30 transition-colors">
                    <td className="py-2 px-3 text-center">
                      <ActionMenu align="left">
                        <ActionMenuItem
                          icon={<IconEdit size={14} />}
                          onClick={() => openModal(u)}
                        >
                          Editar Unidade
                        </ActionMenuItem>
                        <ActionMenuDivider />
                        <ActionMenuItem
                          icon={<IconTrash size={14} />}
                          variant="danger"
                          onClick={() => handleDelete(u)}
                        >
                          Excluir Unidade
                        </ActionMenuItem>
                      </ActionMenu>
                    </td>
                    <td className="py-2 px-3 font-mono font-semibold">#{u.code}</td>
                    <td className="py-2 px-3 font-mono font-bold text-foreground">
                      {u.symbol}
                    </td>
                    <td className="py-2 px-3 font-medium">{u.name}</td>
                    <td className="py-2 px-3 text-center">
                      {u.allows_fraction ? "Sim (Decimal)" : "Não (Inteiro)"}
                    </td>
                    <td className="py-2 px-3 text-center font-mono">{u.materials_count}</td>
                    <td className="py-2 px-3 text-center font-mono">{u.services_count}</td>
                    <td className="py-2 px-3">
                      <span className="inline-flex items-center gap-1.5">
                        <span
                          className={`h-2 w-2 rounded-full ${
                            u.is_active ? "bg-emerald-500" : "bg-muted-foreground"
                          }`}
                        />
                        {u.is_active ? "Ativa" : "Inativa"}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </DataTableCard>

      {modalOpen && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 m-0 z-50 flex items-center justify-center bg-black/50 p-4"
        >
          <form
            onSubmit={handleSave}
            className="w-full max-w-md rounded-xl border border-border bg-card text-card-foreground shadow-xl overflow-hidden"
          >
            <div className="flex items-center justify-between border-b border-border px-5 py-3.5 bg-muted/20">
              <h3 className="text-sm font-bold">
                {editingUnit ? "Editar Unidade de Medida" : "Nova Unidade de Medida"}
              </h3>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setModalOpen(false)}
                className="h-7 w-7 p-0"
              >
                <IconX size={15} />
              </Button>
            </div>
            <div className="p-5 space-y-3 text-xs">
              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">Sigla (Ex.: UN, M, KG) *</label>
                <ClearableInput
                  value={symbol}
                  onChange={(e) => setSymbol(e.target.value)}
                  onClear={() => setSymbol("")}
                  placeholder="UN"
                />
              </div>
              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">Descrição da Unidade *</label>
                <ClearableInput
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  onClear={() => setName("")}
                  placeholder="Unidade"
                />
              </div>
              <div className="space-y-2 pt-1">
                <div className="flex items-center justify-between rounded-lg border border-border p-2.5">
                  <span className="font-semibold">Permitir Quantidade Fracionada</span>
                  <Switch
                    checked={allowsFraction}
                    onCheckedChange={setAllowsFraction}
                  />
                </div>
                <div className="flex items-center justify-between rounded-lg border border-border p-2.5">
                  <span className="font-semibold">Unidade Ativa</span>
                  <Switch checked={isActive} onCheckedChange={setIsActive} />
                </div>
              </div>
            </div>
            <div className="flex justify-end gap-2 border-t border-border px-5 py-3 bg-muted/20">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setModalOpen(false)}
              >
                Cancelar
              </Button>
              <Button type="submit" size="sm" disabled={saving}>
                {saving ? "Salvando..." : "Salvar Unidade"}
              </Button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}

export default SuprimentosUnidadesView;
