import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  IconAlertTriangle,
  IconCheck,
  IconCopy,
  IconPencil,
  IconPlus,
  IconSparkles,
  IconTrash,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { Modal } from "@/components/ui/modal";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import {
  PROMPT_STRUCTURE_BLOCKS,
  compactPromptForTokenEconomy,
  deriveTaskTitleFromPrompt,
  estimatePromptTokens,
  resolveCurrentDomainTarget,
} from "./promptEditorUtils";

export interface TaskPromptEditable {
  id: string;
  code?: string;
  task_number?: number;
  formatted_number?: string;
  title: string;
  status?: string;
  instruction?: string | null;
  description?: string | null;
}

export interface TaskPromptModalProps {
  open: boolean;
  workspaceId: string;
  editingTask?: TaskPromptEditable | null;
  onClose: () => void;
  onSaved?: (savedTask: unknown) => void;
}

function extractApiErrorMessage(err: unknown, fallback: string): string {
  if (err && typeof err === "object") {
    const response = (err as { response?: { data?: { message?: string; detail?: string } } }).response;
    const msg = response?.data?.message || response?.data?.detail;
    if (typeof msg === "string" && msg.trim()) {
      return msg.trim();
    }
  }
  return fallback;
}

export const TaskPromptModal: React.FC<TaskPromptModalProps> = ({
  open,
  workspaceId,
  editingTask = null,
  onClose,
  onSaved,
}) => {
  const isEditMode = Boolean(editingTask);
  const [title, setTitle] = useState<string>("");
  const [prompt, setPrompt] = useState<string>("");
  const [tokensSavedTotal, setTokensSavedTotal] = useState<number>(0);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [copiedFeedback, setCopiedFeedback] = useState<boolean>(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState<boolean>(false);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    if (!open) return;
    if (editingTask) {
      setTitle(editingTask.title || "");
      setPrompt(editingTask.instruction ?? editingTask.description ?? "");
    } else {
      setTitle("");
      setPrompt("");
    }
    setTokensSavedTotal(0);
    setFeedback(null);
    setCopiedFeedback(false);
    setErrorMessage(null);
    window.requestAnimationFrame(() => {
      textareaRef.current?.focus();
    });
  }, [open, editingTask]);

  const metrics = useMemo(() => {
    const tokens = estimatePromptTokens(prompt);
    const trimmed = prompt.trim();
    const words = trimmed ? trimmed.split(/\s+/).filter(Boolean).length : 0;
    const chars = prompt.length;
    const lines = prompt ? prompt.replace(/\r\n?/g, "\n").split("\n").length : 0;
    return { tokens, words, chars, lines };
  }, [prompt]);

  const handleAppendBlock = useCallback((template: string) => {
    setPrompt((prev) => {
      const cleaned = prev.replace(/[ \t]+$/g, "");
      if (!cleaned) return template;
      const sep = cleaned.endsWith("\n") ? "" : "\n";
      return `${cleaned}${sep}${template}`;
    });
    window.requestAnimationFrame(() => {
      const el = textareaRef.current;
      if (!el) return;
      el.focus();
      el.selectionStart = el.value.length;
      el.selectionEnd = el.value.length;
    });
  }, []);

  const handleCompactPrompt = useCallback(() => {
    const result = compactPromptForTokenEconomy(prompt);
    setPrompt(result.text);
    if (result.savedChars > 0) {
      setTokensSavedTotal((prev) => prev + result.savedTokens);
      setFeedback(
        `Prompt enxugado: -${result.savedTokens} ~tokens (-${result.savedChars} caracteres)`
      );
    } else {
      setFeedback("O prompt já está enxuto e livre de ruídos.");
    }
    window.setTimeout(() => setFeedback(null), 3200);
  }, [prompt]);

  const handleCopyPrompt = useCallback(async () => {
    const cleanPrompt = prompt.trim();
    if (!cleanPrompt) return;
    try {
      await navigator.clipboard.writeText(cleanPrompt);
      setCopiedFeedback(true);
      window.setTimeout(() => setCopiedFeedback(false), 1800);
    } catch {
      setErrorMessage("Não foi possível copiar o prompt para a área de transferência.");
    }
  }, [prompt]);

  const handleClearPrompt = useCallback(() => {
    setPrompt("");
    setFeedback(null);
    setErrorMessage(null);
    window.requestAnimationFrame(() => {
      textareaRef.current?.focus();
    });
  }, []);

  const handleSave = useCallback(async () => {
    const cleanPrompt = prompt.trim();
    if (!workspaceId || !cleanPrompt || isSaving) return;

    const resolvedTitle = title.trim() || deriveTaskTitleFromPrompt(cleanPrompt);
    setIsSaving(true);
    setErrorMessage(null);

    try {
      const res = editingTask
        ? await AXIOS_INSTANCE.patch(
            `/api/v1/workspaces/${workspaceId}/dev-tasks/${editingTask.id}`,
            {
              title: resolvedTitle,
              instruction: cleanPrompt,
              description: cleanPrompt,
            }
          )
        : await AXIOS_INSTANCE.post(
            `/api/v1/workspaces/${workspaceId}/dev-tasks`,
            {
              title: resolvedTitle,
              instruction: cleanPrompt,
              description: cleanPrompt,
              slice_name: "core",
              task_type: "feature",
              priority: "medium",
              initial_status: "new",
              domain_target: resolveCurrentDomainTarget(),
            }
          );

      window.dispatchEvent(
        new CustomEvent("softforge:dev-tasks-changed", {
          detail: { workspaceId },
        })
      );
      onSaved?.(res.data);
      onClose();
    } catch (err: unknown) {
      setErrorMessage(
        extractApiErrorMessage(err, "Não foi possível salvar a tarefa em 1. Aberta.")
      );
    } finally {
      setIsSaving(false);
    }
  }, [prompt, workspaceId, isSaving, title, editingTask, onSaved, onClose]);

  const handleTextareaKeyDown = useCallback(
    (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
        e.preventDefault();
        void handleSave();
      }
    },
    [handleSave]
  );

  const taskRefLabel = editingTask?.formatted_number || editingTask?.code;
  const isEditingDraft = isEditMode && editingTask?.status === "draft";

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="xl"
      allowFullscreenToggle
      icon={<IconPencil size={18} />}
      title={
        isEditMode
          ? `Editar Tarefa ${taskRefLabel ? `(${taskRefLabel})` : ""} — Editor de Prompt`
          : "Nova Tarefa — Editor de Prompt"
      }
      subtitle={
        isEditingDraft
          ? "Edite o rascunho em 1. Aberta antes de confirmar e iniciar a entrevista."
          : "Salva em 1. Aberta (confirmada) pronta para iniciar a entrevista com o agente."
      }
      subHeader={
        <div className="flex flex-wrap items-center justify-between gap-2.5">
          <div className="flex flex-wrap items-center gap-2 text-[11px]">
            <span
              data-testid="task-prompt-stage-pill"
              className="inline-flex items-center gap-1.5 rounded border border-border bg-muted/40 px-2 py-0.5 font-medium text-foreground"
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${isEditingDraft ? "bg-slate-400" : "bg-indigo-500"}`}
              />
              <span>{isEditingDraft ? "1. Aberta · Rascunho" : "1. Aberta"}</span>
            </span>
            <span
              data-testid="task-prompt-tokens"
              className="font-mono font-semibold text-foreground tabular-nums"
            >
              ~{metrics.tokens} tokens
            </span>
            <span className="text-muted-foreground font-mono tabular-nums">
              {metrics.words} palavras • {metrics.chars} caracteres • {metrics.lines} linhas
            </span>
            {tokensSavedTotal > 0 && (
              <span className="font-mono text-emerald-600 dark:text-emerald-400">
                (-{tokensSavedTotal} ~tokens economizados)
              </span>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={!prompt.trim() || isSaving}
              onClick={handleCompactPrompt}
              className="h-7 gap-1 px-2.5 text-[11px]"
              title="Remove espaços redundantes, excesso de quebras e blocos vazios para economizar tokens"
            >
              <IconSparkles size={13} className="text-primary" />
              <span>Enxugar Prompt</span>
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={!prompt.trim() || isSaving}
              onClick={() => void handleCopyPrompt()}
              className="h-7 gap-1 px-2.5 text-[11px]"
              title="Copiar texto do prompt"
            >
              {copiedFeedback ? (
                <>
                  <IconCheck size={13} className="text-emerald-500" />
                  <span>Copiado</span>
                </>
              ) : (
                <>
                  <IconCopy size={13} />
                  <span>Copiar</span>
                </>
              )}
            </Button>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              disabled={!prompt || isSaving}
              onClick={handleClearPrompt}
              className="h-7 gap-1 px-2 text-[11px] text-muted-foreground hover:text-destructive"
              title="Limpar área do prompt"
            >
              <IconTrash size={13} />
              <span>Limpar</span>
            </Button>
          </div>
        </div>
      }
      footer={
        <>
          <div className="flex flex-wrap items-center gap-2 text-[11px]">
            <span className="font-mono text-muted-foreground">Ctrl+Enter para salvar</span>
            {feedback && (
              <span className="text-emerald-600 dark:text-emerald-400 font-medium">
                {feedback}
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={onClose}
              disabled={isSaving}
              className="h-8 text-xs"
            >
              Cancelar
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={isSaving || !prompt.trim()}
              onClick={() => void handleSave()}
              className="h-8 text-xs gap-1.5"
            >
              <IconPencil size={14} />
              <span>{isSaving ? "Salvando..." : "Salvar"}</span>
            </Button>
          </div>
        </>
      }
    >
      <div className="space-y-4">
        {errorMessage && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2.5 text-xs text-destructive"
          >
            <IconAlertTriangle size={15} className="shrink-0 mt-0.5" />
            <span>{errorMessage}</span>
          </div>
        )}

        <div className="space-y-1.5">
          <label
            htmlFor="task-prompt-title"
            className="block text-xs font-medium text-foreground"
          >
            Título (opcional)
          </label>
          <ClearableInput
            id="task-prompt-title"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            onClear={() => setTitle("")}
            disabled={isSaving}
            placeholder="Opcional — se vazio, será derivado automaticamente da 1ª linha do prompt"
          />
          <p className="text-[11px] text-muted-foreground">
            Deixe em branco para gerar um título automático a partir da primeira linha do prompt.
          </p>
        </div>

        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
              Blocos de Estrutura
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            {PROMPT_STRUCTURE_BLOCKS.map((block) => (
              <Button
                key={block.id}
                type="button"
                size="sm"
                variant="outline"
                disabled={isSaving}
                onClick={() => handleAppendBlock(block.template)}
                title={block.description}
                className="h-7 gap-1 px-2.5 text-[11px]"
              >
                <IconPlus size={12} className="text-primary" />
                <span>{block.label.replace(/^\+\s*/, "")}</span>
              </Button>
            ))}
          </div>
        </div>

        <div className="space-y-1.5">
          <label
            htmlFor="task-prompt-textarea"
            className="block text-xs font-medium text-foreground"
          >
            Prompt da Tarefa
          </label>
          <textarea
            id="task-prompt-textarea"
            ref={textareaRef}
            rows={12}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            onKeyDown={handleTextareaKeyDown}
            disabled={isSaving}
            placeholder="Descreva o objetivo, arquivos/rotas envolvidas, restrições e validação esperada..."
            className="w-full min-h-[260px] rounded-md border border-input bg-background px-3.5 py-2.5 font-mono text-xs leading-relaxed text-foreground placeholder:text-muted-foreground focus:border-primary focus:outline-hidden resize-y"
          />
        </div>
      </div>
    </Modal>
  );
};
