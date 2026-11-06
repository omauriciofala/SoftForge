import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconCheck,
  IconEdit,
  IconFolders,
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
import { Switch } from "@/components/ui/switch";
import {
  SuprimentosBootstrapResponse,
  SuprimentosDepartment,
  fetchSuprimentosBootstrap,
} from "../suprimentos_saldos/suprimentosApi";

export const FEATURE_META = {
  id: "suprimentos_departamentos",
  appId: "suprimentos",
  slug: "departamentos",
  aliases: ["stock_departments", "setores"],
  label: "Departamentos / Setores",
  icon: IconFolders,
  category: "addon" as const,
  order: 90,
  showInSidebar: false,
};

export function SuprimentosDepartamentosView() {
  const { activeWorkspace } = useWorkspaces();

  const [data, setData] = useState<SuprimentosBootstrapResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");

  const [modalOpen, setModalOpen] = useState(false);
  const [editingDept, setEditingDept] = useState<SuprimentosDepartment | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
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

  const departments = data?.departments || [];

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return departments.filter((d) => {
      if (!q) return true;
      return (
        d.name.toLowerCase().includes(q) || (d.description || "").toLowerCase().includes(q)
      );
    });
  }, [departments, search]);

  const openModal = (dept?: SuprimentosDepartment) => {
    if (dept) {
      setEditingDept(dept);
      setName(dept.name);
      setDescription(dept.description || "");
      setIsActive(dept.is_active);
    } else {
      setEditingDept(null);
      setName("");
      setDescription("");
      setIsActive(true);
    }
    setModalOpen(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace?.id || !name.trim()) return;
    setSaving(true);
    try {
      const payload = {
        name: name.trim(),
        description: description.trim() || null,
        is_active: isActive,
      };
      if (editingDept) {
        await AXIOS_INSTANCE.put(
          `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/departments/${editingDept.id}`,
          payload
        );
      } else {
        await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/departments`,
          payload
        );
      }
      setModalOpen(false);
      await loadData();
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (d: SuprimentosDepartment) => {
    if (!activeWorkspace?.id) return;
    await AXIOS_INSTANCE.delete(
      `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/departments/${d.id}`
    );
    await loadData();
  };

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Departamentos / Setores"
        subtitle="Setores de almoxarifado, rede externa, infraestrutura e frota."
        count={filtered.length}
        countLabel="departamentos"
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
              <span>Novo Departamento</span>
            </Button>
          </div>
        }
      />

      <KpiGrid cols={3}>
        <KpiCard
          label="Total de Departamentos"
          value={departments.length}
          icon={<IconFolders size={18} />}
          variant="default"
        />
        <KpiCard
          label="Setores Ativos"
          value={departments.filter((d) => d.is_active).length}
          icon={<IconCheck size={18} />}
          variant="success"
        />
        <KpiCard
          label="Com Materiais Vinculados"
          value={departments.filter((d) => d.materials_count > 0).length}
          icon={<IconFolders size={18} />}
          variant="info"
        />
      </KpiGrid>

      <ListingFilters
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Buscar por nome ou descrição do departamento..."
        onReset={() => setSearch("")}
      />

      <DataTableCard>
        {filtered.length === 0 ? (
          <EmptyState
            icon={<IconFolders size={28} />}
            title="Nenhum departamento encontrado"
            description="Organize seus materiais, serviços e depósitos por setor operacional."
            action={
              <Button type="button" size="sm" onClick={() => openModal()}>
                <IconPlus size={15} />
                <span>Novo Departamento</span>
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
                  <th className="py-2.5 px-3">Departamento / Setor</th>
                  <th className="py-2.5 px-3">Descrição</th>
                  <th className="py-2.5 px-3 w-28 text-center">Materiais</th>
                  <th className="py-2.5 px-3 w-28 text-center">Depósitos</th>
                  <th className="py-2.5 px-3 w-28">Situação</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filtered.map((d) => (
                  <tr key={d.id} className="hover:bg-muted/30 transition-colors">
                    <td className="py-2 px-3 text-center">
                      <ActionMenu align="left">
                        <ActionMenuItem icon={<IconEdit size={14} />} onClick={() => openModal(d)}>
                          Editar Departamento
                        </ActionMenuItem>
                        <ActionMenuDivider />
                        <ActionMenuItem
                          icon={<IconTrash size={14} />}
                          variant="danger"
                          onClick={() => handleDelete(d)}
                        >
                          Excluir Departamento
                        </ActionMenuItem>
                      </ActionMenu>
                    </td>
                    <td className="py-2 px-3 font-mono font-semibold">#{d.code}</td>
                    <td className="py-2 px-3 font-medium text-foreground">{d.name}</td>
                    <td className="py-2 px-3 text-muted-foreground">{d.description || "—"}</td>
                    <td className="py-2 px-3 text-center font-mono">{d.materials_count}</td>
                    <td className="py-2 px-3 text-center font-mono">{d.depots_count}</td>
                    <td className="py-2 px-3">
                      <span className="inline-flex items-center gap-1.5">
                        <span
                          className={`h-2 w-2 rounded-full ${
                            d.is_active ? "bg-emerald-500" : "bg-muted-foreground"
                          }`}
                        />
                        {d.is_active ? "Ativo" : "Inativo"}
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
                {editingDept ? "Editar Departamento" : "Novo Departamento"}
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
                <label className="text-xs font-normal text-muted-foreground block mb-1">Nome do Departamento *</label>
                <ClearableInput
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  onClear={() => setName("")}
                  placeholder="Ex.: Rede Externa & Fibra (FTTH)"
                />
              </div>
              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">Descrição</label>
                <ClearableInput
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  onClear={() => setDescription("")}
                  placeholder="Escopo operacional do setor..."
                />
              </div>
              <div className="flex items-center justify-between rounded-lg border border-border p-2.5">
                <span className="font-semibold">Departamento Ativo</span>
                <Switch checked={isActive} onCheckedChange={setIsActive} />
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
                {saving ? "Salvando..." : "Salvar Departamento"}
              </Button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}

export default SuprimentosDepartamentosView;
