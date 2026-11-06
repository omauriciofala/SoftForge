import React, { useCallback, useEffect, useState } from "react";
import { IconEdit, IconPlus, IconRefresh, IconTrash, IconX } from "@tabler/icons-react";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { ListingHeader } from "@/components/ui/listing-header";
import { ListingFilters } from "@/components/ui/listing-filters";
import { DataTableCard } from "@/components/ui/data-table-card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { ActionMenu, ActionMenuDivider, ActionMenuItem } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { ticketsApi, TicketsStatusConfig } from "../tickets_chamados/ticketsApi";

export function TicketsStatusView() {
  const { activeWorkspace } = useWorkspaces();
  const workspaceId = activeWorkspace?.id;

  const [items, setItems] = useState<TicketsStatusConfig[]>([]);
  const [loading, setLoading] = useState(false);
  const [scopeFilter, setScopeFilter] = useState<"ALL" | "TICKET" | "FIELD_OCCUR" | "TASK">("ALL");

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<TicketsStatusConfig | null>(null);
  const [scope, setScope] = useState<"TICKET" | "FIELD_OCCUR" | "TASK">("TICKET");
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [stageKey, setStageKey] = useState("OPEN");
  const [colorTone, setColorTone] = useState("blue");
  const [sortOrder, setSortOrder] = useState("1");
  const [isFinal, setIsFinal] = useState(false);
  const [isActive, setIsActive] = useState(true);
  const [saving, setSaving] = useState(false);

  const loadData = useCallback(async () => {
    if (!workspaceId) return;
    setLoading(true);
    try {
      const res = await ticketsApi.getBootstrap(workspaceId);
      setItems(res.status_configs);
    } finally {
      setLoading(false);
    }
  }, [workspaceId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const filtered = items.filter((i) => scopeFilter === "ALL" || i.scope === scopeFilter);

  const openCreate = () => {
    setEditing(null);
    setScope("TICKET");
    setCode("ST-CUSTOM");
    setName("");
    setStageKey("IN_PROGRESS");
    setColorTone("blue");
    setSortOrder(String(items.length + 1));
    setIsFinal(false);
    setIsActive(true);
    setModalOpen(true);
  };

  const openEdit = (st: TicketsStatusConfig) => {
    setEditing(st);
    setScope(st.scope);
    setCode(st.code);
    setName(st.name);
    setStageKey(st.stage_key);
    setColorTone(st.color_tone);
    setSortOrder(String(st.sort_order));
    setIsFinal(st.is_final);
    setIsActive(st.is_active);
    setModalOpen(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !name.trim()) return;
    setSaving(true);
    try {
      const payload = {
        scope,
        code: code.trim(),
        name: name.trim(),
        stage_key: stageKey,
        color_tone: colorTone,
        sort_order: Number(sortOrder) || 1,
        is_final: isFinal,
        is_active: isActive,
      };
      if (editing) {
        await ticketsApi.updateStatusConfig(workspaceId, editing.id, payload);
      } else {
        await ticketsApi.createStatusConfig(workspaceId, payload);
      }
      setModalOpen(false);
      await loadData();
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (st: TicketsStatusConfig) => {
    if (!workspaceId) return;
    await ticketsApi.deleteStatusConfig(workspaceId, st.id);
    await loadData();
  };

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Status de Chamados & Etapas de Campo (FSM)"
        subtitle="Máquina de estados de Chamados, Tarefas e Acionamentos FSM."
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
              <span>Novo Status</span>
            </Button>
          </div>
        }
      />

      <ListingFilters>
        <div className="flex flex-wrap items-center gap-1.5">
          {(
            [
              { id: "ALL", label: "Todos os Escopos" },
              { id: "TICKET", label: "Chamados (TICKET)" },
              { id: "FIELD_OCCUR", label: "Campo FSM (FIELD_OCCUR)" },
              { id: "TASK", label: "Tarefas (TASK)" },
            ] as const
          ).map((t) => (
            <Button
              key={t.id}
              type="button"
              size="sm"
              variant={scopeFilter === t.id ? "default" : "outline"}
              onClick={() => setScopeFilter(t.id)}
              className="h-8 text-xs"
            >
              {t.label}
            </Button>
          ))}
        </div>
      </ListingFilters>

      <DataTableCard>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-border bg-muted/30 text-muted-foreground font-semibold">
                <th className="w-12 px-3 py-2.5 text-center">Ações</th>
                <th className="px-3 py-2.5">Escopo</th>
                <th className="px-3 py-2.5">Ordem</th>
                <th className="px-3 py-2.5">Código</th>
                <th className="px-3 py-2.5">Nome de Exibição</th>
                <th className="px-3 py-2.5">Chave FSM</th>
                <th className="px-3 py-2.5">Encerrador</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/60">
              {filtered.map((st) => (
                <tr key={st.id} className="hover:bg-muted/20">
                  <td className="w-12 px-3 py-2.5 text-center">
                    <ActionMenu align="left">
                      <ActionMenuItem icon={<IconEdit size={14} />} onClick={() => openEdit(st)}>
                        Editar Status
                      </ActionMenuItem>
                      <ActionMenuDivider />
                      <ActionMenuItem
                        icon={<IconTrash size={14} />}
                        variant="danger"
                        onClick={() => void handleDelete(st)}
                      >
                        Excluir Status
                      </ActionMenuItem>
                    </ActionMenu>
                  </td>
                  <td className="px-3 py-2.5 font-mono text-muted-foreground">{st.scope}</td>
                  <td className="px-3 py-2.5 font-mono">{st.sort_order}</td>
                  <td className="px-3 py-2.5 font-mono font-semibold text-foreground">{st.code}</td>
                  <td className="px-3 py-2.5 font-semibold text-foreground">{st.name}</td>
                  <td className="px-3 py-2.5 font-mono text-muted-foreground">{st.stage_key}</td>
                  <td className="px-3 py-2.5">
                    {st.is_final ? "Sim (Finaliza SLA)" : "Em aberto"}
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
                {editing ? "Editar Status" : "Novo Status / Etapa FSM"}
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
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Escopo</label>
                  <SearchableSelect
                    value={scope}
                    onChange={(v) => setScope((v as any) || "TICKET")}
                    options={[
                      { value: "TICKET", label: "Chamados (TICKET)" },
                      { value: "FIELD_OCCUR", label: "Campo FSM (FIELD_OCCUR)" },
                      { value: "TASK", label: "Tarefas (TASK)" },
                    ]}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Ordem</label>
                  <ClearableInput
                    type="number"
                    value={sortOrder}
                    onChange={(e) => setSortOrder(e.target.value)}
                    onClear={() => setSortOrder("1")}
                  />
                </div>
              </div>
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
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Chave FSM *</label>
                  <ClearableInput
                    required
                    value={stageKey}
                    onChange={(e) => setStageKey(e.target.value)}
                    onClear={() => setStageKey("OPEN")}
                  />
                </div>
              </div>
              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">
                  Nome de Exibição *
                </label>
                <ClearableInput
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  onClear={() => setName("")}
                />
              </div>
              <div className="flex items-center justify-between pt-1">
                <span className="font-semibold text-foreground">Etapa Finalizadora de SLA</span>
                <Switch checked={isFinal} onCheckedChange={setIsFinal} />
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

export default TicketsStatusView;
