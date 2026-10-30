import React, { useCallback, useEffect, useState } from "react";
import {
  IconCheck,
  IconFlask,
  IconPlayerPlay,
  IconRefresh,
  IconRobot,
  IconSparkles,
  IconWebhook,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { useRouter } from "@/core/router";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { PageHeader } from "@/components/ui/page-header";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import type { FeatureMetadata, SubNavGroup } from "@/features/registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";

export const AGENT_SUB_NAV: SubNavGroup[] = [
  {
    id: "ia-e-lab",
    label: "Agente de IA & Lab",
    items: [
      {
        id: "perfil-prompts",
        title: "Perfil & Prompts",
        summary: "Persona, campos de qualificação e transbordo",
        icon: IconSparkles,
      },
      {
        id: "bot-api",
        title: "Cérebros Externos",
        summary: "Integração via Webhook HTTP (n8n, Dify, Flowise)",
        icon: IconWebhook,
      },
      {
        id: "laboratorio",
        title: "Laboratório (Lab)",
        summary: "Simulador de cenários com nota do Juiz de IA",
        icon: IconFlask,
      },
    ],
  },
];

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "conversa_agent",
  appId: "conversa",
  slug: "agente",
  aliases: ["ia", "lab", "agent"],
  label: "Agente de IA",
  icon: IconRobot,
  category: "addon",
  order: 70,
  showInSidebar: true,
  subNavSearchPlaceholder: "Filtrar seção do agente...",
  subNav: AGENT_SUB_NAV,
};

interface AgentConfigData {
  id: string;
  workspace_id: string;
  agent_name: string;
  is_enabled: boolean;
  model_provider: string;
  model_name: string;
  system_prompt: string;
  qualification_fields: string[];
  handoff_keywords: string[];
  coalesce_window_ms: number;
  external_bot_enabled: boolean;
  external_bot_url?: string | null;
  external_bot_token_last4?: string | null;
}

interface LabRunItem {
  id: string;
  workspace_id: string;
  persona_name: string;
  scenario_prompt: string;
  customer_message: string;
  agent_reply: string;
  extracted_ficha: Record<string, string>;
  judge_score: number;
  judge_verdict: string;
  judge_feedback: string;
  is_test: boolean;
  created_at: string;
}

const PROVIDER_OPTIONS: SearchableOption[] = [
  { value: "openai", label: "OpenAI (GPT-4o / Mini)" },
  { value: "anthropic", label: "Anthropic (Claude 3.7 Sonnet)" },
  { value: "gemini", label: "Google Gemini 2.5 Pro" },
];

