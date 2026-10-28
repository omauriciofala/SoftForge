import React, { useEffect, useMemo, useState } from "react";
import {
  IconAlertTriangle,
  IconCheck,
  IconCircleCheck,
  IconClock,
  IconCopy,
  IconEye,
  IconFileCode,
  IconHistory,
  IconListCheck,
  IconPlayerPlay,
  IconRefresh,
  IconRobot,
  IconTerminal2,
  IconX,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { useRouter } from "@/core/router";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { ListingFilters, PageHeader } from "@/components/ui/page-header";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import type { FeatureMetadata, SubNavGroup } from "@/features/registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";

export const DEV_TASKS_SUB_NAV: SubNavGroup[] = [
  {
    id: "status-tarefa",
    label: "Status da Tarefa",
    items: [
      { id: "todas", title: "Todas", icon: IconListCheck },
      { id: "pendentes", title: "Pendentes", icon: IconClock },
      { id: "em-execucao", title: "Em Execução", icon: IconPlayerPlay },
      { id: "concluidas", title: "Concluídas", icon: IconCircleCheck },
      { id: "bloqueadas", title: "Bloqueadas / Falhas", icon: IconAlertTriangle },
    ],
  },
];

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "dev_tasks",
  slug: "tarefas-ia",
  aliases: ["dev_tasks", "dev-tasks", "tarefas", "agent-tasks"],
  label: "Tarefas de IA (#001)",
  icon: IconRobot,
  category: "core",
  order: 8,
  showInSidebar: true,
  subNavSearchPlaceholder: "Filtrar status...",
  subNav: DEV_TASKS_SUB_NAV,
};

type StatusFilterKey = "all" | "todo" | "in_progress" | "completed" | "blocked";

const SUB_ROUTE_TO_STATUS: Record<string, StatusFilterKey> = {
  todas: "all",
  all: "all",
  pendentes: "todo",
  todo: "todo",
  "em-execucao": "in_progress",
  in_progress: "in_progress",
  concluidas: "completed",
  completed: "completed",
  bloqueadas: "blocked",
  blocked: "blocked",
};

const STATUS_FILTER_META: Record<
  StatusFilterKey,
  { slug: string; label: string }
> = {
  all: { slug: "todas", label: "Todas" },
  todo: { slug: "pendentes", label: "Pendentes" },
  in_progress: { slug: "em-execucao", label: "Em Execução" },
  completed: { slug: "concluidas", label: "Concluídas" },
  blocked: { slug: "bloqueadas", label: "Bloqueadas / Falhas" },
};

export interface DevTaskNote {
  id: string;
  task_id: string;
  author: string;
  note_type: "progress" | "decision" | "blocker" | "verification";
  content: string;
  created_at: string;
}

export interface DevTask {
  id: string;
  task_number: number;
  formatted_number: string;
  slice_name: string;
  workspace_id: string;
  project_id: string | null;
  title: string;
  instruction: string | null;
  description: string | null;
  task_type: "feature" | "bugfix" | "refactor" | "test" | "doc" | "chore";
  priority: "low" | "medium" | "high" | "urgent";
  status: "todo" | "in_progress" | "review" | "completed" | "failed" | "blocked" | "cancelled";
  target_files: string[];
  acceptance_criteria: string[];
  verification_command: string | null;
  verification_output: string | null;
  git_branch: string | null;
  assigned_agent: string | null;
  created_by_id: string | null;
  created_at: string;
  updated_at: string;
  notes: DevTaskNote[];
}

const TASK_TYPE_LABELS: Record<string, string> = {
  feature: "Feature",
  bugfix: "Bugfix",
  refactor: "Refactor",
  test: "Test",
  doc: "Doc",
  chore: "Chore",
};

const PRIORITY_META: Record<
  string,
  { label: string; className: string }
> = {
  urgent: { label: "Urgente", className: "font-bold text-red-600 dark:text-red-400" },
  high: { label: "Alta", className: "font-semibold text-amber-600 dark:text-amber-400" },
  medium: { label: "Média", className: "font-medium text-primary" },
  low: { label: "Baixa", className: "text-muted-foreground" },
};

const STATUS_META: Record<
  string,
  { label: string; dotClass: string; textClass: string }
