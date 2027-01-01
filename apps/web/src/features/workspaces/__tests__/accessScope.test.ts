import { describe, expect, it } from "vitest";
import {
  AGENTICO_MODULES,
  canOpenApp,
  canOpenFeature,
  getAccessScope,
  getAccessScopeModules,
} from "../accessScope";

describe("accessScope", () => {
  it("reconhece o acesso pela lista de módulos", () => {
    expect(getAccessScope({ role: "admin", allowed_modules: null })).toBe("full");
    expect(getAccessScope({ role: "admin", allowed_modules: [] })).toBe("full");
    expect(getAccessScope({ role: "owner", allowed_modules: ["carroz"] })).toBe("full");
    expect(getAccessScope({ role: "admin", allowed_modules: AGENTICO_MODULES })).toBe("agentico");
    expect(getAccessScope({ role: "member", allowed_modules: ["carroz"] })).toBe("carroz");
    expect(getAccessScope({ role: "member", allowed_modules: ["legendarios"] })).toBe("custom");
  });

  it("não libera o Console, usuários, chaves de API nem configurações de módulos ao Agêntico", () => {
    const modules = getAccessScopeModules("agentico") ?? [];
    for (const denied of ["terminal", "members", "invites", "roles", "api-keys", "slices", "pessoas"]) {
      expect(modules).not.toContain(denied);
    }
  });

  it("mostra só Agêntico, Início e Minha Conta a quem é restrito ao Agêntico", () => {
    const nilo = { role: "admin" as const, allowed_modules: AGENTICO_MODULES };
    expect(["agentico", "home", "conta"].every((id) => canOpenApp(id, nilo))).toBe(true);
    expect(["pessoas", "core", "conversa", undefined].some((id) => canOpenApp(id, nilo))).toBe(false);
    expect(canOpenApp("pessoas", { role: "admin", allowed_modules: null })).toBe(true);
    expect(canOpenApp("pessoas", null)).toBe(true);
  });

  it("esconde o Console e as telas dele de quem não tem o módulo", () => {
    const consoleIds = ["terminal", "terminal_comandos", "terminal_perfis"];
    const opened = (allowed_modules: string[] | null) =>
      consoleIds.filter((id) =>
        canOpenFeature({ id, appId: "agentico" }, { role: "admin", allowed_modules })
      );
    expect(opened(AGENTICO_MODULES)).toEqual([]);
    expect(opened([...AGENTICO_MODULES, "terminal"])).toEqual(consoleIds);
    expect(opened(null)).toEqual(consoleIds);
    const nilo = { role: "admin" as const, allowed_modules: AGENTICO_MODULES };
    expect(canOpenFeature({ id: "dev_tasks", appId: "agentico" }, nilo)).toBe(true);
    expect(canOpenFeature({ id: "pessoas", appId: "pessoas" }, nilo)).toBe(false);
  });
});
