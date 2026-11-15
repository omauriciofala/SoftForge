import { describe, expect, it } from "vitest";
import { resolveSliceSettings } from "@/features/settings-registry";
import {
  compactPromptForTokenEconomy,
  estimatePromptTokens,
} from "../TerminalView";

describe("Terminal — SliceSettingsContribution autodiscovery", () => {
  it("resolve presets e bloco informativo de terminal_agy", () => {
    const agy = resolveSliceSettings("terminal_agy");
    expect(agy.paramPresets.map((p) => p.key)).toEqual([
      "default_cwd",
      "skip_permissions",
    ]);
    expect(agy.topBlockRenderers).toHaveLength(1);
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
