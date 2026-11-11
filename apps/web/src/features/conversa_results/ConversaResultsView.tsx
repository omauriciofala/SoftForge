import React, { useCallback, useEffect, useState } from "react";
import {
  IconActivity,
  IconChartFunnel,
  IconPlus,
  IconRefresh,
  IconTargetArrow,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { useRouter } from "@/core/router";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { ColumnSelector } from "@/components/ui/column-selector";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { ListingHeader, PageHeader } from "@/components/ui/page-header";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { parseAppRouteSegments, type FeatureMetadata, type SubNavGroup } from "@/features/registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";

export const RESULTS_SUB_NAV: SubNavGroup[] = [
  {
    id: "resultados-e-capi",
    label: "Resultados & CAPI",
    items: [
      {
        id: "funil-vendas",
        title: "Funil de Vendas",
        summary: "Volume financeiro e conversão por estágio",
        icon: IconChartFunnel,
      },
      {
        id: "performance-ia",
        title: "Performance da IA",
        summary: "Cobertura autônoma e qualidade do Juiz IA",
        icon: IconActivity,
      },
      {
        id: "atribuicao-capi",
        title: "Atribuição CAPI",
        summary: "Sinais Click-to-WhatsApp e Meta Conversions API",
        icon: IconTargetArrow,
      },
    ],
  },
];

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "conversa_results",
  appId: "conversa",
  slug: "resultados",
  aliases: ["results", "capi", "analytics"],
  label: "Resultados",
  icon: IconChartFunnel,
  category: "addon",
  order: 80,
  showInSidebar: true,
  subNavSearchPlaceholder: "Filtrar seção de resultados...",
  subNav: RESULTS_SUB_NAV,
};

interface ResultsSummaryData {
  total_leads: number;
  stage_counts: Record<string, number>;
  pipeline_value_cents: number;
  won_value_cents: number;
  conversion_rate_pct: number;
  open_threads_count: number;
  resolved_threads_count: number;
  ai_active_pct: number;
  avg_lab_judge_score: number;
  capi_events_count: number;
  ctwa_attributed_leads: number;
}

interface CapiEventItem {
  id: string;
  workspace_id: string;
  lead_id?: string | null;
  event_name: string;
  ctwa_clid?: string | null;
  value_cents: number;
  currency: string;
  pixel_id?: string | null;
  status: string;
  created_at: string;
}

interface SimpleLeadOption {
  id: string;
  title: string;
  contact_name: string;
  estimated_value_cents: number;
}

const CAPI_EVENT_OPTIONS: SearchableOption[] = [
  { value: "Lead", label: "Lead (Início de Conversa)" },
  { value: "QualifiedLead", label: "QualifiedLead (Lead Qualificado)" },
  { value: "Schedule", label: "Schedule (Consulta Agendada)" },
  { value: "Purchase", label: "Purchase (Venda Ganha)" },
];

function formatCurrencyBRL(cents: number): string {
  return (cents / 100).toLocaleString("pt-BR", {
    style: "currency",
    currency: "BRL",
  });
}

