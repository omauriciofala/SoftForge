import React from "react";
import {
  IconBolt,
  IconBrandOpenai,
  IconCheck,
  IconCodeAsterisk,
  IconCopy,
  IconEdit,
  IconFolder,
  IconPlayerPlay,
  IconPower,
  IconRefresh,
  IconRobot,
  IconServer,
  IconSourceCode,
  IconSparkles,
  IconTerminal2,
  IconTrash,
  IconX,
} from "@tabler/icons-react";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { ListingFilters, type FilterShortcutTab } from "@/components/ui/listing-filters";
import { ListingHeader } from "@/components/ui/listing-header";
import { cn } from "@/lib/utils";
import {
  SNIPPET_CATEGORY_LABELS,
  type TerminalActivityState,
  type TerminalAllowedCwd,
  type TerminalAppSlice,
  type TerminalCatalogResponse,
  type TerminalProfileType,
  type TerminalSessionItem,
  type TerminalSnippetItem,
  formatAgentTabTooltip,
  formatDisplayTabLabel,
  getExecutorBadgeLabel,
  getProfileIcon,
  getProfileLabel,
  getSliceRouteForProfile,
  getTabStatusIndicatorProps,
  isAgentExecutorProfile,
} from "../terminalUtils";

interface TerminalManagementSectionsProps {
  activeSlice: TerminalAppSlice;
  errorMessage: string | null;
  setErrorMessage: (msg: string | null) => void;
  catalog: TerminalCatalogResponse | null;
  sessions: TerminalSessionItem[];
  sessionActivityStates: Record<string, TerminalActivityState>;
  isSpawning: boolean;
  snippetExecutorTabs: FilterShortcutTab[];
  snippetExecutorFilter: string;
  setSnippetExecutorFilter: (val: string) => void;
  snippetSearch: string;
  setSnippetSearch: (val: string) => void;
  snippetCategoryFilter: string;
  setSnippetCategoryFilter: (val: string) => void;
  filteredSnippets: TerminalSnippetItem[];
  isRunningSnippetId: string | null;
  copiedSnippetId: string | null;
  setCopiedSnippetId: (id: string | null) => void;
  cwdSearch: string;
  setCwdSearch: (val: string) => void;
  filteredCwds: TerminalAllowedCwd[];
  navigate: (path: string) => void;
  setActiveSessionId: (id: string | null) => void;
  openCreateSnippetModal: () => void;
  openEditSnippetModal: (snip: TerminalSnippetItem) => void;
  openDuplicateSnippetModal: (snip: TerminalSnippetItem) => void;
  onOpenPromptEditor: () => void;
  onOpenSnippetInPromptEditor: (snip: TerminalSnippetItem) => void;
  onDeleteSnippet: (id: string) => void;
  onTriggerSnippet: (snip: TerminalSnippetItem, executeImmediately: boolean) => void;
  onRefreshCatalog: () => void;
  onSpawnSession: (
    profile: TerminalProfileType,
    cwd: string,
    title?: string,
    navigateToSlice?: boolean
  ) => void;
  onRequestCloseSession: (
    sess: TerminalSessionItem,
    index: number,
    e: React.MouseEvent
  ) => void;
  modalsSlot: React.ReactNode;
}

