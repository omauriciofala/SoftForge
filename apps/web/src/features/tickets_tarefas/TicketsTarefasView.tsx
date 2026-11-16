import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconCheck,
  IconClock,
  IconEdit,
  IconFileText,
  IconListCheck,
  IconPlus,
  IconRefresh,
  IconTrash,
  IconX,
} from "@tabler/icons-react";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { ListingHeader } from "@/components/ui/listing-header";
import { ListingFilters } from "@/components/ui/listing-filters";
import { DataTableCard } from "@/components/ui/data-table-card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { MaskedInput } from "@/components/ui/masked-input";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { ActionMenu, ActionMenuDivider, ActionMenuItem } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { EntityAttachments } from "@/features/storage/EntityAttachments";
import {
  formatDateBr,
  TASK_STATUS_LABELS,
  TICKETS_PRIORITY_LABELS,
  ticketsApi,
  TicketsBackofficeTask,
  TicketsBootstrapResponse,
} from "../tickets_chamados/ticketsApi";

export function TicketsTarefasView() {
  const { activeWorkspace } = useWorkspaces();
  const workspaceId = activeWorkspace?.id;

  const [data, setData] = useState<TicketsBootstrapResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<"ALL" | "OPEN" | "IN_PROGRESS" | "COMPLETED">(
    "ALL"
  );

  // Modal de Tarefa
  const [modalOpen, setModalOpen] = useState(false);
  const [editingItem, setEditingItem] = useState<TicketsBackofficeTask | null>(null);
  const [saving, setSaving] = useState(false);

  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [promptText, setPromptText] = useState("");
  const [ticketId, setTicketId] = useState("");
  const [templateId, setTemplateId] = useState("");
  const [status, setStatus] = useState("OPEN");
  const [priority, setPriority] = useState("NORMAL");
  const [assignedPersonId, setAssignedPersonId] = useState("");
  const [requesterPersonId, setRequesterPersonId] = useState("");
  const [dueDate, setDueDate] = useState("");
  const [notes, setNotes] = useState("");

  // Modal de Visualização de Prompt / Instruções
  const [promptTask, setPromptTask] = useState<TicketsBackofficeTask | null>(null);

  const loadData = useCallback(async () => {
    if (!workspaceId) return;
    setLoading(true);
    try {
      const res = await ticketsApi.getBootstrap(workspaceId);
      setData(res);
    } finally {
      setLoading(false);
    }
  }, [workspaceId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const filteredTasks = useMemo(() => {
    const list = data?.tasks || [];
    const q = search.trim().toLowerCase();
    return list.filter((item) => {
      if (statusFilter !== "ALL" && item.status !== statusFilter) return false;
      if (!q) return true;
      return (
        item.protocol.toLowerCase().includes(q) ||
        item.title.toLowerCase().includes(q) ||
        (item.ticket_protocol || "").toLowerCase().includes(q) ||
        (item.assigned_name || "").toLowerCase().includes(q)
      );
    });
  }, [data?.tasks, search, statusFilter]);

  const openCreateModal = () => {
    setEditingItem(null);
    setTitle("");
    setDescription("");
    setPromptText("");
    setTicketId("");
    setTemplateId("");
    setStatus("OPEN");
    setPriority("NORMAL");
    setAssignedPersonId("");
    setRequesterPersonId("");
    setDueDate(formatDateBr(new Date().toISOString().slice(0, 10)));
    setNotes("");
    setModalOpen(true);
  };

  const openEditModal = (item: TicketsBackofficeTask) => {
    setEditingItem(item);
    setTitle(item.title);
    setDescription(item.description || "");
    setPromptText(item.prompt_text || "");
    setTicketId(item.ticket_id || "");
    setTemplateId(item.template_id || "");
    setStatus(item.status);
    setPriority(item.priority);
    setAssignedPersonId(item.assigned_person_id || "");
    setRequesterPersonId(item.requester_person_id || "");
    setDueDate(item.due_date ? formatDateBr(item.due_date) : "");
    setNotes(item.notes || "");
    setModalOpen(true);
  };

  const handleSelectTemplate = (tplId: string) => {
    setTemplateId(tplId);
    const tpl = (data?.task_templates || []).find((t) => t.id === tplId);
    if (tpl) {
      if (!title.trim()) setTitle(tpl.title);
      setPriority(tpl.default_priority);
      if (tpl.prompt_instructions) setPromptText(tpl.prompt_instructions);
    }
  };

  const handleSaveTask = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !title.trim()) return;
    setSaving(true);
    try {
      let isoDate: string | null = null;
      if (/^\d{2}\/\d{2}\/\d{4}$/.test(dueDate.trim())) {
        const [d, m, y] = dueDate.trim().split("/");
        isoDate = `${y}-${m}-${d}`;
      }
      const payload = {
        title: title.trim(),
        description: description.trim() || null,
        prompt_text: promptText.trim() || null,
        ticket_id: ticketId || null,
        template_id: templateId || null,
        status,
        priority,
        assigned_person_id: assignedPersonId || null,
        requester_person_id: requesterPersonId || null,
        due_date: isoDate,
        notes: notes.trim() || null,
      };
      if (editingItem) {
        await ticketsApi.updateTask(workspaceId, editingItem.id, payload);
      } else {
        await ticketsApi.createTask(workspaceId, payload);
      }
      setModalOpen(false);
      await loadData();
    } finally {
      setSaving(false);
    }
  };

  const handleQuickComplete = async (item: TicketsBackofficeTask) => {
    if (!workspaceId) return;
    await ticketsApi.updateTask(workspaceId, item.id, { status: "COMPLETED" });
    await loadData();
  };

  const handleDeleteTask = async (item: TicketsBackofficeTask) => {
    if (!workspaceId) return;
    await ticketsApi.deleteTask(workspaceId, item.id);
    await loadData();
  };

  const kpis = data?.kpis;

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Tarefas de BackOffice (OM Tasks)"
        subtitle="Atividades de Engenharia, CGR, As-Built e Provisionamento."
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
            <Button type="button" size="sm" onClick={openCreateModal} className="h-9 gap-1.5">
              <IconPlus size={16} />
              <span>Nova Tarefa</span>
            </Button>
          </div>
        }
      />

      {/* KPIs */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="rounded-xl border border-border bg-card p-4 shadow-2xs">
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>Total de Tarefas</span>
            <IconListCheck size={16} className="text-primary" />
          </div>
          <div className="mt-2 text-2xl font-bold text-foreground">{kpis?.tasks_total ?? 0}</div>
          <p className="mt-1 text-[11px] text-muted-foreground">Fila geral de BackOffice</p>
        </div>

        <div className="rounded-xl border border-border bg-card p-4 shadow-2xs">
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>Pendentes (Abertas)</span>
            <IconClock size={16} className="text-sky-500" />
          </div>
          <div className="mt-2 text-2xl font-bold text-foreground">{kpis?.tasks_open ?? 0}</div>
          <p className="mt-1 text-[11px] text-muted-foreground">Aguardando início de execução</p>
        </div>

        <div className="rounded-xl border border-border bg-card p-4 shadow-2xs">
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>Em Execução</span>
            <IconFileText size={16} className="text-amber-500" />
          </div>
          <div className="mt-2 text-2xl font-bold text-foreground">
            {kpis?.tasks_in_progress ?? 0}
          </div>
          <p className="mt-1 text-[11px] text-muted-foreground">Em tratamento pela engenharia</p>
        </div>

        <div className="rounded-xl border border-border bg-card p-4 shadow-2xs">
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>Concluídas</span>
            <IconCheck size={16} className="text-emerald-500" />
          </div>
          <div className="mt-2 text-2xl font-bold text-emerald-600 dark:text-emerald-400">
            {kpis?.tasks_completed ?? 0}
          </div>
          <p className="mt-1 text-[11px] text-muted-foreground">Checklist e laudo validados</p>
        </div>
      </div>

      {/* Filtros */}
      <ListingFilters>
        <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3 w-full">
          <div className="w-full sm:w-80">
            <ClearableInput
              placeholder="Buscar protocolo, título, chamado, responsável..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onClear={() => setSearch("")}
            />
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {(
              [
                { id: "ALL", label: "Todas" },
                { id: "OPEN", label: "Pendentes" },
                { id: "IN_PROGRESS", label: "Em Execução" },
                { id: "COMPLETED", label: "Concluídas" },
              ] as const
            ).map((tab) => (
              <Button
                key={tab.id}
                type="button"
                size="sm"
                variant={statusFilter === tab.id ? "default" : "outline"}
                onClick={() => setStatusFilter(tab.id)}
                className="h-8 text-xs"
              >
                {tab.label}
              </Button>
            ))}
          </div>
        </div>
      </ListingFilters>

      {/* Tabela */}
      <DataTableCard>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-border bg-muted/30 text-muted-foreground font-semibold">
                <th className="w-12 px-3 py-2.5 text-center">Ações</th>
                <th className="px-3 py-2.5">Protocolo</th>
                <th className="px-3 py-2.5">Tarefa & Template</th>
                <th className="px-3 py-2.5">Chamado Origem</th>
                <th className="px-3 py-2.5">Responsável</th>
                <th className="px-3 py-2.5">Prioridade</th>
                <th className="px-3 py-2.5">Status</th>
                <th className="px-3 py-2.5">Prazo</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/60">
              {filteredTasks.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-4 py-8 text-center text-muted-foreground">
                    Nenhuma tarefa encontrada.
                  </td>
                </tr>
              ) : (
                filteredTasks.map((item) => (
                  <tr key={item.id} className="hover:bg-muted/20 transition-colors">
                    <td className="w-12 px-3 py-2.5 text-center">
                      <ActionMenu align="left">
                        <ActionMenuItem
                          icon={<IconFileText size={14} />}
                          onClick={() => setPromptTask(item)}
                        >
                          Ver Prompt / Roteiro Técnico
                        </ActionMenuItem>
                        <ActionMenuItem
                          icon={<IconEdit size={14} />}
                          onClick={() => openEditModal(item)}
                        >
                          Editar Tarefa
                        </ActionMenuItem>
                        <ActionMenuItem
                          icon={<IconCheck size={14} />}
                          onClick={() => void handleQuickComplete(item)}
                        >
                          Concluir Tarefa
                        </ActionMenuItem>
                        <ActionMenuDivider />
                        <ActionMenuItem
                          icon={<IconTrash size={14} />}
                          variant="danger"
                          onClick={() => void handleDeleteTask(item)}
                        >
                          Excluir Tarefa
                        </ActionMenuItem>
                      </ActionMenu>
                    </td>
                    <td className="px-3 py-2.5 font-mono font-semibold text-foreground whitespace-nowrap">
                      {item.protocol}
                    </td>
                    <td className="px-3 py-2.5 max-w-sm">
                      <div className="font-semibold text-foreground truncate">{item.title}</div>
                      <div className="text-[11px] text-muted-foreground truncate">
                        {item.template_title || item.description || "—"}
                      </div>
                    </td>
                    <td className="px-3 py-2.5 font-mono text-foreground whitespace-nowrap">
                      {item.ticket_protocol || "Avulsa"}
                    </td>
                    <td className="px-3 py-2.5">
                      <div className="font-medium text-foreground">
                        {item.assigned_name || "Fila BackOffice"}
                      </div>
                      {item.requester_name && (
                        <div className="text-[11px] text-muted-foreground">
                          Solic.: {item.requester_name}
                        </div>
                      )}
                    </td>
                    <td className="px-3 py-2.5 whitespace-nowrap">
                      <span
                        className={`font-semibold ${
                          item.priority === "CRITICAL"
                            ? "text-rose-600 dark:text-rose-400"
                            : item.priority === "HIGH"
                              ? "text-amber-600 dark:text-amber-400"
                              : "text-foreground"
                        }`}
                      >
                        {TICKETS_PRIORITY_LABELS[item.priority] || item.priority}
                      </span>
                    </td>
                    <td className="px-3 py-2.5 whitespace-nowrap">
                      <div className="flex items-center gap-1.5">
                        <span
                          className={`h-2 w-2 rounded-full ${
                            item.status === "COMPLETED"
                              ? "bg-emerald-500"
                              : item.status === "IN_PROGRESS"
                                ? "bg-amber-500"
                                : "bg-sky-500"
                          }`}
                        />
                        <span className="font-medium text-foreground">
                          {TASK_STATUS_LABELS[item.status] || item.status}
                        </span>
                      </div>
                    </td>
                    <td className="px-3 py-2.5 font-mono text-[11px] text-muted-foreground whitespace-nowrap">
                      {formatDateBr(item.due_date)}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </DataTableCard>

      {/* MODAL CRIAR / EDITAR TAREFA */}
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
          <div className="relative z-10 w-full max-w-2xl rounded-xl border border-border bg-card text-card-foreground shadow-2xl overflow-hidden flex flex-col max-h-[90vh]">
            <div className="p-4 border-b border-border bg-muted/20 flex items-center justify-between">
              <div>
                <h3 className="text-base font-bold text-foreground">
                  {editingItem ? `Editar Tarefa ${editingItem.protocol}` : "Nova Tarefa de BackOffice"}
                </h3>
                <p className="text-xs text-muted-foreground">
                  Vincule a um template operacional, chamado de origem e responsável técnico.
                </p>
              </div>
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

            <form onSubmit={handleSaveTask} className="p-5 space-y-4 overflow-y-auto text-xs">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Template Operacional (Opcional)
                  </label>
                  <SearchableSelect
                    value={templateId}
                    onChange={(v) => handleSelectTemplate(v)}
                    options={[
                      { value: "", label: "Tarefa livre sem template" },
                      ...(data?.task_templates || []).map((t) => ({
                        value: t.id,
                        label: `${t.code} — ${t.title}`,
                      })),
                    ]}
                    placeholder="Selecione um template..."
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Chamado Vinculado (Opcional)
                  </label>
                  <SearchableSelect
                    value={ticketId}
                    onChange={(v) => setTicketId(v)}
                    options={[
                      { value: "", label: "Tarefa avulsa (sem chamado)" },
                      ...(data?.tickets || []).map((t) => ({
                        value: t.id,
                        label: `${t.protocol} — ${t.title}`,
                      })),
                    ]}
                    placeholder="Selecione o chamado..."
                  />
                </div>
              </div>

              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">
                  Título da Tarefa *
                </label>
                <ClearableInput
                  required
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  onClear={() => setTitle("")}
                  placeholder="Ex: Atualizar Diagrama Unifilar de Fusões no GIS"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Status</label>
                  <SearchableSelect
                    value={status}
                    onChange={(v) => setStatus(v || "OPEN")}
                    options={Object.entries(TASK_STATUS_LABELS).map(([k, v]) => ({
                      value: k,
                      label: v,
                    }))}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Prioridade</label>
                  <SearchableSelect
                    value={priority}
                    onChange={(v) => setPriority(v || "NORMAL")}
                    options={Object.entries(TICKETS_PRIORITY_LABELS).map(([k, v]) => ({
                      value: k,
                      label: v,
                    }))}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Prazo (DD/MM/AAAA)
                  </label>
                  <MaskedInput
                    mask="date"
                    value={dueDate}
                    onValueChange={(val) => setDueDate(val)}
                    placeholder="DD/MM/AAAA"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Responsável pela Execução (Pessoas)
                  </label>
                  <SearchableSelect
                    value={assignedPersonId}
                    onChange={(v) => setAssignedPersonId(v)}
                    options={[
                      { value: "", label: "Fila BackOffice" },
                      ...(data?.persons || []).map((p) => ({
                        value: p.id,
                        label: p.name,
                      })),
                    ]}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Solicitante</label>
                  <SearchableSelect
                    value={requesterPersonId}
                    onChange={(v) => setRequesterPersonId(v)}
                    options={[
                      { value: "", label: "Não informado" },
                      ...(data?.persons || []).map((p) => ({
                        value: p.id,
                        label: p.name,
                      })),
                    ]}
                  />
                </div>
              </div>

              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">
                  Descrição da Atividade
                </label>
                <textarea
                  rows={2}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs"
                  placeholder="Contexto operacional da atividade..."
                />
              </div>

              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">
                  Prompt / Roteiro de Execução Padronizado
                </label>
                <textarea
                  rows={3}
                  value={promptText}
                  onChange={(e) => setPromptText(e.target.value)}
                  className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs font-mono"
                  placeholder="Instruções passo a passo herdadas do template..."
                />
              </div>

              {editingItem && (
                <EntityAttachments
                  entityType="tickets"
                  entityId={editingItem.id}
                  entityLabel={`${editingItem.protocol} — ${editingItem.title}`}
                  contextGroup="tarefas"
                  targetRoute="/tkt/tarefas"
                  defaultCategory="evidencia"
                  title="Anexos e Evidências da Tarefa"
                />
              )}

              <div className="flex items-center justify-end gap-2 pt-3 border-t border-border">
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

      {/* MODAL VISUALIZAR PROMPT / ROTEIRO */}
      {promptTask && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 m-0 z-50 flex items-center justify-center p-4"
        >
          <div
            className="fixed inset-0 m-0 bg-black/60 backdrop-blur-xs"
            onClick={() => setPromptTask(null)}
          />
          <div className="relative z-10 w-full max-w-lg rounded-xl border border-border bg-card text-card-foreground shadow-2xl overflow-hidden">
            <div className="p-4 border-b border-border bg-muted/20 flex items-center justify-between">
              <div>
                <div className="text-[11px] font-mono font-bold text-primary uppercase">
                  Roteiro Operacional · {promptTask.protocol}
                </div>
                <h3 className="text-sm font-bold text-foreground mt-0.5">{promptTask.title}</h3>
              </div>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setPromptTask(null)}
                className="h-8 w-8 p-0"
              >
                <IconX size={16} />
              </Button>
            </div>
            <div className="p-5 space-y-3 text-xs">
              <div>
                <div className="font-semibold text-muted-foreground mb-1">Descrição:</div>
                <p className="text-foreground">{promptTask.description || "Sem descrição."}</p>
              </div>
              <div>
                <div className="font-semibold text-muted-foreground mb-1">
                  Prompt / Instruções de Execução:
                </div>
                <div className="rounded-lg border border-border bg-muted/20 p-3 font-mono whitespace-pre-wrap text-foreground">
                  {promptTask.prompt_text || "Nenhum roteiro específico cadastrado."}
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default TicketsTarefasView;
