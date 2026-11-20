export interface SkillCatalogSummary {
  id: string;
  slug: string;
  name: string;
  is_public: boolean;
  is_default: boolean;
  is_active: boolean;
}

export interface SkillCatalogItem {
  id: string;
  workspace_id: string;
  slug: string;
  name: string;
  description: string;
  instructions: string;
  is_public: boolean;
  is_default: boolean;
  is_active: boolean;
  skills_count: number;
  skill_ids: string[];
  mcp_path: string;
  created_at: string;
  updated_at: string;
}

export interface SkillSummaryItem {
  id: string;
  workspace_id: string;
  slug: string;
  name: string;
  description: string;
  tags: string[];
  version: string;
  content_sha256: string;
  is_public: boolean;
  is_active: boolean;
  view_count: number;
  download_count: number;
  files_count: number;
  catalogs: SkillCatalogSummary[];
  created_at: string;
  updated_at: string;
}

export interface SkillFileItem {
  id: string;
  skill_id: string;
  path: string;
  mime_type: string;
  size_bytes: number;
  sha256: string;
  content_text?: string | null;
  is_binary: boolean;
}

export interface SkillDetailItem extends SkillSummaryItem {
  skill_md: string;
  files: SkillFileItem[];
}

export interface BootstrapResponse {
  workspace_id: string;
  total_skills: number;
  public_skills: number;
  total_catalogs: number;
  total_downloads: number;
  skills: SkillSummaryItem[];
  catalogs: SkillCatalogItem[];
}

export interface SkillImportResult {
  skill: SkillDetailItem;
  imported_files_count: number;
  action: string;
}

export const DEFAULT_SKILL_TEMPLATE = `---
name: minha-skill
description: Descreva objetivamente quando o agente deve ativar esta skill.
version: 1.0.0
---

# Minha Skill

## Passos
1. Verifique o contexto antes de executar comandos.
2. Valide o resultado ao final.
`;

export function extractApiError(err: unknown, fallback: string): string {
  if (err && typeof err === "object" && "response" in err) {
    const resp = (err as { response?: { data?: { message?: unknown; detail?: unknown } } }).response;
    const msg = resp?.data?.message ?? resp?.data?.detail;
    if (typeof msg === "string" && msg.trim()) {
      return msg;
    }
    if (Array.isArray(msg) && msg.length > 0) {
      const first = msg[0];
      if (first && typeof first === "object" && "msg" in first) {
        return String((first as { msg: unknown }).msg);
      }
    }
  }
  return fallback;
}
