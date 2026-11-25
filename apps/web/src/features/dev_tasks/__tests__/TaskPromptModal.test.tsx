import { describe, expect, it, vi, beforeEach } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { TaskPromptModal } from "../TaskPromptModal";
import {
  compactPromptForTokenEconomy,
  deriveTaskTitleFromPrompt,
  estimatePromptTokens,
} from "../promptEditorUtils";

describe("Editor de Prompt (dev_tasks) — Curadoria e Economia de Tokens", () => {
  it("retorna 0 tokens para prompt vazio ou apenas espaços", () => {
    expect(estimatePromptTokens("")).toBe(0);
    expect(estimatePromptTokens("   \n\t  ")).toBe(0);
  });

  it("calcula estimativa coerente de tokens para um prompt técnico", () => {
    const prompt =
      "/grill-me em https://dev-softforge.redepronta.com/ia/tarefas/todas implemente o modal Editor de Prompt para economizar tokens.";
    const tokens = estimatePromptTokens(prompt);
    expect(tokens).toBeGreaterThan(15);
    expect(tokens).toBeLessThan(60);
  });

  it("enxuga múltiplas quebras de linha, espaços redundantes e blocos vazios contabilizando economia", () => {
    const noisyPrompt = [
      "/plan   ",
      "",
      "",
      "",
      "Objetivo:   Implementar   o   Editor de Prompt   em /ia/tarefas.   ",
      "Contexto/Arquivos:   ",
      "-   ",
      "",
      "",
      "Restrições:   Não alterar produção diretamente.   ",
    ].join("\n");

    const result = compactPromptForTokenEconomy(noisyPrompt);

    expect(result.text).toBe(
      [
        "/plan",
        "",
        "Objetivo: Implementar o Editor de Prompt em /ia/tarefas.",
        "",
        "Restrições: Não alterar produção diretamente.",
      ].join("\n")
    );
    expect(result.savedChars).toBeGreaterThan(20);
    expect(result.savedTokens).toBeGreaterThanOrEqual(1);
  });

  it("deriva título conciso e limpo da 1ª linha do prompt com fallback seguro", () => {
    expect(deriveTaskTitleFromPrompt("Objetivo: Criar filtro no painel\nRestrições: sem quebra")).toBe(
      "Criar filtro no painel"
    );
    expect(deriveTaskTitleFromPrompt("#   Ajustar botão na topbar")).toBe(
      "Ajustar botão na topbar"
    );
    expect(deriveTaskTitleFromPrompt("   ")).toBe("Nova tarefa");
    const longLine = "a".repeat(150);
    const derived = deriveTaskTitleFromPrompt(longLine);
    expect(derived.length).toBeLessThanOrEqual(120);
    expect(derived.endsWith("...")).toBe(true);
  });
});