export const ConversaAgentView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const { segments } = useRouter();

  const rawSub =
    segments[0]?.toLowerCase() === "app" ? segments[3] : segments[1];
  const activeSubPage =
    rawSub === "bot-api"
      ? "bot-api"
      : rawSub === "laboratorio"
        ? "laboratorio"
        : "perfil-prompts";

  const [config, setConfig] = useState<AgentConfigData | null>(null);
  const [labRuns, setLabRuns] = useState<LabRunItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [savedNotice, setSavedNotice] = useState(false);

  // Editable config fields
  const [agentName, setAgentName] = useState("Assistente Conversa IA");
  const [isEnabled, setIsEnabled] = useState(true);
  const [modelProvider, setModelProvider] = useState("openai");
  const [modelName, setModelName] = useState("gpt-4o-mini");
  const [systemPrompt, setSystemPrompt] = useState("");
  const [qualFieldsText, setQualFieldsText] = useState("interesse, orcamento, urgencia");
  const [handoffText, setHandoffText] = useState("atendente, humano, gerente");
  const [coalesceMs, setCoalesceMs] = useState("3500");

  // External bot API fields
  const [extEnabled, setExtEnabled] = useState(false);
  const [extUrl, setExtUrl] = useState("");
  const [extToken, setExtToken] = useState("");

  // Lab simulator fields
  const [personaName, setPersonaName] = useState("Cliente Interessado");
  const [scenarioPrompt, setScenarioPrompt] = useState(
    "Lead vindo de anúncio CTWA pedindo orçamento e prazo."
  );
  const [customerMessage, setCustomerMessage] = useState(
    "Olá! Vi o anúncio no Instagram. Qual o valor do pacote completo? Meu orçamento é R$ 3.500 e tenho urgência."
  );
  const [runningSim, setRunningSim] = useState(false);

  const fetchAgentData = useCallback(async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    try {
      const [cfgRes, runsRes] = await Promise.all([
        AXIOS_INSTANCE.get<AgentConfigData>(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/agent/config`
        ),
        AXIOS_INSTANCE.get<LabRunItem[]>(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/agent/lab/runs`
        ),
      ]);
      const c = cfgRes.data;
      setConfig(c);
      setAgentName(c.agent_name);
      setIsEnabled(c.is_enabled);
      setModelProvider(c.model_provider);
      setModelName(c.model_name);
      setSystemPrompt(c.system_prompt);
      setQualFieldsText((c.qualification_fields || []).join(", "));
      setHandoffText((c.handoff_keywords || []).join(", "));
      setCoalesceMs(String(c.coalesce_window_ms));
      setExtEnabled(c.external_bot_enabled);
      setExtUrl(c.external_bot_url || "");
      setLabRuns(runsRes.data);
    } catch (err) {
      console.error("Erro ao carregar configurações do Agente IA:", err);
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace]);

  useEffect(() => {
    fetchAgentData();
  }, [fetchAgentData]);

  const handleSaveConfig = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace) return;
    setSaving(true);
    setSavedNotice(false);
    try {
      const qualificationFields = qualFieldsText
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const handoffKeywords = handoffText
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);

      const payload: Record<string, unknown> = {
        agent_name: agentName.trim() || "Assistente Conversa IA",
        is_enabled: isEnabled,
        model_provider: modelProvider,
        model_name: modelName.trim() || "gpt-4o-mini",
        system_prompt: systemPrompt,
        qualification_fields: qualificationFields,
        handoff_keywords: handoffKeywords,
        coalesce_window_ms: Number.parseInt(coalesceMs, 10) || 3500,
        external_bot_enabled: extEnabled,
        external_bot_url: extUrl.trim() || null,
      };
      if (extToken.trim()) {
        payload.external_bot_token = extToken.trim();
      }

      const res = await AXIOS_INSTANCE.put<AgentConfigData>(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/agent/config`,
        payload
      );
      setConfig(res.data);
      setExtToken("");
      setSavedNotice(true);
    } catch (err) {
      console.error("Erro ao salvar configurações do agente:", err);
    } finally {
      setSaving(false);
    }
  };

  const handleRunLabSimulation = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !customerMessage.trim()) return;
    setRunningSim(true);
    try {
      const res = await AXIOS_INSTANCE.post<LabRunItem>(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/agent/lab/runs`,
        {
          persona_name: personaName.trim() || "Cliente Interessado",
          scenario_prompt: scenarioPrompt.trim(),
          customer_message: customerMessage.trim(),
        }
      );
      setLabRuns((prev) => [res.data, ...prev]);
    } catch (err) {
      console.error("Erro ao executar simulação no Lab:", err);
    } finally {
      setRunningSim(false);
    }
  };

  if (activeSubPage === "bot-api") {
    return (
      <div className="space-y-6">
        <PageHeader
          title="Cérebros Externos (Bot API & n8n / Dify / Flowise)"
          subtitle="Conecte fluxos cognitivos externos via Webhook assíncrono."
        />
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Roteador de Cérebro Externo</CardTitle>
            <CardDescription>
              Quando ativado, as mensagens recebidas na Caixa de Entrada com IA ligada são encaminhadas para o seu endpoint HTTP.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSaveConfig} className="space-y-4">
              <div className="flex items-center justify-between rounded-md border border-border p-3.5">
                <div>
                  <div className="text-sm font-medium text-foreground">
                    Habilitar Cérebro Externo (Bot API)
                  </div>
                  <div className="text-xs text-muted-foreground">
                    Substitui ou complementa o prompt nativo por um agente externo via HTTP POST.
                  </div>
                </div>
                <Switch checked={extEnabled} onCheckedChange={setExtEnabled} />
              </div>

              <div className="grid gap-4 md:grid-cols-2">
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-muted-foreground">
                    URL do Webhook do Bot Externo
                  </label>
                  <ClearableInput
                    value={extUrl}
                    onChange={(e) => setExtUrl(e.target.value)}
                    onClear={() => setExtUrl("")}
                    placeholder="https://n8n.suaempresa.com/webhook/conversa-bot"
                  />
                </div>
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-muted-foreground">
                    Bearer Token de Autenticação{" "}
                    {config?.external_bot_token_last4
                      ? `(Atual: ${config.external_bot_token_last4})`
                      : ""}
                  </label>
                  <ClearableInput
                    type="password"
                    value={extToken}
                    onChange={(e) => setExtToken(e.target.value)}
                    onClear={() => setExtToken("")}
                    placeholder="Novo token secreto (opcional)"
                  />
                </div>
              </div>

              <div className="flex items-center justify-end gap-3">
                {savedNotice && (
                  <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-600">
                    <IconCheck className="h-4 w-4" /> Configuração salva
                  </span>
                )}
                <Button type="submit" size="sm" disabled={saving}>
                  {saving ? "Salvando..." : "Salvar Cérebro Externo"}
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      </div>
    );
  }

  if (activeSubPage === "laboratorio") {
    return (
      <div className="space-y-6">
        <PageHeader
          title="Laboratório de Simulação e Juiz de IA"
          subtitle="Teste cenários sintéticos isolados (is_test) sem afetar o funil."
          actions={
            <Button
              variant="outline"
              size="sm"
              onClick={fetchAgentData}
              disabled={loading}
            >
              <IconRefresh className="mr-1.5 h-4 w-4" />
              Atualizar Bateria
            </Button>
          }
        />

        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-base">Disparar Simulação Controlada</CardTitle>
            <CardDescription>
              Todas as execuções do Laboratório são marcadas com is_test=true e avaliadas automaticamente pelo Juiz de IA (0 a 100).
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleRunLabSimulation} className="grid gap-4 md:grid-cols-3">
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-muted-foreground">
                  Persona do Cliente Simulado
                </label>
                <ClearableInput
                  value={personaName}
                  onChange={(e) => setPersonaName(e.target.value)}
                  onClear={() => setPersonaName("")}
                  placeholder="Ex.: Cliente Urgente Meta Ads"
                  required
                />
              </div>
              <div className="space-y-1.5 md:col-span-2">
                <label className="text-xs font-medium text-muted-foreground">
                  Contexto / Cenário de Teste
                </label>
                <ClearableInput
                  value={scenarioPrompt}
                  onChange={(e) => setScenarioPrompt(e.target.value)}
                  onClear={() => setScenarioPrompt("")}
                  placeholder="Ex.: Cliente perguntando preço e querendo agendar"
                  required
                />
              </div>
              <div className="space-y-1.5 md:col-span-3">
                <label className="text-xs font-medium text-muted-foreground">
                  Mensagem Simulada do Cliente
                </label>
                <ClearableInput
                  value={customerMessage}
                  onChange={(e) => setCustomerMessage(e.target.value)}
                  onClear={() => setCustomerMessage("")}
                  placeholder="Digite a fala do cliente para testar extração da ficha e resposta..."
                  required
                />
              </div>
              <div className="md:col-span-3 flex justify-end">
                <Button type="submit" size="sm" disabled={runningSim}>
                  <IconPlayerPlay className="mr-1.5 h-4 w-4" />
                  {runningSim ? "Executando Simulação..." : "Executar Simulação + Juiz IA"}
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>

        <DataTableCard>
          {labRuns.length === 0 ? (
            <EmptyState
              icon={<IconFlask className="h-6 w-6 text-muted-foreground" />}
              title="Nenhuma bateria executada no Laboratório"
              description="Dispare uma simulação acima para inspecionar a extração de ficha e a nota do Juiz de IA."
            />
          ) : (
            <div className="divide-y divide-border">
              {labRuns.map((run) => (
                <div key={run.id} className="p-4 space-y-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span
                        className={`h-2.5 w-2.5 rounded-full ${
                          run.judge_score >= 80 ? "bg-emerald-500" : "bg-amber-500"
                        }`}
                      />
                      <span className="text-sm font-semibold text-foreground">
                        {run.persona_name}
                      </span>
                      <span className="text-xs text-muted-foreground">
                        · {run.scenario_prompt}
                      </span>
                    </div>
                    <div className="text-xs font-semibold">
                      Nota do Juiz IA:{" "}
                      <span className="text-primary">{run.judge_score}/100</span> (
                      {run.judge_verdict})
                    </div>
                  </div>

                  <div className="grid gap-3 md:grid-cols-2 text-xs">
                    <div className="rounded-md border border-border bg-muted/20 p-3">
                      <div className="font-semibold text-muted-foreground mb-1">
                        Entrada do Cliente (is_test=true):
                      </div>
                      <p className="text-foreground">{run.customer_message}</p>
                    </div>
                    <div className="rounded-md border border-border bg-primary/5 p-3">
                      <div className="font-semibold text-primary mb-1">
                        Resposta Gerada pelo Agente:
                      </div>
                      <p className="text-foreground">{run.agent_reply}</p>
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
                    <div>
                      <strong>Ficha Extraída:</strong>{" "}
                      {Object.keys(run.extracted_ficha || {}).length > 0
                        ? JSON.stringify(run.extracted_ficha)
                        : "Nenhum campo extraído"}
                    </div>
                    <div>{run.judge_feedback}</div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </DataTableCard>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Perfil do Agente de IA & Qualificação"
        subtitle="Configure instruções, campos da ficha e gatilhos de transbordo."
      />

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Comportamento Cognitivo e Coalescência</CardTitle>
          <CardDescription>
            O agente responde automaticamente conversas com IA ativa e extrai campos para a Ficha de Qualificação do contato.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSaveConfig} className="space-y-4">
            <div className="flex items-center justify-between rounded-md border border-border p-3.5">
              <div>
                <div className="text-sm font-medium text-foreground">
                  Atendimento Autônomo Habilitado no Workspace
                </div>
                <div className="text-xs text-muted-foreground">
                  Ativa a resposta automática e qualificação de leads nas conversas omnichannel.
                </div>
              </div>
              <Switch checked={isEnabled} onCheckedChange={setIsEnabled} />
            </div>

            <div className="grid gap-4 md:grid-cols-4">
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-muted-foreground">
                  Nome da Persona IA
                </label>
                <ClearableInput
                  value={agentName}
                  onChange={(e) => setAgentName(e.target.value)}
                  onClear={() => setAgentName("")}
                  placeholder="Sofia Concierge"
                  required
                />
              </div>
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-muted-foreground">
                  Provedor LLM
                </label>
                <SearchableSelect
                  value={modelProvider}
                  onChange={setModelProvider}
                  options={PROVIDER_OPTIONS}
                  placeholder="Provedor"
                />
              </div>
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-muted-foreground">
                  Modelo LLM
                </label>
                <ClearableInput
                  value={modelName}
                  onChange={(e) => setModelName(e.target.value)}
                  onClear={() => setModelName("gpt-4o-mini")}
                  placeholder="gpt-4o-mini"
                />
              </div>
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-muted-foreground">
                  Janela de Coalescência (ms)
                </label>
                <ClearableInput
                  value={coalesceMs}
                  onChange={(e) => setCoalesceMs(e.target.value)}
                  onClear={() => setCoalesceMs("3500")}
                  placeholder="3500"
                />
              </div>
            </div>

            <div className="grid gap-4 md:grid-cols-2">
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-muted-foreground">
                  Campos da Ficha de Qualificação (separados por vírgula)
                </label>
                <ClearableInput
                  value={qualFieldsText}
                  onChange={(e) => setQualFieldsText(e.target.value)}
                  onClear={() => setQualFieldsText("")}
                  placeholder="interesse, orcamento, urgencia, cidade"
                />
              </div>
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-muted-foreground">
                  Palavras-Chave de Handoff Humano (pausam a IA automaticamente)
                </label>
                <ClearableInput
                  value={handoffText}
                  onChange={(e) => setHandoffText(e.target.value)}
                  onClear={() => setHandoffText("")}
                  placeholder="atendente, humano, gerente, reclamacao"
                />
              </div>
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">
                Prompt de Sistema (Instruções Mestras do Agente)
              </label>
              <textarea
                rows={4}
                value={systemPrompt}
                onChange={(e) => setSystemPrompt(e.target.value)}
                className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary/30"
                placeholder="Descreva o tom de voz, regras comerciais e perguntas de qualificação..."
              />
            </div>

            <div className="flex items-center justify-end gap-3">
              {savedNotice && (
                <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-600">
                  <IconCheck className="h-4 w-4" /> Perfil atualizado com sucesso
                </span>
              )}
              <Button type="submit" size="sm" disabled={saving}>
                {saving ? "Salvando..." : "Salvar Configurações do Agente"}
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>
    </div>
  );
};

export default ConversaAgentView;
