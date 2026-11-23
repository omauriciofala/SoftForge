import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import type { DevTask } from "../DevTasksView";
import { InterviewWorkspaceModal } from "../InterviewWorkspaceModal";

describe("InterviewWorkspaceModal — Chat Vinculado, Compilação e Promoção para Plano", () => {
  const baseTask: DevTask = {
    id: "task-iv-1",
    task_number: 220,
    code: "WT6-CEF",
    formatted_number: "WT6-CEF",
    slice_name: "dev_tasks",
    workspace_id: "ws-1",
    project_id: null,
    title: "Assistente de entrevista",
    instruction: "Implementar fluxo de entrevista com compilação e autoavaliação.",
    description: "Implementar fluxo de entrevista com compilação e autoavaliação.",
    interview_summary: null,
    plan_markdown: null,
    execution_prompt: null,
    self_evaluation: null,
    domain_target: "softforge.redepronta.com",
    task_type: "feature",
    priority: "medium",
    status: "interview",
    target_files: [],
    acceptance_criteria: [],
    verification_command: null,
    verification_output: null,
    git_branch: null,
    assigned_agent: "antigravity",
    created_by_id: null,
    created_at: "2026-11-23T00:00:00Z",
    updated_at: "2026-11-23T00:00:00Z",
    subtasks_total: 0,
    subtasks_completed: 0,
    subtasks: [],
    notes: [],
  };

  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    cleanup();
  });

  it("conversa no Chat vinculado, compila para a aba Compilação, gera rascunho de plano, avalia e promove via /plan", async () => {
    const encoder = new TextEncoder();
    const ssePayload = [
      `event: meta\ndata: ${JSON.stringify({
        user_message: {
          id: "msg-u1",
          conversation_id: "conv-1",
          workspace_id: "ws-1",
          role: "user",
          content: "Qual o recorte principal?",
          created_at: "2026-11-23T12:00:00Z",
        },
      })}\n\n`,
      `event: delta\ndata: ${JSON.stringify({ text: "Definir objetivo e " })}\n\n`,
      `event: done\ndata: ${JSON.stringify({
        conversation: { id: "conv-1", workspace_id: "ws-1", user_id: "u-1", title: "Entrevista WT6-CEF" },
        user_message: {
          id: "msg-u1",
          conversation_id: "conv-1",
          workspace_id: "ws-1",
          role: "user",
          content: "Qual o recorte principal?",
          created_at: "2026-11-23T12:00:00Z",
        },
        assistant_message: {
          id: "msg-a1",
          conversation_id: "conv-1",
          workspace_id: "ws-1",
          role: "assistant",
          content: "Definir objetivo e arquivos-alvo.",
          model: "gpt-4o-mini",
          created_at: "2026-11-23T12:00:01Z",
        },
        active_source: "catalog",
        knowledge_sources: [],
      })}\n\n`,
    ].join("");

    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue({
      ok: true,
      body: new ReadableStream({
        start(controller) {
          controller.enqueue(encoder.encode(ssePayload));
          controller.close();
        },
      }),
    } as Response);

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/ai-chat/conversations")) {
        return { data: [] } as never;
      }
      return { data: {} } as never;
    });

    const compiledMd =
      "## Objetivo\n- Assistente de entrevista em 2 abas.\n\n" +
      "## Contexto\n- Pipeline 1-6 do SoftForge.\n\n" +
      "## Arquivos e Áreas Afetadas\n- `apps/api/src/slices/dev_tasks/interview.py`\n\n" +
      "## Critérios de Aceite\n- Promover somente via /plan.\n\n" +
      "## Verificação\n- `python3 tools/scripts/verify.py`";

    const selfEval = {
      score: 95,
      readiness: "ready" as const,
      can_promote_to_plan: true,
      estimated_tokens: 180,
      checks: [
        { id: "target_files", label: "Arquivos-Alvo", status: "pass" as const, detail: "1 caminho" },
      ],
      open_questions: [],
      warnings: [],
      evaluated_at: "2026-11-23T12:02:00Z",
    };

    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockImplementation(async (url: string) => {
      if (url.endsWith("/ai-chat/conversations")) {
        return {
          data: {
            id: "conv-1",
            workspace_id: "ws-1",
            user_id: "u-1",
            title: "Entrevista WT6-CEF",
            dev_task_id: baseTask.id,
            created_at: "2026-11-23T12:00:00Z",
            updated_at: "2026-11-23T12:00:00Z",
            messages: [],
          },
        } as never;
      }
      if (url.endsWith("/interview/compile")) {
        return {
          data: {
            task: { ...baseTask, interview_summary: compiledMd, self_evaluation: selfEval },
            compiled_markdown: compiledMd,
            conversation_id: "conv-1",
            messages_used: 2,
            used_llm: false,
            curation: { raw_tokens: 240, compiled_tokens: 110, tokens_saved: 130, reduction_pct: 54.2 },
            self_evaluation: selfEval,
          },
        } as never;
      }
      if (url.endsWith("/interview/draft-plan")) {
        return {
          data: {
            plan_markdown: "# Plano WT6-CEF\n- Etapa 1",
            target_files: ["apps/api/src/slices/dev_tasks/interview.py"],
            acceptance_criteria: ["Promover somente via /plan."],
            verification_command: "python3 tools/scripts/verify.py",
            execution_prompt: "[WT6-CEF] Implementar assistente em 2 abas.",
            used_llm: false,
            curation: { raw_tokens: 110, compiled_tokens: 45, tokens_saved: 65, reduction_pct: 59.1 },
            self_evaluation: selfEval,
          },
        } as never;
      }
      if (url.endsWith("/self-evaluate")) {
        return { data: selfEval } as never;
      }
      if (url.endsWith("/plan")) {
        return {
          data: {
            ...baseTask,
            status: "planned",
            interview_summary: compiledMd,
            plan_markdown: "# Plano WT6-CEF\n- Etapa 1",
            execution_prompt: "[WT6-CEF] Implementar assistente em 2 abas.",
            self_evaluation: selfEval,
          },
        } as never;
      }
      return { data: {} } as never;
    });

    const patchSpy = vi.spyOn(AXIOS_INSTANCE, "patch").mockResolvedValue({
      data: { ...baseTask, interview_summary: `${compiledMd}\n- Nota` },
    } as never);

    const onClose = vi.fn();
    const onTaskUpdated = vi.fn();

    render(
      <InterviewWorkspaceModal
        open={true}
        workspaceId="ws-1"
        task={baseTask}
        onClose={onClose}
        onTaskUpdated={onTaskUpdated}
      />
    );

    expect(await screen.findByTestId("interview-tab-chat")).toBeInTheDocument();
    expect(screen.getByTestId("interview-tab-compilation")).toBeInTheDocument();

    // Enviar mensagem no Chat -> cria conversa com dev_task_id e consome SSE
    const chatBox = await screen.findByLabelText("Responder ou questionar o assistente");
    fireEvent.change(chatBox, { target: { value: "Qual o recorte principal?" } });
    fireEvent.click(screen.getByRole("button", { name: "Enviar" }));

    expect(await screen.findByText("Definir objetivo e arquivos-alvo.")).toBeInTheDocument();
    expect(fetchSpy).toHaveBeenCalledWith(
      expect.stringContaining("/ai-chat/conversations/conv-1/messages/stream"),
      expect.objectContaining({ method: "POST" })
    );

    // Clicar em Compilar -> chama /interview/compile e muda para aba Compilação
    fireEvent.click(screen.getByTestId("interview-compile-btn"));

    const compilationEditor = (await screen.findByLabelText(
      "Compilação estruturada da entrevista (interview_summary)"
    )) as HTMLTextAreaElement;
    expect(compilationEditor.value).toContain("Assistente de entrevista em 2 abas.");
    expect(screen.getByTestId("interview-score-indicator").textContent).toContain("95/100");

    // Editar compilação e salvar (PATCH /dev-tasks/{id})
    fireEvent.change(compilationEditor, { target: { value: `${compiledMd}\n- Nota` } });
    fireEvent.click(screen.getByRole("button", { name: "Salvar" }));
    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/dev-tasks/task-iv-1",
        { interview_summary: `${compiledMd}\n- Nota` }
      );
    });

    // Gerar Plano exclusivamente da compilação -> exibe Autoavaliação e formulário revisável
    fireEvent.click(screen.getByTestId("interview-draft-plan-btn"));
    expect(await screen.findByTestId("interview-self-eval-card")).toBeInTheDocument();
    expect(
      (screen.getByLabelText("Comando de Verificação (Guardrail)") as HTMLInputElement).value
    ).toBe("python3 tools/scripts/verify.py");

    // Fechar Plano -> chama POST /plan e promove tarefa para 3. Plano
    fireEvent.click(screen.getByTestId("interview-promote-plan-btn"));
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/dev-tasks/task-iv-1/plan",
        expect.objectContaining({
          target_files: ["apps/api/src/slices/dev_tasks/interview.py"],
          acceptance_criteria: ["Promover somente via /plan."],
          verification_command: "python3 tools/scripts/verify.py",
          execution_prompt: "[WT6-CEF] Implementar assistente em 2 abas.",
        })
      );
      expect(onTaskUpdated).toHaveBeenCalledWith(
        expect.objectContaining({ status: "planned" })
      );
      expect(onClose).toHaveBeenCalled();
    });
  });
});
