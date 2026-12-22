import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { SLICE_SETTINGS as PESSOAS_SETTINGS } from "@/features/pessoas_todas/settings";
import {
  getRegisteredSettingsContributions,
  resolveSliceSettings,
  type SliceSettingsContribution,
  slugifyIdentifier,
} from "@/features/settings-registry";
import { slugifyIdentifier as libSlugifyIdentifier } from "@/lib/utils";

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

  it("slugifica identificadores acentuados com segurança e reexporta helper puro de lib/utils", () => {
    expect(slugifyIdentifier).toBe(libSlugifyIdentifier);
    expect(slugifyIdentifier("Negociação Comercial #1")).toBe("negociacao_comercial_1");
  });

  it("resolve configurações de financas_entries (/fin/lancamentos) e conversa_pipeline sem erro", () => {
    const financas = resolveSliceSettings("financas_entries");
    expect(financas.auxiliaryRoutes.map((r) => r.href)).toEqual([
      "/fin/contas",
      "/fin/custos",
      "/fin/categ",
    ]);
    expect(financas.relatedLinks.map((l) => l.href)).toEqual([
      "/fin/inicio",
      "/fin/fluxo",
      "/fin/extrato",
      "/fin/pagar",
      "/fin/receber",
    ]);

    const pipeline = resolveSliceSettings("conversa_pipeline");
    expect(pipeline.auxiliaryRoutes.map((r) => r.href)).toEqual([
      "/crm/wpp",
      "/crm/agente",
    ]);
    expect(pipeline.customModalRenderers.length).toBeGreaterThan(0);
  });

  it("impede dependência circular garantindo zero imports de valor de settings-registry em features/*/settings.tsx", () => {
    const featuresDir = path.resolve(__dirname, "..");
    const entries = fs.readdirSync(featuresDir, { withFileTypes: true });
    const settingsFiles = entries
      .filter((entry) => entry.isDirectory())
      .map((entry) => path.join(featuresDir, entry.name, "settings.tsx"))
      .filter((filePath) => fs.existsSync(filePath));

    expect(settingsFiles.length).toBeGreaterThanOrEqual(10);

    const importRegex =
      /^\s*import\s+([^;]*?)\s+from\s+["']([^"']*settings-registry(?:\.ts)?)["']/gm;
    const violations: string[] = [];

    for (const filePath of settingsFiles) {
      const content = fs.readFileSync(filePath, "utf8");
      importRegex.lastIndex = 0;
      let match: RegExpExecArray | null;
      while ((match = importRegex.exec(content)) !== null) {
        const clause = match[1].trim();
        if (/^type\s+/.test(clause)) {
          continue;
        }
        const braced = clause.match(/^\{([\s\S]*)\}$/);
        if (braced) {
          const specifiers = braced[1]
            .split(",")
            .map((s) => s.trim())
            .filter(Boolean);
          const allTypeOnly =
            specifiers.length > 0 && specifiers.every((s) => /^type\s+/.test(s));
          if (allTypeOnly) {
            continue;
          }
        }
        violations.push(`${path.relative(featuresDir, filePath)}: ${match[0].trim()}`);
      }
    }

    expect(violations).toEqual([]);
  });
});