export const TerminalManagementSections: React.FC<TerminalManagementSectionsProps> = ({
  activeSlice,
  errorMessage,
  setErrorMessage,
  catalog,
  sessions,
  sessionActivityStates,
  isSpawning,
  snippetExecutorTabs,
  snippetExecutorFilter,
  setSnippetExecutorFilter,
  snippetSearch,
  setSnippetSearch,
  snippetCategoryFilter,
  setSnippetCategoryFilter,
  filteredSnippets,
  isRunningSnippetId,
  copiedSnippetId,
  setCopiedSnippetId,
  cwdSearch,
  setCwdSearch,
  filteredCwds,
  navigate,
  setActiveSessionId,
  openCreateSnippetModal,
  openEditSnippetModal,
  openDuplicateSnippetModal,
  onOpenPromptEditor,
  onOpenSnippetInPromptEditor,
  onDeleteSnippet,
  onTriggerSnippet,
  onRefreshCatalog,
  onSpawnSession,
  onRequestCloseSession,
  modalsSlot,
}) => {
  return (
    <div className="flex h-full min-h-0 flex-1 flex-col overflow-y-auto bg-background text-foreground p-4 sm:p-6 space-y-5">
      {errorMessage && (
        <div className="flex items-center justify-between rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-2.5 text-xs text-destructive">
          <span>{errorMessage}</span>
          <button
            type="button"
            onClick={() => setErrorMessage(null)}
            className="rounded p-1 hover:bg-destructive/20"
          >
            <IconX className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {activeSlice === "comandos" ? (
        <>
          <ListingHeader
            title="Comandos Rápidos"
            subtitle="Cadastre, edite e vincule comandos aos Agentes IA ou Console."
            sliceId="terminal_comandos"
            primaryActionLabel="Novo Comando Rápido"
            onPrimaryAction={openCreateSnippetModal}
            actions={
              <div className="flex flex-wrap items-center gap-1.5">
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={onOpenPromptEditor}
                  className="h-8 gap-1.5 text-xs"
                  title="Abrir o Editor de Prompt para redigir, estruturar e economizar tokens"
                >
                  <IconEdit className="h-3.5 w-3.5 text-primary" />
                  <span>Editor de Prompt</span>
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => navigate("/ia/hermes")}
                  className="h-8 gap-1.5 text-xs"
                >
                  <IconRobot className="h-3.5 w-3.5 text-primary" />
                  <span>Hermes</span>
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => navigate("/ia/agy")}
                  className="h-8 gap-1.5 text-xs"
                >
                  <IconSparkles className="h-3.5 w-3.5 text-primary" />
                  <span>Gemini (Agy)</span>
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => navigate("/ia/claude")}
                  className="h-8 gap-1.5 text-xs"
                >
                  <IconCodeAsterisk className="h-3.5 w-3.5 text-primary" />
                  <span>Claude</span>
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => navigate("/ia/codex")}
                  className="h-8 gap-1.5 text-xs"
                >
                  <IconBrandOpenai className="h-3.5 w-3.5 text-primary" />
                  <span>Codex</span>
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => navigate("/ia/opencode")}
                  className="h-8 gap-1.5 text-xs"
                >
                  <IconSourceCode className="h-3.5 w-3.5 text-primary" />
                  <span>OpenCode</span>
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => navigate("/ia/console")}
                  className="h-8 gap-1.5 text-xs"
                >
                  <IconTerminal2 className="h-3.5 w-3.5" />
                  <span>Console</span>
                </Button>
              </div>
            }
          />

          <ListingFilters
            tabs={snippetExecutorTabs}
            activeTab={snippetExecutorFilter}
            onTabChange={setSnippetExecutorFilter}
            search={snippetSearch}
            onSearchChange={setSnippetSearch}
            searchPlaceholder="Filtrar por título, comando, prompt ou descrição..."
            rightSlot={
              <select
                value={snippetCategoryFilter}
                onChange={(e) => setSnippetCategoryFilter(e.target.value)}
                className="h-9 rounded-md border border-input bg-background px-2.5 text-xs text-foreground focus:border-primary focus:outline-hidden"
                title="Filtrar por categoria"
              >
                <option value="all">Todas as categorias</option>
                <option value="guardrails">Guardrails SoftForge</option>
                <option value="docker">Docker & Containers</option>
                <option value="git">Git & Versionamento</option>
                <option value="servidor">Servidor agy1</option>
                <option value="obsidian">Segundo Cérebro (Obsidian)</option>
                <option value="custom">Customizados</option>
              </select>
            }
          />

          {filteredSnippets.length === 0 ? (
            <DataTableCard>
              <EmptyState
                icon={<IconBolt size={24} stroke={1.6} />}
                title="Nenhum comando rápido encontrado para este filtro"
                description="Cadastre um novo Comando Rápido vinculado a um Agente (Hermes, Agy, Claude, Codex, OpenCode) ou ao Console (Bash)."
                actionLabel="Novo Comando Rápido"
                onAction={openCreateSnippetModal}
              />
            </DataTableCard>
          ) : (
            <div className="grid grid-cols-1 gap-3.5 lg:grid-cols-2">
              {filteredSnippets.map((snip) => {
                const ProfileIcon = getProfileIcon(snip.target_profile);
                const isBusy = isRunningSnippetId === snip.id;
                const isAgent = isAgentExecutorProfile(
                  snip.target_profile,
                  catalog?.profiles
                );
                const executorBadge = getExecutorBadgeLabel(
                  snip.target_profile,
                  catalog?.profiles
                );
                return (
                  <div
                    key={snip.id}
                    className="flex flex-col justify-between rounded-lg border border-border bg-card p-4 shadow-2xs transition hover:border-primary/40"
                  >
                    <div className="space-y-2.5">
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-2">
                            <span
                              className={cn(
                                "inline-flex items-center gap-1 rounded px-2 py-0.5 text-[10px] font-semibold",
                                isAgent
                                  ? "bg-primary/15 text-primary"
                                  : "border border-border bg-muted text-foreground/85"
                              )}
                            >
                              <ProfileIcon className="h-3 w-3 text-primary" />
                              {executorBadge}
                            </span>
                            <span className="rounded bg-muted/70 px-2 py-0.5 text-[10px] font-medium text-muted-foreground">
                              {SNIPPET_CATEGORY_LABELS[snip.category] || snip.category}
                            </span>
                          </div>
                          <h3 className="mt-1.5 truncate text-sm font-semibold text-foreground">
                            {snip.title}
                          </h3>
                          {snip.description && (
                            <p className="mt-0.5 text-xs text-muted-foreground">
                              {snip.description}
                            </p>
                          )}
                        </div>

                        <ActionMenu>
                          <ActionMenuItem
                            icon={<IconSparkles className="h-4 w-4" />}
                            onClick={() => onOpenSnippetInPromptEditor(snip)}
                          >
                            Curar no Editor de Prompt
                          </ActionMenuItem>
                          <ActionMenuItem
                            icon={<IconEdit className="h-4 w-4" />}
                            onClick={() => openEditSnippetModal(snip)}
                          >
                            Editar Comando / Executor
                          </ActionMenuItem>
                          <ActionMenuItem
                            icon={<IconCopy className="h-4 w-4" />}
                            onClick={() => openDuplicateSnippetModal(snip)}
                          >
                            Duplicar Comando
                          </ActionMenuItem>
                          <ActionMenuSeparator />
                          <ActionMenuItem
                            variant="danger"
                            icon={<IconTrash className="h-4 w-4" />}
                            onClick={() => onDeleteSnippet(snip.id)}
                          >
                            Excluir Comando
                          </ActionMenuItem>
                        </ActionMenu>
                      </div>

                      <div className="group relative flex items-center justify-between gap-2 rounded-md border border-border bg-muted/40 px-3 py-2 font-mono text-xs text-foreground">
                        <code className="overflow-x-auto whitespace-pre-wrap break-all">
                          {snip.command}
                        </code>
                        <button
                          type="button"
                          onClick={() => {
                            void navigator.clipboard.writeText(snip.command);
                            setCopiedSnippetId(snip.id);
                            window.setTimeout(() => setCopiedSnippetId(null), 1600);
                          }}
                          className="shrink-0 rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
                          title="Copiar comando"
                        >
                          {copiedSnippetId === snip.id ? (
                            <IconCheck className="h-3.5 w-3.5 text-emerald-500" />
                          ) : (
                            <IconCopy className="h-3.5 w-3.5" />
                          )}
                        </button>
                      </div>
                    </div>

                    <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
                      <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
                        {snip.cwd ? (
                          <span className="truncate font-mono text-[10px]">
                            cwd: {snip.cwd}
                          </span>
                        ) : (
                          <span className="text-[10px]">cwd: diretório da sessão ativa</span>
                        )}
                      </div>

                      <div className="flex flex-wrap items-center gap-1.5">
                        <Button
                          type="button"
                          size="sm"
                          variant="ghost"
                          onClick={() => onOpenSnippetInPromptEditor(snip)}
                          className="h-7 px-2 text-xs text-primary hover:text-primary"
                          title="Abre este comando no Editor de Prompt para curar e enxugar tokens antes de enviar"
                        >
                          <IconEdit className="mr-1 h-3.5 w-3.5" />
                          Curar no Editor
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          disabled={isBusy}
                          onClick={() => onTriggerSnippet(snip, false)}
                          className="h-7 px-2.5 text-xs"
                          title="Abre a tela do Agente/Console vinculado e insere no prompt sem pressionar Enter"
                        >
                          <IconTerminal2 className="mr-1 h-3.5 w-3.5" />
                          Inserir no Prompt
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          disabled={isBusy}
                          onClick={() => onTriggerSnippet(snip, true)}
                          className="h-7 px-2.5 text-xs"
                          title="Envia com Enter para execução direta pelo Agente ou Console vinculado"
                        >
                          <IconPlayerPlay className="mr-1 h-3.5 w-3.5" />
                          {isBusy
                            ? "Enviando..."
                            : snip.target_profile === "hermes"
                              ? "Executar no Hermes"
                              : snip.target_profile === "agy"
                                ? "Executar no Gemini (Agy)"
                                : snip.target_profile === "claude"
                                  ? "Executar no Claude"
                                  : snip.target_profile === "codex"
                                    ? "Executar no Codex"
                                    : snip.target_profile === "opencode"
                                      ? "Executar no OpenCode"
                                      : "Executar no Console"}
                        </Button>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </>
      ) : (
        <>
          <ListingHeader
            title="Perfis de Execução & Diretórios Homologados"
            subtitle="Ponte PTY (agy1), perfis, diretórios e sessões ativas."
            sliceId="terminal_perfis"
            actions={
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={onRefreshCatalog}
                className="h-8 gap-1.5 text-xs"
              >
                <IconRefresh className="h-3.5 w-3.5" />
                <span>Atualizar Status</span>
              </Button>
            }
          />

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-lg border border-border bg-card p-3.5 shadow-2xs">
              <span className="text-[11px] font-medium text-muted-foreground">
                Ponte PTY Host (agy1)
              </span>
              <div className="mt-1 flex items-center gap-2">
                <span
                  className={cn(
                    "h-2.5 w-2.5 rounded-full",
                    catalog?.host_bridge_connected ? "bg-emerald-500" : "bg-amber-500"
                  )}
                />
                <span className="text-sm font-semibold text-foreground">
                  {catalog?.host_bridge_connected
                    ? "Conectada (172.18.0.1:9129)"
                    : "Fallback Local (Container)"}
                </span>
              </div>
            </div>

            <div className="rounded-lg border border-border bg-card p-3.5 shadow-2xs">
              <span className="text-[11px] font-medium text-muted-foreground">
                Perfis Homologados
              </span>
              <div className="mt-1 text-lg font-semibold text-foreground">
                {catalog?.profiles.length || 4}
              </div>
            </div>

            <div className="rounded-lg border border-border bg-card p-3.5 shadow-2xs">
              <span className="text-[11px] font-medium text-muted-foreground">
                Diretórios Permitidos (allowed_cwds)
              </span>
              <div className="mt-1 text-lg font-semibold text-foreground">
                {catalog?.allowed_cwds.length || 0}
              </div>
            </div>

            <div className="rounded-lg border border-border bg-card p-3.5 shadow-2xs">
              <span className="text-[11px] font-medium text-muted-foreground">
                Sessões PTY Ativas no Workspace
              </span>
              <div className="mt-1 text-lg font-semibold text-primary">
                {sessions.filter((s) => s.is_alive).length} / 12
              </div>
            </div>
          </div>

          <div className="space-y-2.5">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              Perfis de Execução PTY
            </h2>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {(catalog?.profiles || []).map((prof) => {
                const IconComp = getProfileIcon(prof.id);
                return (
                  <div
                    key={prof.id}
                    className="flex flex-col justify-between rounded-lg border border-border bg-card p-4 shadow-2xs"
                  >
                    <div>
                      <div className="mb-2 flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <IconComp className="h-4 w-4 text-primary" />
                          <span className="text-sm font-semibold text-foreground">
                            {prof.label}
                          </span>
                        </div>
                        <span className="rounded bg-primary/10 px-2 py-0.5 text-[10px] font-semibold text-primary">
                          {prof.badge}
                        </span>
                      </div>
                      <p className="mb-3 text-xs leading-relaxed text-muted-foreground">
                        {prof.description}
                      </p>
                    </div>
                    <div className="flex items-center justify-between border-t border-border pt-3">
                      <span className="truncate font-mono text-[11px] text-muted-foreground">
                        {prof.default_cwd}
                      </span>
                      <Button
                        type="button"
                        size="sm"
                        disabled={isSpawning}
                        onClick={() =>
                          onSpawnSession(prof.id, prof.default_cwd, undefined, true)
                        }
                        className="h-7 px-2.5 text-xs"
                      >
                        <IconPlayerPlay className="mr-1 h-3.5 w-3.5" />
                        Iniciar
                      </Button>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          <div className="space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                Diretórios de Trabalho Homologados (`allowed_cwds`)
              </h2>
              <ClearableInput
                value={cwdSearch}
                onChange={(e) => setCwdSearch(e.target.value)}
                onClear={() => setCwdSearch("")}
                placeholder="Filtrar diretório ou projeto..."
                containerClassName="w-full sm:w-64"
                className="h-8 text-xs"
              />
            </div>

            <DataTableCard>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-border bg-muted/40 text-[11px] font-semibold uppercase text-muted-foreground">
                      <th className="px-4 py-2.5">Projeto / Ambiente</th>
                      <th className="px-4 py-2.5">Caminho Absoluto (`cwd`)</th>
                      <th className="px-4 py-2.5 text-right">Abertura Rápida</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {filteredCwds.map((item) => (
                      <tr key={item.path} className="hover:bg-muted/30">
                        <td className="px-4 py-2.5 font-medium text-foreground">
                          <span className="inline-flex items-center gap-2">
                            <IconFolder className="h-4 w-4 text-primary" />
                            {item.label}
                          </span>
                        </td>
                        <td className="px-4 py-2.5 font-mono text-muted-foreground">
                          {item.path}
                        </td>
                        <td className="px-4 py-2.5 text-right">
                          <div className="inline-flex items-center justify-end gap-1.5">
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              disabled={isSpawning}
                              onClick={() =>
                                onSpawnSession(
                                  item.path === "/app" ? "container_shell" : "host_bash",
                                  item.path,
                                  `Bash • ${item.path.split("/").pop() || "root"}`,
                                  true
                                )
                              }
                              className="h-7 px-2.5 text-xs"
                            >
                              <IconServer className="mr-1 h-3.5 w-3.5" />
                              Abrir Bash
                            </Button>
                            {item.path !== "/app" && (
                              <>
                                <Button
                                  type="button"
                                  size="sm"
                                  variant="outline"
                                  disabled={isSpawning}
                                  onClick={() =>
                                    onSpawnSession("agy", item.path, undefined, true)
                                  }
                                  className="h-7 px-2.5 text-xs"
                                >
                                  <IconSparkles className="mr-1 h-3.5 w-3.5 text-primary" />
                                  Abrir Gemini (Agy)
                                </Button>
                                <Button
                                  type="button"
                                  size="sm"
                                  variant="outline"
                                  disabled={isSpawning}
                                  onClick={() =>
                                    onSpawnSession("claude", item.path, undefined, true)
                                  }
                                  className="h-7 px-2.5 text-xs"
                                >
                                  <IconCodeAsterisk className="mr-1 h-3.5 w-3.5 text-primary" />
                                  Abrir Claude
                                </Button>
                                <Button
                                  type="button"
                                  size="sm"
                                  variant="outline"
                                  disabled={isSpawning}
                                  onClick={() =>
                                    onSpawnSession("codex", item.path, undefined, true)
                                  }
                                  className="h-7 px-2.5 text-xs"
                                >
                                  <IconBrandOpenai className="mr-1 h-3.5 w-3.5 text-primary" />
                                  Abrir Codex
                                </Button>
                                <Button
                                  type="button"
                                  size="sm"
                                  variant="outline"
                                  disabled={isSpawning}
                                  onClick={() =>
                                    onSpawnSession("opencode", item.path, undefined, true)
                                  }
                                  className="h-7 px-2.5 text-xs"
                                >
                                  <IconSourceCode className="mr-1 h-3.5 w-3.5 text-primary" />
                                  Abrir OpenCode
                                </Button>
                              </>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </DataTableCard>
          </div>

          <div className="space-y-2.5">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              Sessões PTY Ativas no Workspace ({sessions.length})
            </h2>
            <DataTableCard>
              {sessions.length === 0 ? (
                <EmptyState
                  icon={<IconTerminal2 size={24} stroke={1.6} />}
                  title="Nenhuma sessão PTY em execução"
                  description="Inicie uma sessão em um dos perfis acima para abrir um pseudo-terminal persistente."
                />
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-border bg-muted/40 text-[11px] font-semibold uppercase text-muted-foreground">
                        <th className="px-4 py-2.5">Aba / Título</th>
                        <th className="px-4 py-2.5">Perfil</th>
                        <th className="px-4 py-2.5">Diretório (`cwd`)</th>
                        <th className="px-4 py-2.5">PID / Janela</th>
                        <th className="px-4 py-2.5">Operador</th>
                        <th className="px-4 py-2.5 text-right">Ações</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {sessions.map((sess, idx) => {
                        const IconComp = getProfileIcon(sess.profile);
                        const tabLabel = formatDisplayTabLabel(sess, idx);
                        const effectiveState: TerminalActivityState =
                          sessionActivityStates[sess.id] || sess.activity_state || "idle";
                        const { dotClassName, statusTitle } =
                          getTabStatusIndicatorProps(
                            sess.is_alive,
                            effectiveState,
                            sess.pid
                          );
                        return (
                          <tr key={sess.id} className="hover:bg-muted/30">
                            <td
                              className="px-4 py-2.5 font-semibold text-foreground"
                              title={formatAgentTabTooltip(sess, statusTitle)}
                            >
                              <span className="inline-flex items-center gap-2 font-mono">
                                <span
                                  className={cn(
                                    "h-2 w-2 rounded-full transition-colors",
                                    dotClassName
                                  )}
                                  title={statusTitle}
                                />
                                {tabLabel}
                              </span>
                            </td>
                            <td className="px-4 py-2.5">
                              <span className="inline-flex items-center gap-1.5 text-foreground/90">
                                <IconComp className="h-3.5 w-3.5 text-primary" />
                                {getProfileLabel(sess.profile)}
                              </span>
                            </td>
                            <td className="px-4 py-2.5 font-mono text-muted-foreground">
                              {sess.cwd}
                            </td>
                            <td className="px-4 py-2.5 font-mono text-muted-foreground">
                              PID {sess.pid} • {sess.cols}×{sess.rows}
                            </td>
                            <td className="px-4 py-2.5 text-muted-foreground">
                              {sess.user_email}
                            </td>
                            <td className="px-4 py-2.5 text-right">
                              <div className="inline-flex items-center justify-end gap-1.5">
                                <Button
                                  type="button"
                                  size="sm"
                                  variant="outline"
                                  onClick={() => {
                                    setActiveSessionId(sess.id);
                                    navigate(getSliceRouteForProfile(sess.profile));
                                  }}
                                  className="h-7 px-2.5 text-xs"
                                >
                                  Abrir Terminal
                                </Button>
                                <Button
                                  type="button"
                                  size="sm"
                                  variant="ghost"
                                  onClick={(e) => onRequestCloseSession(sess, idx, e)}
                                  className="h-7 px-2 text-xs text-destructive hover:bg-destructive/15"
                                >
                                  <IconPower className="h-3.5 w-3.5" />
                                </Button>
                              </div>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </DataTableCard>
          </div>
        </>
      )}

      {modalsSlot}
    </div>
  );
};
