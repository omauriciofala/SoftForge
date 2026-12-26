import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import type { DevTask } from "../DevTasksView";
import { InterviewWorkspaceModal } from "../InterviewWorkspaceModal";

vi.mock("@/features/terminal/components/EmbeddedTerminalPane", async () => {
  const React = await import("react");
  return {
    EmbeddedTerminalPane: React.forwardRef(
      (
        props: {
          sessionId: string | null;
          profile?: string;
          onStatusChange?: (status: "connected") => void;
          onActivityChange?: (sid: string, state: "idle" | "working") => void;
          onChangeAgent?: () => void;
        },
        ref: React.Ref<unknown>
      ) => {
        React.useImperativeHandle(ref, () => ({
          sendRawInput: vi.fn(),
          copySelection: vi.fn().mockResolvedValue(true),
          pasteClipboard: vi.fn().mockResolvedValue(true),
          fit: vi.fn(),
          focus: vi.fn(),
          reconnect: vi.fn(),
          getSelection: vi.fn().mockReturnValue(""),
          getDimensions: vi.fn().mockReturnValue({ cols: 120, rows: 34 }),
        }));
        React.useEffect(() => {
          props.onStatusChange?.("connected");
        }, [props.sessionId]);
        return (
          <div data-testid={`mock-iv-xterm-${props.profile || "unknown"}-${props.sessionId}`}>
            <button
              type="button"
              onClick={() => props.sessionId && props.onActivityChange?.(props.sessionId, "working")}
            >
              Simular working TUI
            </button>
            {props.onChangeAgent && (
              <button type="button" onClick={props.onChangeAgent}>
                Trocar Agente Mock
              </button>
            )}
          </div>
        );
      }
    ),
  };
});