> = {
  todo: {
    label: "Pendente",
    dotClass: "bg-zinc-400",
    textClass: "text-muted-foreground",
  },
  in_progress: {
    label: "Em Execução",
    dotClass: "bg-blue-500 animate-pulse",
    textClass: "font-semibold text-blue-600 dark:text-blue-400",
  },
  review: {
    label: "Em Revisão",
    dotClass: "bg-amber-500",
    textClass: "font-semibold text-amber-600 dark:text-amber-400",
  },
  completed: {
    label: "Concluída",
    dotClass: "bg-emerald-500",
    textClass: "font-semibold text-emerald-600 dark:text-emerald-400",
  },
  blocked: {
    label: "Bloqueada",
    dotClass: "bg-red-500",
    textClass: "font-semibold text-red-600 dark:text-red-400",
  },
  failed: {
    label: "Falhou",
    dotClass: "bg-red-600",
    textClass: "font-semibold text-red-600 dark:text-red-400",
  },
  cancelled: {
    label: "Cancelada",
    dotClass: "bg-zinc-400",
    textClass: "line-through text-muted-foreground",
  },
};

function formatTaskNumber(task: DevTask): string {
  if (task.formatted_number) return task.formatted_number;
  const num = task.task_number || 1;
  return `#${String(num).padStart(3, "0")}`;
}

function getTaskInstruction(task: DevTask): string {
  return (task.instruction || task.description || "").trim();
}

