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

describe("App Agêntico — Catálogo, Slugs Curtos e Compatibilidade de Rotas Legadas", () => {
  it("resolve metadados canônicos do App Agêntico (slug curto 'ia') tanto por 'agentico' quanto por 'terminal'", () => {
    const canonical = getAppMetadata("agentico");
    const legacy = getAppMetadata("terminal");

    expect(canonical.id).toBe("agentico");
    expect(canonical.slug).toBe("ia");
    expect(canonical.label).toBe("Agêntico");
    expect(canonical.subtitle).toBe("Projetos, Tarefas Autônomas, Agentes IA & Terminais");
    expect(legacy).toEqual(canonical);
  });

  it("posiciona Tarefas de IA como 1ª tela padrão do App Agêntico (/ia/tarefas/todas) acima de Projetos e remove projects/dev_tasks do Core", () => {
    const features = getRegisteredFeatures();
    const apps = getRegisteredApps(features);

    const agenticoByShortSlug = resolveAppBySlug("ia", apps);
    const agenticoByLegacySlug = resolveAppBySlug("agentico", apps);
    const agenticoByLegacyAlias = resolveAppBySlug("terminal", apps);

    expect(agenticoByShortSlug).toBeDefined();
    expect(agenticoByLegacySlug?.id).toBe("agentico");
    expect(agenticoByLegacyAlias?.id).toBe("agentico");
    expect(agenticoByShortSlug?.defaultPath).toBe("/ia/solicitacoes/todas");

    const sidebarIds = (agenticoByShortSlug?.features || [])
      .filter((f) => f.showInSidebar !== false)
      .map((f) => f.id);

    expect(sidebarIds).toEqual([
      "solicitacoes",
      "dev_tasks",
      "projects",
      "ai_providers",
      "ai_assistants",
      "ai_prompts",
      "skills",
      "knowledge",
      "mcp",
      "terminal_agy",
      "terminal_claude",
      "terminal_codex",
      "terminal_opencode",
      "terminal_hermes",
      "terminal",
      "terminal_comandos",
      "terminal_perfis",
    ]);

    const coreApp = resolveAppBySlug("core", apps);
    expect(coreApp?.features.some((f) => f.id === "dev_tasks")).toBe(false);
    expect(coreApp?.features.some((f) => f.id === "projects")).toBe(false);

    const byLegacyProj = resolveFeatureBySlug("proj", features);
    expect(byLegacyProj?.id).toBe("projects");
    expect(byLegacyProj?.appId).toBe("agentico");
    expect(getFeatureBasePath(byLegacyProj!)).toBe("/ia/projetos");
  });

  it("resolve rotas curtas /ia/* e rotas legadas /app/agentico/*, /app/arquivos/* e /tarefas/*", () => {
    const features = getRegisteredFeatures();
    const apps = getRegisteredApps(features);

    const devTasks = resolveFeatureBySlug("tarefas", features);
    expect(devTasks?.id).toBe("dev_tasks");
    expect(devTasks?.appId).toBe("agentico");
    expect(devTasks?.slug).toBe("tarefas");
    expect(devTasks?.label).toBe("Tarefas de IA");
    expect(getFeatureBasePath(devTasks!, "todas")).toBe("/ia/tarefas/todas");

    const agySlice = resolveFeatureBySlug("agy", features, "agentico");
    expect(agySlice?.id).toBe("terminal_agy");
    expect(agySlice?.label).toBe("Gemini");
    expect(agySlice?.sidebarSection).toBe("Agentes");
    expect(getFeatureBasePath(agySlice!)).toBe("/ia/agy");

    const codexSlice = resolveFeatureBySlug("codex", features, "agentico");
    expect(codexSlice?.id).toBe("terminal_codex");
    expect(getFeatureBasePath(codexSlice!)).toBe("/ia/codex");

    const openCodeSlice = resolveFeatureBySlug("opencode", features, "agentico");
    expect(openCodeSlice?.id).toBe("terminal_opencode");
    expect(openCodeSlice?.sidebarSection).toBe("Agentes");
    expect(getFeatureBasePath(openCodeSlice!)).toBe("/ia/opencode");

    const cmdSlice = resolveFeatureBySlug("comandos", features, "agentico");
    expect(cmdSlice?.id).toBe("terminal_comandos");
    expect(cmdSlice?.slug).toBe("cmd");
    expect(getFeatureBasePath(cmdSlice!)).toBe("/ia/cmd");

    const parsedShort = parseAppRouteSegments(["arq", "meus"], apps);
    expect(parsedShort.isAppRoute).toBe(true);
    expect(parsedShort.matchedApp?.id).toBe("arquivos");
    expect(parsedShort.sliceSegment).toBe("meus");

    const parsedLegacy = parseAppRouteSegments(["app", "arquivos", "meus-arquivos"], apps);
    expect(parsedLegacy.isAppRoute).toBe(true);
    expect(parsedLegacy.isLegacyAppPrefix).toBe(true);
    expect(parsedLegacy.matchedApp?.id).toBe("arquivos");
    expect(parsedLegacy.sliceSegment).toBe("meus-arquivos");
  });

  it("migra automaticamente abas de sessão legadas (/app/terminal/*, /app/arquivos/* e /tarefas/*)", () => {
    const normalized = writeSessionAppTabs(
      [
        { app_id: "terminal", last_path: "/app/terminal/agy" },
        { app_id: "core", last_path: "/tarefas/todas" },
        { app_id: "arquivos", last_path: "/app/arquivos/meus-arquivos" },
      ],
      false
    );

    expect(normalized).toEqual([
      { app_id: "agentico", last_path: "/ia/agy" },
      { app_id: "core", last_path: "/hooks" },
      { app_id: "arquivos", last_path: "/arq/meus-arquivos" },
    ]);

    const normalizedDirectProjects = writeSessionAppTabs(
      [
        { app_id: "agentico", last_path: "/proj" },
      ],
      false
    );

    expect(normalizedDirectProjects).toEqual([
      { app_id: "agentico", last_path: "/ia/projetos" },
    ]);

    const normalizedDirectTasks = writeSessionAppTabs(
      [
        { app_id: "agentico", last_path: "/tarefas/in_progress" },
      ],
      false
    );

    expect(normalizedDirectTasks).toEqual([
      { app_id: "agentico", last_path: "/ia/tarefas/in_progress" },
    ]);

    const normalizedSkillsAcervo = writeSessionAppTabs(
      [
        { app_id: "agentico", last_path: "/ia/skills/acervo" },
      ],
      false
    );

    expect(normalizedSkillsAcervo).toEqual([
      { app_id: "agentico", last_path: "/ia/skills" },
    ]);
  });
});
