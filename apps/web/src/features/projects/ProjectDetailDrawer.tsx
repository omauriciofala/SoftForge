import React, { useEffect, useState } from "react";
import {
  IconBrandGit,
  IconCheck,
  IconCodeAsterisk,
  IconCopy,
  IconExternalLink,
  IconFolderCode,
  IconFolders,
  IconListCheck,
  IconNotes,
  IconRobot,
  IconShieldLock,
  IconSparkles,
  IconTerminal2,
  IconX,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { useRouter } from "@/core/router";
import { EntityAttachments } from "@/features/storage/EntityAttachments";
import {
  extractApiErrorMessage,
  launchProjectAgentSession,
  listProjectDevTasks,
  type ProjectAgentProfile,
  type ProjectItem,
  type ProjectLinkedDevTask,
} from "./projectsApi";

const KIND_LABELS: Record<string, string> = {
  product: "Produto",
  project: "Projeto",
  infra: "Infra",
  library: "Biblioteca",
};

const STATUS_STYLE: Record<string, { label: string; dotClass: string; textClass: string }> = {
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

const STAGE_CHIPS: Array<{ key: string; label: string }> = [
  { key: "new", label: "1. Aberta" },
  { key: "interview", label: "2. Entrevista" },
  { key: "planned", label: "3. Plano" },
  { key: "in_progress", label: "4. Em Execução" },
  { key: "review", label: "5. Homologação" },
  { key: "completed", label: "6. Concluída" },
];

const AGENT_BUTTONS: Array<{
  id: ProjectAgentProfile;
  label: string;
  icon: React.ReactNode;
}> = [
  { id: "agy", label: "Gemini", icon: <IconSparkles size={13} /> },
  { id: "claude", label: "Claude", icon: <IconCodeAsterisk size={13} /> },
  { id: "codex", label: "Codex", icon: <IconTerminal2 size={13} /> },
  { id: "opencode", label: "OpenCode", icon: <IconFolderCode size={13} /> },
  { id: "hermes", label: "Hermes", icon: <IconRobot size={13} /> },
  { id: "host_bash", label: "Console Bash", icon: <IconTerminal2 size={13} /> },
];

interface ProjectDetailDrawerProps {
  project: ProjectItem | null;
  workspaceId: string;
  onClose: () => void;
  onEdit: (project: ProjectItem) => void;
}

export const ProjectDetailDrawer: React.FC<ProjectDetailDrawerProps> = ({
  project,
  workspaceId,
  onClose,
  onEdit,
}) => {
  const { navigate } = useRouter();
  const [recentTasks, setRecentTasks] = useState<ProjectLinkedDevTask[]>([]);
  const [loadingTasks, setLoadingTasks] = useState(false);
  const [launchingProfile, setLaunchingProfile] = useState<ProjectAgentProfile | null>(null);
  const [launchError, setLaunchError] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  useEffect(() => {
    if (!project || !workspaceId) {
      setRecentTasks([]);
      return;
    }
    let cancelled = false;
    setLoadingTasks(true);
    setLaunchError(null);
    void (async () => {
      try {
        const res = await listProjectDevTasks(workspaceId, project.id);
        if (!cancelled) {
          setRecentTasks(res.items);
        }
      } catch {
        if (!cancelled) {
          setRecentTasks([]);
        }
      } finally {
        if (!cancelled) {
          setLoadingTasks(false);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [project?.id, workspaceId]);

  useEffect(() => {
    if (!project) return;
    const handleEsc = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", handleEsc);
    return () => window.removeEventListener("keydown", handleEsc);
  }, [project, onClose]);

  if (!project) return null;

  const statusMeta = STATUS_STYLE[project.status] || STATUS_STYLE.active;
  const hasDevPath = Boolean(project.dev_path && project.dev_path.trim());

  const handleCopy = (key: string, text: string) => {
    void navigator.clipboard?.writeText(text);
    setCopiedKey(key);
    window.setTimeout(() => setCopiedKey(null), 1800);
  };

  const handleLaunchAgent = async (profile: ProjectAgentProfile) => {
    if (!project.dev_path) return;
    setLaunchingProfile(profile);
    setLaunchError(null);
    try {
      const { route } = await launchProjectAgentSession(workspaceId, profile, project.dev_path);
      onClose();
      navigate(route);
    } catch (err: unknown) {
      setLaunchError(
        extractApiErrorMessage(err, "Não foi possível iniciar a sessão PTY no diretório DEV.")
      );
    } finally {
      setLaunchingProfile(null);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`Detalhes do projeto ${project.name}`}
      className="fixed inset-0 m-0 z-50 flex justify-end"
    >
      <div
        className="fixed inset-0 m-0 bg-black/50 backdrop-blur-xs transition-opacity animate-in fade-in-0 duration-150"
        onClick={onClose}
      />

      <aside className="relative z-10 w-full max-w-2xl h-full bg-card text-card-foreground border-l border-border shadow-2xl flex flex-col animate-in slide-in-from-right duration-200">
        {/* Header */}
        <div className="p-4 border-b border-border bg-muted/20 shrink-0 space-y-2">
          <div className="flex items-start justify-between gap-3">
            <div className="space-y-1 min-w-0">
              <div className="flex items-center gap-2 flex-wrap text-xs">
                <IconFolders size={16} className="text-primary shrink-0" />
                <span className="font-mono text-xs font-semibold text-primary">
                  /{project.slug}
                </span>
                <span className="text-muted-foreground">•</span>
                <span className="text-muted-foreground font-medium">
                  {KIND_LABELS[project.kind] || project.kind}
                </span>
                <span className="text-muted-foreground">•</span>
                <span className="inline-flex items-center gap-1.5">
                  <span className={`h-2 w-2 rounded-full shrink-0 ${statusMeta.dotClass}`} />
                  <span className={statusMeta.textClass}>{statusMeta.label}</span>
                </span>
              </div>
              <h2 className="text-base font-bold text-foreground break-words">{project.name}</h2>
            </div>

            <div className="flex items-center gap-1.5 shrink-0">
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => onEdit(project)}
                className="h-7 text-xs"
              >
                Editar
              </Button>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                onClick={onClose}
                aria-label="Fechar detalhes"
                className="h-7 w-7 p-0"
              >
                <IconX size={15} />
              </Button>
            </div>
          </div>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-5 space-y-5 text-xs">
          {/* Bloco 1: Contexto & Caminhos */}
          <section className="space-y-2.5">
            <div className="font-semibold text-muted-foreground uppercase tracking-wider text-[11px]">
              Contexto & Caminhos
            </div>

            {project.description && (
              <p className="rounded-md border border-border bg-muted/20 p-3 text-foreground leading-relaxed whitespace-pre-wrap">
                {project.description}
              </p>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <div className="rounded-md border border-border bg-background/60 p-2.5 space-y-0.5">
                <div className="text-[10px] uppercase text-muted-foreground">Domínio Canônico</div>
                <div className="font-mono text-foreground break-all">
                  {project.domain || "Não informado"}
                </div>
              </div>
              <div className="rounded-md border border-border bg-background/60 p-2.5 space-y-0.5">
                <div className="text-[10px] uppercase text-muted-foreground">Stack</div>
                <div className="text-foreground break-words">
                  {project.stack || "Não informada"}
                </div>
              </div>
            </div>

            <div className="space-y-2">
              <div className="flex items-center justify-between gap-2 rounded-md border border-border bg-background/60 p-2.5">
                <div className="min-w-0">
                  <div className="text-[10px] uppercase text-muted-foreground">
                    Diretório DEV (Atuação PTY)
                  </div>
                  <div className="font-mono text-foreground break-all">
                    {project.dev_path || "Não configurado"}
                  </div>
                </div>
                {project.dev_path && (
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    onClick={() => handleCopy("dev_path", project.dev_path!)}
                    className="h-7 w-7 p-0 shrink-0"
                    title="Copiar diretório DEV"
                    aria-label="Copiar diretório DEV"
                  >
                    {copiedKey === "dev_path" ? (
                      <IconCheck size={14} className="text-emerald-500" />
                    ) : (
                      <IconCopy size={14} />
                    )}
                  </Button>
                )}
              </div>

              {project.execution_host && (
                <div className="rounded-md border border-border bg-background/60 p-2.5">
                  <div className="text-[10px] uppercase text-muted-foreground">Servidor de execução</div>
                  <div className="font-mono text-foreground break-all">{project.execution_host}</div>
                </div>
              )}

              {project.prod_path && (
                <div className="flex items-center justify-between gap-2 rounded-md border border-amber-500/30 bg-amber-500/5 p-2.5">
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5 text-[10px] uppercase text-amber-700 dark:text-amber-400 font-semibold">
                      <IconShieldLock size={12} />
                      <span>Diretório PROD (Somente leitura — agentes atuam apenas em DEV)</span>
                    </div>
                    <div className="font-mono text-foreground break-all">{project.prod_path}</div>
                  </div>
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    onClick={() => handleCopy("prod_path", project.prod_path!)}
                    className="h-7 w-7 p-0 shrink-0"
                    title="Copiar diretório PROD"
                    aria-label="Copiar diretório PROD"
                  >
                    {copiedKey === "prod_path" ? (
                      <IconCheck size={14} className="text-emerald-500" />
                    ) : (
                      <IconCopy size={14} />
                    )}
                  </Button>
                </div>
              )}

              {project.git_repo_url && (
                <div className="flex items-center justify-between gap-2 rounded-md border border-border bg-background/60 p-2.5">
                  <div className="flex items-center gap-2 min-w-0">
                    <IconBrandGit size={14} className="text-primary shrink-0" />
                    <span className="font-mono truncate">{project.git_repo_url}</span>
                  </div>
                  <a
                    href={project.git_repo_url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 text-primary hover:underline shrink-0"
                  >
                    <span>Abrir Git</span>
                    <IconExternalLink size={12} />
                  </a>
                </div>
              )}

              {project.obsidian_path && (
                <div className="flex items-center justify-between gap-2 rounded-md border border-border bg-background/60 p-2.5">
                  <div className="flex items-center gap-2 min-w-0">
                    <IconNotes size={14} className="text-primary shrink-0" />
                    <span className="truncate">{project.obsidian_path}</span>
                  </div>
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    onClick={() => handleCopy("obsidian_path", project.obsidian_path!)}
                    className="h-7 w-7 p-0 shrink-0"
                    title="Copiar caminho Obsidian"
                    aria-label="Copiar caminho Obsidian"
                  >
                    {copiedKey === "obsidian_path" ? (
                      <IconCheck size={14} className="text-emerald-500" />
                    ) : (
                      <IconCopy size={14} />
                    )}
                  </Button>
                </div>
              )}
            </div>
          </section>

          {/* Bloco 2: Abrir Agente PTY */}
          <section className="space-y-2.5 pt-3 border-t border-border">
            <div className="font-semibold text-muted-foreground uppercase tracking-wider text-[11px]">
              Abrir Agente PTY no Diretório DEV
            </div>

            {launchError && (
              <div
                role="alert"
                className="rounded-md border border-destructive/20 bg-destructive/10 p-2.5 text-destructive"
              >
                {launchError}
              </div>
            )}

            {!hasDevPath && (
              <div className="rounded-md border border-dashed border-border bg-muted/20 p-3 text-muted-foreground">
                Configure o <strong>Diretório DEV</strong> do projeto para iniciar sessões PTY de
                agentes diretamente na árvore de desenvolvimento.
              </div>
            )}

            <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
              {AGENT_BUTTONS.map((agent) => (
                <Button
                  key={agent.id}
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={!hasDevPath || launchingProfile !== null}
                  onClick={() => void handleLaunchAgent(agent.id)}
                  className="h-8 justify-start gap-1.5 text-xs"
                >
                  {agent.icon}
                  <span>
                    {launchingProfile === agent.id ? "Abrindo..." : `Abrir ${agent.label}`}
                  </span>
                </Button>
              ))}
            </div>
          </section>

          {/* Bloco 3: Tarefas Agênticas (dev_tasks) */}
          <section className="space-y-2.5 pt-3 border-t border-border">
            <div className="flex items-center justify-between gap-2">
              <div className="font-semibold text-muted-foreground uppercase tracking-wider text-[11px] flex items-center gap-1.5">
                <IconListCheck size={14} className="text-primary" />
                <span>
                  Tarefas Agênticas ({project.dev_tasks_open_count} abertas /{" "}
                  {project.dev_tasks_count} total)
                </span>
              </div>
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => {
                  onClose();
                  navigate(
                    `/ia/tarefas/todas?project=${encodeURIComponent(project.slug || project.id)}`
                  );
                }}
                className="h-7 text-xs gap-1"
              >
                <span>Ver todas em Tarefas</span>
              </Button>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-6 gap-1.5">
              {STAGE_CHIPS.map((stage) => {
                const count =
                  stage.key === "new"
                    ? (project.dev_tasks_by_stage?.new || 0) +
                      (project.dev_tasks_by_stage?.draft || 0)
                    : project.dev_tasks_by_stage?.[stage.key] || 0;
                return (
                  <div
                    key={stage.key}
                    className="rounded-md border border-border bg-muted/20 px-2.5 py-1.5"
                  >
                    <div className="text-[10px] text-muted-foreground truncate">{stage.label}</div>
                    <div className="font-mono text-sm font-bold text-foreground">{count}</div>
                  </div>
                );
              })}
            </div>

            {loadingTasks ? (
              <div className="py-3 text-center text-muted-foreground">
                Carregando tarefas agênticas...
              </div>
            ) : recentTasks.length === 0 ? (
              <div className="rounded-md border border-dashed border-border bg-muted/10 p-3 text-center text-muted-foreground">
                Nenhuma tarefa agêntica vinculada a este projeto ainda.
              </div>
            ) : (
              <div className="rounded-md border border-border divide-y divide-border">
                {recentTasks.slice(0, 5).map((task) => (
                  <div
                    key={task.id}
                    className="flex items-center justify-between gap-2 px-3 py-2 text-xs"
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      <span className="font-mono font-bold text-primary shrink-0">
                        {task.code || task.formatted_number}
                      </span>
                      <span className="text-foreground truncate">{task.title}</span>
                    </div>
                    <span className="font-mono text-[10px] uppercase text-muted-foreground shrink-0">
                      {task.status}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* Bloco 4: Anexos (/arq) */}
          <section className="pt-3 border-t border-border">
            <EntityAttachments
              entityType="projects"
              entityId={project.id}
              entityLabel={project.name}
              contextGroup="entity"
              targetRoute="/ia/projetos"
              title="Anexos"
              compact={true}
            />
          </section>
        </div>

        {/* Footer */}
        <div className="p-3.5 border-t border-border bg-muted/20 flex items-center justify-between shrink-0">
          <span className="text-[11px] text-muted-foreground font-mono">ESC para fechar</span>
          <Button type="button" variant="outline" size="sm" onClick={onClose} className="h-7 text-xs">
            Fechar
          </Button>
        </div>
      </aside>
    </div>
  );
};
