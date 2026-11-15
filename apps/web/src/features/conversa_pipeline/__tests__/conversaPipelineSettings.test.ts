import { describe, expect, it } from "vitest";
import { resolveSliceSettings } from "@/features/settings-registry";

describe("Conversa Pipeline — SliceSettingsContribution autodiscovery", () => {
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
});
