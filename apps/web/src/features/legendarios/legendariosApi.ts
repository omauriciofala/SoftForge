import { AXIOS_INSTANCE } from "@/lib/api-client";

export interface LegendarioSearchResult {
  id: string;
  slug: string;
  name: string;
  role: string;
  numero_id?: string | null;
  top_label?: string | null;
  municipio?: string | null;
  igreja?: string | null;
  telefone?: string | null;
}

export interface LegendariosReportsSummary {
  totalEventos: number;
  totalLegendarios: number;
  totalServos: number;
  totalConfirmacoesGeral: number;
  totalComIgreja: number;
  totalSemIgreja: number;
}

export interface PendingPatchValidation {
  chave: string;
  tipo: "numero" | "primeiro_top" | "servico" | "outro";
  target_id: string;
  person_id: string;
  person_name: string;
  numero_id?: string | null;
  titulo: string;
  detalhe: string;
  created_at?: string | null;
}

export interface LegendariosPatchesSummaryPayload {
  meusPatches: {
    resumo: {
      total_patches: number;
      total_servicos: number;
      total_validados: number;
    };
  };
  gerenciamento?: {
    pendentesValidacao: PendingPatchValidation[];
  };
}

export function getLegendariosPortalUrl(): string {
  if (typeof window === "undefined") {
    return "http://localhost:5173/dashboard";
  }
  const host = (window.location.hostname || "").trim().toLowerCase();
  const protocol = window.location.protocol || "https:";
  if (!host || host === "localhost" || host === "127.0.0.1") {
    return "http://localhost:5173/dashboard";
  }
  if (
    host.startsWith("dev2-sf.") ||
    host.startsWith("dev2-") ||
    host.startsWith("dev-sf.") ||
    host.startsWith("dev-softforge.") ||
    host.startsWith("dev-")
  ) {
    return "https://dev2-valedasmesas.agy1.redepronta.com/dashboard";
  }
  return `${protocol}//valedasmesas.com/dashboard`;
}

export interface LegendariosSliceSettingsResponse {
  is_enabled: boolean;
}

export interface LegendarioBaseItem {
  id: string;
  workspace_id: string;
  nome: string;
  slug: string;
  cidade?: string | null;
  uf?: string | null;
  descricao?: string | null;
  domains: string[];
  ativo: boolean;
  is_default: boolean;
  pessoas_count: number;
  eventos_count: number;
  patches_pendentes_count: number;
}

export interface LegendarioBasesResponse {
  bases: LegendarioBaseItem[];
  active_base_id: string;
}

export interface LegendarioBaseUpsertPayload {
  nome: string;
  slug?: string | null;
  cidade?: string | null;
  uf?: string | null;
  descricao?: string | null;
  domains?: string[];
  ativo?: boolean;
  is_default?: boolean;
}

function buildScopeParams(
  workspaceSlug?: string,
  baseId?: string,
  extra?: Record<string, string>
): Record<string, string> | undefined {
  const params: Record<string, string> = { ...(extra || {}) };
  if (workspaceSlug) params.workspace_slug = workspaceSlug;
  if (baseId) params.base_id = baseId;
  return Object.keys(params).length > 0 ? params : undefined;
}

export const legendariosApi = {
  async getSliceSettings(workspaceId: string): Promise<LegendariosSliceSettingsResponse> {
    const res = await AXIOS_INSTANCE.get<LegendariosSliceSettingsResponse>(
      `/api/v1/workspaces/${workspaceId}/slices/legendarios/settings`
    );
    return res.data;
  },

  async enableSlice(workspaceId: string): Promise<LegendariosSliceSettingsResponse> {
    const res = await AXIOS_INSTANCE.put<LegendariosSliceSettingsResponse>(
      `/api/v1/workspaces/${workspaceId}/slices/legendarios/settings`,
      { is_enabled: true }
    );
    return res.data;
  },

  async listBases(workspaceSlug?: string): Promise<LegendarioBasesResponse> {
    const res = await AXIOS_INSTANCE.get<LegendarioBasesResponse>("/api/v1/legendarios/bases", {
      params: buildScopeParams(workspaceSlug),
    });
    return res.data;
  },

  async createBase(
    payload: LegendarioBaseUpsertPayload,
    workspaceSlug?: string
  ): Promise<{ message: string; base: LegendarioBaseItem }> {
    const res = await AXIOS_INSTANCE.post<{ message: string; base: LegendarioBaseItem }>(
      "/api/v1/legendarios/bases",
      payload,
      { params: buildScopeParams(workspaceSlug) }
    );
    return res.data;
  },

  async updateBase(
    baseId: string,
    payload: LegendarioBaseUpsertPayload,
    workspaceSlug?: string
  ): Promise<{ message: string; base: LegendarioBaseItem }> {
    const res = await AXIOS_INSTANCE.put<{ message: string; base: LegendarioBaseItem }>(
      `/api/v1/legendarios/bases/${baseId}`,
      payload,
      { params: buildScopeParams(workspaceSlug) }
    );
    return res.data;
  },

  async getDashboard(
    workspaceSlug?: string,
    baseId?: string
  ): Promise<{ dashboardModules: Record<string, boolean> }> {
    const res = await AXIOS_INSTANCE.get("/api/v1/legendarios/dashboard", {
      params: buildScopeParams(workspaceSlug, baseId),
    });
    return res.data;
  },

  async getReportsSummary(
    workspaceSlug?: string,
    baseId?: string
  ): Promise<LegendariosReportsSummary> {
    const res = await AXIOS_INSTANCE.get("/api/v1/legendarios/dashboard/relatorios", {
      params: buildScopeParams(workspaceSlug, baseId),
    });
    return res.data;
  },

  async getPatchesPayload(
    workspaceSlug?: string,
    baseId?: string
  ): Promise<LegendariosPatchesSummaryPayload> {
    const res = await AXIOS_INSTANCE.get("/api/v1/legendarios/dashboard/patches", {
      params: buildScopeParams(workspaceSlug, baseId),
    });
    return res.data;
  },

  async searchLegendarios(
    q: string,
    workspaceSlug?: string,
    baseId?: string
  ): Promise<{ results: LegendarioSearchResult[] }> {
    const res = await AXIOS_INSTANCE.get("/api/v1/legendarios/dashboard/legendarios/buscar", {
      params: buildScopeParams(workspaceSlug, baseId, { q }),
    });
    return res.data;
  },

  async validatePatch(
    tipo: PendingPatchValidation["tipo"],
    targetId: string,
    workspaceSlug?: string,
    baseId?: string
  ): Promise<LegendariosPatchesSummaryPayload & { message?: string }> {
    const res = await AXIOS_INSTANCE.post(
      "/api/v1/legendarios/dashboard/patches/validar",
      {
        tipo,
        target_id: targetId,
      },
      {
        params: buildScopeParams(workspaceSlug, baseId),
      }
    );
    return res.data;
  },
};
