import { describe, expect, it } from "vitest";
import { resolveSliceSettings } from "@/features/settings-registry";
import { compactPromptForTokenEconomy, estimatePromptTokens } from "../TerminalView";
import {
  type TerminalSessionItem,
  extractTaskCode,
  formatAgentTabTooltip,
  formatDisplayTabLabel,
  getTerminalCloseTabTooltip,
  getTerminalEmptyStateMessage,
  getTerminalSpawnButtonLabel,
  getTerminalSpawnButtonTooltip,
  isOpenDevTaskStatus,
  normalizeSessionsSequentialTitles,
} from "../terminalUtils";

describe("Terminal — SliceSettingsContribution autodiscovery", () => {
  it("resolve presets e bloco informativo de terminal_agy, terminal_claude, terminal_codex e terminal_opencode", () => {
    const agy = resolveSliceSettings("terminal_agy");
    expect(agy.paramPresets.map((p) => p.key)).toEqual([
      "default_cwd",
      "skip_permissions",
    ]);
    expect(agy.topBlockRenderers).toHaveLength(1);

    const claude = resolveSliceSettings("terminal_claude");
    expect(claude.paramPresets.map((p) => p.key)).toEqual([
      "default_cwd",
      "skip_permissions",
    ]);
    expect(claude.topBlockRenderers).toHaveLength(1);

    const codex = resolveSliceSettings("terminal_codex");
    expect(codex.paramPresets.map((p) => p.key)).toEqual([
      "default_cwd",
      "skip_permissions",
    ]);
    expect(codex.topBlockRenderers).toHaveLength(1);

    const opencode = resolveSliceSettings("terminal_opencode");
    expect(opencode.paramPresets.map((p) => p.key)).toEqual([
      "default_cwd",
      "skip_permissions",
    ]);
    expect(opencode.topBlockRenderers).toHaveLength(1);
  });
});

describe("Editor de Prompt — Curadoria e Economia de Tokens", () => {
  it("retorna 0 tokens para prompt vazio ou apenas espaços", () => {
    expect(estimatePromptTokens("")).toBe(0);
    expect(estimatePromptTokens("   \n\t  ")).toBe(0);
  });

  it("calcula estimativa coerente de tokens para um prompt técnico", () => {
    const prompt =
      "/grill-me em https://dev-softforge.redepronta.com/app/terminal/agy implemente um modal Editor de Prompt para economizar tokens.";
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
      "Objetivo:   Implementar   o   Editor de Prompt   no terminal Agy.   ",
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
        "Objetivo: Implementar o Editor de Prompt no terminal Agy.",
        "",
        "Restrições: Não alterar produção diretamente.",
      ].join("\n")
    );
    expect(result.savedChars).toBeGreaterThan(20);
    expect(result.savedTokens).toBeGreaterThanOrEqual(1);
  });
});

