import { describe, expect, it } from "vitest";
import { SLICE_SETTINGS as PESSOAS_SETTINGS } from "@/features/pessoas_todas/settings";
import {
  getRegisteredSettingsContributions,
  resolveSliceSettings,
  slugifyIdentifier,
} from "@/features/settings-registry";

describe("settings-registry autodiscovery & Deletion Test", () => {
  it("descobre automaticamente os módulos settings.tsx via import.meta.glob", () => {
    const all = getRegisteredSettingsContributions();
    expect(all.length).toBeGreaterThanOrEqual(15);
  });

  it("resolve rotas auxiliares de Suprimentos incluindo /sup/justificativas", () => {
    const sup = resolveSliceSettings("suprimentos_inventario");
    expect(sup.auxiliaryRoutes.map((r) => r.href)).toContain("/sup/justificativas");
    expect(sup.auxiliaryRoutes).toHaveLength(6);
  });

  it("normaliza etapas e origens padrão para conversa_pipeline", () => {
    const pipe = resolveSliceSettings("conversa_pipeline");
    expect(pipe.auxiliaryLists.map((l) => l.paramKey)).toContain("loss_reasons");
    expect(pipe.auxCardRenderers.length).toBeGreaterThanOrEqual(1);
    expect(pipe.customModalRenderers.length).toBeGreaterThanOrEqual(1);

    let normalized: Record<string, any> = {};
    for (const fn of pipe.normalizeFunctions) {
      normalized = fn(normalized, "conversa_pipeline");
    }
    expect(Array.isArray(normalized.pipeline_stages)).toBe(true);
    expect(normalized.pipeline_stages.length).toBeGreaterThanOrEqual(6);
    expect(Array.isArray(normalized.lead_sources)).toBe(true);
  });

  it("resolve presets de storage e terminal_agy", () => {
    const storage = resolveSliceSettings("arquivos_inicio");
    expect(storage.paramPresets.map((p) => p.key)).toEqual([
      "server_repository_path",
      "max_upload_size_mb",
    ]);
    expect(storage.topBlockRenderers).toHaveLength(1);

    const agy = resolveSliceSettings("terminal_agy");
    expect(agy.paramPresets.map((p) => p.key)).toEqual([
      "default_cwd",
      "skip_permissions",
    ]);
    expect(agy.topBlockRenderers).toHaveLength(1);
  });

  it("suporta o Deletion Test quando fatias opcionais (financas/conversa) são podadas", () => {
    const coreOnly = resolveSliceSettings("pessoas_clientes", PESSOAS_SETTINGS);
    expect(coreOnly.auxiliaryRoutes.map((r) => r.href)).toEqual(["/pes/grupos"]);
    expect(coreOnly.relatedLinks.map((l) => l.href)).toEqual(["/pes/todas"]);
  });

  it("slugifica identificadores acentuados com segurança", () => {
    expect(slugifyIdentifier("Negociação Comercial #1")).toBe("negociacao_comercial_1");
  });
});
