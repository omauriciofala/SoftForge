import React, { useEffect, useMemo, useState } from "react";
import {
  IconAlertTriangle,
  IconFolderCode,
  IconPlayerPlay,
  IconRobot,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import type { DevTask } from "./DevTasksView";
import { resolveExecutionHost } from "./remoteExecution";
import { estimatePromptTokens, resolveCurrentDomainTarget } from "./promptEditorUtils";

export type AgentExecutorProfile = "agy" | "claude" | "codex" | "opencode" | "hermes";

export interface DevTaskExecuteResponse {
  task: DevTask;
  session_id: string | null;
  agent_profile: AgentExecutorProfile;
  agent_route: string | null;
  cwd: string | null;
  prompt_preview: string;
  execution_host?: string | null;
}

interface CatalogCwdOption {
  path: string;
  label: string;
}

interface CatalogProfileAvailability {
  id: string;
  available?: boolean;
  unavailable_reason?: string | null;
}

const REMOTE_TIMEOUT_OPTIONS = [
  { value: 30, label: "30 minutos" },
  { value: 60, label: "1 hora" },
  { value: 120, label: "2 horas" },
  { value: 240, label: "4 horas" },
];
const DEFAULT_REMOTE_TIMEOUT = 120;

const AGENT_OPTIONS: {
  id: AgentExecutorProfile;
  label: string;
  hint: string;
}[] = [
  { id: "agy", label: "Gemini (Agy)", hint: "CLI /ia/agy" },
  { id: "claude", label: "Claude", hint: "Claude Code CLI" },
  { id: "codex", label: "Codex", hint: "OpenAI Codex CLI" },
  { id: "opencode", label: "OpenCode", hint: "OpenCode CLI" },
  { id: "hermes", label: "Hermes", hint: "Hermes TUI" },
];

export function resolveDefaultAgentProfile(assignedAgent?: string | null): AgentExecutorProfile {
  const norm = (assignedAgent || "").trim().toLowerCase();
  if (norm === "claude") return "claude";
  if (norm === "codex") return "codex";
  if (norm === "opencode") return "opencode";
  if (norm === "hermes") return "hermes";
  return "agy";
}

export function normalizeDomainTarget(domainTarget?: string | null): string {
  const clean = (domainTarget || resolveCurrentDomainTarget())
    .trim()
    .replace(/^\/+|\/+$/g, "")
    .replace(/^dev2?[-.]/, "");
  return clean || resolveCurrentDomainTarget();
}

export function isDevWorkspaceCwd(path: string): boolean {
  return /^\/var\/www\/dev2?[-.][^/]+$/.test(path.trim());
}

export function isSafeProjectDevPath(path?: string | null): boolean {
  const trimmed = (path || "").trim();
  if (!trimmed || !trimmed.startsWith("/") || trimmed.includes("..")) return false;
  if (trimmed.startsWith("/var/www/")) {
    return isDevWorkspaceCwd(trimmed);
  }
  return true;
}

/** Captação de vitrines do Carroz: só usa ferramentas MCP e não precisa de pasta de código. */
const OPERATIONAL_ACTOR = "carroz:external_sources";

export function resolvePreferredDevCwd(task?: DevTask | null): string {
  if (isSafeProjectDevPath(task?.project_dev_path)) {
    return task!.project_dev_path!.trim();
  }
  return "";
}

function normalizeTaskStatus(status: string): string {
  if (status === "nova") return "new";
  if (status === "rascunho") return "draft";
  if (status === "todo") return "planned";
  if (status === "homologation") return "review";
  return status;
}

interface ExecuteTaskModalProps {
  open: boolean;
  workspaceId: string;
  task: DevTask | null;
  allTasks: DevTask[];
  onClose: () => void;
  onExecuted: (result: DevTaskExecuteResponse, autoOpen: boolean) => void;
}

export const ExecuteTaskModal: React.FC<ExecuteTaskModalProps> = ({
  open,
  workspaceId,
  task,
  allTasks,
  onClose,
  onExecuted,
}) => {
  const preferredCwd = useMemo(() => resolvePreferredDevCwd(task), [task]);
  const isOperational = task?.created_by_actor === OPERATIONAL_ACTOR;
  const remoteHost = isOperational ? "" : resolveExecutionHost(task);

  const [agentProfile, setAgentProfile] = useState<AgentExecutorProfile>("agy");
  const [cwd, setCwd] = useState<string>(preferredCwd);
  const [catalogCwds, setCatalogCwds] = useState<CatalogCwdOption[]>([]);
  const [profileAvailability, setProfileAvailability] = useState<
    Record<string, { available: boolean; unavailable_reason?: string | null }>
  >({});
  const [extraInstruction, setExtraInstruction] = useState<string>("");
  const [resumeConversation, setResumeConversation] = useState<boolean>(true);
  const [autoOpen, setAutoOpen] = useState<boolean>(true);
  const [timeoutMinutes, setTimeoutMinutes] = useState<number>(DEFAULT_REMOTE_TIMEOUT);
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const savedConversationId = (task?.agent_conversation_id || "").trim();
  const savedAgentProfile = task?.agent_profile
    ? resolveDefaultAgentProfile(task.agent_profile)
    : resolveDefaultAgentProfile(task?.assigned_agent);
  const canResumeConversation = Boolean(savedConversationId && savedAgentProfile === agentProfile);

  useEffect(() => {
    if (!open || !task) return;
    setAgentProfile(resolveDefaultAgentProfile(task.agent_profile || task.assigned_agent));
    setCwd(resolvePreferredDevCwd(task));
    setExtraInstruction("");
    setResumeConversation(Boolean(task.agent_conversation_id));
    setAutoOpen(true);
    setTimeoutMinutes(DEFAULT_REMOTE_TIMEOUT);
    setErrorMsg(null);
  }, [open, task]);

  useEffect(() => {
    if (!open || !workspaceId || remoteHost) return;
    let cancelled = false;
    void (async () => {
      try {
        const res = await AXIOS_INSTANCE.get<{
          allowed_cwds?: CatalogCwdOption[];
          profiles?: CatalogProfileAvailability[];
        }>(`/api/v1/workspaces/${workspaceId}/terminal/catalog`);
        if (cancelled) return;
        const devOptions = (res.data?.allowed_cwds || []).filter((item) =>
          isDevWorkspaceCwd(item.path)
        );
        setCatalogCwds(devOptions);
        setCwd((current) => current || devOptions[0]?.path || "");

        const availMap: Record<string, { available: boolean; unavailable_reason?: string | null }> =
          {};
        for (const prof of res.data?.profiles || []) {
          if (prof && prof.id) {
            availMap[prof.id] = {
              available: prof.available !== false,
              unavailable_reason: prof.unavailable_reason ?? null,
            };
          }
        }
        setProfileAvailability(availMap);

        const defaultProf = resolveDefaultAgentProfile(task?.agent_profile || task?.assigned_agent);
        if (availMap[defaultProf] && availMap[defaultProf].available === false) {
          const firstAvail = AGENT_OPTIONS.find((opt) => availMap[opt.id]?.available !== false);
          if (firstAvail) {
            setAgentProfile(firstAvail.id);
          }
        }
      } catch {
        if (!cancelled) {
          setCatalogCwds([]);
          setProfileAvailability({});
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [open, workspaceId, remoteHost, task?.agent_profile, task?.assigned_agent]);

  const cwdOptions = useMemo(() => {
    const map = new Map<string, CatalogCwdOption>();
    if (preferredCwd) {
      map.set(preferredCwd, { path: preferredCwd, label: `DEV do projeto (${preferredCwd})` });
    }
    for (const item of catalogCwds) {
      if (!map.has(item.path)) {
        map.set(item.path, item);
      }
    }
    return Array.from(map.values());
  }, [catalogCwds, preferredCwd]);

  const concurrentTasks = useMemo(() => {
    if (!task || remoteHost) return [];
    const targetDomain = normalizeDomainTarget(task.domain_target);
    return allTasks.filter((item) => {
      if (item.id === task.id) return false;
      if (normalizeTaskStatus(item.status) !== "in_progress") return false;
      return normalizeDomainTarget(item.domain_target) === targetDomain;
    });
  }, [allTasks, task, remoteHost]);

  if (!task) {
    return null;
  }

  const normalizedStatus = normalizeTaskStatus(task.status);
  const isRetry = normalizedStatus === "blocked" || normalizedStatus === "failed";
  const taskCode = task.code || task.formatted_number || `#${task.task_number}`;
  const selectedAvailability = profileAvailability[agentProfile];
  const isSelectedProfileUnavailable = !remoteHost && selectedAvailability?.available === false;
  const missingDevDir = !remoteHost && !cwd && !isOperational;
  const startLabel = remoteHost
    ? `Entra na fila do servidor ${remoteHost}`
    : isRetry
      ? "Reexecução -> 4. Em Execução em nova sessão PTY limpa"
      : "3. Plano -> 4. Em Execução em nova sessão PTY limpa";

  const handleConfirm = async () => {
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const payload = remoteHost
        ? {
            agent_profile: "claude",
            extra_instruction: extraInstruction.trim() || null,
            timeout_minutes: timeoutMinutes,
          }
        : {
            agent_profile: agentProfile,
            cwd: cwd || null,
            skip_permissions: true,
            extra_instruction: extraInstruction.trim() || null,
            resume_conversation: canResumeConversation ? resumeConversation : false,
          };
      const res = await AXIOS_INSTANCE.post<DevTaskExecuteResponse>(
        `/api/v1/workspaces/${workspaceId}/dev-tasks/${task.id}/execute`,
        payload
      );
      onExecuted(res.data, autoOpen && !remoteHost);
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { message?: string; detail?: string } } })?.response?.data
          ?.message ||
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        (remoteHost
          ? "Não foi possível colocar a tarefa na fila."
          : "Não foi possível iniciar a sessão PTY do agente para esta tarefa.");
      setErrorMsg(detail);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="lg"
      icon={<IconPlayerPlay size={18} className="text-primary" />}
      title={isRetry ? `Reexecutar tarefa ${taskCode}` : `Executar tarefa ${taskCode}`}
      subtitle={startLabel}
      footer={
        <>
          <Button type="button" variant="outline" size="sm" onClick={onClose} disabled={submitting}>
            Cancelar
          </Button>
          <Button
            type="button"
            variant="default"
            size="sm"
            onClick={() => void handleConfirm()}
            disabled={submitting || isSelectedProfileUnavailable || missingDevDir}
            className="gap-1.5"
          >
            <IconPlayerPlay size={14} />
            <span>{submitting ? "Iniciando..." : "Confirmar"}</span>
          </Button>
        </>
      }
    >
      <div className="space-y-4 text-xs">
        {/* Resumo da tarefa */}
        <div className="rounded-md border border-border bg-muted/25 p-3 space-y-1">
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <span className="font-mono font-bold text-primary">{taskCode}</span>
            <span className="font-mono text-[11px] text-muted-foreground">
              {task.slice_name} • {normalizeDomainTarget(task.domain_target)}
            </span>
          </div>
          <div className="font-semibold text-sm text-foreground">{task.title}</div>
          <div className="text-[11px] text-muted-foreground">
            {isRetry ? "Reexecução -> 4. Em Execução" : "3. Plano -> 4. Em Execução"}
          </div>
          {task.execution_prompt && (
            <div
              data-testid="execute-curated-prompt-info"
              className="pt-1 text-[11px] font-mono text-emerald-700 dark:text-emerald-300"
            >
              Prompt de execução curado (~{estimatePromptTokens(task.execution_prompt)} tokens) será
              enviado ao agente.
            </div>
          )}
        </div>

        {/* Alerta de autoavaliação antes da aprovação humana do disparo */}
        {task.self_evaluation &&
          (task.self_evaluation.readiness !== "ready" ||
            task.self_evaluation.warnings.length > 0 ||
            task.self_evaluation.open_questions.length > 0) && (
            <div
              role="note"
              data-testid="execute-self-eval-warning"
              className="rounded-md border border-amber-500/40 bg-amber-500/10 p-3 flex items-start gap-2.5 text-amber-900 dark:text-amber-200"
            >
              <IconAlertTriangle
                size={16}
                className="text-amber-600 dark:text-amber-400 shrink-0 mt-0.5"
              />
              <div className="space-y-1">
                <div className="font-semibold">
                  Autoavaliação: {task.self_evaluation.score}/100 ({task.self_evaluation.readiness})
                </div>
                {task.self_evaluation.warnings.length > 0 && (
                  <ul className="list-disc pl-4 space-y-0.5 text-[11px]">
                    {task.self_evaluation.warnings.slice(0, 4).map((w, idx) => (
                      <li key={idx}>{w}</li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          )}

        {/* Aviso visual de concorrência no mesmo repositório DEV */}
        {concurrentTasks.length > 0 && (
          <div
            role="alert"
            className="rounded-md border border-amber-500/40 bg-amber-500/10 p-3 flex items-start gap-2.5 text-amber-900 dark:text-amber-200"
          >
            <IconAlertTriangle size={16} className="text-amber-600 dark:text-amber-400 shrink-0 mt-0.5" />
            <div className="space-y-1">
              <div className="font-semibold">
                Concorrência detectada em {normalizeDomainTarget(task.domain_target)}
              </div>
              <p className="text-[11px] leading-relaxed">
                Já existe outra tarefa em andamento neste repositório. Você ainda pode prosseguir se as fatias forem independentes:
              </p>
              <ul className="list-disc pl-4 space-y-0.5 font-mono text-[11px]">
                {concurrentTasks.map((ct) => (
                  <li key={ct.id}>
                    {ct.code || ct.formatted_number} — {ct.title}
                  </li>
                ))}
              </ul>
            </div>
          </div>
        )}

        {errorMsg && (
          <div
            role="alert"
            className="rounded-md border border-destructive/30 bg-destructive/10 p-2.5 text-destructive"
          >
            {errorMsg}
          </div>
        )}

        {remoteHost && (
          <>
            <p
              role="note"
              data-testid="execute-remote-note"
              className="rounded-md border border-border bg-muted/40 p-2.5 text-[11px] text-muted-foreground"
            >
              O Claude executa esta tarefa no servidor {remoteHost}, uma por vez. No fim, ele abre um
              pull request e a tarefa vai para 5. Homologação.
              {task.executor_online === false &&
                ` O ${remoteHost} não está respondendo agora: a tarefa começa quando ele voltar.`}
            </p>
            <div className="space-y-1.5">
              <label htmlFor="execute-task-timeout" className="block font-semibold text-foreground">
                Tempo máximo
              </label>
              <select
                id="execute-task-timeout"
                value={timeoutMinutes}
                onChange={(e) => setTimeoutMinutes(Number(e.target.value))}
                className="h-9 w-full rounded-md border border-input bg-background px-3 text-xs text-foreground focus:border-primary focus:outline-hidden"
              >
                {REMOTE_TIMEOUT_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>
          </>
        )}

        {/* Escolha do Agente PTY */}
        {!remoteHost && (
          <div className="space-y-1.5">
            <div className="font-semibold text-foreground flex items-center gap-1.5">
              <IconRobot size={14} className="text-primary" />
              <span>Agente Executor</span>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-2">
              {AGENT_OPTIONS.map((opt) => {
                const selected = agentProfile === opt.id;
                const avail = profileAvailability[opt.id];
                const isAvailable = avail ? avail.available !== false : true;
                const unavailableReason = avail?.unavailable_reason || "Indisponível no host";
                return (
                  <button
                    key={opt.id}
                    type="button"
                    disabled={!isAvailable}
                    onClick={() => setAgentProfile(opt.id)}
                    aria-pressed={selected}
                    title={!isAvailable ? unavailableReason : opt.hint}
                    className={`rounded-md border px-3 py-2 text-left transition-colors ${
                      !isAvailable
                        ? "cursor-not-allowed border-border/60 bg-muted/40 text-muted-foreground opacity-60"
                        : selected
                          ? "border-primary bg-primary/10 text-foreground"
                          : "border-border bg-card text-muted-foreground hover:bg-muted/40 hover:text-foreground"
                    }`}
                  >
                    <div className="font-semibold text-xs text-foreground">{opt.label}</div>
                    <div className="text-[10px] font-mono text-muted-foreground truncate">
                      {!isAvailable ? unavailableReason : opt.hint}
                    </div>
                  </button>
                );
              })}
            </div>
            {isSelectedProfileUnavailable && (
              <p className="text-[11px] text-destructive" role="alert">
                {selectedAvailability?.unavailable_reason ||
                  "O perfil selecionado não possui binário disponível no host."}
              </p>
            )}
          </div>
        )}

        {/* Seleção do diretório DEV */}
        {!remoteHost && cwdOptions.length > 0 && (
          <div className="space-y-1.5">
            <label
              htmlFor="execute-task-cwd"
              className="font-semibold text-foreground flex items-center gap-1.5"
            >
              <IconFolderCode size={14} className="text-primary" />
              <span>Diretório DEV (cwd)</span>
            </label>
            <select
              id="execute-task-cwd"
              value={cwd}
              onChange={(e) => setCwd(e.target.value)}
              className="h-9 w-full rounded-md border border-input bg-background px-3 text-xs font-mono text-foreground focus:border-primary focus:outline-hidden"
            >
              {cwdOptions.map((item) => (
                <option key={item.path} value={item.path}>
                  {item.label}
                </option>
              ))}
            </select>
          </div>
        )}
        {missingDevDir && (
          <p
            role="note"
            className="rounded-md border border-border bg-muted/40 p-2.5 text-[11px] text-muted-foreground"
          >
            Este projeto não tem pasta de desenvolvimento neste servidor. Programe fora dele e envie
            um pull request para a branch master.
          </p>
        )}

        {/* Instrução adicional opcional */}
        <div className="space-y-1.5">
          <label
            htmlFor="execute-task-extra-instruction"
            className="block font-semibold text-foreground"
          >
            Instrução adicional (opcional)
          </label>
          <textarea
            id="execute-task-extra-instruction"
            rows={2}
            value={extraInstruction}
            onChange={(e) => setExtraInstruction(e.target.value)}
            placeholder="Observação pontual repassada ao agente no início da sessão..."
            className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs text-foreground placeholder:text-muted-foreground focus:border-primary focus:outline-hidden"
          />
        </div>

        {/* Retomada de conversa persistida (ou aviso ao trocar de agente) */}
        {!remoteHost &&
          savedConversationId &&
          (canResumeConversation ? (
            <label className="flex items-center gap-2 cursor-pointer select-none pt-1">
              <input
                type="checkbox"
                data-testid="execute-task-resume-checkbox"
                checked={resumeConversation}
                onChange={(e) => setResumeConversation(e.target.checked)}
                className="h-4 w-4 rounded border-input text-primary focus:ring-primary"
              />
              <span className="text-xs font-medium text-foreground">
                Retomar conversa anterior ({savedAgentProfile} ·{" "}
                <span className="font-mono text-muted-foreground">
                  {savedConversationId.slice(0, 8)}
                </span>
                )
              </span>
            </label>
          ) : (
            <p
              data-testid="execute-task-clean-switch-hint"
              className="text-[11px] text-muted-foreground pt-1"
            >
              Troca de agente ({savedAgentProfile} → {agentProfile}) iniciará uma conversa limpa.
            </p>
          ))}

        {/* Checkbox Abrir sessão automaticamente */}
        {!remoteHost && (
          <label className="flex items-center gap-2 cursor-pointer select-none pt-1">
            <input
              type="checkbox"
              checked={autoOpen}
              onChange={(e) => setAutoOpen(e.target.checked)}
              className="h-4 w-4 rounded border-input text-primary focus:ring-primary"
            />
            <span className="text-xs font-medium text-foreground">
              Abrir sessão do agente automaticamente
            </span>
          </label>
        )}
      </div>
    </Modal>
  );
};
export default ExecuteTaskModal;