describe("Abas de Agentes (XXX-XXX) vs Console (#01, #02)", () => {
  const baseSession = (
    overrides: Partial<TerminalSessionItem>
  ): TerminalSessionItem => ({
    id: "sess-1",
    workspace_id: "ws-1",
    user_id: "u-1",
    user_email: "mol@redepronta.com",
    profile: "agy",
    title: "K7M-9P2",
    cwd: "/var/www/dev-softforge.redepronta.com",
    cols: 120,
    rows: 34,
    pid: 1234,
    is_alive: true,
    created_at: 1000,
    last_activity_at: 1000,
    attached_clients: 1,
    execution_target: "host",
    ...overrides,
  });

  it("valida códigos puros XXX-XXX sem caracteres ambíguos", () => {
    expect(extractTaskCode("K7M-9P2")).toBe("K7M-9P2");
    expect(extractTaskCode("#k7m-9p2")).toBe("K7M-9P2");
    expect(extractTaskCode("O0I-1AA")).toBeNull();
    expect(extractTaskCode("#01")).toBeNull();
  });

  it("preserva XXX-XXX em agy/hermes/claude/codex/opencode e mantém #01, #02 no Console", () => {
    const normalized = normalizeSessionsSequentialTitles([
      baseSession({
        id: "agy-1",
        profile: "agy",
        title: "K7M-9P2",
        task_code: "K7M-9P2",
        created_at: 10,
      }),
      baseSession({
        id: "hermes-1",
        profile: "hermes",
        title: "R3D-7F8",
        task_code: "R3D-7F8",
        created_at: 20,
      }),
      baseSession({
        id: "claude-1",
        profile: "claude",
        title: "V8C-AU8",
        task_code: "V8C-AU8",
        created_at: 25,
      }),
      baseSession({
        id: "codex-1",
        profile: "codex",
        title: "AUP-FLK",
        task_code: "AUP-FLK",
        created_at: 28,
      }),
      baseSession({
        id: "opencode-1",
        profile: "opencode",
        title: "NBM-RYQ",
        task_code: "NBM-RYQ",
        created_at: 29,
      }),
      baseSession({
        id: "bash-1",
        profile: "host_bash",
        title: "Bash Host",
        created_at: 30,
      }),
      baseSession({
        id: "bash-2",
        profile: "container_shell",
        title: "Container",
        created_at: 40,
      }),
    ]);

    expect(formatDisplayTabLabel(normalized[0], 0)).toBe("K7M-9P2");
    expect(formatDisplayTabLabel(normalized[1], 1)).toBe("R3D-7F8");
    expect(formatDisplayTabLabel(normalized[2], 2)).toBe("V8C-AU8");
    expect(formatDisplayTabLabel(normalized[3], 3)).toBe("AUP-FLK");
    expect(formatDisplayTabLabel(normalized[4], 4)).toBe("NBM-RYQ");
    expect(formatDisplayTabLabel(normalized[5], 5)).toBe("#01");
    expect(formatDisplayTabLabel(normalized[6], 6)).toBe("#02");
  });

  it("exige modal de fechamento apenas para interview e in_progress (fecha livremente em planned, review e completed)", () => {
    expect(isOpenDevTaskStatus("interview")).toBe(true);
    expect(isOpenDevTaskStatus("in_progress")).toBe(true);
    expect(isOpenDevTaskStatus("planned")).toBe(false);
    expect(isOpenDevTaskStatus("todo")).toBe(false);
    expect(isOpenDevTaskStatus("review")).toBe(false);
    expect(isOpenDevTaskStatus("completed")).toBe(false);
    expect(isOpenDevTaskStatus("blocked")).toBe(false);
    expect(isOpenDevTaskStatus(null)).toBe(false);
  });

  it("gera tooltip contextual para aba provisória vs tarefa salva", () => {
    const provisional = baseSession({
      profile: "agy",
      title: "K7M-9P2",
      task_code: "K7M-9P2",
      task_persisted: false,
    });
    const persisted = baseSession({
      profile: "hermes",
      title: "R3D-7F8",
      task_code: "R3D-7F8",
      task_persisted: true,
      task_title: "Corrigir fila do worker",
      task_status: "in_progress",
    });

    expect(formatAgentTabTooltip(provisional, "Liberado para usar (PID 1234)")).toContain(
      "Prévia K7M-9P2"
    );
    expect(formatAgentTabTooltip(persisted, "Trabalhando... (PID 1234)")).toContain(
      "Tarefa R3D-7F8 (Em Execução) — Corrigir fila do worker"
    );
  });

  it("padroniza botões, tooltips e mensagens de estado vazio como '+ Tarefa' nos Agentes TUI e '+ Aba' no Console", () => {
    expect(getTerminalSpawnButtonLabel("hermes")).toBe("Tarefa");
    expect(getTerminalSpawnButtonLabel("agy")).toBe("Tarefa");
    expect(getTerminalSpawnButtonLabel("claude")).toBe("Tarefa");
    expect(getTerminalSpawnButtonLabel("codex")).toBe("Tarefa");
    expect(getTerminalSpawnButtonLabel("opencode")).toBe("Tarefa");
    expect(getTerminalSpawnButtonLabel("console")).toBe("Aba");

    expect(getTerminalEmptyStateMessage("hermes", "Hermes", false)).toBe(
      "Nenhuma tarefa aberta em Hermes."
    );
    expect(getTerminalEmptyStateMessage("agy", "Gemini (Agy)", false)).toBe(
      "Nenhuma tarefa aberta em Gemini (Agy)."
    );
    expect(getTerminalEmptyStateMessage("claude", "Claude", false)).toBe(
      "Nenhuma tarefa aberta em Claude."
    );
    expect(getTerminalEmptyStateMessage("codex", "Codex", false)).toBe(
      "Nenhuma tarefa aberta em Codex."
    );
    expect(getTerminalEmptyStateMessage("opencode", "OpenCode", false)).toBe(
      "Nenhuma tarefa aberta em OpenCode."
    );
    expect(getTerminalEmptyStateMessage("hermes", "Hermes", true)).toBe(
      "Iniciando tarefa de Hermes..."
    );
    expect(getTerminalEmptyStateMessage("console", "Console", false)).toBe(
      "Nenhuma aba aberta em Console."
    );
    expect(getTerminalEmptyStateMessage("console", "Console", true)).toBe(
      "Iniciando sessão #01 de Console..."
    );

    const existingConsole = [
      baseSession({
        id: "bash-1",
        profile: "host_bash",
        title: "#01",
        created_at: 30,
      }),
    ];
    expect(
      getTerminalSpawnButtonTooltip("hermes", "Hermes", existingConsole)
    ).toBe("Abrir nova tarefa de Hermes com código único");
    expect(
      getTerminalSpawnButtonTooltip("agy", "Gemini (Agy)", existingConsole)
    ).toBe("Abrir nova tarefa de Gemini (Agy) com código único");
    expect(
      getTerminalSpawnButtonTooltip("claude", "Claude", existingConsole)
    ).toBe("Abrir nova tarefa de Claude com código único");
    expect(
      getTerminalSpawnButtonTooltip("codex", "Codex", existingConsole)
    ).toBe("Abrir nova tarefa de Codex com código único");
    expect(
      getTerminalSpawnButtonTooltip("opencode", "OpenCode", existingConsole)
    ).toBe("Abrir nova tarefa de OpenCode com código único");
    expect(
      getTerminalSpawnButtonTooltip("console", "Console", existingConsole)
    ).toBe("Abrir nova aba #02 de Console");

    expect(getTerminalCloseTabTooltip("hermes", "K7M-9P2")).toBe(
      "Encerrar tarefa K7M-9P2"
    );
    expect(getTerminalCloseTabTooltip("agy", "K7M-9P2")).toBe(
      "Encerrar tarefa K7M-9P2"
    );
    expect(getTerminalCloseTabTooltip("claude", "V8C-AU8")).toBe(
      "Encerrar tarefa V8C-AU8"
    );
    expect(getTerminalCloseTabTooltip("codex", "AUP-FLK")).toBe(
      "Encerrar tarefa AUP-FLK"
    );
    expect(getTerminalCloseTabTooltip("opencode", "NBM-RYQ")).toBe(
      "Encerrar tarefa NBM-RYQ"
    );
    expect(getTerminalCloseTabTooltip("console", "#01")).toBe(
      "Encerrar aba #01"
    );
  });
});
