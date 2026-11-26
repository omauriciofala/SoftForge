import React, { useCallback, useEffect, useState } from "react";
import {
  IconArchive,
  IconArchiveOff,
  IconEdit,
  IconEye,
  IconFolders,
  IconListCheck,
  IconRefresh,
  IconSparkles,
  IconTrash,
  IconX,
} from "@tabler/icons-react";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { ListingFilters } from "@/components/ui/listing-filters";
import { ListingHeader } from "@/components/ui/listing-header";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import { useRouter } from "@/core/router";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { ProjectDetailDrawer } from "./ProjectDetailDrawer";
import {
  PROJECT_KIND_OPTIONS,
  PROJECT_STATUS_OPTIONS,
  ProjectFormModal,
} from "./ProjectFormModal";
import {
  deleteProject,
  extractApiErrorMessage,
  launchProjectAgentSession,
  listProjects,
  type ProjectItem,
  updateProject,
} from "./projectsApi";

export { FEATURE_META } from "./meta";

const KIND_LABELS: Record<string, string> = {
  product: "Produto",
  project: "Projeto",
  infra: "Infra",
  library: "Biblioteca",
};

const STATUS_META: Record<string, { label: string; dotClass: string; textClass: string }> = {
  active: {
    label: "Ativo",
    dotClass: "bg-emerald-500",
    textClass: "text-emerald-600 dark:text-emerald-400 font-semibold",
  },
  paused: {
    label: "Pausado",
    dotClass: "bg-amber-500",
    textClass: "text-amber-600 dark:text-amber-400 font-semibold",
  },
  maintenance: {
    label: "Manutenção",
    dotClass: "bg-sky-500",
    textClass: "text-sky-600 dark:text-sky-400 font-semibold",
  },
  archived: {
    label: "Arquivado",
    dotClass: "bg-zinc-400",
    textClass: "text-muted-foreground",
  },
};

const KIND_FILTER_OPTIONS: SearchableOption[] = [
  { value: "", label: "Todos os tipos" },
  ...PROJECT_KIND_OPTIONS,
];

const STATUS_FILTER_OPTIONS: SearchableOption[] = [
  { value: "", label: "Todos os status" },
  ...PROJECT_STATUS_OPTIONS,
];

