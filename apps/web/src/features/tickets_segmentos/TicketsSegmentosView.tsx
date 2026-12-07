import React, { useCallback, useEffect, useMemo, useState } from "react";
import { IconEdit, IconPlus, IconRefresh, IconTrash, IconX } from "@tabler/icons-react";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { ListingHeader } from "@/components/ui/listing-header";
import { ColumnSelector } from "@/components/ui/column-selector";
import { DataTableCard } from "@/components/ui/data-table-card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { ActionMenu, ActionMenuDivider, ActionMenuItem } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { ticketsApi, TicketsCategory, TicketsSegment } from "../tickets_chamados/ticketsApi";

export function TicketsSegmentosView() {
  const { activeWorkspace } = useWorkspaces();
  const workspaceId = activeWorkspace?.id;

  const [categories, setCategories] = useState<TicketsCategory[]>([]);
  const [segments, setSegments] = useState<TicketsSegment[]>([]);
  const [loading, setLoading] = useState(false);

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<TicketsSegment | null>(null);
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [categoryType, setCategoryType] = useState("B2B");
  const [slaHours, setSlaHours] = useState("8");
  const [description, setDescription] = useState("");
  const [isActive, setIsActive] = useState(true);
  const [saving, setSaving] = useState(false);

  const loadData = useCallback(async () => {
    if (!workspaceId) return;
    setLoading(true);
    try {
      const res = await ticketsApi.getBootstrap(workspaceId);
      setCategories(res.categories || []);
      setSegments(res.segments || []);
    } finally {
      setLoading(false);
    }
  }, [workspaceId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const categoryMap = useMemo(() => {
    const map = new Map<string, TicketsCategory>();
    for (const c of categories) {
      map.set(c.code.toUpperCase(), c);
    }
    return map;
  }, [categories]);

  const categoryOptions = useMemo(() => {
    const active = categories.filter((c) => c.is_active);
    const options = active.map((c) => ({
      value: c.code,
      label: `${c.code} — ${c.name}`,
    }));
    if (
      categoryType &&
      !options.some((o) => o.value.toUpperCase() === categoryType.toUpperCase())
    ) {
      const existing = categoryMap.get(categoryType.toUpperCase());
      options.push({
        value: existing ? existing.code : categoryType,
        label: existing ? `${existing.code} — ${existing.name} (Inativa)` : categoryType,
      });
    }
    return options;
  }, [categories, categoryType, categoryMap]);

  const openCreate = () => {
    const defaultCategory =
      categories.find((c) => c.is_active)?.code || categories[0]?.code || "B2B";
    setEditing(null);
    setCode(`SEG-0${segments.length + 1}`);
    setName("");
    setCategoryType(defaultCategory);
    setSlaHours("8");
    setDescription("");
    setIsActive(true);
    setModalOpen(true);
  };

  const openEdit = (s: TicketsSegment) => {
    setEditing(s);
    setCode(s.code);
    setName(s.name);
    setCategoryType(s.category_type);
    setSlaHours(String(s.sla_hours));
    setDescription(s.description || "");
    setIsActive(s.is_active);
    setModalOpen(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !name.trim()) return;
    setSaving(true);
    try {
      const payload = {
        code: code.trim() || "SEG-01",
        name: name.trim(),
        category_type: categoryType,
        sla_hours: Number(slaHours) || 8,
        description: description.trim() || null,
        is_active: isActive,
      };
      if (editing) {
        await ticketsApi.updateSegment(workspaceId, editing.id, payload);
      } else {
        await ticketsApi.createSegment(workspaceId, payload);
      }
      setModalOpen(false);
      await loadData();
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (s: TicketsSegment) => {
    if (!workspaceId) return;
    await ticketsApi.deleteSegment(workspaceId, s.id);
    await loadData();
  };

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Segmentos Operacionais"
        subtitle="Segmentos operacionais, tipo de rede e metas de SLA."
        actions={
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void loadData()}
              disabled={loading}
              className="h-9 gap-1.5"
            >
              <IconRefresh size={16} className={loading ? "animate-spin" : ""} />
              <span>Atualizar</span>
            </Button>
            <Button type="button" size="sm" onClick={openCreate} className="h-9 gap-1.5">
              <IconPlus size={16} />
              <span>Novo Segmento</span>
            </Button>
            <ColumnSelector />
          </div>
        }
      />

      <DataTableCard>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-border bg-muted/30 text-muted-foreground font-semibold">
                <th className="w-12 px-3 py-2.5 text-center">Ações</th>
                <th className="px-3 py-2.5">Código</th>
                <th className="px-3 py-2.5">Segmento</th>
                <th className="px-3 py-2.5">Tipo de Rede</th>
                <th className="px-3 py-2.5">Meta SLA (h)</th>
                <th className="px-3 py-2.5">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/60">
              {segments.map((s) => (
                <tr key={s.id} className="hover:bg-muted/20">
                  <td className="w-12 px-3 py-2.5 text-center">
                    <ActionMenu align="left">
                      <ActionMenuItem icon={<IconEdit size={14} />} onClick={() => openEdit(s)}>
                        Editar Segmento
                      </ActionMenuItem>
                      <ActionMenuDivider />
                      <ActionMenuItem
                        icon={<IconTrash size={14} />}
                        variant="danger"
                        onClick={() => void handleDelete(s)}
                      >
                        Excluir Segmento
                      </ActionMenuItem>
                    </ActionMenu>
                  </td>
                  <td className="px-3 py-2.5 font-mono font-semibold text-foreground">{s.code}</td>
                  <td className="px-3 py-2.5">
                    <div className="font-semibold text-foreground">{s.name}</div>
                    <div className="text-[11px] text-muted-foreground">{s.description || "—"}</div>
                  </td>
                  <td className="px-3 py-2.5 text-foreground">
                    <span className="font-mono font-semibold">{s.category_type}</span>
                    {categoryMap.get(s.category_type.toUpperCase()) && (
                      <div className="text-[11px] text-muted-foreground">
                        {categoryMap.get(s.category_type.toUpperCase())?.name}
                      </div>
                    )}
                  </td>
                  <td className="px-3 py-2.5 font-mono font-semibold text-foreground">
                    {s.sla_hours}h
                  </td>
                  <td className="px-3 py-2.5">
                    <span
                      className={
                        s.is_active
                          ? "text-emerald-600 dark:text-emerald-400 font-medium"
                          : "text-muted-foreground"
                      }
                    >
                      {s.is_active ? "Ativo" : "Inativo"}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </DataTableCard>

      {modalOpen && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 m-0 z-50 flex items-center justify-center p-4"
        >
          <div
            className="fixed inset-0 m-0 bg-black/60 backdrop-blur-xs"
            onClick={() => setModalOpen(false)}
          />
          <div className="relative z-10 w-full max-w-md rounded-xl border border-border bg-card text-card-foreground shadow-2xl overflow-hidden">
            <div className="p-4 border-b border-border bg-muted/20 flex items-center justify-between">
              <h3 className="text-sm font-bold text-foreground">
                {editing ? "Editar Segmento" : "Novo Segmento Operacional"}
              </h3>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setModalOpen(false)}
                className="h-8 w-8 p-0"
              >
                <IconX size={16} />
              </Button>
            </div>
            <form onSubmit={handleSave} className="p-5 space-y-4 text-xs">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Código *</label>
                  <ClearableInput
                    required
                    value={code}
                    onChange={(e) => setCode(e.target.value)}
                    onClear={() => setCode("")}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Meta SLA (Horas) *
                  </label>
                  <ClearableInput
                    type="number"
                    required
                    value={slaHours}
                    onChange={(e) => setSlaHours(e.target.value)}
                    onClear={() => setSlaHours("8")}
                  />
                </div>
              </div>
              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">
                  Nome do Segmento *
                </label>
                <ClearableInput
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  onClear={() => setName("")}
                />
              </div>
              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">
                  Categoria / Tipo de Rede
                </label>
                <SearchableSelect
                  value={categoryType}
                  onChange={(v) =>
                    setCategoryType(
                      v || categories.find((c) => c.is_active)?.code || categories[0]?.code || "B2B"
                    )
                  }
                  options={categoryOptions}
                />
              </div>
              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">Descrição</label>
                <ClearableInput
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  onClear={() => setDescription("")}
                />
              </div>
              <div className="flex items-center justify-between pt-1">
                <span className="font-semibold text-foreground">Segmento Ativo</span>
                <Switch checked={isActive} onCheckedChange={setIsActive} />
              </div>
              <div className="flex justify-end gap-2 pt-3 border-t border-border">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setModalOpen(false)}
                >
                  Cancelar
                </Button>
                <Button type="submit" size="sm" disabled={saving}>
                  {saving ? "Salvando..." : "Salvar"}
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}

export default TicketsSegmentosView;
