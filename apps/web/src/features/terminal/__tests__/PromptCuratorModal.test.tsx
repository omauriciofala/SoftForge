import { useRef, useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { PromptCuratorModal } from "../components/PromptCuratorModal";
import type { PromptHistoryEntry, TerminalSnippetItem } from "../terminalUtils";

afterEach(() => {
  cleanup();
});

const OPENCODE_SNIPPETS: TerminalSnippetItem[] = [
  {
    id: "snip-oc-1",
    workspace_id: "ws-1",
    title: "Auditar UI",
    command: "/skill sf-entrevista",
    description: "Inicia entrevista no OpenCode",
    category: "guardrails",
    target_profile: "opencode",
    cwd: "/var/www/dev-softforge.redepronta.com",
    auto_execute: false,
    is_builtin: true,
    created_at: 1000,
  },
  {
    id: "snip-agy-1",
    workspace_id: "ws-1",
    title: "Snippet de outro agente",
    command: "comando-agy",
    description: "Não deve aparecer na aba opencode",
    category: "guardrails",
    target_profile: "agy",
    cwd: "/var/www/dev-softforge.redepronta.com",
    auto_execute: false,
    is_builtin: true,
    created_at: 1000,
  },
];

const SAMPLE_HISTORY: PromptHistoryEntry[] = [
  {
    id: "hist-1",
    prompt: "TEXTO_HIST",
    target_profile: "opencode",
    estimated_tokens: 4,
    char_count: 10,
    sent_at: 1732200000000,
    executed_immediately: true,
  },
];

function PromptCuratorHarness({ initialDraft = "" }: { initialDraft?: string }) {
  const [promptDraft, setPromptDraft] = useState(initialDraft);
  const [promptSideTab, setPromptSideTab] = useState<"favorites" | "history">("favorites");
  const [promptSideSearch, setPromptSideSearch] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  return (
    <PromptCuratorModal
      open={true}
      activeSession={{
        id: "sess-oc-1",
        workspace_id: "ws-1",
        user_id: "u-1",
        user_email: "mol@redepronta.com",
        profile: "opencode",
        title: "NBM-RYQ",
        cwd: "/var/www/dev-softforge.redepronta.com",
        cols: 120,
        rows: 34,
        pid: 1234,
        is_alive: true,
        created_at: 1000,
        last_activity_at: 1000,
        attached_clients: 1,
        execution_target: "host",
        task_code: "NBM-RYQ",
      }}
      activeSlice="opencode"
      visibleSessions={[]}
      snippets={OPENCODE_SNIPPETS}
      promptDraft={promptDraft}
      setPromptDraft={setPromptDraft}
      promptTextareaRef={textareaRef}
      promptSideTab={promptSideTab}
      setPromptSideTab={setPromptSideTab}
      promptSideSearch={promptSideSearch}
      setPromptSideSearch={setPromptSideSearch}
      promptHistory={SAMPLE_HISTORY}
      promptSavedFeedback={null}
      setPromptSavedFeedback={vi.fn()}
      promptTokensSavedTotal={0}
      showSaveFavoriteForm={false}
      setShowSaveFavoriteForm={vi.fn()}
      quickFavoriteTitle=""
      setQuickFavoriteTitle={vi.fn()}
      quickFavoriteCategory="custom"
      setQuickFavoriteCategory={vi.fn()}
      isQuickSavingFavorite={false}
      isSendingPrompt={false}
      onClose={vi.fn()}
      onCompactDraft={vi.fn()}
      onToggleSlashCommand={vi.fn()}
      onAppendPromptBlock={vi.fn()}
      onSaveDraftAsFavorite={vi.fn()}
      onClearPromptHistory={vi.fn()}
      onSendCuratedPrompt={vi.fn()}
    />
  );
}

describe("PromptCuratorModal — OpenCode, remoção de Fechar e Inserir no Cursor", () => {
  it("omite Fechar (Manter Rascunho), identifica OpenCode e unifica Favoritos/Histórico em Inserir no Cursor", () => {
    render(<PromptCuratorHarness initialDraft="" />);

    expect(screen.queryByRole("button", { name: /Fechar \(Manter Rascunho\)/i })).toBeNull();
    expect(screen.getByRole("button", { name: /Inserir no Terminal \(Sem Enter\)/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Enviar com Enter \(OpenCode\)/i })).toBeInTheDocument();

    // Favoritos filtra apenas opencode e não exibe os botões antigos
    expect(screen.getByText("Auditar UI")).toBeInTheDocument();
    expect(screen.queryByText("Snippet de outro agente")).toBeNull();
    expect(screen.queryByRole("button", { name: /\+ Anexar/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /Carregar no Editor/i })).toBeNull();

    const insertBtn = screen.getByRole("button", { name: "Inserir no Cursor" });
    fireEvent.click(insertBtn);

    const textarea = screen.getByLabelText(/Redação e Curadoria do Prompt/i) as HTMLTextAreaElement;
    expect(textarea.value).toBe("/skill sf-entrevista");

    // Muda rascunho para "Inicio Fim" e posiciona cursor no índice 7 (logo após "Inicio ")
    fireEvent.change(textarea, { target: { value: "Inicio Fim" } });
    textarea.focus();
    textarea.setSelectionRange(7, 7);
    fireEvent.select(textarea);

    fireEvent.click(screen.getByRole("button", { name: "Inserir no Cursor" }));
    expect(textarea.value).toBe("Inicio /skill sf-entrevistaFim");

    // Alterna para Histórico e verifica substituição na seleção atual [7, 10]
    fireEvent.click(screen.getByRole("button", { name: /Histórico \(1\)/i }));
    expect(screen.queryByRole("button", { name: /Reutilizar no Editor/i })).toBeNull();

    fireEvent.change(textarea, { target: { value: "Inicio Fim" } });
    textarea.focus();
    textarea.setSelectionRange(7, 10);
    fireEvent.select(textarea);

    fireEvent.click(screen.getByRole("button", { name: "Inserir no Cursor" }));
    expect(textarea.value).toBe("Inicio TEXTO_HIST");
  });
});
