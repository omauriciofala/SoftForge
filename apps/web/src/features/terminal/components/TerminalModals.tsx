import React from "react";
import { IconBolt, IconX } from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { Modal } from "@/components/ui/modal";
import { Switch } from "@/components/ui/switch";
import { cn } from "@/lib/utils";
import {
  type PendingCloseSessionInfo,
  type TerminalCatalogResponse,
  type TerminalProfileInfo,
  type TerminalProfileType,
  type TerminalSnippetCategory,
  type TerminalSnippetItem,
  getProfileIcon,
  isAgentExecutorProfile,
  isOpenDevTaskStatus,
} from "../terminalUtils";

interface SnippetFormModalProps {
  open: boolean;
  editingSnippet: TerminalSnippetItem | null;
  catalog: TerminalCatalogResponse | null;
  agentProfiles: TerminalProfileInfo[];
  consoleProfiles: TerminalProfileInfo[];
  snippetProfile: TerminalProfileType;
  setSnippetProfile: (profile: TerminalProfileType) => void;
  snippetTitle: string;
  setSnippetTitle: (title: string) => void;
  snippetCommand: string;
  setSnippetCommand: (cmd: string) => void;
  snippetDescription: string;
  setSnippetDescription: (desc: string) => void;
  snippetCategory: TerminalSnippetCategory;
  setSnippetCategory: (cat: TerminalSnippetCategory) => void;
  snippetCwd: string;
  setSnippetCwd: (cwd: string) => void;
  snippetAutoExecute: boolean;
  setSnippetAutoExecute: (auto: boolean) => void;
  isSavingSnippet: boolean;
  onClose: () => void;
  onSave: () => void;
}

