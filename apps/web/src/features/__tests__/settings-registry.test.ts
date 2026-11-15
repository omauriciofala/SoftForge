import { describe, expect, it } from "vitest";
import { SLICE_SETTINGS as PESSOAS_SETTINGS } from "@/features/pessoas_todas/settings";
import {
  getRegisteredSettingsContributions,
  resolveSliceSettings,
  type SliceSettingsContribution,
  slugifyIdentifier,
} from "@/features/settings-registry";

describe("settings-registry autodiscovery & Deletion Test (Core-only safe)", () => {
  it("descobre automaticamente os módulos settings.tsx do Core via import.meta.glob", () => {
    const all = getRegisteredSettingsContributions();
    expect(all.length).toBeGreaterThanOrEqual(6);
  });

  it("resolve presets e bloco de diretório físico do Core storage", () => {
    const storage = resolveSliceSettings("arquivos_inicio");
    expect(storage.paramPresets.map((p) => p.key)).toEqual([
      "server_repository_path",
      "max_upload_size_mb",
    ]);
    expect(storage.topBlockRenderers).toHaveLength(1);
  });

  it("suporta o Deletion Test quando fatias opcionais (financas/conversa/suprimentos) são podadas", () => {
    const coreOnly = resolveSliceSettings("pessoas_clientes", PESSOAS_SETTINGS);
    expect(coreOnly.auxiliaryRoutes.map((r) => r.href)).toEqual(["/pes/grupos"]);
    expect(coreOnly.relatedLinks.map((l) => l.href)).toEqual(["/pes/todas"]);
  });

  it("mescla e deduplica contribuições sintéticas de add-ons sobre fatias Core", () => {
    const addonContribution: SliceSettingsContribution = {
      sliceIds: ["pessoas_clientes"],
      relatedLinks: [
        { title: "Todas as Pessoas", description: "Duplicado ignorado", href: "/pes/todas" },
        { title: "Add-on Financeiro", description: "Injetado por add-on", href: "/fin/receber" },
      ],
    };
    const merged = resolveSliceSettings("pessoas_clientes", [
      ...PESSOAS_SETTINGS,
      addonContribution,
    ]);
    expect(merged.relatedLinks.map((l) => l.href)).toEqual(["/pes/todas", "/fin/receber"]);
  });

  it("slugifica identificadores acentuados com segurança", () => {
    expect(slugifyIdentifier("Negociação Comercial #1")).toBe("negociacao_comercial_1");
  });
});