export const ConversaResultsView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const { segments } = useRouter();

  const rawSub = parseAppRouteSegments(segments).subSegment;
  const activeSubPage =
    rawSub === "performance-ia"
      ? "performance-ia"
      : rawSub === "atribuicao-capi"
        ? "atribuicao-capi"
        : "funil-vendas";

  const [summary, setSummary] = useState<ResultsSummaryData | null>(null);
  const [capiEvents, setCapiEvents] = useState<CapiEventItem[]>([]);
  const [leads, setLeads] = useState<SimpleLeadOption[]>([]);
  const [loading, setLoading] = useState(false);

  // Create CAPI event form
  const [showCapiForm, setShowCapiForm] = useState(false);
  const [selectedLeadId, setSelectedLeadId] = useState("");
  const [eventName, setEventName] = useState("Purchase");
  const [ctwaClid, setCtwaClid] = useState("");
  const [valueReais, setValueReais] = useState("0");
  const [submitting, setSubmitting] = useState(false);

  const fetchResults = useCallback(async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    try {
      const [sumRes, capiRes, leadsRes] = await Promise.all([
        AXIOS_INSTANCE.get<ResultsSummaryData>(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/results/summary`
        ),
        AXIOS_INSTANCE.get<CapiEventItem[]>(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/results/capi-events`
        ),
        AXIOS_INSTANCE.get<SimpleLeadOption[]>(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/leads`
        ),
      ]);
      setSummary(sumRes.data);
      setCapiEvents(capiRes.data);
      setLeads(leadsRes.data);
      if (leadsRes.data.length > 0 && !selectedLeadId) {
        setSelectedLeadId(leadsRes.data[0].id);
      }
    } catch (err) {
      console.error("Erro ao carregar métricas de resultados:", err);
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, selectedLeadId]);

  useEffect(() => {
    fetchResults();
  }, [fetchResults]);

  const handleCreateCapiEvent = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace) return;
    setSubmitting(true);
    try {
      const numericReais = Number.parseFloat(valueReais.replace(",", ".")) || 0;
      const valueCents = Math.max(0, Math.round(numericReais * 100));
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/results/capi-events`,
        {
          lead_id: selectedLeadId || null,
          event_name: eventName,
          ctwa_clid: ctwaClid.trim() || null,
          value_cents: valueCents,
          currency: "BRL",
        }
      );
      setCtwaClid("");
      setValueReais("0");
      setShowCapiForm(false);
      await fetchResults();
    } catch (err) {
      console.error("Erro ao disparar evento Meta CAPI:", err);
    } finally {
      setSubmitting(false);
    }
  };

  if (activeSubPage === "performance-ia") {
    return (
      <div className="space-y-6">
        <PageHeader
          title="Performance do Agente de IA & Atendimento"
          subtitle="Cobertura autônoma, conversas resolvidas e qualidade no Lab."
          actions={
            <Button
              variant="outline"
              size="sm"
              onClick={fetchResults}
              disabled={loading}
            >
              <IconRefresh className="mr-1.5 h-4 w-4" />
              Atualizar
            </Button>
          }
        />

        <div className="grid gap-4 md:grid-cols-4">
          <Card>
            <CardHeader className="pb-2">
              <CardDescription>Cobertura Autônoma da IA</CardDescription>
              <CardTitle className="text-2xl">
                {summary ? `${summary.ai_active_pct.toFixed(1)}%` : "0%"}
              </CardTitle>
            </CardHeader>
            <CardContent className="text-xs text-muted-foreground">
              Conversas 1:1 com atendimento IA ativo
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-2">
              <CardDescription>Conversas em Aberto</CardDescription>
              <CardTitle className="text-2xl">
                {summary?.open_threads_count ?? 0}
              </CardTitle>
            </CardHeader>
            <CardContent className="text-xs text-muted-foreground">
              Aguardando conclusão ou qualificação
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-2">
              <CardDescription>Conversas Resolvidas</CardDescription>
              <CardTitle className="text-2xl">
                {summary?.resolved_threads_count ?? 0}
              </CardTitle>
            </CardHeader>
            <CardContent className="text-xs text-muted-foreground">
              Atendimentos finalizados com sucesso
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-2">
              <CardDescription>Nota Média do Juiz IA (Lab)</CardDescription>
              <CardTitle className="text-2xl text-primary">
                {summary ? `${summary.avg_lab_judge_score.toFixed(1)}/100` : "0/100"}
              </CardTitle>
            </CardHeader>
            <CardContent className="text-xs text-muted-foreground">
              Qualidade das simulações sintéticas
            </CardContent>
          </Card>
        </div>
      </div>
    );
  }

  if (activeSubPage === "atribuicao-capi") {
    const leadOptions: SearchableOption[] = [
      { value: "", label: "Sem lead vinculado (evento avulso)" },
      ...leads.map((l) => ({
        value: l.id,
        label: `${l.title} — ${l.contact_name}`,
      })),
    ];

    return (
      <div className="space-y-6">
        <ListingHeader
          title="Atribuição Meta Ads (Click-to-WhatsApp & CAPI)"
          subtitle="Rastreie ctwa_clid e envie conversões para a API da Meta."
          primaryActionLabel="Disparar Evento CAPI"
          primaryActionIcon={<IconPlus className="h-4 w-4" />}
          onPrimaryAction={() => setShowCapiForm((v) => !v)}
          actions={
            <Button
              variant="outline"
              size="sm"
              onClick={fetchResults}
              disabled={loading}
            >
              <IconRefresh className="mr-1.5 h-4 w-4" />
              Atualizar
            </Button>
          }
        />

        <div className="grid gap-4 md:grid-cols-3">
          <Card>
            <CardHeader className="pb-2">
              <CardDescription>Leads Atribuídos a CTWA</CardDescription>
              <CardTitle className="text-2xl">
                {summary?.ctwa_attributed_leads ?? 0}
              </CardTitle>
            </CardHeader>
            <CardContent className="text-xs text-muted-foreground">
              Oportunidades reais com ctwa_clid capturado
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-2">
              <CardDescription>Eventos CAPI Disparados</CardDescription>
              <CardTitle className="text-2xl">
                {summary?.capi_events_count ?? 0}
              </CardTitle>
            </CardHeader>
            <CardContent className="text-xs text-muted-foreground">
              Sinais enviados ao Meta Conversions API
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-2">
              <CardDescription>Receita Ganha Real</CardDescription>
              <CardTitle className="text-2xl text-emerald-600">
                {formatCurrencyBRL(summary?.won_value_cents ?? 0)}
              </CardTitle>
            </CardHeader>
            <CardContent className="text-xs text-muted-foreground">
              Exclui automaticamente registros de teste (is_test)
            </CardContent>
          </Card>
        </div>

        {showCapiForm && (
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-base">
                Registrar / Disparar Conversão Meta CAPI
              </CardTitle>
              <CardDescription>
                Se o Lead possuir ctwa_clid vinculado, o evento herda automaticamente o identificador do clique no anúncio.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleCreateCapiEvent} className="grid gap-4 md:grid-cols-4">
                <div className="space-y-1.5">
                  <label className="text-xs font-normal text-muted-foreground">
                    Lead Relacionado
                  </label>
                  <SearchableSelect
                    value={selectedLeadId}
                    onChange={setSelectedLeadId}
                    options={leadOptions}
                    placeholder="Selecionar lead"
                  />
                </div>
                <div className="space-y-1.5">
                  <label className="text-xs font-normal text-muted-foreground">
                    Evento de Conversão
                  </label>
                  <SearchableSelect
                    value={eventName}
                    onChange={setEventName}
                    options={CAPI_EVENT_OPTIONS}
                    placeholder="Evento"
                  />
                </div>
                <div className="space-y-1.5">
                  <label className="text-xs font-normal text-muted-foreground">
                    Valor da Conversão (R$)
                  </label>
                  <ClearableInput
                    value={valueReais}
                    onChange={(e) => setValueReais(e.target.value)}
                    onClear={() => setValueReais("0")}
                    placeholder="Ex.: 3500"
                  />
                </div>
                <div className="space-y-1.5">
                  <label className="text-xs font-normal text-muted-foreground">
                    CTWA Click ID (Opcional se herdado)
                  </label>
                  <ClearableInput
                    value={ctwaClid}
                    onChange={(e) => setCtwaClid(e.target.value)}
                    onClear={() => setCtwaClid("")}
                    placeholder="CTWA_..."
                  />
                </div>
                <div className="md:col-span-4 flex justify-end gap-2">
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    onClick={() => setShowCapiForm(false)}
                  >
                    Cancelar
                  </Button>
                  <Button type="submit" size="sm" disabled={submitting}>
                    {submitting ? "Disparando..." : "Enviar Evento CAPI"}
                  </Button>
                </div>
              </form>
            </CardContent>
          </Card>
        )}

        <div className="flex justify-end">
          <ColumnSelector />
        </div>

        <DataTableCard>
          {capiEvents.length === 0 ? (
            <EmptyState
              icon={<IconTargetArrow className="h-6 w-6 text-muted-foreground" />}
              title="Nenhum evento Meta CAPI registrado"
              description="Dispare eventos de conversão (Lead, QualifiedLead, Schedule, Purchase) para otimizar suas campanhas CTWA."
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b border-border bg-muted/30 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                    <th className="px-4 py-3">Evento</th>
                    <th className="px-4 py-3">CTWA Click ID</th>
                    <th className="px-4 py-3">Valor</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3">Data</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {capiEvents.map((ev) => (
                    <tr key={ev.id} className="hover:bg-muted/20">
                      <td className="px-4 py-3 font-medium text-foreground">
                        {ev.event_name}
                      </td>
                      <td className="px-4 py-3 font-mono text-xs text-muted-foreground">
                        {ev.ctwa_clid || "—"}
                      </td>
                      <td className="px-4 py-3 text-foreground">
                        {formatCurrencyBRL(ev.value_cents)}
                      </td>
                      <td className="px-4 py-3 text-xs">
                        <span className="inline-flex items-center gap-1.5">
                          <span className="h-2 w-2 rounded-full bg-emerald-500" />
                          {ev.status}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-xs text-muted-foreground">
                        {new Date(ev.created_at).toLocaleString("pt-BR")}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </DataTableCard>
      </div>
    );
  }

  const stageCounts = summary?.stage_counts || {};

  return (
    <div className="space-y-6">
      <PageHeader
        title="Resultados Comerciais & Funil de Vendas"
        subtitle="Indicadores reais de conversão livres de dados de teste."
        actions={
          <Button
            variant="outline"
            size="sm"
            onClick={fetchResults}
            disabled={loading}
          >
            <IconRefresh className="mr-1.5 h-4 w-4" />
            Atualizar Métricas
          </Button>
        }
      />

      <div className="grid gap-4 md:grid-cols-4">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Total de Leads Reais</CardDescription>
            <CardTitle className="text-2xl">
              {summary?.total_leads ?? 0}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">
            Exclui simulações sintéticas do Laboratório
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Volume Total no Pipeline</CardDescription>
            <CardTitle className="text-2xl">
              {formatCurrencyBRL(summary?.pipeline_value_cents ?? 0)}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">
            Soma das oportunidades ativas e fechadas
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Receita Fechada (Ganho)</CardDescription>
            <CardTitle className="text-2xl text-emerald-600">
              {formatCurrencyBRL(summary?.won_value_cents ?? 0)}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">
            Negócios concluídos no estágio Ganho
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Taxa de Conversão</CardDescription>
            <CardTitle className="text-2xl">
              {summary ? `${summary.conversion_rate_pct.toFixed(1)}%` : "0%"}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">
            Proporção de leads ganhos sobre o total
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Distribuição por Estágio do Funil</CardTitle>
          <CardDescription>
            Quantidade de oportunidades em cada etapa do Pipeline Kanban.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="grid gap-3 sm:grid-cols-3 md:grid-cols-6">
            {[
              { id: "novo", label: "Novo Lead" },
              { id: "qualificado", label: "Qualificado" },
              { id: "agendado", label: "Agendado" },
              { id: "proposta", label: "Proposta" },
              { id: "ganho", label: "Ganho" },
              { id: "perdido", label: "Perdido" },
            ].map((st) => (
              <div
                key={st.id}
                className="rounded-md border border-border bg-muted/20 p-3 text-center"
              >
                <div className="text-xs text-muted-foreground">{st.label}</div>
                <div className="mt-1 text-xl font-bold text-foreground">
                  {stageCounts[st.id] ?? 0}
                </div>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>
    </div>
  );
};

export default ConversaResultsView;
