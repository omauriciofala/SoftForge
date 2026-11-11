import { describe, expect, it } from "vitest";
import {
  getAppMetadata,
  getFeatureBasePath,
  getRegisteredApps,
  getRegisteredFeatures,
  resolveAppBySlug,
  resolveFeatureBySlug,
} from "../../registry";
import { writeSessionAppTabs } from "@/core/router";

describe("App Agêntico — Catálogo, Sidebar e Compatibilidade de Rotas Legadas", () => {
  it("resolve metadados canônicos do App Agêntico tanto por 'agentico' quanto pelo alias legado 'terminal'", () => {
    const canonical = getAppMetadata("agentico");
    const legacy = getAppMetadata("terminal");

    expect(canonical.id).toBe("agentico");
    expect(canonical.slug).toBe("agentico");
    expect(canonical.label).toBe("Agêntico");
    expect(canonical.subtitle).toBe("Tarefas Autônomas, Agentes IA & Terminais");
    expect(legacy).toEqual(canonical);
  });

  it("posiciona Tarefas como 1ª tela padrão do App Agêntico (/app/agentico/tarefas/todas) e remove dev_tasks do Core", () => {
    const features = getRegisteredFeatures();
    const apps = getRegisteredApps(features);

    const agenticoBySlug = resolveAppBySlug("agentico", apps);
    const agenticoByLegacyAlias = resolveAppBySlug("terminal", apps);

    expect(agenticoBySlug).toBeDefined();
    expect(agenticoByLegacyAlias?.id).toBe("agentico");
    expect(agenticoBySlug?.defaultPath).toBe("/app/agentico/tarefas/todas");

    const sidebarIds = (agenticoBySlug?.features || [])
      .filter((f) => f.showInSidebar !== false)
      .map((f) => f.id);

    expect(sidebarIds).toEqual([
      "dev_tasks",
      "terminal_hermes",
      "terminal_agy",
      "terminal",
      "terminal_comandos",
      "terminal_perfis",
    ]);

    const coreApp = resolveAppBySlug("core", apps);
    expect(coreApp?.features.some((f) => f.id === "dev_tasks")).toBe(false);
  });

  it("resolve rotas legadas /tarefas/* e /app/terminal/* para os caminhos canônicos de /app/agentico/*", () => {
    const features = getRegisteredFeatures();
    const devTasks = resolveFeatureBySlug("tarefas", features);
    expect(devTasks?.id).toBe("dev_tasks");
    expect(devTasks?.appId).toBe("agentico");
    expect(getFeatureBasePath(devTasks!, "todas")).toBe("/app/agentico/tarefas/todas");

    const agySlice = resolveFeatureBySlug("agy", features, "agentico");
    expect(agySlice?.id).toBe("terminal_agy");
    expect(getFeatureBasePath(agySlice!)).toBe("/app/agentico/agy");
  });

  it("migra automaticamente abas de sessão legadas (app_id: terminal e last_path: /tarefas/*)", () => {
    const normalized = writeSessionAppTabs(
      [
        { app_id: "terminal", last_path: "/app/terminal/agy" },
        { app_id: "core", last_path: "/tarefas/todas" },
      ],
      false
    );

    expect(normalized).toEqual([
      { app_id: "agentico", last_path: "/app/agentico/agy" },
      { app_id: "core", last_path: "/projetos" },
    ]);

    const normalizedDirectTasks = writeSessionAppTabs(
      [{ app_id: "agentico", last_path: "/tarefas/in_progress" }],
      false
    );

    expect(normalizedDirectTasks).toEqual([
      { app_id: "agentico", last_path: "/app/agentico/tarefas/in_progress" },
    ]);
  });
});
