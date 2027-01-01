import type { Workspace } from "./WorkspaceContext";

/**
 * Trechos da API (`/workspaces/{id}/<trecho>`) que o app Agêntico usa. O servidor recusa os demais
 * para quem tem `allowed_modules`. Console, Chaves de API e Configurações de módulos ficam de fora.
 */
export const AGENTICO_MODULES = [
  "dev-tasks",
  "solicitations",
  "projects",
  "ai-assistants",
  "ai-prompts",
  "ai-providers",
  "ai-chat",
  "skills",
  "knowledge",
  "mcp",
];

/** `custom` é uma lista montada fora da tela de Usuários, como a dos Legendários. */
export type AccessScope = "full" | "agentico" | "carroz" | "custom";

export const ACCESS_SCOPE_LABELS: Record<Exclude<AccessScope, "custom">, string> = {
  full: "SoftForge Completo",
  agentico: "Apenas Agêntico",
  carroz: "Apenas Carroz",
};

type AccessSubject = Pick<Workspace, "role" | "allowed_modules">;

export function getAccessScope({ role, allowed_modules }: AccessSubject): AccessScope {
  if (role === "owner" || !allowed_modules?.length) return "full";
  if (allowed_modules.includes("carroz")) return "carroz";
  if (allowed_modules.includes("dev-tasks")) return "agentico";
  return "custom";
}

export function getAccessScopeModules(scope: Exclude<AccessScope, "custom">): string[] | null {
  if (scope === "full") return null;
  return scope === "agentico" ? [...AGENTICO_MODULES] : ["carroz"];
}

/** Início e Minha Conta acompanham o Agêntico: são a entrada e a troca de senha da própria pessoa. */
const AGENTICO_SCOPE_APPS = new Set(["agentico", "home", "conta"]);

export function canOpenApp(appId: string | undefined, workspace: AccessSubject | null): boolean {
  if (!workspace || getAccessScope(workspace) !== "agentico") return true;
  return AGENTICO_SCOPE_APPS.has(appId ?? "core");
}

/** Dentro do Agêntico, o Console e as telas dele só aparecem para quem tem o módulo `terminal`. */
export function canOpenFeature(
  feature: { id: string; appId?: string },
  workspace: AccessSubject | null
): boolean {
  if (!canOpenApp(feature.appId, workspace)) return false;
  if (!workspace || getAccessScope(workspace) !== "agentico") return true;
  const isConsole = feature.id === "terminal" || feature.id.startsWith("terminal_");
  return !isConsole || Boolean(workspace.allowed_modules?.includes("terminal"));
}