describe("<TaskPromptModal /> — Abertura limpa em 1. Aberta", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it("abre sempre limpo sem Favoritos, Histórico ou Slash Commands e salva em 1. Aberta (new) com título derivado", async () => {
    window.localStorage.setItem("softforge_prompt_editor_draft_ws-1_todas", "Rascunho antigo");

    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValueOnce({
      data: {
        id: "task-new-1",
        code: "ABC-234",
        task_number: 224,
        formatted_number: "ABC-234",
        title: "Implementar relatório de vendas",
        instruction: "Objetivo: Implementar relatório de vendas",
        status: "new",
      },
    } as never);
    const onClose = vi.fn();
    const onSaved = vi.fn();

    const { rerender } = render(
      <TaskPromptModal
        open={true}
        workspaceId="ws-1"
        onClose={onClose}
        onSaved={onSaved}
      />
    );

    const titleInput = screen.getByLabelText("Título (opcional)") as HTMLInputElement;
    const promptTextarea = screen.getByLabelText("Prompt da Tarefa") as HTMLTextAreaElement;

    expect(titleInput.value).toBe("");
    expect(promptTextarea.value).toBe("");
    expect(screen.getByTestId("task-prompt-stage-pill").textContent).toBe("1. Aberta");
    expect(screen.getByTestId("task-prompt-tokens").textContent).toBe("~0 tokens");

    // Garante ausência de Favoritos, Histórico e Slash Commands
    expect(screen.queryByText(/Prompts Favoritos/i)).toBeNull();
    expect(screen.queryByText(/Histórico/i)).toBeNull();
    expect(screen.queryByText("/grill-me")).toBeNull();

    // Testa Blocos de Estrutura + Enxugar Prompt
    fireEvent.click(screen.getByRole("button", { name: "Objetivo" }));
    expect(promptTextarea.value).toBe("Objetivo: ");

    fireEvent.change(promptTextarea, {
      target: {
        value:
          "Objetivo:   Implementar relatório de vendas   \n\n\nRestrições:   ",
      },
    });
    expect(screen.getByTestId("task-prompt-tokens").textContent).not.toBe("~0 tokens");

    fireEvent.click(screen.getByRole("button", { name: "Enxugar Prompt" }));
    expect(promptTextarea.value).toBe("Objetivo: Implementar relatório de vendas");

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Salvar" }));
    });

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/dev-tasks",
        expect.objectContaining({
          title: "Implementar relatório de vendas",
          instruction: "Objetivo: Implementar relatório de vendas",
          description: "Objetivo: Implementar relatório de vendas",
          slice_name: "core",
          task_type: "feature",
          priority: "medium",
          initial_status: "new",
        })
      );
    });
    expect(onSaved).toHaveBeenCalledTimes(1);
    expect(onClose).toHaveBeenCalledTimes(1);

    // Reabre em modo create -> garante que abre limpo novamente
    rerender(
      <TaskPromptModal
        open={false}
        workspaceId="ws-1"
        onClose={onClose}
        onSaved={onSaved}
      />
    );
    rerender(
      <TaskPromptModal
        open={true}
        workspaceId="ws-1"
        onClose={onClose}
        onSaved={onSaved}
      />
    );
    expect((screen.getByLabelText("Prompt da Tarefa") as HTMLTextAreaElement).value).toBe("");
    expect((screen.getByLabelText("Título (opcional)") as HTMLInputElement).value).toBe("");
  });

  it("carrega tarefa existente (draft/new) no modo edição, exibe pill adequada e envia PATCH", async () => {
    const patchSpy = vi.spyOn(AXIOS_INSTANCE, "patch").mockResolvedValueOnce({
      data: {
        id: "task-draft-2",
        code: "DEF-567",
        title: "Título editado",
        instruction: "Prompt editado",
        status: "draft",
      },
    } as never);
    const onClose = vi.fn();

    render(
      <TaskPromptModal
        open={true}
        workspaceId="ws-1"
        editingTask={{
          id: "task-draft-2",
          code: "DEF-567",
          title: "Título original",
          status: "draft",
          instruction: "Prompt original",
        }}
        onClose={onClose}
      />
    );

    expect(screen.getByTestId("task-prompt-stage-pill").textContent).toBe("1. Aberta · Rascunho");
    const titleInput = screen.getByLabelText("Título (opcional)") as HTMLInputElement;
    const promptTextarea = screen.getByLabelText("Prompt da Tarefa") as HTMLTextAreaElement;
    expect(titleInput.value).toBe("Título original");
    expect(promptTextarea.value).toBe("Prompt original");

    fireEvent.change(titleInput, { target: { value: "Título editado" } });
    fireEvent.change(promptTextarea, { target: { value: "Prompt editado" } });

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Salvar" }));
    });

    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/dev-tasks/task-draft-2",
        {
          title: "Título editado",
          instruction: "Prompt editado",
          description: "Prompt editado",
        }
      );
    });
    expect(onClose).toHaveBeenCalledTimes(1);

    cleanup();
    render(
      <TaskPromptModal
        open={true}
        workspaceId="ws-1"
        editingTask={{
          id: "task-new-2",
          code: "NEW-789",
          title: "Tarefa confirmada",
          status: "new",
          instruction: "Prompt da tarefa confirmada",
        }}
        onClose={onClose}
      />
    );
    expect(screen.getByTestId("task-prompt-stage-pill").textContent).toBe("1. Aberta");
  });

  it("exibe erro inline caso a API retorne HTTP 403 no ambiente DEV", async () => {
    vi.spyOn(AXIOS_INSTANCE, "post").mockRejectedValueOnce({
      response: {
        status: 403,
        data: {
          message: "Controlador Único ativo em produção.",
        },
      },
    });

    render(
      <TaskPromptModal
        open={true}
        workspaceId="ws-1"
        onClose={vi.fn()}
      />
    );

    fireEvent.change(screen.getByLabelText("Prompt da Tarefa"), {
      target: { value: "Objetivo: Testar erro inline" },
    });

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Salvar" }));
    });

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("Controlador Único ativo em produção.");
  });

  it("captura automaticamente o assistente padrão de Tarefas de IA, permite trocar no seletor e envia assistant_id", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValueOnce({
      data: [
        {
          id: "asst-sec-1",
          name: "Revisor Secundário",
          model_override: "openai/gpt-4o-mini",
          is_default: false,
        },
        {
          id: "asst-def-2",
          name: "Arquiteto DevTasks",
          model_override: "anthropic/claude-3.5-sonnet",
          is_default: true,
        },
      ],
    } as never);

    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValueOnce({
      data: {
        id: "task-asst-1",
        code: "TSK-100",
        title: "Tarefa com assistente",
        status: "new",
        assistant_id: "asst-sec-1",
        assistant_name: "Revisor Secundário",
      },
    } as never);

    render(
      <TaskPromptModal
        open={true}
        workspaceId="ws-1"
        onClose={vi.fn()}
      />
    );

    const asstField = await screen.findByTestId("task-prompt-assistant-field");
    expect(asstField.textContent).toContain("Arquiteto DevTasks");

    // Troca para o segundo assistente no dropdown
    const combo = asstField.querySelector("[role='combobox']") as HTMLElement;
    fireEvent.click(combo);
    fireEvent.click(await screen.findByText("Revisor Secundário"));

    fireEvent.change(screen.getByLabelText("Prompt da Tarefa"), {
      target: { value: "Objetivo: Validar envio do assistant_id selecionado" },
    });

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Salvar" }));
    });

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/dev-tasks",
        expect.objectContaining({
          assistant_id: "asst-sec-1",
          initial_status: "new",
        })
      );
    });
  });

  it("exibe aviso não-bloqueante com link para /ia/assistentes quando nenhum assistente está marcado para Tarefas de IA", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValueOnce({ data: [] } as never);
    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValueOnce({
      data: {
        id: "task-no-asst",
        code: "TSK-101",
        title: "Tarefa sem assistente",
        status: "new",
      },
    } as never);

    render(
      <TaskPromptModal
        open={true}
        workspaceId="ws-1"
        onClose={vi.fn()}
      />
    );

    const notice = await screen.findByTestId("task-prompt-no-assistant-notice");
    expect(notice.textContent).toContain("Tarefas de IA");
    const link = screen.getByRole("link", { name: "Configurar em /ia/assistentes" });
    expect(link).toHaveAttribute("href", "/ia/assistentes");

    fireEvent.change(screen.getByLabelText("Prompt da Tarefa"), {
      target: { value: "Objetivo: Permitir salvar mesmo sem assistente vinculado" },
    });

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Salvar" }));
    });

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/dev-tasks",
        expect.not.objectContaining({ assistant_id: expect.anything() })
      );
    });
  });
});