export const ProjectsView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const { navigate } = useRouter();
  const workspaceId = activeWorkspace?.id;

  const [projects, setProjects] = useState<ProjectItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const [kindFilter, setKindFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [includeArchived, setIncludeArchived] = useState(false);
  const [page, setPage] = useState(1);
  const pageSize = 20;

  const [formModalOpen, setFormModalOpen] = useState(false);
  const [editingProject, setEditingProject] = useState<ProjectItem | null>(null);
  const [selectedProject, setSelectedProject] = useState<ProjectItem | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<ProjectItem | null>(null);
  const [deleting, setDeleting] = useState(false);

  const fetchProjects = useCallback(async () => {
    if (!workspaceId) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await listProjects(workspaceId, {
        search,
        kind: kindFilter,
        status: statusFilter,
        includeArchived,
        limit: 100,
      });
      setProjects(res.items);
      setSelectedProject((prev) =>
        prev ? res.items.find((item) => item.id === prev.id) || null : null
      );
    } catch (err: unknown) {
      setErrorMsg(extractApiErrorMessage(err, "Erro ao carregar projetos."));
    } finally {
      setLoading(false);
    }
  }, [workspaceId, search, kindFilter, statusFilter, includeArchived]);

  useEffect(() => {
    void fetchProjects();
  }, [fetchProjects]);

  useEffect(() => {
    setPage(1);
  }, [search, kindFilter, statusFilter, includeArchived]);

  const paginatedProjects = projects.slice((page - 1) * pageSize, page * pageSize);

  const handleOpenNew = () => {
    setEditingProject(null);
    setFormModalOpen(true);
  };

  const handleOpenEdit = (proj: ProjectItem) => {
    setEditingProject(proj);
    setFormModalOpen(true);
  };

  const handleSaved = (saved: ProjectItem) => {
    setFormModalOpen(false);
    setEditingProject(null);
    setSelectedProject((prev) => (prev?.id === saved.id ? saved : prev));
    void fetchProjects();
  };

  const handleToggleArchive = async (proj: ProjectItem) => {
    if (!workspaceId) return;
    const nextArchived = proj.status !== "archived";
    try {
      await updateProject(workspaceId, proj.id, {
        status: nextArchived ? "archived" : "active",
        is_archived: nextArchived,
      });
      await fetchProjects();
    } catch (err: unknown) {
      setErrorMsg(extractApiErrorMessage(err, "Não foi possível atualizar o status do projeto."));
    }
  };

  const handleQuickOpenGemini = async (proj: ProjectItem) => {
    if (!workspaceId || !proj.dev_path) {
      setSelectedProject(proj);
      return;
    }
    try {
      const { route } = await launchProjectAgentSession(workspaceId, "agy", proj.dev_path);
      navigate(route);
    } catch (err: unknown) {
      setErrorMsg(
        extractApiErrorMessage(err, "Não foi possível abrir sessão Gemini no diretório DEV.")
      );
    }
  };

  const handleConfirmDelete = async () => {
    if (!workspaceId || !deleteTarget) return;
    setDeleting(true);
    try {
      await deleteProject(workspaceId, deleteTarget.id);
      if (selectedProject?.id === deleteTarget.id) {
        setSelectedProject(null);
      }
      setDeleteTarget(null);
      await fetchProjects();
    } catch (err: unknown) {
      setErrorMsg(extractApiErrorMessage(err, "Não foi possível excluir o projeto."));
    } finally {
      setDeleting(false);
    }
  };

  const hasActiveFilters = Boolean(
    search.trim() || kindFilter || statusFilter || includeArchived
  );

  const resetFilters = () => {
    setSearch("");
    setKindFilter("");
    setStatusFilter("");
    setIncludeArchived(false);
  };

  return (
    <div className="space-y-4">
      <ListingHeader
        title="Projetos"
        subtitle="Hub de contexto de produto, código, ambientes DEV e tarefas."
        primaryActionLabel="Novo Projeto"
        onPrimaryAction={handleOpenNew}
        actions={
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => void fetchProjects()}
            disabled={loading}
            className="h-8 text-xs gap-1.5"
          >
            <IconRefresh className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            <span>Atualizar</span>
          </Button>
        }
      />

      {errorMsg && (
        <div
          role="alert"
          className="rounded-md border border-destructive/30 bg-destructive/10 p-3 text-xs text-destructive"
        >
          {errorMsg}
        </div>
      )}

      <ListingFilters
        searchValue={search}
        onSearchChange={setSearch}
        searchPlaceholder="Buscar por nome, slug, domínio ou stack..."
        tableKey="projects-hub-grid"
        rightSlot={
          <div className="flex items-center gap-2 flex-wrap sm:flex-nowrap">
            <div className="w-40">
              <SearchableSelect
                options={KIND_FILTER_OPTIONS}
                value={kindFilter}
                onChange={setKindFilter}
                placeholder="Tipo"
                searchPlaceholder="Filtrar tipo..."
              />
            </div>
            <div className="w-40">
              <SearchableSelect
                options={STATUS_FILTER_OPTIONS}
                value={statusFilter}
                onChange={setStatusFilter}
                placeholder="Status"
                searchPlaceholder="Filtrar status..."
              />
            </div>
            <div className="pl-1">
              <Switch
                size="sm"
                checked={includeArchived}
                onCheckedChange={setIncludeArchived}
                label="Arquivados"
              />
            </div>
            {hasActiveFilters && (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={resetFilters}
                className="h-8 px-2 text-xs text-muted-foreground hover:text-foreground gap-1 shrink-0"
              >
                <IconX size={13} />
                <span>Limpar</span>
              </Button>
            )}
          </div>
        }
      />

      <DataTableCard
        tableKey="projects-hub-grid"
        pagination={{
          page,
          pageSize,
          totalItems: projects.length,
          onPageChange: setPage,
        }}
      >
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs border-collapse">
            <thead className="border-b border-border bg-muted/40 text-[11px] uppercase tracking-wider text-muted-foreground">
              <tr>
                <th className="w-12 px-3 py-2.5 text-center font-semibold">Ações</th>
                <th className="px-4 py-2.5 font-semibold">Projeto</th>
                <th className="w-28 px-3 py-2.5 font-semibold">Tipo</th>
                <th className="px-3 py-2.5 font-semibold">Domínio & Stack</th>
                <th className="px-3 py-2.5 font-semibold">Diretório DEV</th>
                <th className="w-36 px-3 py-2.5 font-semibold">Tarefas</th>
                <th className="w-32 px-3 py-2.5 font-semibold">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/60">
              {paginatedProjects.map((proj, idx) => {
                const statusInfo = STATUS_META[proj.status] || STATUS_META.active;
                const isSelected = selectedProject?.id === proj.id;
                return (
                  <tr
                    key={proj.id}
                    onClick={() => setSelectedProject(proj)}
                    className={`cursor-pointer transition-colors ${
                      isSelected
                        ? "bg-amber-50/90 dark:bg-amber-950/30 row-active"
                        : idx % 2 === 1
                          ? "bg-muted/20 hover:bg-muted/40"
                          : "bg-card hover:bg-muted/40"
                    }`}
                  >
                    <td
                      className="w-12 px-3 py-2.5 text-center"
                      onClick={(e) => e.stopPropagation()}
                    >
                      <ActionMenu align="left" title={`Ações do projeto ${proj.name}`}>
                        <ActionMenuItem
                          icon={<IconEye size={14} />}
                          label="Detalhes"
                          onClick={() => setSelectedProject(proj)}
                        />
                        <ActionMenuItem
                          icon={<IconEdit size={14} />}
                          label="Editar"
                          onClick={() => handleOpenEdit(proj)}
                        />
                        {proj.dev_path && (
                          <ActionMenuItem
                            icon={<IconSparkles size={14} />}
                            label="Abrir Agente PTY"
                            onClick={() => void handleQuickOpenGemini(proj)}
                          />
                        )}
                        <ActionMenuItem
                          icon={<IconListCheck size={14} />}
                          label="Ver Tarefas"
                          onClick={() =>
                            navigate(
                              `/ia/tarefas/todas?project=${encodeURIComponent(proj.slug || proj.id)}`
                            )
                          }
                        />
                        <ActionMenuSeparator />
                        <ActionMenuItem
                          icon={
                            proj.status === "archived" ? (
                              <IconArchiveOff size={14} />
                            ) : (
                              <IconArchive size={14} />
                            )
                          }
                          label={proj.status === "archived" ? "Reativar" : "Arquivar"}
                          onClick={() => void handleToggleArchive(proj)}
                        />
                        <ActionMenuItem
                          icon={<IconTrash size={14} />}
                          label="Excluir"
                          variant="danger"
                          onClick={() => setDeleteTarget(proj)}
                        />
                      </ActionMenu>
                    </td>

                    <td className="px-4 py-2.5 min-w-[200px]">
                      <div className="font-semibold text-foreground">{proj.name}</div>
                      <div className="font-mono text-[11px] text-muted-foreground">/{proj.slug}</div>
                    </td>

                    <td className="px-3 py-2.5 font-mono text-[11px] text-foreground whitespace-nowrap">
                      {KIND_LABELS[proj.kind] || proj.kind}
                    </td>

                    <td className="px-3 py-2.5 min-w-[200px]">
                      <div className="font-mono text-[11px] text-foreground truncate">
                        {proj.domain || "—"}
                      </div>
                      {proj.stack && (
                        <div className="text-[11px] text-muted-foreground truncate">
                          {proj.stack}
                        </div>
                      )}
                    </td>

                    <td className="px-3 py-2.5 font-mono text-[11px] text-muted-foreground max-w-[260px] truncate">
                      {proj.dev_path || "—"}
                    </td>

                    <td className="px-3 py-2.5 whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                      <button
                        type="button"
                        onClick={() =>
                          navigate(
                            `/ia/tarefas/todas?project=${encodeURIComponent(proj.slug || proj.id)}`
                          )
                        }
                        className="inline-flex items-center gap-1.5 font-mono text-xs text-primary hover:underline"
                      >
                        <IconListCheck size={14} />
                        <span>
                          {proj.dev_tasks_open_count} abertas / {proj.dev_tasks_count}
                        </span>
                      </button>
                    </td>

                    <td className="px-3 py-2.5 whitespace-nowrap">
                      <span className="inline-flex items-center gap-1.5">
                        <span className={`h-2 w-2 rounded-full shrink-0 ${statusInfo.dotClass}`} />
                        <span className={`text-[11px] ${statusInfo.textClass}`}>
                          {statusInfo.label}
                        </span>
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        {!loading && projects.length === 0 && (
          <EmptyState
            icon={<IconFolders className="h-5 w-5" />}
            title="Nenhum projeto cadastrado"
            description="Cadastre produtos, sistemas ou bibliotecas para vincular diretórios DEV, agentes PTY e DevTasks."
            actionLabel={
              search || kindFilter || statusFilter || includeArchived
                ? "Limpar filtros"
                : "Novo Projeto"
            }
            onAction={
              search || kindFilter || statusFilter || includeArchived ? resetFilters : handleOpenNew
            }
          />
        )}
      </DataTableCard>

      {workspaceId && (
        <ProjectFormModal
          open={formModalOpen}
          workspaceId={workspaceId}
          project={editingProject}
          onClose={() => {
            setFormModalOpen(false);
            setEditingProject(null);
          }}
          onSaved={handleSaved}
        />
      )}

      {workspaceId && (
        <ProjectDetailDrawer
          project={selectedProject}
          workspaceId={workspaceId}
          onClose={() => setSelectedProject(null)}
          onEdit={(proj) => handleOpenEdit(proj)}
        />
      )}

      <Modal
        open={Boolean(deleteTarget)}
        onClose={() => setDeleteTarget(null)}
        size="sm"
        icon={<IconTrash size={18} className="text-destructive" />}
        title="Excluir Projeto"
        subtitle="Esta ação remove apenas o cadastro do projeto."
        footer={
          <div className="flex w-full items-center justify-end gap-2">
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => setDeleteTarget(null)}
              disabled={deleting}
            >
              Cancelar
            </Button>
            <Button
              type="button"
              variant="destructive"
              size="sm"
              onClick={() => void handleConfirmDelete()}
              disabled={deleting}
            >
              {deleting ? "Excluindo..." : "Confirmar Exclusão"}
            </Button>
          </div>
        }
      >
        <p className="text-xs text-muted-foreground leading-relaxed">
          Deseja excluir o projeto{" "}
          <strong className="text-foreground">{deleteTarget?.name}</strong>? As{" "}
          <strong>DevTasks</strong> vinculadas serão preservadas integralmente (apenas o vínculo{" "}
          <code className="font-mono">project_id</code> será removido).
        </p>
      </Modal>
    </div>
  );
};
export default ProjectsView;