export const SnippetFormModal: React.FC<SnippetFormModalProps> = ({
  open,
  editingSnippet,
  catalog,
  agentProfiles,
  consoleProfiles,
  snippetProfile,
  setSnippetProfile,
  snippetTitle,
  setSnippetTitle,
  snippetCommand,
  setSnippetCommand,
  snippetDescription,
  setSnippetDescription,
  snippetCategory,
  setSnippetCategory,
  snippetCwd,
  setSnippetCwd,
  snippetAutoExecute,
  setSnippetAutoExecute,
  isSavingSnippet,
  onClose,
  onSave,
}) => {
  if (!open) return null;
  const isSelectedAgent = isAgentExecutorProfile(snippetProfile, catalog?.profiles);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-xs">
      <div className="max-h-[92vh] w-full max-w-xl overflow-y-auto rounded-xl border border-border bg-card p-5 text-card-foreground shadow-2xl">
        <div className="mb-4 flex items-center justify-between border-b border-border pb-3">
          <div className="flex items-center gap-2">
            <IconBolt className="h-4 w-4 text-primary" />
            <div>
              <h3 className="text-sm font-semibold">
                {editingSnippet
                  ? "Editar Comando Rápido & Executor"
                  : "Novo Comando Rápido"}
              </h3>
              <p className="text-[11px] text-muted-foreground">
                Defina qual Agente de IA ou Console executará este comando e edite seu conteúdo.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
          >
            <IconX className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-4">
          <div className="rounded-lg border border-border bg-muted/20 p-3 space-y-3">
            <div>
              <span className="block text-xs font-semibold text-foreground">
                1. Quem vai executar este comando? *
              </span>
              <span className="text-[11px] text-muted-foreground">
                Vincule o comando a um Agente Autônomo de IA (Hermes, Agy, Claude, Codex, OpenCode ou futuros agentes) ou ao Console Operacional (Bash).
              </span>
            </div>

            <div className="space-y-2">
              <span className="block text-[10px] font-semibold uppercase tracking-wider text-primary">
                Agentes Autônomos de IA
              </span>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {agentProfiles.map((prof) => {
                  const IconComp = getProfileIcon(prof.id);
                  const isSelected = snippetProfile === prof.id;
                  const isUnavailable = prof.available === false;
                  return (
                    <button
                      key={prof.id}
                      type="button"
                      disabled={isUnavailable}
                      title={isUnavailable ? prof.unavailable_reason || "Indisponível no host" : undefined}
                      onClick={() => {
                        setSnippetProfile(prof.id);
                        if (!snippetCwd) {
                          setSnippetCwd(prof.default_cwd);
                        }
                      }}
                      className={cn(
                        "flex flex-col items-start rounded-lg border p-2.5 text-left transition",
                        isUnavailable
                          ? "cursor-not-allowed border-border/60 bg-muted/40 opacity-60 text-muted-foreground"
                          : isSelected
                            ? "border-primary bg-primary/12 text-foreground shadow-2xs"
                            : "border-border bg-card text-foreground/85 hover:border-primary/40"
                      )}
                    >
                      <div className="flex w-full items-center justify-between gap-1.5">
                        <span className="inline-flex items-center gap-1.5 text-xs font-semibold">
                          <IconComp className="h-3.5 w-3.5 text-primary" />
                          {prof.id === "hermes"
                            ? "Hermes Agent"
                            : prof.id === "agy"
                              ? "Gemini (Agy)"
                              : prof.id === "claude"
                                ? "Claude"
                                : prof.id === "codex"
                                  ? "Codex"
                                  : prof.id === "opencode"
                                    ? "OpenCode"
                                    : prof.label}
                        </span>
                        <span className="rounded bg-primary/10 px-1.5 py-0.5 text-[9px] font-semibold text-primary">
                          {isUnavailable ? "Indisponível" : "Agente IA"}
                        </span>
                      </div>
                      <span className="mt-1 line-clamp-1 text-[10px] text-muted-foreground">
                        {isUnavailable
                          ? prof.unavailable_reason || "Binário indisponível no host agy1"
                          : "Envia prompt/comando direto ao agente em tela"}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="space-y-2 pt-1">
              <span className="block text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                Console Operacional (Terminal Interativo Normal)
              </span>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {consoleProfiles.map((prof) => {
                  const IconComp = getProfileIcon(prof.id);
                  const isSelected = snippetProfile === prof.id;
                  const isUnavailable = prof.available === false;
                  return (
                    <button
                      key={prof.id}
                      type="button"
                      disabled={isUnavailable}
                      title={isUnavailable ? prof.unavailable_reason || "Indisponível no host" : undefined}
                      onClick={() => {
                        setSnippetProfile(prof.id);
                        if (prof.id === "container_shell") {
                          setSnippetCwd("/app");
                        }
                      }}
                      className={cn(
                        "flex flex-col items-start rounded-lg border p-2.5 text-left transition",
                        isUnavailable
                          ? "cursor-not-allowed border-border/60 bg-muted/40 opacity-60 text-muted-foreground"
                          : isSelected
                            ? "border-primary bg-primary/12 text-foreground shadow-2xs"
                            : "border-border bg-card text-foreground/85 hover:border-primary/40"
                      )}
                    >
                      <div className="flex w-full items-center justify-between gap-1.5">
                        <span className="inline-flex items-center gap-1.5 text-xs font-semibold">
                          <IconComp className="h-3.5 w-3.5 text-primary" />
                          {prof.id === "host_bash"
                            ? "Console (Bash Host)"
                            : prof.label}
                        </span>
                        <span className="rounded border border-border bg-muted px-1.5 py-0.5 text-[9px] font-medium text-muted-foreground">
                          {isUnavailable ? "Indisponível" : "Console"}
                        </span>
                      </div>
                      <span className="mt-1 line-clamp-1 text-[10px] text-muted-foreground">
                        {isUnavailable
                          ? prof.unavailable_reason || "Binário indisponível no host agy1"
                          : "Executa comando shell no terminal do operador"}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-muted-foreground">
              2. Título do Comando Rápido *
            </label>
            <ClearableInput
              value={snippetTitle}
              onChange={(e) => setSnippetTitle(e.target.value)}
              onClear={() => setSnippetTitle("")}
              placeholder={
                isSelectedAgent
                  ? "Ex.: Planejamento Estruturado (/plan)"
                  : "Ex.: Rodar Testes da Fatia Storage"
              }
              className="h-8 text-xs"
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-muted-foreground">
              {isSelectedAgent
                ? "3. Prompt ou Comando para o Agente em Tela *"
                : "3. Linha de Comando Shell para o Console (Bash) *"}
            </label>
            <textarea
              rows={3}
              value={snippetCommand}
              onChange={(e) => setSnippetCommand(e.target.value)}
              placeholder={
                isSelectedAgent
                  ? "Ex.: /grill-me ou instrução direta para o agente executar..."
                  : "Ex.: pytest src/slices/storage/tests/ -q"
              }
              className="w-full rounded-md border border-input bg-background px-3 py-2 font-mono text-xs text-foreground placeholder:text-muted-foreground focus:border-primary focus:outline-hidden"
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-muted-foreground">
              Descrição Operacional (opcional)
            </label>
            <ClearableInput
              value={snippetDescription}
              onChange={(e) => setSnippetDescription(e.target.value)}
              onClear={() => setSnippetDescription("")}
              placeholder="Explica brevemente o propósito deste comando ou prompt"
              className="h-8 text-xs"
            />
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-muted-foreground">
                Categoria
              </label>
              <select
                value={snippetCategory}
                onChange={(e) =>
                  setSnippetCategory(e.target.value as TerminalSnippetCategory)
                }
                className="h-8 w-full rounded-md border border-input bg-background px-2.5 text-xs text-foreground focus:border-primary focus:outline-hidden"
              >
                <option value="custom">Customizado</option>
                <option value="guardrails">Guardrails SoftForge</option>
                <option value="docker">Docker & Containers</option>
                <option value="git">Git & Versionamento</option>
                <option value="servidor">Servidor agy1</option>
                <option value="obsidian">Segundo Cérebro (Obsidian)</option>
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-muted-foreground">
                Diretório Inicial Sugerido (`cwd`)
              </label>
              <select
                value={snippetCwd}
                onChange={(e) => setSnippetCwd(e.target.value)}
                className="h-8 w-full rounded-md border border-input bg-background px-2.5 text-xs text-foreground focus:border-primary focus:outline-hidden"
              >
                <option value="">Manter diretório da sessão ativa</option>
                {(catalog?.allowed_cwds || []).map((c) => (
                  <option key={c.path} value={c.path}>
                    {c.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="flex items-center justify-between rounded-lg border border-border bg-muted/30 px-3 py-2">
            <div>
              <span className="block text-xs font-medium text-foreground">
                Executar imediatamente com Enter
              </span>
              <span className="text-[11px] text-muted-foreground">
                Desative se preferir apenas inserir no prompt para complementar antes de enviar.
              </span>
            </div>
            <Switch
              checked={snippetAutoExecute}
              onCheckedChange={setSnippetAutoExecute}
            />
          </div>
        </div>

        <div className="mt-5 flex items-center justify-end gap-2 border-t border-border pt-3">
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={onClose}
            className="text-xs"
          >
            Cancelar
          </Button>
          <Button
            type="button"
            size="sm"
            disabled={isSavingSnippet || !snippetTitle.trim() || !snippetCommand.trim()}
            onClick={onSave}
            className="text-xs"
          >
            {isSavingSnippet ? "Salvando..." : "Salvar"}
          </Button>
        </div>
      </div>
    </div>
  );
};

interface CloseSessionConfirmModalProps {
  pendingCloseSession: PendingCloseSessionInfo | null;
  onCancel: () => void;
  onConfirmClose: (
    sessionId: string,
    unfinishedTaskAction?: "keep_pending" | "cancel"
  ) => void;
}

export const CloseSessionConfirmModal: React.FC<CloseSessionConfirmModalProps> = ({
  pendingCloseSession,
  onCancel,
  onConfirmClose,
}) => {
  if (!pendingCloseSession) return null;
  const hasOpenTask =
    Boolean(pendingCloseSession.taskPersisted) &&
    isOpenDevTaskStatus(pendingCloseSession.taskStatus);
  const isWorking = pendingCloseSession.state === "working";
  const isWaiting = pendingCloseSession.state === "waiting_input";
  const statusBadgeClass = isWorking
    ? "border-amber-500/40 bg-amber-500/12 text-amber-600 dark:text-amber-400"
    : isWaiting
      ? "border-rose-500/40 bg-rose-500/12 text-rose-600 dark:text-rose-400"
      : "border-emerald-500/40 bg-emerald-500/12 text-emerald-600 dark:text-emerald-400";
  const statusDotClass = isWorking
    ? "bg-amber-400"
    : isWaiting
      ? "bg-rose-500"
      : "bg-emerald-500";
  const statusLabel = isWorking
    ? "Trabalhando (Amarelo)"
    : isWaiting
      ? "Aguardando Interação (Vermelho)"
      : "Liberado (Verde)";
  const taskCodeLabel = pendingCloseSession.taskCode || pendingCloseSession.label;

  return (
    <Modal
      open={Boolean(pendingCloseSession)}
      onClose={onCancel}
      title={`Encerrar aba ${pendingCloseSession.label}?`}
      subtitle={
        hasOpenTask
          ? `A tarefa ${taskCodeLabel} já está salva e ainda está em aberto.`
          : "Sessão ativa com atividade pendente no terminal."
      }
      size="sm"
      footer={
        hasOpenTask ? (
          <>
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={onCancel}
              className="text-xs"
            >
              Manter Sessão Aberta
            </Button>
            <Button
              type="button"
              size="sm"
              variant="secondary"
              onClick={() => onConfirmClose(pendingCloseSession.id, "keep_pending")}
              className="text-xs"
            >
              Manter Pendente
            </Button>
            <Button
              type="button"
              size="sm"
              variant="destructive"
              onClick={() => onConfirmClose(pendingCloseSession.id, "cancel")}
              className="text-xs"
            >
              Cancelar Tarefa
            </Button>
          </>
        ) : (
          <>
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={onCancel}
              className="text-xs"
            >
              Manter Sessão Aberta
            </Button>
            <Button
              type="button"
              size="sm"
              variant="destructive"
              onClick={() => onConfirmClose(pendingCloseSession.id)}
              className="text-xs"
            >
              Encerrar Mesmo Assim
            </Button>
          </>
        )
      }
    >
      <div className="space-y-3 text-xs">
        <div className="flex flex-wrap items-center gap-2">
          <span
            className={cn(
              "inline-flex items-center gap-1.5 rounded-md border px-2 py-1 font-medium",
              statusBadgeClass
            )}
          >
            <span
              className={cn(
                "h-2 w-2 rounded-full",
                (isWorking || isWaiting) && "animate-pulse",
                statusDotClass
              )}
            />
            {statusLabel}
          </span>
          <span className="font-mono font-semibold text-foreground">
            {pendingCloseSession.label}
          </span>
        </div>

        {hasOpenTask ? (
          <div className="space-y-2">
            {pendingCloseSession.taskTitle && (
              <div className="rounded-md border border-border bg-muted/30 p-2.5">
                <div className="font-mono text-[11px] font-semibold text-primary">
                  {taskCodeLabel}
                </div>
                <div className="mt-0.5 font-medium text-foreground">
                  {pendingCloseSession.taskTitle}
                </div>
              </div>
            )}
            <p className="text-muted-foreground leading-relaxed">
              Esta aba já iniciou trabalho formal na tarefa{" "}
              <strong className="font-mono text-foreground">{taskCodeLabel}</strong>.
              Escolha se deseja mantê-la em{" "}
              <strong className="text-foreground">Plano / Entrevista</strong> em Tarefas para
              retomar depois em outra aba ou marcá-la como{" "}
              <strong className="text-foreground">Cancelada</strong>.
            </p>
          </div>
        ) : (
          <p className="text-muted-foreground leading-relaxed">
            {isWorking
              ? "O agente ou processo nesta aba ainda está executando comandos em tempo real. Encerrar agora interromperá imediatamente a execução em andamento."
              : "Esta aba está aguardando uma resposta ou revisão sua no terminal. Encerrar agora descartará o estado atual da sessão."}
            {!pendingCloseSession.taskPersisted &&
              " Como nenhuma tarefa formal foi gravada, nem a tarefa nem o código provisório serão salvos."}
          </p>
        )}
      </div>
    </Modal>
  );
};
