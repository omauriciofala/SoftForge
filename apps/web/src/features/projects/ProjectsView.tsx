import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconFolders,
  IconListCheck,
  IconPlus,
  IconRefresh,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { ActionMenu, ActionMenuItem } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { ListingFilters } from "@/components/ui/listing-filters";
import { ListingHeader } from "@/components/ui/listing-header";
import { Modal } from "@/components/ui/modal";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";

interface Task {
  id: string;
  project_id: string;
  title: string;
  status: string;
  priority: string;
}

interface Project {
  id: string;
  workspace_id: string;
  name: string;
  description: string | null;
  is_archived: boolean;
  created_at: string;
  tasks_count: number;
}

export const ProjectsView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const [projects, setProjects] = useState<Project[]>([]);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");

  const [isCreatingProject, setIsCreatingProject] = useState(false);
  const [savingProject, setSavingProject] = useState(false);
  const [projectError, setProjectError] = useState<string | null>(null);
  const [newProjectName, setNewProjectName] = useState("");
  const [newProjectDesc, setNewProjectDesc] = useState("");

  const [selectedProject, setSelectedProject] = useState<Project | null>(null);
  const [projectTasks, setProjectTasks] = useState<Task[]>([]);
  const [loadingTasks, setLoadingTasks] = useState(false);
  const [newTaskTitle, setNewTaskTitle] = useState("");
  const [savingTask, setSavingTask] = useState(false);
  const [taskError, setTaskError] = useState<string | null>(null);

  const workspaceId = activeWorkspace?.id;

  const fetchProjects = useCallback(async () => {
    if (!workspaceId) return;
    setLoading(true);
    try {
      const res = await AXIOS_INSTANCE.get<{ items: Project[]; total: number }>(
        `/api/v1/workspaces/${workspaceId}/projects`
      );
      setProjects(res.data.items);
    } catch (err) {
      console.error("Erro ao carregar projetos:", err);
    } finally {
      setLoading(false);
    }
  }, [workspaceId]);

  useEffect(() => {
    fetchProjects();
  }, [fetchProjects]);

  const filteredProjects = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return projects;
    return projects.filter(
      (p) =>
        p.name.toLowerCase().includes(q) ||
        (p.description || "").toLowerCase().includes(q)
    );
  }, [projects, search]);

  const handleCreateProject = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !newProjectName.trim()) return;
    setSavingProject(true);
    setProjectError(null);
    try {
      await AXIOS_INSTANCE.post(`/api/v1/workspaces/${workspaceId}/projects`, {
        name: newProjectName.trim(),
        description: newProjectDesc.trim() || null,
      });
      setNewProjectName("");
      setNewProjectDesc("");
      setIsCreatingProject(false);
      await fetchProjects();
    } catch (err: unknown) {
      const apiErr = err as { response?: { data?: { message?: string } }; message?: string };
      setProjectError(
        apiErr.response?.data?.message || "Não foi possível salvar o projeto."
      );
    } finally {
      setSavingProject(false);
    }
  };

  const openTasksModal = async (project: Project) => {
    if (!workspaceId) return;
    setSelectedProject(project);
    setNewTaskTitle("");
    setTaskError(null);
    setLoadingTasks(true);
    try {
      const res = await AXIOS_INSTANCE.get<Task[]>(
        `/api/v1/workspaces/${workspaceId}/projects/${project.id}/tasks`
      );
      setProjectTasks(res.data);
    } catch (err) {
      console.error("Erro ao carregar tarefas:", err);
      setProjectTasks([]);
    } finally {
      setLoadingTasks(false);
    }
  };

  const handleCreateTask = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !selectedProject || !newTaskTitle.trim()) return;
    setSavingTask(true);
    setTaskError(null);
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${workspaceId}/projects/${selectedProject.id}/tasks`,
        {
          title: newTaskTitle.trim(),
          status: "todo",
          priority: "medium",
        }
      );
      setNewTaskTitle("");
      const res = await AXIOS_INSTANCE.get<Task[]>(
        `/api/v1/workspaces/${workspaceId}/projects/${selectedProject.id}/tasks`
      );
      setProjectTasks(res.data);
      await fetchProjects();
    } catch (err: unknown) {
      const apiErr = err as { response?: { data?: { message?: string } }; message?: string };
      setTaskError(apiErr.response?.data?.message || "Não foi possível adicionar a tarefa.");
    } finally {
      setSavingTask(false);
    }
  };

  return (
    <div className="space-y-4">
      <ListingHeader
        title="Projetos & Tarefas"
        subtitle="Gestão de projetos, metas e entregas do workspace."
        primaryActionLabel="Novo Projeto"
        onPrimaryAction={() => {
          setProjectError(null);
          setIsCreatingProject(true);
        }}
        actions={
          <Button
            variant="outline"
            size="sm"
            onClick={fetchProjects}
            disabled={loading}
            className="h-8 text-xs gap-1.5"
          >
            <IconRefresh className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            <span>Atualizar</span>
          </Button>
        }
      />

      <ListingFilters
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Filtrar projetos por nome ou descrição..."
        tableKey="projects-grid"
      />

      <DataTableCard tableKey="projects-grid">
        {loading && projects.length === 0 ? (
          <div className="py-12 text-center text-xs text-muted-foreground">
            Carregando projetos...
          </div>
        ) : filteredProjects.length === 0 ? (
          <EmptyState
            icon={<IconFolders className="h-5 w-5" />}
            title="Nenhum projeto encontrado"
            description="Crie seu primeiro projeto para organizar metas e tarefas do workspace."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border bg-muted/40 text-[11px] uppercase tracking-wider text-muted-foreground">
                <tr>
                  <th className="px-4 py-3 font-semibold">Projeto</th>
                  <th className="px-4 py-3 font-semibold">Descrição</th>
                  <th className="px-4 py-3 font-semibold">Tarefas</th>
                  <th className="px-4 py-3 font-semibold">Criado em</th>
                  <th className="px-4 py-3 text-right font-semibold">Ações</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {filteredProjects.map((proj) => (
                  <tr key={proj.id} className="hover:bg-muted/30 transition-colors">
                    <td className="px-4 py-3 font-semibold text-foreground">
                      {proj.name}
                    </td>
                    <td className="px-4 py-3 text-muted-foreground max-w-md truncate">
                      {proj.description || "—"}
                    </td>
                    <td className="px-4 py-3">
                      <button
                        type="button"
                        onClick={() => openTasksModal(proj)}
                        className="inline-flex items-center gap-1.5 font-mono text-xs text-primary hover:underline"
                      >
                        <IconListCheck size={14} />
                        <span>{proj.tasks_count} tarefa(s)</span>
                      </button>
                    </td>
                    <td className="px-4 py-3 font-mono text-muted-foreground">
                      {new Date(proj.created_at).toLocaleDateString("pt-BR")}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <ActionMenu align="right" title={`Ações do projeto ${proj.name}`}>
                        <ActionMenuItem
                          icon={<IconListCheck size={14} />}
                          label="Gerenciar Tarefas"
                          onClick={() => openTasksModal(proj)}
                        />
                      </ActionMenu>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </DataTableCard>

      {/* Modal: Novo Projeto */}
      <Modal
        open={isCreatingProject}
        onClose={() => {
          setProjectError(null);
          setIsCreatingProject(false);
        }}
        size="md"
        icon={<IconFolders size={18} />}
        title="Novo Projeto"
        subtitle="Projetos respeitam o isolamento multi-tenant do workspace."
        footer={
          <div className="flex w-full items-center justify-end gap-2">
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                setProjectError(null);
                setIsCreatingProject(false);
              }}
            >
              Cancelar
            </Button>
            <Button
              type="submit"
              form="create-project-form"
              size="sm"
              disabled={savingProject || !newProjectName.trim()}
            >
              {savingProject ? "Salvando..." : "Salvar"}
            </Button>
          </div>
        }
      >
        <form id="create-project-form" onSubmit={handleCreateProject} className="space-y-3.5">
          {projectError ? (
            <div className="rounded-md border border-destructive/20 bg-destructive/10 p-2 text-xs text-destructive">
              {projectError}
            </div>
          ) : null}
          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">
              Nome do Projeto *
            </label>
            <ClearableInput
              placeholder="Ex: Expansão Comercial 2026"
              value={newProjectName}
              onChange={(e) => setNewProjectName(e.target.value)}
              onClear={() => setNewProjectName("")}
              required
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">
              Descrição (Opcional)
            </label>
            <ClearableInput
              placeholder="Ex: Metas, cronograma e entregáveis principais"
              value={newProjectDesc}
              onChange={(e) => setNewProjectDesc(e.target.value)}
              onClear={() => setNewProjectDesc("")}
            />
          </div>
        </form>
      </Modal>

      {/* Modal: Tarefas do Projeto */}
      <Modal
        open={Boolean(selectedProject)}
        onClose={() => {
          setTaskError(null);
          setSelectedProject(null);
        }}
        size="md"
        icon={<IconListCheck size={18} />}
        title={selectedProject ? `Tarefas — ${selectedProject.name}` : "Tarefas"}
        subtitle="Adicione e acompanhe tarefas vinculadas a este projeto."
        footer={
          <div className="flex w-full items-center justify-end">
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                setTaskError(null);
                setSelectedProject(null);
              }}
            >
              Fechar
            </Button>
          </div>
        }
      >
        <div className="space-y-4">
          {taskError ? (
            <div className="rounded-md border border-destructive/20 bg-destructive/10 p-2 text-xs text-destructive">
              {taskError}
            </div>
          ) : null}
          <form onSubmit={handleCreateTask} className="flex items-center gap-2">
            <div className="flex-1">
              <ClearableInput
                aria-label="Título da nova tarefa"
                placeholder="Título da nova tarefa..."
                value={newTaskTitle}
                onChange={(e) => setNewTaskTitle(e.target.value)}
                onClear={() => setNewTaskTitle("")}
              />
            </div>
            <Button
              type="submit"
              size="sm"
              disabled={savingTask || !newTaskTitle.trim()}
              className="shrink-0"
            >
              <IconPlus size={14} className="mr-1" />
              Adicionar
            </Button>
          </form>

          {loadingTasks ? (
            <div className="py-6 text-center text-xs text-muted-foreground">
              Carregando tarefas...
            </div>
          ) : projectTasks.length === 0 ? (
            <div className="rounded-lg border border-dashed border-border bg-muted/10 p-6 text-center text-xs text-muted-foreground">
              Nenhuma tarefa cadastrada neste projeto ainda.
            </div>
          ) : (
            <div className="rounded-lg border border-border bg-card divide-y divide-border">
              {projectTasks.map((task) => (
                <div
                  key={task.id}
                  className="flex items-center justify-between gap-2 px-3 py-2 text-xs"
                >
                  <span className="text-foreground truncate">{task.title}</span>
                  <span className="font-mono text-[10px] uppercase text-muted-foreground shrink-0">
                    {task.status}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </Modal>
    </div>
  );
};
