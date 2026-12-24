export type DesignMutationKind = "text" | "prop" | "grid_span";

export interface DesignMutationItem {
  id: string;
  loc: string;
  file: string;
  line: number;
  col: number;
  kind: DesignMutationKind;
  propName?: string;
  value: string | boolean | number;
  expectedOriginal?: string;
  elementLabel?: string;
  componentName?: string;
}

export interface DesignStatusResponse {
  enabled: boolean;
  bridge_online: boolean;
  head_sha?: string | null;
  head_subject?: string | null;
  can_revert: boolean;
  error?: string | null;
}

export interface DesignPreviewResponse {
  ok: boolean;
  diff: string;
  touched_files: string[];
  applied_count: number;
}

export interface DesignApplyResponse {
  ok: boolean;
  commit_sha?: string | null;
  commit_subject?: string | null;
  touched_files: string[];
  diff?: string;
  pushed?: boolean;
  push_warning?: string;
  can_revert?: boolean;
}

export interface DesignRevertResponse {
  ok: boolean;
  reverted_sha?: string | null;
  commit_sha?: string | null;
  commit_subject?: string | null;
  pushed?: boolean;
  can_revert?: boolean;
}

export interface ParsedLoc {
  file: string;
  line: number;
  col: number;
}

export function parseDesignLoc(loc: string | null | undefined): ParsedLoc | null {
  if (!loc) return null;
  const parts = loc.split(":");
  if (parts.length < 3) return null;
  const col = Number(parts[parts.length - 1]);
  const line = Number(parts[parts.length - 2]);
  const file = parts.slice(0, -2).join(":");
  if (!file || !Number.isFinite(line) || !Number.isFinite(col) || line < 1 || col < 1) {
    return null;
  }
  return { file, line, col };
}

export function parseDesignPropsAttr(
  raw: string | null | undefined
): Record<string, string | number | boolean> {
  if (!raw) return {};
  try {
    const parsed = JSON.parse(raw);
    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
      return parsed as Record<string, string | number | boolean>;
    }
  } catch {
    // Fallback silencioso para atributo malformado
  }
  return {};
}

export function buildMutationKey(
  loc: string,
  kind: DesignMutationKind,
  propName?: string
): string {
  return `${loc}::${kind}::${propName || ""}`;
}
