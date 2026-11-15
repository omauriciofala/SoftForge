import { describe, expect, it } from "vitest";
import { resolveSliceSettings } from "@/features/settings-registry";

describe("Suprimentos — SliceSettingsContribution autodiscovery", () => {
  it("resolve rotas auxiliares de Suprimentos incluindo /sup/justificativas", () => {
    const sup = resolveSliceSettings("suprimentos_inventario");
    expect(sup.auxiliaryRoutes.map((r) => r.href)).toContain("/sup/justificativas");
    expect(sup.auxiliaryRoutes).toHaveLength(6);
  });
});
