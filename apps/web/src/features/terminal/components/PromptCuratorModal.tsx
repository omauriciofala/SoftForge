import React from "react";
import {
  IconCheck,
  IconCopy,
  IconEdit,
  IconPlayerPlay,
  IconPlus,
  IconSparkles,
  IconTerminal2,
  IconTrash,
  IconX,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { Modal } from "@/components/ui/modal";
import { cn } from "@/lib/utils";
import {
  PROMPT_SLASH_SHORTCUTS,
  PROMPT_STRUCTURE_BLOCKS,
  type PromptHistoryEntry,
  type TerminalAppSlice,
  type TerminalSessionItem,
  type TerminalSnippetCategory,
  type TerminalSnippetItem,
  estimatePromptTokens,
  formatDisplayTabLabel,
  getDefaultProfileForSlice,
  getProfileIcon,
  getProfileLabel,
} from "../terminalUtils";

interface PromptCuratorModalProps {
  open: boolean;
  activeSession: TerminalSessionItem | null;
  activeSlice: TerminalAppSlice;
  visibleSessions: TerminalSessionItem[];
  snippets: TerminalSnippetItem[];
  promptDraft: string;
  setPromptDraft: React.Dispatch<React.SetStateAction<string>>;
  promptTextareaRef: React.RefObject<HTMLTextAreaElement>;
  promptSideTab: "favorites" | "history";
  setPromptSideTab: (tab: "favorites" | "history") => void;
  promptSideSearch: string;
  setPromptSideSearch: (search: string) => void;
  promptHistory: PromptHistoryEntry[];
  promptSavedFeedback: string | null;
  setPromptSavedFeedback: (feedback: string | null) => void;
  promptTokensSavedTotal: number;
  showSaveFavoriteForm: boolean;
  setShowSaveFavoriteForm: React.Dispatch<React.SetStateAction<boolean>>;
  quickFavoriteTitle: string;
  setQuickFavoriteTitle: (title: string) => void;
  quickFavoriteCategory: TerminalSnippetCategory;
  setQuickFavoriteCategory: (cat: TerminalSnippetCategory) => void;
  isQuickSavingFavorite: boolean;
  isSendingPrompt: boolean;
  onClose: () => void;
  onCompactDraft: () => void;
  onToggleSlashCommand: (cmd: string) => void;
  onAppendPromptBlock: (template: string) => void;
  onSaveDraftAsFavorite: () => void;
  onClearPromptHistory: () => void;
  onSendCuratedPrompt: (executeImmediately: boolean) => void;
}

export const PromptCuratorModal: React.FC<PromptCuratorModalProps> = ({
  open,
  activeSession,
  activeSlice,
  visibleSessions,
  snippets,
  promptDraft,
  setPromptDraft,
  promptTextareaRef,
  promptSideTab,
  setPromptSideTab,
  promptSideSearch,
  setPromptSideSearch,
  promptHistory,
  promptSavedFeedback,
  setPromptSavedFeedback,
  promptTokensSavedTotal,
  showSaveFavoriteForm,
  setShowSaveFavoriteForm,
  quickFavoriteTitle,
  setQuickFavoriteTitle,
  quickFavoriteCategory,
  setQuickFavoriteCategory,
  isQuickSavingFavorite,
  isSendingPrompt,
  onClose,
  onCompactDraft,
  onToggleSlashCommand,
  onAppendPromptBlock,
  onSaveDraftAsFavorite,
  onClearPromptHistory,
  onSendCuratedPrompt,
}) => {
  const lastSelectionRef = React.useRef<{ start: number; end: number }>({
    start: 0,
    end: 0,
  });

  React.useEffect(() => {
    if (open) {
      const len = promptDraft.length;
      lastSelectionRef.current = { start: len, end: len };
    }
    // Só inicializa a seleção ao abrir o modal para preservar o cursor durante a redação
  }, [open]);

  const syncTextareaSelection = React.useCallback(() => {
    const el = promptTextareaRef.current;
    if (!el) return;
    lastSelectionRef.current = {
      start: typeof el.selectionStart === "number" ? el.selectionStart : el.value.length,
      end: typeof el.selectionEnd === "number" ? el.selectionEnd : el.value.length,
    };
  }, [promptTextareaRef]);

  const insertTextAtCursor = React.useCallback(
    (snippetText: string) => {
      if (!promptDraft.trim()) {
        const nextPos = snippetText.length;
        lastSelectionRef.current = { start: nextPos, end: nextPos };
        setPromptDraft(snippetText);
        requestAnimationFrame(() => {
          const targetEl = promptTextareaRef.current;
          if (targetEl) {
            targetEl.focus();
            targetEl.setSelectionRange(nextPos, nextPos);
          }
        });
        return;
      }

      const el = promptTextareaRef.current;
      const len = promptDraft.length;
      const rawStart =
        el && document.activeElement === el && typeof el.selectionStart === "number"
          ? el.selectionStart
          : lastSelectionRef.current.start;
      const rawEnd =
        el && document.activeElement === el && typeof el.selectionEnd === "number"
          ? el.selectionEnd
          : lastSelectionRef.current.end;
      const start = Math.max(0, Math.min(len, rawStart));
      const end = Math.max(start, Math.min(len, rawEnd));

      const nextValue = promptDraft.slice(0, start) + snippetText + promptDraft.slice(end);
      const nextPos = start + snippetText.length;
      lastSelectionRef.current = { start: nextPos, end: nextPos };
      setPromptDraft(nextValue);

      requestAnimationFrame(() => {
        const targetEl = promptTextareaRef.current;
        if (targetEl) {
          targetEl.focus();
          targetEl.setSelectionRange(nextPos, nextPos);
        }
      });
    },
    [promptDraft, promptTextareaRef, setPromptDraft]
  );

  if (!open) return null;

  const targetProf = activeSession?.profile || getDefaultProfileForSlice(activeSlice);
  const targetExecutorLabel =
    targetProf === "hermes"
      ? "Hermes Agent"
      : targetProf === "agy"
        ? "Gemini (Agy)"
        : targetProf === "claude"
          ? "Claude"
          : targetProf === "codex"
            ? "Codex"
            : targetProf === "opencode"
              ? "OpenCode"
              : "Console (Bash)";
  const TargetIcon = getProfileIcon(targetProf);

  const charCount = promptDraft.length;
  const trimmedPrompt = promptDraft.trim();
  const wordCount = trimmedPrompt
    ? trimmedPrompt.split(/\s+/).filter(Boolean).length
    : 0;
  const lineCount = promptDraft ? promptDraft.split(/\r?\n/).length : 1;
  const estimatedTokens = estimatePromptTokens(promptDraft);

  const sideQuery = promptSideSearch.trim().toLowerCase();
  const favoritePromptsForAgent = snippets.filter((s) => {
    if (
      (targetProf === "hermes" ||
        targetProf === "agy" ||
        targetProf === "claude" ||
        targetProf === "codex" ||
        targetProf === "opencode") &&
      s.target_profile !== targetProf
    ) {
      return false;
    }
    if (!sideQuery) return true;
    return (
      s.title.toLowerCase().includes(sideQuery) ||
      s.command.toLowerCase().includes(sideQuery) ||
      s.description.toLowerCase().includes(sideQuery)
    );
  });

  const filteredPromptHistory = promptHistory.filter((h) => {
    if (!sideQuery) return true;
    return h.prompt.toLowerCase().includes(sideQuery);
  });

  const activeTabNumberLabel = activeSession
    ? formatDisplayTabLabel(
        activeSession,
        Math.max(
          0,
          visibleSessions.findIndex((s) => s.id === activeSession.id)
        )
      )
    : "Nova Sessão";

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={`Editor de Prompt — ${targetExecutorLabel}`}
      subtitle="Redija, estruture e enxugue prompts para economizar tokens."
      icon={<IconEdit className="h-4 w-4" />}
      size="xl"
      allowFullscreenToggle
      subHeader={
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-md border border-border bg-card px-2.5 py-1 font-medium text-foreground">
              <TargetIcon className="h-3.5 w-3.5 text-primary" />
              <span>{targetExecutorLabel}</span>
              <span className="font-mono text-muted-foreground">
                ({activeTabNumberLabel})
              </span>
            </span>

            <span className="inline-flex items-center gap-1.5 rounded-md border border-primary/30 bg-primary/10 px-2.5 py-1 font-mono font-semibold text-primary">
              ~{estimatedTokens} tokens
            </span>

            <span className="text-[11px] text-muted-foreground">
              {wordCount} palavras • {charCount} caracteres • {lineCount}{" "}
              {lineCount === 1 ? "linha" : "linhas"}
            </span>

            {promptTokensSavedTotal > 0 && (
              <span className="inline-flex items-center gap-1 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[11px] font-medium text-emerald-600 dark:text-emerald-400">
                <IconCheck className="h-3 w-3" />
                Economia acumulada: -{promptTokensSavedTotal} ~tokens
              </span>
            )}
          </div>

          <div className="flex items-center gap-1.5">
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={!trimmedPrompt}
              onClick={onCompactDraft}
              className="h-7 gap-1.5 px-2.5 text-xs"
              title="Remove linhas vazias duplicadas, espaços excedentes e marcadores em branco para economizar tokens"
            >
              <IconSparkles className="h-3.5 w-3.5 text-primary" />
              <span>Enxugar Prompt (Economizar Tokens)</span>
            </Button>

            <Button
              type="button"
              size="sm"
              variant="ghost"
              disabled={!promptDraft}
              onClick={() => {
                void navigator.clipboard.writeText(promptDraft);
                setPromptSavedFeedback("Prompt copiado para a área de transferência!");
                window.setTimeout(() => setPromptSavedFeedback(null), 2200);
              }}
              className="h-7 px-2 text-xs text-muted-foreground hover:text-foreground"
              title="Copiar texto do editor"
            >
              <IconCopy className="mr-1 h-3.5 w-3.5" />
              Copiar
            </Button>

            <Button
              type="button"
              size="sm"
              variant="ghost"
              disabled={!promptDraft}
              onClick={() => setPromptDraft("")}
              className="h-7 px-2 text-xs text-muted-foreground hover:text-destructive"
              title="Limpar rascunho atual"
            >
              <IconTrash className="mr-1 h-3.5 w-3.5" />
              Limpar
            </Button>
          </div>
        </div>
      }
      footer={
        <>
          <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
            <span>
              Rascunho salvo automaticamente •{" "}
              <strong className="font-semibold text-foreground">Enter</strong> quebra linha •{" "}
              <strong className="font-semibold text-foreground">Ctrl+Enter</strong> insere no
              terminal
            </span>
            {promptSavedFeedback && (
              <span className="font-medium text-emerald-600 dark:text-emerald-400">
                • {promptSavedFeedback}
              </span>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={!trimmedPrompt || isSendingPrompt}
              onClick={() => onSendCuratedPrompt(false)}
              className="gap-1.5 text-xs"
              title="Insere o prompt curado no terminal ativo sem pressionar Enter, permitindo revisar antes de executar"
            >
              <IconTerminal2 className="h-3.5 w-3.5" />
              <span>Inserir no Terminal (Sem Enter)</span>
            </Button>

            <Button
              type="button"
              size="sm"
              disabled={!trimmedPrompt || isSendingPrompt}
              onClick={() => onSendCuratedPrompt(true)}
              className="gap-1.5 text-xs"
              title="Envia o prompt curado e pressiona Enter imediatamente no terminal"
            >
              <IconPlayerPlay className="h-3.5 w-3.5" />
              <span>
                {isSendingPrompt
                  ? "Enviando..."
                  : `Enviar com Enter (${targetExecutorLabel})`}
              </span>
            </Button>
          </div>
        </>
      }
    >
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="space-y-3 lg:col-span-7">
          <div className="rounded-lg border border-border bg-muted/20 p-3 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-1">
              <span className="text-[11px] font-semibold text-foreground">
                1. Fluxo / Slash Command (1 clique para prefixar ou alternar)
              </span>
              <span className="text-[10px] text-muted-foreground">
                Direciona o modo de raciocínio do agente
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              {PROMPT_SLASH_SHORTCUTS.map((item) => {
                const isPrefixActive =
                  trimmedPrompt === item.command ||
                  trimmedPrompt.startsWith(`${item.command} `);
                return (
                  <button
                    key={item.command}
                    type="button"
                    onClick={() => onToggleSlashCommand(item.command)}
                    title={item.description}
                    className={cn(
                      "inline-flex items-center gap-1 rounded-md border px-2.5 py-1 font-mono text-xs transition",
                      isPrefixActive
                        ? "border-primary bg-primary text-primary-foreground font-semibold shadow-2xs"
                        : "border-border bg-background text-foreground hover:border-primary/50 hover:bg-muted"
                    )}
                  >
                    <span>{item.label}</span>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-muted/15 px-3 py-2">
            <span className="text-[11px] font-medium text-muted-foreground">
              2. Estruturar prompt enxuto:
            </span>
            <div className="flex flex-wrap items-center gap-1.5">
              {PROMPT_STRUCTURE_BLOCKS.map((blk) => (
                <button
                  key={blk.id}
                  type="button"
                  onClick={() => onAppendPromptBlock(blk.template)}
                  title={blk.tooltip}
                  className="rounded border border-border bg-background px-2 py-1 text-[11px] font-medium text-foreground transition hover:border-primary/40 hover:text-primary"
                >
                  {blk.label}
                </button>
              ))}
            </div>
          </div>

          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <label
                htmlFor="softforge-prompt-editor-textarea"
                className="text-xs font-semibold text-foreground"
              >
                3. Redação e Curadoria do Prompt
              </label>
              <button
                type="button"
                onClick={() => setShowSaveFavoriteForm((prev) => !prev)}
                disabled={!trimmedPrompt}
                className="inline-flex items-center gap-1 text-[11px] font-semibold text-primary hover:underline disabled:opacity-40"
              >
                <IconPlus className="h-3.5 w-3.5" />
                <span>Favoritar Prompt</span>
              </button>
            </div>

            <textarea
              id="softforge-prompt-editor-textarea"
              ref={promptTextareaRef}
              rows={12}
              value={promptDraft}
              onChange={(e) => {
                setPromptDraft(e.target.value);
                syncTextareaSelection();
              }}
              onSelect={syncTextareaSelection}
              onKeyUp={syncTextareaSelection}
              onMouseUp={syncTextareaSelection}
              onFocus={syncTextareaSelection}
              onKeyDown={(e) => {
                if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
                  e.preventDefault();
                  if (e.shiftKey) {
                    onSendCuratedPrompt(true);
                  } else {
                    onSendCuratedPrompt(false);
                  }
                }
              }}
              placeholder={`Redija ou cole aqui seu prompt para ${targetExecutorLabel}...\n\nDica: Use Enter livremente para organizar em múltiplas linhas sem disparar no terminal.\nQuando terminar de curar, clique em "Inserir no Terminal" (ou Ctrl+Enter) ou "Enviar com Enter".`}
              className="w-full min-h-[260px] resize-y rounded-lg border border-input bg-background p-3.5 font-mono text-xs leading-relaxed text-foreground placeholder:text-muted-foreground focus:border-primary focus:outline-hidden shadow-inner"
            />
          </div>

          {showSaveFavoriteForm && (
            <div className="rounded-lg border border-primary/30 bg-primary/5 p-3 space-y-2.5">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-foreground">
                  Salvar Prompt Curado nos Favoritos ({targetExecutorLabel})
                </span>
                <button
                  type="button"
                  onClick={() => setShowSaveFavoriteForm(false)}
                  className="rounded p-0.5 text-muted-foreground hover:text-foreground"
                >
                  <IconX className="h-3.5 w-3.5" />
                </button>
              </div>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                <div className="sm:col-span-2">
                  <ClearableInput
                    value={quickFavoriteTitle}
                    onChange={(e) => setQuickFavoriteTitle(e.target.value)}
                    onClear={() => setQuickFavoriteTitle("")}
                    placeholder="Título do prompt favorito (ex.: Auditar Fatia & Testes)"
                    className="h-8 text-xs"
                  />
                </div>
                <div>
                  <select
                    value={quickFavoriteCategory}
                    onChange={(e) =>
                      setQuickFavoriteCategory(
                        e.target.value as TerminalSnippetCategory
                      )
                    }
                    className="h-8 w-full rounded-md border border-input bg-background px-2 text-xs text-foreground focus:border-primary focus:outline-hidden"
                  >
                    <option value="custom">Customizado</option>
                    <option value="guardrails">Guardrails SoftForge</option>
                    <option value="git">Git & Versionamento</option>
                    <option value="docker">Docker & Containers</option>
                    <option value="servidor">Servidor agy1</option>
                    <option value="obsidian">Segundo Cérebro (Obsidian)</option>
                  </select>
                </div>
              </div>
              <div className="flex justify-end gap-2">
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => setShowSaveFavoriteForm(false)}
                  className="h-7 text-xs"
                >
                  Cancelar
                </Button>
                <Button
                  type="button"
                  size="sm"
                  disabled={
                    isQuickSavingFavorite || !quickFavoriteTitle.trim() || !trimmedPrompt
                  }
                  onClick={onSaveDraftAsFavorite}
                  className="h-7 text-xs"
                >
                  {isQuickSavingFavorite ? "Salvando..." : "Salvar"}
                </Button>
              </div>
            </div>
          )}
        </div>

        <div className="flex flex-col rounded-lg border border-border bg-muted/15 overflow-hidden lg:col-span-5">
          <div className="border-b border-border bg-card p-3 space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <div className="inline-flex rounded-md border border-border bg-background p-0.5">
                <button
                  type="button"
                  onClick={() => setPromptSideTab("favorites")}
                  className={cn(
                    "rounded px-2.5 py-1 text-[11px] font-medium transition",
                    promptSideTab === "favorites"
                      ? "bg-primary text-primary-foreground"
                      : "text-muted-foreground hover:text-foreground"
                  )}
                >
                  Prompts Favoritos ({favoritePromptsForAgent.length})
                </button>
                <button
                  type="button"
                  onClick={() => setPromptSideTab("history")}
                  className={cn(
                    "rounded px-2.5 py-1 text-[11px] font-medium transition",
                    promptSideTab === "history"
                      ? "bg-primary text-primary-foreground"
                      : "text-muted-foreground hover:text-foreground"
                  )}
                >
                  Histórico ({filteredPromptHistory.length})
                </button>
              </div>

              {promptSideTab === "history" && promptHistory.length > 0 && (
                <button
                  type="button"
                  onClick={onClearPromptHistory}
                  className="text-[11px] text-muted-foreground hover:text-destructive"
                >
                  Limpar histórico
                </button>
              )}
            </div>

            <ClearableInput
              value={promptSideSearch}
              onChange={(e) => setPromptSideSearch(e.target.value)}
              onClear={() => setPromptSideSearch("")}
              placeholder={
                promptSideTab === "favorites"
                  ? "Buscar nos prompts favoritos..."
                  : "Buscar no histórico de prompts enviados..."
              }
              className="h-8 text-xs"
            />
          </div>

          <div className="flex-1 overflow-y-auto max-h-[380px] p-3 space-y-2.5">
            {promptSideTab === "favorites" ? (
              favoritePromptsForAgent.length === 0 ? (
                <div className="rounded-lg border border-dashed border-border p-5 text-center space-y-2">
                  <p className="text-xs font-medium text-foreground">
                    Nenhum prompt favorito encontrado
                  </p>
                  <p className="text-[11px] text-muted-foreground">
                    Redija um prompt à esquerda e clique em &ldquo;Salvar nos Prompts
                    Favoritos&rdquo; para reutilizar com 1 clique.
                  </p>
                </div>
              ) : (
                favoritePromptsForAgent.map((snip) => {
                  const snipTokens = estimatePromptTokens(snip.command);
                  return (
                    <div
                      key={snip.id}
                      className="rounded-lg border border-border bg-card p-3 shadow-2xs transition hover:border-primary/40 space-y-2"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <h4 className="truncate text-xs font-semibold text-foreground">
                            {snip.title}
                          </h4>
                          {snip.description && (
                            <p className="mt-0.5 line-clamp-1 text-[11px] text-muted-foreground">
                              {snip.description}
                            </p>
                          )}
                        </div>
                        <span className="shrink-0 rounded bg-muted px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground">
                          ~{snipTokens} tok
                        </span>
                      </div>

                      <div className="rounded border border-border bg-muted/40 px-2.5 py-1.5 font-mono text-[11px] text-foreground">
                        <code className="line-clamp-3 whitespace-pre-wrap break-all">
                          {snip.command}
                        </code>
                      </div>

                      <div className="flex items-center justify-end gap-1.5">
                        <Button
                          type="button"
                          size="sm"
                          onClick={() => insertTextAtCursor(snip.command)}
                          className="h-7 px-2.5 text-[11px]"
                          title="Insere este prompt na posição atual do cursor no editor (ou carrega completo se vazio)"
                        >
                          Inserir no Cursor
                        </Button>
                      </div>
                    </div>
                  );
                })
              )
            ) : filteredPromptHistory.length === 0 ? (
              <div className="rounded-lg border border-dashed border-border p-5 text-center space-y-1.5">
                <p className="text-xs font-medium text-foreground">
                  Histórico de prompts vazio
                </p>
                <p className="text-[11px] text-muted-foreground">
                  Os prompts que você enviar por este editor ficarão registrados aqui para
                  reutilização rápida.
                </p>
              </div>
            ) : (
              filteredPromptHistory.map((item) => (
                <div
                  key={item.id}
                  className="rounded-lg border border-border bg-card p-3 shadow-2xs transition hover:border-primary/40 space-y-2"
                >
                  <div className="flex items-center justify-between gap-2 text-[10px] text-muted-foreground">
                    <span>
                      {new Date(item.sent_at).toLocaleTimeString("pt-BR", {
                        hour: "2-digit",
                        minute: "2-digit",
                      })}{" "}
                      • {getProfileLabel(item.target_profile)}
                    </span>
                    <span className="font-mono font-medium text-primary">
                      ~{item.estimated_tokens} tok
                    </span>
                  </div>

                  <div className="rounded border border-border bg-muted/40 px-2.5 py-1.5 font-mono text-[11px] text-foreground">
                    <code className="line-clamp-3 whitespace-pre-wrap break-all">
                      {item.prompt}
                    </code>
                  </div>

                  <div className="flex items-center justify-end gap-1.5">
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      onClick={() => insertTextAtCursor(item.prompt)}
                      className="h-7 px-2.5 text-[11px]"
                      title="Insere este prompt do histórico na posição atual do cursor no editor (ou carrega completo se vazio)"
                    >
                      Inserir no Cursor
                    </Button>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </Modal>
  );
};