describe("InterviewWorkspaceModal — Terminal TUI, Chat Vinculado, Compilação e Promoção para Plano", () => {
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
    domain_target: "sf.redepronta.com",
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

    expect(await screen.findByTestId("interview-tab-terminal")).toHaveAttribute(
      "aria-selected",
      "true"
    );
    expect(screen.getByTestId("interview-tab-chat")).toBeInTheDocument();
    expect(screen.getByTestId("interview-tab-compilation")).toBeInTheDocument();

    // Alterna para aba Chat -> envia mensagem com dev_task_id e consome SSE
    fireEvent.click(screen.getByTestId("interview-tab-chat"));
    const chatBox = await screen.findByLabelText("Responder ou questionar o assistente");
    fireEvent.change(chatBox, { target: { value: "Qual o recorte principal?" } });
    fireEvent.click(screen.getByRole("button", { name: "Enviar" }));

    expect(await screen.findByText("Definir objetivo e arquivos-alvo.")).toBeInTheDocument();
    expect(screen.getByTestId("chat-feed-scroll-container")).toBeInTheDocument();
    const userMsgEl = document.querySelector('[data-chat-message-id="msg-u1"]');
    expect(userMsgEl?.firstElementChild?.className).toContain("bg-primary/10");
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

  it("aba Terminal TUI: exibe 5 agentes, inicia PTY efêmero, sobrevive à troca de abas, bloqueia Esc, compila transcrição e confirma working ao fechar", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/ai-chat/conversations")) {
        return { data: [] } as never;
      }
      if (url.endsWith(`/dev-tasks/${baseTask.id}`)) {
        return { data: baseTask } as never;
      }
      return { data: {} } as never;
    });

    const compiledMd =
      "## Objetivo\n- Entrevista TUI concluída.\n\n## Arquivos e Áreas Afetadas\n- `apps/web/src/features/dev_tasks/InterviewWorkspaceModal.tsx`\n\n## Critérios de Aceite\n- Manter 3 abas.\n\n## Verificação\n- `python3 tools/scripts/verify.py`";

    const selfEval = {
      score: 90,
      readiness: "ready" as const,
      can_promote_to_plan: true,
      estimated_tokens: 120,
      checks: [],
      open_questions: [],
      warnings: [],
      evaluated_at: "2026-11-24T02:00:00Z",
    };

    const postSpy = vi
      .spyOn(AXIOS_INSTANCE, "post")
      .mockImplementation(async (url: string) => {
        if (url.endsWith("/interview/terminal")) {
          return {
            data: {
              task: baseTask,
              session_id: "iv-sess-1",
              agent_profile: "claude",
              cwd: "/var/www/dev-sf.redepronta.com",
              prompt_preview: "Entrevista técnica estilo /grill-me...",
            },
          } as never;
        }
        if (url.endsWith("/interview/compile")) {
          return {
            data: {
              task: { ...baseTask, interview_summary: compiledMd, self_evaluation: selfEval },
              compiled_markdown: compiledMd,
              conversation_id: null,
              messages_used: 0,
              used_llm: false,
              curation: {
                raw_tokens: 200,
                compiled_tokens: 100,
                tokens_saved: 100,
                reduction_pct: 50.0,
              },
              self_evaluation: selfEval,
            },
          } as never;
        }
        return { data: {} } as never;
      });

    const deleteSpy = vi
      .spyOn(AXIOS_INSTANCE, "delete")
      .mockResolvedValue({ data: {} } as never);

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

    // Pré-início exibe exatamente os 5 seletores de agente + Iniciar
    expect(await screen.findByTestId("interview-tui-prestart")).toBeInTheDocument();
    for (const agentId of ["agy", "claude", "codex", "opencode", "hermes"]) {
      expect(screen.getByTestId(`interview-agent-option-${agentId}`)).toBeInTheDocument();
    }

    fireEvent.click(screen.getByTestId("interview-agent-option-claude"));
    fireEvent.click(screen.getByTestId("interview-tui-start-btn"));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/dev-tasks/task-iv-1/interview/terminal",
        expect.objectContaining({ agent_profile: "claude", cols: 120, rows: 34 })
      );
    });

    expect(await screen.findByTestId("mock-iv-xterm-claude-iv-sess-1")).toBeInTheDocument();

    // Alternar para Chat e Compilação mantém o pane TUI vivo montado no DOM
    fireEvent.click(screen.getByTestId("interview-tab-chat"));
    expect(screen.getByTestId("mock-iv-xterm-claude-iv-sess-1")).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("interview-tab-terminal"));

    // Esc não fecha modal com TUI ativa
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).not.toHaveBeenCalled();

    // Compilar direto da aba Terminal TUI envia terminal_session_id
    fireEvent.click(screen.getByTestId("interview-compile-btn"));
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/dev-tasks/task-iv-1/interview/compile",
        expect.objectContaining({ terminal_session_id: "iv-sess-1" })
      );
    });

    // Simula agente working -> fechar modal exige confirmação e encerra sessão PTY ao confirmar
    fireEvent.click(screen.getByTestId("interview-tab-terminal"));
    fireEvent.click(screen.getByText("Simular working TUI"));
    fireEvent.click(screen.getByTestId("interview-modal-close-btn"));
    expect(await screen.findByTestId("interview-tui-working-confirm")).toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();

    fireEvent.click(screen.getByTestId("interview-tui-confirm-stop-btn"));
    await waitFor(() => {
      expect(deleteSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/terminal/sessions/iv-sess-1"
      );
      expect(onClose).toHaveBeenCalled();
    });
  });

  it("exibe erro amigável com atalhos para Chat e Compilação quando POST /interview/terminal retorna 403", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({ data: [] } as never);
    vi.spyOn(AXIOS_INSTANCE, "post").mockRejectedValue({
      response: { status: 403, data: { detail: "Forbidden" } },
    });

    render(
      <InterviewWorkspaceModal
        open={true}
        workspaceId="ws-1"
        task={baseTask}
        onClose={vi.fn()}
        onTaskUpdated={vi.fn()}
      />
    );

    fireEvent.click(await screen.findByTestId("interview-tui-start-btn"));
    expect(await screen.findByTestId("interview-tui-error")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Usar Chat" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Ir para Compilação" })).toBeInTheDocument();
  });

  it("aba Chat exibe assistente vinculado de Tarefas de IA, envia assistant_id na conversa e mostra aviso quando vazio", async () => {
    const encoder = new TextEncoder();
    const ssePayload = `event: done\ndata: ${JSON.stringify({
      conversation: { id: "conv-asst-1", workspace_id: "ws-1", user_id: "u-1", title: "Entrevista" },
      user_message: {
        id: "m-u1",
        conversation_id: "conv-asst-1",
        workspace_id: "ws-1",
        role: "user",
        content: "Pergunta inicial",
        created_at: "2026-11-25T10:00:00Z",
      },
      assistant_message: {
        id: "m-a1",
        conversation_id: "conv-asst-1",
        workspace_id: "ws-1",
        role: "assistant",
        content: "Resposta com Arquiteto Tasks.",
        model: "anthropic/claude-3.5-sonnet",
        created_at: "2026-11-25T10:00:01Z",
      },
      active_source: "catalog",
      knowledge_sources: [],
    })}\n\n`;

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
      if (url.includes("/ai-chat/conversations")) return { data: [] } as never;
      if (url.includes("/ai-assistants")) {
        return {
          data: [
            {
              id: "asst-dt-1",
              name: "Arquiteto Tasks",
              model_override: "anthropic/claude-3.5-sonnet",
              is_default: true,
            },
          ],
        } as never;
      }
      return { data: {} } as never;
    });

    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({
      data: {
        id: "conv-asst-1",
        workspace_id: "ws-1",
        user_id: "u-1",
        title: "Entrevista",
        dev_task_id: baseTask.id,
        assistant_id: "asst-dt-1",
        created_at: "2026-11-25T10:00:00Z",
        updated_at: "2026-11-25T10:00:00Z",
        messages: [],
      },
    } as never);

    render(
      <InterviewWorkspaceModal
        open={true}
        workspaceId="ws-1"
        task={{ ...baseTask, assistant_id: "asst-dt-1", assistant_name: "Arquiteto Tasks" }}
        initialTab="chat"
        onClose={vi.fn()}
        onTaskUpdated={vi.fn()}
      />
    );

    const banner = await screen.findByTestId("interview-active-assistant-banner");
    expect(banner.textContent).toContain("Arquiteto Tasks");
    // O modelo só aparece depois que /ai-assistants responde; antes disso o banner usa os dados da tarefa.
    await waitFor(() =>
      expect(screen.getByTestId("interview-active-assistant-banner").textContent).toContain(
        "anthropic/claude-3.5-sonnet"
      )
    );

    const chatBox = await screen.findByLabelText("Responder ou questionar o assistente");
    fireEvent.change(chatBox, { target: { value: "Pergunta inicial" } });
    fireEvent.click(screen.getByRole("button", { name: "Enviar" }));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/ai-chat/conversations",
        expect.objectContaining({
          dev_task_id: baseTask.id,
          assistant_id: "asst-dt-1",
        })
      );
      expect(fetchSpy).toHaveBeenCalledWith(
        expect.stringContaining("/messages/stream"),
        expect.objectContaining({
          body: expect.stringContaining('"assistant_id":"asst-dt-1"'),
        })
      );
    });

    cleanup();
    vi.restoreAllMocks();
    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({ data: [] } as never);

    render(
      <InterviewWorkspaceModal
        open={true}
        workspaceId="ws-1"
        task={{ ...baseTask, assistant_id: null, assistant_name: null }}
        initialTab="chat"
        onClose={vi.fn()}
        onTaskUpdated={vi.fn()}
      />
    );

    const notice = await screen.findByTestId("interview-no-assistant-notice");
    expect(notice.textContent).toContain("Tarefas de IA");
    expect(screen.getByRole("link", { name: "Configurar em /ia/assistentes" })).toHaveAttribute(
      "href",
      "/ia/assistentes"
    );
  });

  it("exibe toggle 'Retomar conversa anterior' na aba Terminal TUI quando há agent_conversation_id salvo e repassa resume_conversation", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({ data: [] } as never);
    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({
      data: {
        task: { ...baseTask, agent_profile: "codex", agent_conversation_id: "codex-iv-12345678" },
        session_id: "pty-iv-resume-1",
        agent_profile: "codex",
        cwd: "/var/www/dev-sf.redepronta.com",
        prompt_preview: "...",
      },
    } as never);

    render(
      <InterviewWorkspaceModal
        open={true}
        workspaceId="ws-1"
        task={{
          ...baseTask,
          agent_profile: "codex",
          agent_conversation_id: "codex-iv-12345678",
        }}
        initialTab="terminal"
        onClose={vi.fn()}
        onTaskUpdated={vi.fn()}
      />
    );

    const checkbox = (await screen.findByTestId(
      "interview-tui-resume-checkbox"
    )) as HTMLInputElement;
    expect(checkbox.checked).toBe(true);

    // Desmarcar para iniciar limpa -> envia resume_conversation: false
    fireEvent.click(checkbox);
    expect(checkbox.checked).toBe(false);

    fireEvent.click(screen.getByTestId("interview-tui-start-btn"));
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/dev-tasks/task-iv-1/interview/terminal",
        expect.objectContaining({
          agent_profile: "codex",
          resume_conversation: false,
        })
      );
    });
  });
});
