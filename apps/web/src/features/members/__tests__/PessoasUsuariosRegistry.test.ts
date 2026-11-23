import { describe, expect, it } from "vitest";
import {
  getAppMetadata,
  getFeatureBasePath,
  getRegisteredApps,
  getRegisteredFeatures,
  parseAppRouteSegments,
  resolveAppBySlug,
  resolveFeatureBySlug,
} from "../../registry";
import { writeSessionAppTabs } from "@/core/router";

describe("App Pessoas › Usuários — Migração de /equipe, Slugs e Compatibilidade de Rotas", () => {
  it("posiciona a fatia members como 'Usuários' dentro do App Pessoas (/pes/usuarios/*) e remove /equipe do Core", () => {
    const features = getRegisteredFeatures();
    const apps = getRegisteredApps(features);

    const pessoasMeta = getAppMetadata("pessoas");
    expect(pessoasMeta.slug).toBe("pes");
    expect(pessoasMeta.subtitle).toContain("Usuários");

    const pessoasApp = resolveAppBySlug("pes", apps);
    expect(pessoasApp).toBeDefined();

    const sidebarIds = (pessoasApp?.features || [])
      .filter((f) => f.showInSidebar !== false)
      .map((f) => f.id);

    expect(sidebarIds).toContain("members");
    const colabIdx = sidebarIds.indexOf("pessoas_colaboradores");
    const membersIdx = sidebarIds.indexOf("members");
    expect(colabIdx).toBeGreaterThanOrEqual(0);
    expect(membersIdx).toBeGreaterThan(colabIdx);

    const coreApp = resolveAppBySlug("core", apps);
    expect(coreApp?.features.some((f) => f.id === "members")).toBe(false);
  });

  it("resolve a rota canônica /pes/usuarios/* e o alias legado /equipe/*", () => {
    const features = getRegisteredFeatures();
    const apps = getRegisteredApps(features);

    const byCanonical = resolveFeatureBySlug("usuarios", features, "pessoas");
    expect(byCanonical?.id).toBe("members");
    expect(byCanonical?.appId).toBe("pessoas");
    expect(byCanonical?.slug).toBe("usuarios");
    expect(byCanonical?.label).toBe("Usuários");
    expect(getFeatureBasePath(byCanonical!)).toBe("/pes/usuarios");
    expect(getFeatureBasePath(byCanonical!, "membros")).toBe("/pes/usuarios/membros");
    expect(getFeatureBasePath(byCanonical!, "permissoes")).toBe("/pes/usuarios/permissoes");

    const byLegacyEquipe = resolveFeatureBySlug("equipe", features);
    expect(byLegacyEquipe?.id).toBe("members");
    expect(byLegacyEquipe?.appId).toBe("pessoas");

    const parsedCanonical = parseAppRouteSegments(["pes", "usuarios", "convites"], apps);
    expect(parsedCanonical.isAppRoute).toBe(true);
    expect(parsedCanonical.matchedApp?.id).toBe("pessoas");
    expect(parsedCanonical.sliceSegment).toBe("usuarios");
    expect(parsedCanonical.subSegment).toBe("convites");
    expect(parsedCanonical.restSegments).toEqual(["convites"]);
  });

  it("migra automaticamente abas de sessão legadas com /equipe para /pes/usuarios/* ou /hooks", () => {
    const normalized = writeSessionAppTabs(
      [
        { app_id: "pessoas", last_path: "/equipe/permissoes" },
        { app_id: "core", last_path: "/equipe/membros" },
      ],
      false
    );

    expect(normalized).toEqual([
      { app_id: "pessoas", last_path: "/pes/usuarios/permissoes" },
      { app_id: "core", last_path: "/hooks" },
    ]);

    const normalizedRoot = writeSessionAppTabs(
      [{ app_id: "pessoas", last_path: "/equipe" }],
      false
    );

    expect(normalizedRoot).toEqual([
      { app_id: "pessoas", last_path: "/pes/usuarios/membros" },
    ]);
  });
});
