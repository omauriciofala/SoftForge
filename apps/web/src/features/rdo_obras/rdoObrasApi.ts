import { AXIOS_INSTANCE } from "@/lib/api-client";

export interface RdoObraMesDisponivel {
  ano: number;
  mes: number;
  label: string;
}

export interface RdoObraItem {
  id: string;
  nome: string;
  codigo_projeto?: string | null;
  eps?: string | null;
  codigo_deposito?: string | null;
  ticket_padrao?: string | null;
  ativa: boolean;
  data_inicio?: string | null;
  data_inicio_manual?: boolean;
  data_termino?: string | null;
  total_dias_rdo: number;
  total_elementos: number;
  total_elementos_conciliados: number;
  total_elementos_reprovados: number;
  total_evidencias: number;
  meses_disponiveis: RdoObraMesDisponivel[];
}

export interface RdoPessoaObraItem {
  obra_id: string;
  obra_nome: string;
}

export interface RdoPessoaGrupoItem {
  id: string;
  obra_id: string;
  obra_nome: string;
  secao: "fusao" | "lancamento" | string;
  group_jid: string;
  group_name: string;
  instance_name?: string | null;
  ativo: boolean;
}

export interface RdoPessoaItem {
  id: string;
  user_id: string;
  person_id?: string | null;
  nome_civil: string;
  apelido_rdo?: string | null;
  email: string;
  login_alias?: string | null;
  whatsapp?: string | null;
  ativo: boolean;
  preco_cto?: number | null;
  preco_sp?: number | null;
  preco_lr?: number | null;
  preco_fusao?: number | null;
  preco_metro_lancamento?: number | null;
  obras: RdoPessoaObraItem[];
  grupos: RdoPessoaGrupoItem[];
}

export interface RdoWhatsappGrupoOption {
  group_jid: string;
  group_name: string;
  instance_name?: string | null;
  participant_count?: number | null;
  is_monitored: boolean;
  source: string;
}

export interface RdoPessoaGrupoCreatePayload {
  obra_id: string;
  secao: "fusao" | "lancamento";
  group_jid: string;
  group_name: string;
  instance_name?: string | null;
  ativo?: boolean;
}

export interface RdoDeleteResponse {
  ok: boolean;
  id: string;
  ativa?: boolean | null;
}

export interface RdoErpOverview {
  workspace_id?: string;
  workspace_slug?: string;
  total_obras: number;
  obras_ativas: number;
  total_dias_rdo: number;
  total_elementos: number;
  elementos_conciliados: number;
  elementos_pendentes: number;
  elementos_reprovados: number;
  total_fusoes: number;
  total_metros_lancamento: number;
  total_evidencias: number;
  pendencias_abertas: number;
  prestadores_ativos: number;
  total_prestadores: number;
  grupos_whatsapp_vinculados: number;
}

/**
 * Resolve a URL do satélite operacional RDO 2ª Geração conforme o ambiente do host atual:
 * - `dev-*`, `localhost`, `127.0.0.1` -> `https://dev2-rdo.redepronta.com`
 * - Produção (`sf.redepronta.com`, etc.) -> `https://rdo.redepronta.com`
 */
export function getRdoSatelliteUrl(): string {
  if (typeof window === "undefined") {
    return "https://dev2-rdo.redepronta.com";
  }
  const host = (window.location.hostname || "").trim().toLowerCase();
  if (
    !host ||
    host === "localhost" ||
    host === "127.0.0.1" ||
    host.startsWith("dev-") ||
    host.startsWith("dev2-")
  ) {
    return "https://dev2-rdo.redepronta.com";
  }
  return "https://rdo.redepronta.com";
}

function buildScopeParams(
  workspaceSlug?: string,
  extra?: Record<string, string | boolean | undefined>
): Record<string, string | boolean> | undefined {
  const params: Record<string, string | boolean> = {};
  if (workspaceSlug) {
    params.workspace_slug = workspaceSlug;
  }
  if (extra) {
    for (const [key, val] of Object.entries(extra)) {
      if (val !== undefined && val !== "") {
        params[key] = val;
      }
    }
  }
  return Object.keys(params).length > 0 ? params : undefined;
}

function pickNumber(
  sources: Array<Record<string, unknown> | null | undefined>,
  keys: string[],
  fallback: number
): number {
  for (const src of sources) {
    if (!src) continue;
    for (const key of keys) {
      const val = src[key];
      if (typeof val === "number" && Number.isFinite(val)) {
        return val;
      }
    }
  }
  return fallback;
}

