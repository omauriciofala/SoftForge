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
  if (host.startsWith("dev-sf.") || host.startsWith("dev-softforge.") || host.startsWith("dev-")) {
    return "https://dev2-valedasmesas.agy1.redepronta.com/dashboard";
  }
  return `${protocol}//valedasmesas.com/dashboard`;
}

export const legendariosApi = {
  async getDashboard(): Promise<{ dashboardModules: Record<string, boolean> }> {
    const res = await AXIOS_INSTANCE.get("/api/v1/legendarios/dashboard");
    return res.data;
  },

  async getReportsSummary(): Promise<LegendariosReportsSummary> {
    const res = await AXIOS_INSTANCE.get("/api/v1/legendarios/dashboard/relatorios");
    return res.data;
  },

  async getPatchesPayload(): Promise<LegendariosPatchesSummaryPayload> {
    const res = await AXIOS_INSTANCE.get("/api/v1/legendarios/dashboard/patches");
    return res.data;
  },

  async searchLegendarios(q: string): Promise<{ results: LegendarioSearchResult[] }> {
    const res = await AXIOS_INSTANCE.get("/api/v1/legendarios/dashboard/legendarios/buscar", {
      params: { q },
    });
    return res.data;
  },

  async validatePatch(
    tipo: PendingPatchValidation["tipo"],
    targetId: string
  ): Promise<LegendariosPatchesSummaryPayload & { message?: string }> {
    const res = await AXIOS_INSTANCE.post("/api/v1/legendarios/dashboard/patches/validar", {
      tipo,
      target_id: targetId,
    });
    return res.data;
  },
};
