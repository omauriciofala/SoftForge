import React, { useEffect, useState } from "react";
import { IconAlertTriangle, IconCheck, IconMessages } from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import type { DevTask } from "./DevTasksView";
import { answerQuestion, type AnswerQuestionResponse } from "./interviewApi";

export interface AnswerQuestionModalProps {
  open: boolean;
  workspaceId: string;
  task: DevTask | null;
  question: string | null;
  onClose: () => void;
  onAnswered: (result: AnswerQuestionResponse) => void;
}

function extractApiError(err: unknown, fallback: string): string {
  if (err && typeof err === "object") {
    const resp = (
      err as {
        response?: { data?: { message?: string; detail?: string } };
      }
    ).response;
    const msg = resp?.data?.message || resp?.data?.detail;
    if (typeof msg === "string" && msg.trim()) {
      return msg.trim();
    }
  }
  if (err instanceof Error && err.message.trim()) {
    return err.message.trim();
  }
  return fallback;
}

export const AnswerQuestionModal: React.FC<AnswerQuestionModalProps> = ({
  open,
  workspaceId,
  task,
  question,
  onClose,
  onAnswered,
}) => {
  const [answer, setAnswer] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  useEffect(() => {
    if (!open) return;
    setAnswer("");
    setErrorMsg(null);
  }, [open, question, task?.id]);

  const trimmed = answer.trim();
  const isInterviewStage = task?.status === "interview";

  const handleSubmit = async () => {
    if (!workspaceId || !task || !question || !trimmed || trimmed.length > 260 || isSubmitting) {
      return;
    }
    setIsSubmitting(true);
    setErrorMsg(null);
    try {
      const result = await answerQuestion(workspaceId, task.id, {
        question,
        answer: trimmed,
      });
      onAnswered(result);
      onClose();
    } catch (err: unknown) {
      setErrorMsg(
        extractApiError(err, "Não foi possível registrar a resposta na Compilação.")
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="md"
      icon={<IconMessages size={18} />}
      title="Responder Pergunta em Aberto"
      subtitle={
        task
          ? `${task.formatted_number || task.code || ""} — ${task.title}`.slice(0, 65)
          : "Registrar decisão na Compilação"
      }
      footer={
        <>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={onClose}
            disabled={isSubmitting}
            className="h-8 text-xs"
          >
            Cancelar
          </Button>
          <Button
            type="button"
            size="sm"
            data-testid="answer-question-submit-btn"
            disabled={isSubmitting || !trimmed || answer.length > 260}
            onClick={() => void handleSubmit()}
            className="h-8 text-xs gap-1.5"
          >
            <IconCheck size={14} />
            <span>{isSubmitting ? "Salvando..." : "Salvar"}</span>
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        {errorMsg && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
          >
            <IconAlertTriangle size={14} className="shrink-0 mt-0.5" />
            <span>{errorMsg}</span>
          </div>
        )}

        <div className="space-y-1.5">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
            Pergunta em Aberto
          </div>
          <div
            data-testid="answer-question-prompt"
            className="rounded-md border border-border bg-muted/40 px-3 py-2.5 text-xs text-foreground whitespace-pre-wrap break-words"
          >
            {question || ""}
          </div>
        </div>

        {task && !isInterviewStage && (
          <div
            data-testid="answer-question-reopen-hint"
            className="flex items-start gap-2 rounded-md border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-800 dark:text-amber-200"
          >
            <IconAlertTriangle size={14} className="shrink-0 mt-0.5 text-amber-500" />
            <span>
              Esta tarefa será reaberta para <strong>2. Entrevista</strong> preservando o plano
              existente para revisão manual.
            </span>
          </div>
        )}

        <div className="space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <label
              htmlFor="answer-question-textarea"
              className="block text-xs font-medium text-foreground"
            >
              Resposta / Decisão
            </label>
            <span
              data-testid="answer-question-counter"
              className="font-mono text-[11px] text-muted-foreground tabular-nums"
            >
              {answer.length}/260
            </span>
          </div>
          <textarea
            id="answer-question-textarea"
            rows={4}
            maxLength={260}
            value={answer}
            onChange={(e) => setAnswer(e.target.value)}
            disabled={isSubmitting}
            placeholder="Registre a decisão objetiva para fechar esta pendência..."
            className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs text-foreground placeholder:text-muted-foreground focus:border-primary focus:outline-hidden resize-y"
          />
        </div>
      </div>
    </Modal>
  );
};