export function normalizeErpOverview(
  raw: Partial<RdoErpOverview> | Record<string, unknown> | null | undefined,
  obras: RdoObraItem[] = [],
  pessoas: RdoPessoaItem[] = []
): RdoErpOverview {
  const root =
    raw && typeof raw === "object" ? (raw as Record<string, unknown>) : undefined;
  const kpis =
    root?.kpis && typeof root.kpis === "object"
      ? (root.kpis as Record<string, unknown>)
      : undefined;
  const totais =
    root?.totais && typeof root.totais === "object"
      ? (root.totais as Record<string, unknown>)
      : undefined;
  const sources = [root, kpis, totais];

  const fallbackTotalObras = obras.length;
  const fallbackObrasAtivas = obras.filter((o) => o.ativa).length;
  const fallbackDiasRdo = obras.reduce((acc, o) => acc + (o.total_dias_rdo || 0), 0);
  const fallbackElementos = obras.reduce((acc, o) => acc + (o.total_elementos || 0), 0);
  const fallbackConciliados = obras.reduce(
    (acc, o) => acc + (o.total_elementos_conciliados || 0),
    0
  );
  const fallbackReprovados = obras.reduce(
    (acc, o) => acc + (o.total_elementos_reprovados || 0),
    0
  );
  const fallbackPendentes = Math.max(
    0,
    fallbackElementos - fallbackConciliados - fallbackReprovados
  );
  const fallbackEvidencias = obras.reduce((acc, o) => acc + (o.total_evidencias || 0), 0);
  const fallbackTotalPrestadores = pessoas.length;
  const fallbackPrestadoresAtivos = pessoas.filter((p) => p.ativo).length;
  const fallbackGruposVinculados = pessoas.reduce(
    (acc, p) => acc + (p.grupos?.filter((g) => g.ativo !== false).length || 0),
    0
  );

  const totalElementos = pickNumber(
    sources,
    ["total_elementos", "elementos_total"],
    fallbackElementos
  );
  const elementosConciliados = pickNumber(
    sources,
    ["elementos_conciliados", "total_elementos_conciliados"],
    fallbackConciliados
  );
  const elementosReprovados = pickNumber(
    sources,
    ["elementos_reprovados", "total_elementos_reprovados"],
    fallbackReprovados
  );
  const elementosPendentes = pickNumber(
    sources,
    ["elementos_pendentes", "total_elementos_pendentes"],
    Math.max(0, totalElementos - elementosConciliados - elementosReprovados) ||
      fallbackPendentes
  );

  return {
    workspace_id: typeof root?.workspace_id === "string" ? root.workspace_id : undefined,
    workspace_slug:
      typeof root?.workspace_slug === "string" ? root.workspace_slug : undefined,
    total_obras: pickNumber(sources, ["total_obras", "obras_total"], fallbackTotalObras),
    obras_ativas: pickNumber(
      sources,
      ["obras_ativas", "total_obras_ativas"],
      fallbackObrasAtivas
    ),
    total_dias_rdo: pickNumber(
      sources,
      ["total_dias_rdo", "dias_rdo_lancados", "total_diarios"],
      fallbackDiasRdo
    ),
    total_elementos: totalElementos,
    elementos_conciliados: elementosConciliados,
    elementos_pendentes: elementosPendentes,
    elementos_reprovados: elementosReprovados,
    total_fusoes: pickNumber(sources, ["total_fusoes", "fusoes_total"], 0),
    total_metros_lancamento: pickNumber(
      sources,
      ["total_metros_lancamento", "metros_lancamento"],
      0
    ),
    total_evidencias: pickNumber(
      sources,
      ["total_evidencias", "evidencias_total"],
      fallbackEvidencias
    ),
    pendencias_abertas: pickNumber(
      sources,
      ["pendencias_abertas", "total_pendencias_abertas"],
      0
    ),
    prestadores_ativos: pickNumber(
      sources,
      ["prestadores_ativos", "total_prestadores_ativos"],
      fallbackPrestadoresAtivos
    ),
    total_prestadores: pickNumber(
      sources,
      ["total_prestadores", "prestadores_total"],
      fallbackTotalPrestadores
    ),
    grupos_whatsapp_vinculados: pickNumber(
      sources,
      ["grupos_whatsapp_vinculados", "total_grupos_vinculados", "grupos_vinculados"],
      fallbackGruposVinculados
    ),
  };
}

export const rdoObrasApi = {
  async getOverview(workspaceSlug?: string): Promise<RdoErpOverview> {
    const res = await AXIOS_INSTANCE.get<RdoErpOverview>("/api/v1/rdo/erp/overview", {
      params: buildScopeParams(workspaceSlug),
    });
    return normalizeErpOverview(res.data);
  },

  async listObras(workspaceSlug?: string, ativa?: boolean): Promise<RdoObraItem[]> {
    const res = await AXIOS_INSTANCE.get<RdoObraItem[]>("/api/v1/rdo/obras", {
      params: buildScopeParams(workspaceSlug, { ativa }),
    });
    return Array.isArray(res.data) ? res.data : [];
  },

  async listPessoas(
    workspaceSlug?: string,
    filters?: { q?: string; ativo?: boolean }
  ): Promise<RdoPessoaItem[]> {
    const res = await AXIOS_INSTANCE.get<RdoPessoaItem[]>("/api/v1/rdo/cadastros/pessoas", {
      params: buildScopeParams(workspaceSlug, filters),
    });
    return Array.isArray(res.data) ? res.data : [];
  },

  async listWhatsappGrupos(workspaceSlug?: string): Promise<RdoWhatsappGrupoOption[]> {
    const res = await AXIOS_INSTANCE.get<RdoWhatsappGrupoOption[]>(
      "/api/v1/rdo/cadastros/whatsapp-grupos",
      {
        params: buildScopeParams(workspaceSlug),
      }
    );
    return Array.isArray(res.data) ? res.data : [];
  },

  async addPessoaGrupo(
    profileId: string,
    payload: RdoPessoaGrupoCreatePayload,
    workspaceSlug?: string
  ): Promise<RdoPessoaGrupoItem> {
    const res = await AXIOS_INSTANCE.post<RdoPessoaGrupoItem>(
      `/api/v1/rdo/cadastros/pessoas/${profileId}/grupos`,
      payload,
      {
        params: buildScopeParams(workspaceSlug),
      }
    );
    return res.data;
  },

  async removePessoaGrupo(
    profileId: string,
    grupoId: string,
    workspaceSlug?: string
  ): Promise<RdoDeleteResponse> {
    const res = await AXIOS_INSTANCE.delete<RdoDeleteResponse>(
      `/api/v1/rdo/cadastros/pessoas/${profileId}/grupos/${grupoId}`,
      {
        params: buildScopeParams(workspaceSlug),
      }
    );
    return res.data;
  },
};