export const DevTasksView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const { segments, navigate } = useRouter();
  const [tasks, setTasks] = useState<DevTask[]>([]);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Filtro de Status controlado pela Sub-Sidebar esquerda (<SecondarySidebar />) via URL
  const activeSubRoute = segments[1] || "todas";
  const statusTab: StatusFilterKey = SUB_ROUTE_TO_STATUS[activeSubRoute] || "all";
  const activeStatusMeta = STATUS_FILTER_META[statusTab] || STATUS_FILTER_META.all;

  // Filtros e Paginação Canônica
  const [sliceFilter, setSliceFilter] = useState<string>("");
  const [typeFilter, setTypeFilter] = useState<string>("");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [page, setPage] = useState<number>(1);
  const pageSize = 15;

  // Tarefa selecionada para inspeção detalhada (Instrução completa + Histórico)
  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(null);
  const [copiedRef, setCopiedRef] = useState<string | null>(null);

  const fetchTasks = async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await AXIOS_INSTANCE.get<{ items: DevTask[]; total: number }>(
        `/api/v1/workspaces/${activeWorkspace.id}/dev-tasks?limit=100`
      );
      setTasks(res.data.items || []);
    } catch (err: unknown) {
      console.error("Erro ao listar tarefas autônomas do agente:", err);
      setErrorMsg("Não foi possível carregar a fila de tarefas autônomas dos agentes.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchTasks();
  }, [activeWorkspace?.id]);

  // Opções dinâmicas de Slices baseadas nas tarefas + catálogo conhecido
  const sliceOptions: SearchableOption[] = useMemo(() => {
    const knownSlices = new Set<string>([
      "core",
      "auth",
      "workspaces",
      "members",
      "storage",
      "themes",
      "design_system",
      "dev_tasks",
      "projects",
      "knowledge",
      "whatsapp",
      "billing",
      "audit",
      "webhooks",
      "apikeys",
      "notifications",
    ]);
    tasks.forEach((t) => {
      if (t.slice_name) knownSlices.add(t.slice_name);
    });
    return Array.from(knownSlices)
      .sort()
      .map((s) => ({
        value: s,
        label: `Slice: ${s}`,
      }));
  }, [tasks]);

  const typeOptions: SearchableOption[] = useMemo(
    () =>
      Object.entries(TASK_TYPE_LABELS).map(([val, label]) => ({
        value: val,
        label: `Tipo: ${label}`,
      })),
    []
  );

  // Contadores por aba de status
  const counts = useMemo(() => {
    return {
      all: tasks.length,
      todo: tasks.filter((t) => t.status === "todo").length,
      in_progress: tasks.filter((t) => t.status === "in_progress" || t.status === "review").length,
      completed: tasks.filter((t) => t.status === "completed").length,
      blocked: tasks.filter((t) => t.status === "blocked" || t.status === "failed").length,
    };
  }, [tasks]);

  // Filtragem local instantânea
  const filteredTasks = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return tasks.filter((t) => {
      if (statusTab === "todo" && t.status !== "todo") return false;
      if (
        statusTab === "in_progress" &&
        t.status !== "in_progress" &&
        t.status !== "review"
      ) {
        return false;
      }
      if (statusTab === "completed" && t.status !== "completed") return false;
      if (
        statusTab === "blocked" &&
        t.status !== "blocked" &&
        t.status !== "failed"
      ) {
        return false;
      }
      if (sliceFilter && (t.slice_name || "core") !== sliceFilter) return false;
      if (typeFilter && t.task_type !== typeFilter) return false;

      if (q) {
        const numStr = formatTaskNumber(t).toLowerCase();
        const rawNum = String(t.task_number || "");
        const instr = getTaskInstruction(t).toLowerCase();
        const slice = (t.slice_name || "core").toLowerCase();
        const agent = (t.assigned_agent || "").toLowerCase();
        const matches =
          numStr.includes(q) ||
          rawNum === q ||
          t.title.toLowerCase().includes(q) ||
          instr.includes(q) ||
          slice.includes(q) ||
          t.task_type.toLowerCase().includes(q) ||
          agent.includes(q);
        if (!matches) return false;
      }
      return true;
    });
  }, [tasks, statusTab, sliceFilter, typeFilter, searchQuery]);

  // Paginação
  const paginatedTasks = useMemo(() => {
    const start = (page - 1) * pageSize;
    return filteredTasks.slice(start, start + pageSize);
  }, [filteredTasks, page, pageSize]);

  useEffect(() => {
    setPage(1);
  }, [statusTab, sliceFilter, typeFilter, searchQuery]);

  const selectedTask = useMemo(
    () => tasks.find((t) => t.id === selectedTaskId) || null,
    [tasks, selectedTaskId]
  );

  const handleCopyCliRef = (task: DevTask) => {
    const cmd = `python tools/scripts/dev_tasks.py get ${task.task_number || task.id}`;
    navigator.clipboard.writeText(cmd);
    setCopiedRef(task.id);
    setTimeout(() => setCopiedRef(null), 2000);
  };

  const resetFilters = () => {
    setSliceFilter("");
    setTypeFilter("");
    setSearchQuery("");
    if (statusTab !== "all") {
      navigate("/tarefas-ia/todas");
    }
  };

  return (
    <div className="space-y-4">
      {/* 1. Topo Canônico Tabler (<PageHeader /> com border-b pb-4, sem botão de criação manual humana) */}
      <PageHeader
        pretitle="Agentes Autônomos • CLI & MCP"
        title="Tarefas de IA — Fila de Execução Autônoma"
        subtitle="Tarefas criadas e executadas pelos próprios agentes autônomos com número sequencial, título, instrução, tipo, prioridade e slice."
        icon={<IconRobot size={22} />}
        actions={
          <Button
            size="sm"
            variant="outline"
            onClick={fetchTasks}
            disabled={loading}
            className="h-8 text-xs gap-1.5"
          >
            <IconRefresh size={14} className={loading ? "animate-spin" : ""} />
            <span>Atualizar Fila</span>
          </Button>
        }
      />

      {errorMsg && (
        <div className="p-3 text-xs bg-destructive/10 border border-destructive/30 text-destructive rounded-md">
          {errorMsg}
        </div>
      )}

      {/* 2. Barra de Filtros Canônica (<ListingFilters /> — Status na Sub-Sidebar Esquerda) */}
      <ListingFilters
        leftSlot={
          <div className="flex items-center gap-2 text-xs">
            <span className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
              Status:
            </span>
            <span className="font-semibold text-foreground">
              {activeStatusMeta.label}
            </span>
            <span className="font-mono text-[11px] text-muted-foreground">
              ({counts[statusTab]} de {counts.all})
            </span>
          </div>
        }
        searchValue={searchQuery}
        onSearchChange={setSearchQuery}
        searchPlaceholder="Buscar por #001, título, instrução ou slice..."
        rightSlot={
          <div className="flex items-center gap-2 flex-wrap sm:flex-nowrap">
            <div className="w-44">
              <SearchableSelect
                options={sliceOptions}
                value={sliceFilter}
                onChange={setSliceFilter}
                placeholder="Filtrar Slice..."
                searchPlaceholder="Buscar slice..."
              />
            </div>
            <div className="w-40">
              <SearchableSelect
                options={typeOptions}
                value={typeFilter}
                onChange={setTypeFilter}
                placeholder="Filtrar Tipo..."
                searchPlaceholder="Buscar tipo..."
              />
            </div>
          </div>
        }
        kebabMenu={
          <ActionMenu align="right" title="Ações globais da fila de tarefas">
            <ActionMenuItem
              icon={<IconRefresh size={14} />}
              label="Recarregar Fila do Banco"
              onClick={fetchTasks}
            />
            <ActionMenuItem
              icon={<IconX size={14} />}
              label="Limpar Todos os Filtros"
              onClick={resetFilters}
            />
          </ActionMenu>
        }
      />

      {/* 3. Tabela Canônica (<DataTableCard />) com as 6 informações obrigatórias */}
      <DataTableCard
        pagination={{
          page,
          pageSize,
          totalItems: filteredTasks.length,
          onPageChange: setPage,
        }}
      >
        <table className="w-full text-left text-xs border-collapse">
          <thead>
            <tr className="border-b border-border bg-muted/40 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
              <th className="w-12 px-3 py-2.5 text-center">Ações</th>
              <th className="w-20 px-3 py-2.5">Nº</th>
              <th className="w-32 px-3 py-2.5">Slice</th>
              <th className="w-28 px-3 py-2.5">Tipo</th>
              <th className="w-24 px-3 py-2.5">Prioridade</th>
              <th className="px-3 py-2.5">Título & Instrução para o Agente Executar</th>
              <th className="w-36 px-3 py-2.5">Status & Agente</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {paginatedTasks.map((task, idx) => {
              const isSelected = selectedTaskId === task.id;
              const numFormatted = formatTaskNumber(task);
              const instructionText = getTaskInstruction(task);
              const priorityInfo = PRIORITY_META[task.priority] || PRIORITY_META.medium;
              const statusInfo = STATUS_META[task.status] || STATUS_META.todo;
              const typeLabel = TASK_TYPE_LABELS[task.task_type] || task.task_type;

              return (
                <tr
                  key={task.id}
                  onClick={() => setSelectedTaskId(isSelected ? null : task.id)}
                  className={`cursor-pointer transition-colors ${
                    isSelected
                      ? "bg-amber-50/90 dark:bg-amber-950/30 row-active"
                      : idx % 2 === 1
                        ? "bg-muted/20 hover:bg-muted/50"
                        : "bg-card hover:bg-muted/50"
                  }`}
                >
                  {/* 1ª Coluna Fixa à Esquerda: Menu Kebab Canônico (Ícone + Rótulo Obrigatórios) */}
                  <td
                    className="w-12 px-3 py-2.5 text-center align-top"
                    onClick={(e) => e.stopPropagation()}
                  >
                    <ActionMenu title={`Ações da tarefa ${numFormatted}`}>
                      <ActionMenuItem
                        icon={<IconEye size={14} />}
                        label={
                          isSelected
                            ? "Ocultar Painel de Instrução"
                            : "Inspecionar Instrução & Log"
                        }
                        onClick={() => setSelectedTaskId(isSelected ? null : task.id)}
                      />
                      <ActionMenuSeparator />
                      <ActionMenuItem
                        icon={
                          copiedRef === task.id ? (
                            <IconCheck size={14} className="text-emerald-500" />
                          ) : (
                            <IconCopy size={14} />
                          )
                        }
                        label="Copiar Comando CLI da Tarefa"
                        onClick={() => handleCopyCliRef(task)}
                      />
                    </ActionMenu>
                  </td>

                  {/* 2ª Coluna: Número Sequencial da Tarefa (#001) */}
                  <td className="px-3 py-2.5 align-top font-mono font-bold text-primary whitespace-nowrap">
                    {numFormatted}
                  </td>

                  {/* 3ª Coluna: Slice Vertical */}
                  <td className="px-3 py-2.5 align-top font-mono text-[11px] font-semibold text-foreground whitespace-nowrap">
                    {task.slice_name || "core"}
                  </td>

                  {/* 4ª Coluna: Tipo de Tarefa */}
                  <td className="px-3 py-2.5 align-top font-mono text-[11px] uppercase text-muted-foreground whitespace-nowrap">
                    {typeLabel}
                  </td>

                  {/* 5ª Coluna: Prioridade da Tarefa */}
                  <td className={`px-3 py-2.5 align-top text-[11px] whitespace-nowrap ${priorityInfo.className}`}>
                    {priorityInfo.label}
                  </td>

                  {/* 6ª Coluna: Título e Instrução para o Agente Executar */}
                  <td className="px-3 py-2.5 align-top min-w-[280px]">
                    <div className="font-semibold text-foreground leading-snug break-words">
                      {task.title}
                    </div>
                    {instructionText ? (
                      <p className="mt-1 text-[11px] text-muted-foreground whitespace-pre-wrap break-words leading-relaxed">
                        {instructionText}
                      </p>
                    ) : (
                      <p className="mt-0.5 text-[11px] italic text-muted-foreground/70">
                        Sem instrução detalhada informada pelo agente.
                      </p>
                    )}
                  </td>

                  {/* 7ª Coluna: Status e Agente Executor */}
                  <td className="px-3 py-2.5 align-top whitespace-nowrap">
                    <div className="flex items-center gap-1.5">
                      <span className={`h-2 w-2 rounded-full shrink-0 ${statusInfo.dotClass}`} />
                      <span className={`text-[11px] ${statusInfo.textClass}`}>
                        {statusInfo.label}
                      </span>
                    </div>
                    <div className="mt-1 font-mono text-[10px] text-muted-foreground flex items-center gap-1">
                      <IconRobot size={11} className="text-primary shrink-0" />
                      <span>{task.assigned_agent || "autônomo"}</span>
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>

        {filteredTasks.length === 0 && !loading && (
          <EmptyState
            icon={<IconRobot size={22} />}
            title="Nenhuma tarefa autônoma registrada para este filtro"
            description="As tarefas são criadas pelo próprio agente de IA via CLI ('python tools/scripts/dev_tasks.py create --slice ... --title ... --instruction ...') ou via servidor MCP ('create_dev_task')."
            actionLabel={
              statusTab !== "all" || sliceFilter || typeFilter || searchQuery
                ? "Limpar Filtros"
                : undefined
            }
            onAction={
              statusTab !== "all" || sliceFilter || typeFilter || searchQuery
                ? resetFilters
                : undefined
            }
          />
        )}
      </DataTableCard>

      {/* 4. Painel de Inspeção da Tarefa Selecionada (Instrução Completa, Arquivos, Critérios e Log do Agente) */}
      {selectedTask && (
        <Card className="border-primary/40 bg-card shadow-sm">
          <CardHeader className="pb-3 border-b border-border bg-muted/20">
            <div className="flex items-center justify-between gap-2 flex-wrap">
              <div className="flex items-center gap-2.5 flex-wrap text-xs">
                <span className="font-mono text-sm font-bold text-primary">
                  {formatTaskNumber(selectedTask)}
                </span>
                <span className="text-muted-foreground">•</span>
                <span className="font-mono font-semibold text-foreground">
                  Slice: {selectedTask.slice_name || "core"}
                </span>
                <span className="text-muted-foreground">•</span>
                <span className="font-mono uppercase text-muted-foreground">
                  Tipo: {TASK_TYPE_LABELS[selectedTask.task_type] || selectedTask.task_type}
                </span>
                <span className="text-muted-foreground">•</span>
                <span
                  className={
                    (PRIORITY_META[selectedTask.priority] || PRIORITY_META.medium).className
                  }
                >
                  Prioridade: {(PRIORITY_META[selectedTask.priority] || PRIORITY_META.medium).label}
                </span>
              </div>

              <div className="flex items-center gap-2">
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => handleCopyCliRef(selectedTask)}
                  className="h-7 px-2.5 text-[11px] gap-1"
                >
                  {copiedRef === selectedTask.id ? (
                    <>
                      <IconCheck size={13} className="text-emerald-500" />
                      <span>Comando Copiado!</span>
                    </>
                  ) : (
                    <>
                      <IconCopy size={13} />
                      <span>Copiar CLI ({formatTaskNumber(selectedTask)})</span>
                    </>
                  )}
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => setSelectedTaskId(null)}
                  className="h-7 w-7 p-0 text-muted-foreground hover:text-foreground"
                  title="Fechar inspeção"
                >
                  <IconX size={14} />
                </Button>
              </div>
            </div>
            <CardTitle className="text-base font-bold mt-1.5 break-words">
              {selectedTask.title}
            </CardTitle>
            <CardDescription className="text-[11px] font-mono">
              UUID: {selectedTask.id} • Criada em{" "}
              {new Date(selectedTask.created_at).toLocaleString("pt-BR")} • Agente:{" "}
              {selectedTask.assigned_agent || "autônomo"}
            </CardDescription>
          </CardHeader>

          <CardContent className="pt-4 space-y-4 text-xs">
            {/* Bloco Principal: Instrução Completa para o Agente Executar (Quebra de linha natural, sem scroll artificial) */}
            <div className="space-y-1.5">
              <div className="font-bold uppercase tracking-wider text-[11px] text-muted-foreground">
                Instrução para o Agente Executar a Tarefa:
              </div>
              <div className="rounded-md border border-border bg-muted/30 p-3.5 text-xs text-foreground whitespace-pre-wrap break-words leading-relaxed">
                {getTaskInstruction(selectedTask) ||
                  "Nenhuma instrução detalhada registrada pelo agente."}
              </div>
            </div>

            {/* Arquivos-Alvo e Critérios de Aceite (se informados pelo agente) */}
            {(selectedTask.target_files?.length > 0 ||
              selectedTask.acceptance_criteria?.length > 0) && (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {selectedTask.target_files && selectedTask.target_files.length > 0 && (
                  <div className="rounded-md border border-border bg-card p-3 space-y-1.5">
                    <div className="font-semibold text-muted-foreground flex items-center gap-1.5">
                      <IconFileCode size={14} className="text-primary" />
                      <span>Arquivos-Alvo Mapeados pelo Agente:</span>
                    </div>
                    <ul className="space-y-1 font-mono text-[11px] text-foreground">
                      {selectedTask.target_files.map((file, idx) => (
                        <li key={idx} className="break-all">
                          • {file}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {selectedTask.acceptance_criteria &&
                  selectedTask.acceptance_criteria.length > 0 && (
                    <div className="rounded-md border border-border bg-card p-3 space-y-1.5">
                      <div className="font-semibold text-muted-foreground flex items-center gap-1.5">
                        <IconCheck size={14} className="text-emerald-500" />
                        <span>Critérios de Aceite:</span>
                      </div>
                      <ul className="space-y-1 text-foreground">
                        {selectedTask.acceptance_criteria.map((crit, idx) => (
                          <li key={idx} className="break-words">
                            • {crit}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
              </div>
            )}

            {/* Comando de Verificação e Saída do Guardrail */}
            {selectedTask.verification_command && (
              <div className="space-y-1.5">
                <div className="font-semibold text-muted-foreground flex items-center gap-1.5">
                  <IconTerminal2 size={14} className="text-primary" />
                  <span>Comando de Verificação Estrita (Guardrail):</span>
                </div>
                <pre className="whitespace-pre-wrap break-words rounded-md bg-zinc-950 p-3 font-mono text-xs text-emerald-400 border border-zinc-800">
                  $ {selectedTask.verification_command}
                </pre>
              </div>
            )}

            {selectedTask.verification_output && (
              <div className="space-y-1.5">
                <div className="font-semibold text-muted-foreground">
                  Saída da Última Verificação Automática:
                </div>
                <pre className="whitespace-pre-wrap break-words rounded-md bg-zinc-950 p-3 font-mono text-[11px] text-zinc-200 border border-zinc-800">
                  {selectedTask.verification_output}
                </pre>
              </div>
            )}

            {/* Histórico de Notas de Progresso do Agente */}
            <div className="space-y-2 pt-2 border-t border-border">
              <div className="font-semibold text-muted-foreground flex items-center gap-1.5">
                <IconHistory size={14} className="text-primary" />
                <span>
                  Log de Execução do Agente ({selectedTask.notes?.length || 0} registros):
                </span>
              </div>
              {!selectedTask.notes || selectedTask.notes.length === 0 ? (
                <p className="text-muted-foreground italic">
                  Nenhuma nota de execução registrada para esta tarefa até o momento.
                </p>
              ) : (
                <div className="space-y-2">
                  {selectedTask.notes.map((n) => (
                    <div
                      key={n.id}
                      className="rounded-md border border-border bg-muted/25 p-2.5 space-y-1"
                    >
                      <div className="flex items-center justify-between text-[10px] font-mono text-muted-foreground">
                        <span className="font-semibold text-foreground">
                          {n.author} • {n.note_type}
                        </span>
                        <span>{new Date(n.created_at).toLocaleString("pt-BR")}</span>
                      </div>
                      <p className="whitespace-pre-wrap break-words text-foreground">
                        {n.content}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  );
};
export default DevTasksView;
