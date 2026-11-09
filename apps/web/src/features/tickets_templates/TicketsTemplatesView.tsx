import React, { useCallback, useEffect, useState } from "react";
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
import {
  TICKETS_PRIORITY_LABELS,
  ticketsApi,
  TicketsTaskTemplate,
} from "../tickets_chamados/ticketsApi";

export function TicketsTemplatesView() {
  const { activeWorkspace } = useWorkspaces();
  const workspaceId = activeWorkspace?.id;

  const [templates, setTemplates] = useState<TicketsTaskTemplate[]>([]);
  const [loading, setLoading] = useState(false);

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<TicketsTaskTemplate | null>(null);
  const [code, setCode] = useState("");
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState("ENGENHARIA");
  const [defaultPriority, setDefaultPriority] = useState("NORMAL");
  const [estimatedMinutes, setEstimatedMinutes] = useState("60");
  const [promptInstructions, setPromptInstructions] = useState("");
  const [isActive, setIsActive] = useState(true);
  const [saving, setSaving] = useState(false);

  const loadData = useCallback(async () => {
    if (!workspaceId) return;
    setLoading(true);
    try {
      const res = await ticketsApi.getBootstrap(workspaceId);
      setTemplates(res.task_templates);
    } finally {
      setLoading(false);
    }
  }, [workspaceId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const openCreate = () => {
    setEditing(null);
    setCode(`TPL-0${templates.length + 1}`);
    setTitle("");
    setCategory("ENGENHARIA");
    setDefaultPriority("NORMAL");
    setEstimatedMinutes("60");
    setPromptInstructions("");
    setIsActive(true);
    setModalOpen(true);
  };

  const openEdit = (tp: TicketsTaskTemplate) => {
    setEditing(tp);
    setCode(tp.code);
    setTitle(tp.title);
    setCategory(tp.category);
    setDefaultPriority(tp.default_priority);
    setEstimatedMinutes(String(tp.estimated_minutes));
    setPromptInstructions(tp.prompt_instructions || "");
    setIsActive(tp.is_active);
    setModalOpen(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !title.trim()) return;
    setSaving(true);
    try {
      const payload = {
        code: code.trim() || "TPL-01",
        title: title.trim(),
        category,
        default_priority: defaultPriority,
        estimated_minutes: Number(estimatedMinutes) || 60,
        prompt_instructions: promptInstructions.trim() || null,
        is_active: isActive,
      };
      if (editing) {
        await ticketsApi.updateTaskTemplate(workspaceId, editing.id, payload);
      } else {
        await ticketsApi.createTaskTemplate(workspaceId, payload);
      }
      setModalOpen(false);
      await loadData();
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (tp: TicketsTaskTemplate) => {
    if (!workspaceId) return;
    await ticketsApi.deleteTaskTemplate(workspaceId, tp.id);
    await loadData();
  };

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Templates de Tarefas & Prompts de BackOffice"
        subtitle="Modelos padronizados de BackOffice para Engenharia, CGR e NOC."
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
              <span>Novo Template</span>
            </Button>
            <ColumnSelector className="h-9 w-9" />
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
                <th className="px-3 py-2.5">Título & Roteiro</th>
                <th className="px-3 py-2.5">Setor</th>
                <th className="px-3 py-2.5">Prioridade Padrão</th>
                <th className="px-3 py-2.5">Tempo Estimado</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/60">
              {templates.map((tp) => (
                <tr key={tp.id} className="hover:bg-muted/20">
                  <td className="w-12 px-3 py-2.5 text-center">
                    <ActionMenu align="left">
                      <ActionMenuItem icon={<IconEdit size={14} />} onClick={() => openEdit(tp)}>
                        Editar Template
                      </ActionMenuItem>
                      <ActionMenuDivider />
                      <ActionMenuItem
                        icon={<IconTrash size={14} />}
                        variant="danger"
                        onClick={() => void handleDelete(tp)}
                      >
                        Excluir Template
                      </ActionMenuItem>
                    </ActionMenu>
                  </td>
                  <td className="px-3 py-2.5 font-mono font-semibold text-foreground">{tp.code}</td>
                  <td className="px-3 py-2.5 max-w-md">
                    <div className="font-semibold text-foreground">{tp.title}</div>
                    <div className="text-[11px] text-muted-foreground truncate">
                      {tp.prompt_instructions || "—"}
                    </div>
                  </td>
                  <td className="px-3 py-2.5 font-mono text-foreground">{tp.category}</td>
                  <td className="px-3 py-2.5">
                    {TICKETS_PRIORITY_LABELS[tp.default_priority] || tp.default_priority}
                  </td>
                  <td className="px-3 py-2.5 font-mono">{tp.estimated_minutes} min</td>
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
          <div className="relative z-10 w-full max-w-lg rounded-xl border border-border bg-card text-card-foreground shadow-2xl overflow-hidden">
            <div className="p-4 border-b border-border bg-muted/20 flex items-center justify-between">
              <h3 className="text-sm font-bold text-foreground">
                {editing ? "Editar Template" : "Novo Template de Tarefa"}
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
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Setor *</label>
                  <SearchableSelect
                    value={category}
                    onChange={(v) => setCategory(v || "ENGENHARIA")}
                    options={[
                      { value: "ENGENHARIA", label: "Engenharia & GIS" },
                      { value: "CGR", label: "CGR / Qualidade de Rede" },
                      { value: "NOC", label: "NOC / Provisionamento IP" },
                      { value: "INFRAESTRUTURA", label: "Infraestrutura & Energia" },
                    ]}
                  />
                </div>
              </div>
              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">
                  Título do Template *
                </label>
                <ClearableInput
                  required
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  onClear={() => setTitle("")}
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Prioridade Padrão
                  </label>
                  <SearchableSelect
                    value={defaultPriority}
                    onChange={(v) => setDefaultPriority(v || "NORMAL")}
                    options={Object.entries(TICKETS_PRIORITY_LABELS).map(([k, v]) => ({
                      value: k,
                      label: v,
                    }))}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Tempo Estimado (min)
                  </label>
                  <ClearableInput
                    type="number"
                    value={estimatedMinutes}
                    onChange={(e) => setEstimatedMinutes(e.target.value)}
                    onClear={() => setEstimatedMinutes("60")}
                  />
                </div>
              </div>
              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">
                  Prompt / Roteiro de Instruções Operacionais
                </label>
                <textarea
                  rows={4}
                  value={promptInstructions}
                  onChange={(e) => setPromptInstructions(e.target.value)}
                  className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs font-mono"
                  placeholder="Passo 1: Conferir OTDR...\nPasso 2: Atualizar diagrama..."
                />
              </div>
              <div className="flex items-center justify-between pt-1">
                <span className="font-semibold text-foreground">Template Ativo</span>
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

export default TicketsTemplatesView;
