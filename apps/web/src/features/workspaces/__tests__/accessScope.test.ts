import { describe, expect, it } from "vitest";
import { AGENTICO_MODULES, canOpenApp, getAccessScope, getAccessScopeModules } from "../accessScope";

describe("accessScope", () => {
  it("reconhece o acesso pela lista de módulos", () => {
    expect(getAccessScope({ role: "admin", allowed_modules: null })).toBe("full");
    expect(getAccessScope({ role: "admin", allowed_modules: [] })).toBe("full");
    expect(getAccessScope({ role: "owner", allowed_modules: ["carroz"] })).toBe("full");
    expect(getAccessScope({ role: "admin", allowed_modules: AGENTICO_MODULES })).toBe("agentico");
    expect(getAccessScope({ role: "member", allowed_modules: ["carroz"] })).toBe("carroz");
    expect(getAccessScope({ role: "member", allowed_modules: ["legendarios"] })).toBe("custom");
  });

  it("não libera usuários, chaves de API nem configurações de módulos ao Agêntico", () => {
    const modules = getAccessScopeModules("agentico") ?? [];
    for (const denied of ["members", "invites", "roles", "api-keys", "slices", "pessoas"]) {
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
});
