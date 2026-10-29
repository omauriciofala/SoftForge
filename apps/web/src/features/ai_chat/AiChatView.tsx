import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  IconBrain,
  IconCheck,
  IconCopy,
  IconEdit,
  IconKey,
  IconLayoutSidebarLeftCollapse,
  IconLayoutSidebarLeftExpand,
  IconMessagePlus,
  IconMessages,
  IconPlayerPlay,
  IconPlus,
  IconRefresh,
  IconRobot,
  IconSearch,
  IconSend,
  IconSettings,
  IconSparkles,
  IconTrash,
  IconUser,
  IconWorld,
  IconX,
} from "@tabler/icons-react";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { PageHeader } from "@/components/ui/page-header";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import type { FeatureMetadata } from "@/features/registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { cn } from "@/lib/utils";

const STORAGE_COLLAPSED_KEY = "softforge_secondary_sidebar_collapsed";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "ai_chat",
  slug: "inicio",
  aliases: ["ai_chat", "ai-chat", "chat-ia", "assistant", "home"],
  label: "Início & Chat IA",
  icon: IconSparkles,
  category: "addon",
  order: 1,
  showInSidebar: true,
  customShellLayout: true,
};

type AiProviderType = "openai" | "gemini" | "anthropic" | "openai_compatible";

interface AiProviderConfigInfo {
  id: string;
  workspace_id: string;
  user_id?: string | null;
  provider: AiProviderType;
  model: string;
  api_key_masked: string;
  has_api_key: boolean;
  base_url?: string | null;
  system_prompt?: string | null;
  temperature: number;
  is_active: boolean;
  updated_at: string;
}

interface AiSettingsOverview {
  active_source: "user_override" | "workspace_global" | "unconfigured";
  effective_provider?: AiProviderType | null;
  effective_model?: string | null;
  workspace_config?: AiProviderConfigInfo | null;
  user_config?: AiProviderConfigInfo | null;
}

interface AiMessageItem {
  id: string;
  conversation_id: string;
  workspace_id: string;
  role: "user" | "assistant" | "system";
  content: string;
  provider?: string | null;
  model?: string | null;
  created_at: string;
}

interface AiConversationSummary {
  id: string;
  workspace_id: string;
  user_id: string;
  title: string;
  provider?: string | null;
  model?: string | null;
  created_at: string;
  updated_at: string;
}

interface AiConversationDetail extends AiConversationSummary {
  messages: AiMessageItem[];
}

interface AiSendMessageResponse {
  conversation: AiConversationSummary;
  user_message: AiMessageItem;
  assistant_message: AiMessageItem;
  active_source: "user_override" | "workspace_global";
  knowledge_sources: string[];
}

interface AiTestConnectionResponse {
  ok: boolean;
  provider: string;
  model: string;
  latency_ms: number;
  reply_preview: string;
  message: string;
}

const PROVIDER_OPTIONS: SearchableOption[] = [
  {
    value: "openai",
    label: "OpenAI (Oficial)",
    subtitle: "GPT-4o, GPT-4o Mini, o3-mini — api.openai.com",
  },
  {
    value: "gemini",
    label: "Google Gemini (AI Studio)",
    subtitle: "Gemini 2.5 Flash, Gemini 2.5 Pro — generativelanguage.googleapis.com",
  },
  {
    value: "anthropic",
    label: "Anthropic Claude",
    subtitle: "Claude 3.5 Sonnet, Claude 3.5 Haiku — api.anthropic.com",
  },
  {
    value: "openai_compatible",
    label: "OpenRouter / Groq / Compatível OpenAI",
    subtitle: "Qualquer endpoint compatível com /v1/chat/completions",
  },
];

const MODEL_SUGGESTIONS: Record<AiProviderType, string[]> = {
  openai: ["gpt-4o-mini", "gpt-4o", "o3-mini"],
  gemini: ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"],
  anthropic: ["claude-3-5-sonnet-latest", "claude-3-5-haiku-latest"],
  openai_compatible: [
    "openai/gpt-4o-mini",
    "anthropic/claude-3.5-sonnet",
    "meta-llama/llama-3.3-70b-instruct",
  ],
};

const STARTER_PROMPTS = [
  {
    title: "Planejamento & Prioridades do Dia",
    description: "Estruturar um checklist executivo de foco e entregas prioritárias para hoje.",
    prompt:
      "Ajude-me a estruturar um plano de produtividade para o dia de hoje dividido em: 1) Prioridade Crítica, 2) Entregas Técnicas e 3) Revisão Rápida.",
  },
  {
    title: "Especificação Técnica & Arquitetura",
    description: "Redigir um rascunho de ADR, contrato de API ou modelagem de fatia vertical.",
    prompt:
      "Crie um template enxuto de especificação técnica para uma nova funcionalidade seguindo Vertical Slice Architecture ( Modelos, Schemas, Service, Router e View ).",
  },
  {
    title: "Análise de Gargalos Operacionais",
    description: "Identificar oportunidades de automação e melhoria de fluxo na operação.",
    prompt:
      "Quais são as melhores práticas para diagnosticar gargalos em fluxos operacionais e transformá-los em rotinas automatizadas?",
  },
  {
    title: "Consulta à Base de Conhecimento",
    description: "Pesquisar procedimentos, manuais e regras indexadas neste Workspace.",
    prompt:
      "Com base nos documentos indexados no nosso Workspace, faça um resumo dos principais padrões e diretrizes operacionais disponíveis.",
  },
];

function providerDisplayName(provider?: string | null): string {
  switch (provider) {
    case "openai":
      return "OpenAI";
    case "gemini":
      return "Google Gemini";
    case "anthropic":
      return "Anthropic Claude";
    case "openai_compatible":
      return "OpenRouter / Compatível";
    default:
      return provider || "IA";
  }
}

export const AiChatView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const wsId = activeWorkspace?.id;

  // Sub-Sidebar de Histórico de Conversas
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(() => {
    if (typeof window !== "undefined") {
      return localStorage.getItem(STORAGE_COLLAPSED_KEY) === "1";
    }
    return false;
  });
  const [historyFilter, setHistoryFilter] = useState("");

  // Estado das Configurações e Conversas
  const [settings, setSettings] = useState<AiSettingsOverview | null>(null);
  const [conversations, setConversations] = useState<AiConversationSummary[]>([]);
  const [activeConversation, setActiveConversation] = useState<AiConversationDetail | null>(null);
  const [isLoadingInitial, setIsLoadingInitial] = useState(true);

  // Composer de Mensagem
  const [messageInput, setMessageInput] = useState("");
  const [useKnowledgeRag, setUseKnowledgeRag] = useState(true);
  const [isSending, setIsSending] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);
  const [lastSources, setLastSources] = useState<string[]>([]);
  const [copiedMsgId, setCopiedMsgId] = useState<string | null>(null);
  const composerRef = useRef<HTMLTextAreaElement>(null);

  // Edição inline de título de conversa
  const [renamingConvId, setRenamingConvId] = useState<string | null>(null);
  const [renamingTitle, setRenamingTitle] = useState("");

  // Modal de Configuração da Conexão de IA (Híbrido: Workspace Global vs. Override Pessoal)
  const [isConfigModalOpen, setIsConfigModalOpen] = useState(false);
  const [configScope, setConfigScope] = useState<"workspace" | "user">("workspace");
  const [cfgProvider, setCfgProvider] = useState<AiProviderType>("openai");
  const [cfgModel, setCfgModel] = useState("gpt-4o-mini");
  const [cfgApiKey, setCfgApiKey] = useState("");
  const [cfgBaseUrl, setCfgBaseUrl] = useState("");
  const [cfgSystemPrompt, setCfgSystemPrompt] = useState("");
  const [cfgTemperature, setCfgTemperature] = useState(0.7);
  const [isSavingConfig, setIsSavingConfig] = useState(false);
  const [isTestingConfig, setIsTestingConfig] = useState(false);
  const [configFeedback, setConfigFeedback] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);

  const toggleSidebarCollapsed = () => {
    const next = !sidebarCollapsed;
    setSidebarCollapsed(next);
    if (typeof window !== "undefined") {
      localStorage.setItem(STORAGE_COLLAPSED_KEY, next ? "1" : "0");
    }
  };

  const syncFormWithScope = useCallback(
    (scope: "workspace" | "user", currentSettings: AiSettingsOverview | null) => {
      const target =
        scope === "workspace"
          ? currentSettings?.workspace_config
          : currentSettings?.user_config;
      if (target) {
        setCfgProvider(target.provider);
        setCfgModel(target.model);
        setCfgApiKey("");
        setCfgBaseUrl(target.base_url || "");
        setCfgSystemPrompt(target.system_prompt || "");
        setCfgTemperature(target.temperature ?? 0.7);
      } else {
        setCfgProvider("openai");
        setCfgModel("gpt-4o-mini");
        setCfgApiKey("");
        setCfgBaseUrl("");
        setCfgSystemPrompt("");
        setCfgTemperature(0.7);
      }
      setConfigFeedback(null);
    },
    []
  );

  const loadConversationDetail = useCallback(
    async (convId: string) => {
      if (!wsId) return;
      try {
        const res = await AXIOS_INSTANCE.get<AiConversationDetail>(
          `/api/v1/workspaces/${wsId}/ai-chat/conversations/${convId}`
        );
        setActiveConversation(res.data);
        setChatError(null);
      } catch (err) {
        console.error("Erro ao carregar conversa de IA:", err);
      }
    },
    [wsId]
  );

  const loadWorkspaceAiData = useCallback(async () => {
    if (!wsId) return;
    setIsLoadingInitial(true);
    try {
      const [settingsRes, convsRes] = await Promise.all([
        AXIOS_INSTANCE.get<AiSettingsOverview>(`/api/v1/workspaces/${wsId}/ai-chat/settings`),
        AXIOS_INSTANCE.get<AiConversationSummary[]>(
          `/api/v1/workspaces/${wsId}/ai-chat/conversations`
        ),
      ]);
      setSettings(settingsRes.data);
      setConversations(convsRes.data);

      if (convsRes.data.length > 0) {
        await loadConversationDetail(convsRes.data[0].id);
      } else {
        setActiveConversation(null);
      }
    } catch (err) {
      console.error("Falha ao inicializar Chat de IA:", err);
    } finally {
      setIsLoadingInitial(false);
    }
  }, [wsId, loadConversationDetail]);

  useEffect(() => {
    loadWorkspaceAiData();
  }, [loadWorkspaceAiData]);

  const filteredConversations = useMemo(() => {
    const q = historyFilter.trim().toLowerCase();
    if (!q) return conversations;
    return conversations.filter((c) => c.title.toLowerCase().includes(q));
  }, [conversations, historyFilter]);

  const handleOpenConfigModal = (initialScope?: "workspace" | "user") => {
    const targetScope =
      initialScope ||
      (settings?.active_source === "user_override" ? "user" : "workspace");
    setConfigScope(targetScope);
    syncFormWithScope(targetScope, settings);
    setIsConfigModalOpen(true);
  };

  const handleCreateNewConversation = async () => {
    if (!wsId) return;
    try {
      const res = await AXIOS_INSTANCE.post<AiConversationDetail>(
        `/api/v1/workspaces/${wsId}/ai-chat/conversations`,
        { title: "Nova Conversa" }
      );
      setConversations((prev) => [res.data, ...prev]);
      setActiveConversation(res.data);
      setChatError(null);
      setLastSources([]);
      window.setTimeout(() => composerRef.current?.focus(), 30);
    } catch (err) {
      console.error("Erro ao criar conversa:", err);
    }
  };

  const handleRenameConversation = async (convId: string) => {
    if (!wsId || !renamingTitle.trim()) {
      setRenamingConvId(null);
      return;
    }
    try {
      const res = await AXIOS_INSTANCE.patch<AiConversationSummary>(
        `/api/v1/workspaces/${wsId}/ai-chat/conversations/${convId}`,
        { title: renamingTitle.trim() }
      );
      setConversations((prev) =>
        prev.map((c) => (c.id === convId ? res.data : c))
      );
      if (activeConversation?.id === convId) {
        setActiveConversation((prev) =>
          prev ? { ...prev, title: res.data.title } : null
        );
      }
    } catch (err) {
      console.error("Erro ao renomear conversa:", err);
    } finally {
      setRenamingConvId(null);
    }
  };

  const handleDeleteConversation = async (convId: string) => {
    if (!wsId) return;
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${wsId}/ai-chat/conversations/${convId}`
      );
      const remaining = conversations.filter((c) => c.id !== convId);
      setConversations(remaining);
      if (activeConversation?.id === convId) {
        if (remaining.length > 0) {
          await loadConversationDetail(remaining[0].id);
        } else {
          setActiveConversation(null);
        }
      }
    } catch (err) {
      console.error("Erro ao excluir conversa:", err);
    }
  };

  const handleSendMessage = async (customPrompt?: string) => {
    if (!wsId || isSending) return;
    const textToSend = (customPrompt ?? messageInput).trim();
    if (!textToSend) return;

    if (settings?.active_source === "unconfigured") {
      handleOpenConfigModal("workspace");
      return;
    }

    setIsSending(true);
    setChatError(null);
    if (!customPrompt) {
      setMessageInput("");
    }

    try {
      let targetConvId = activeConversation?.id;
      if (!targetConvId) {
        const created = await AXIOS_INSTANCE.post<AiConversationDetail>(
          `/api/v1/workspaces/${wsId}/ai-chat/conversations`,
          { title: "Nova Conversa" }
        );
        targetConvId = created.data.id;
        setActiveConversation(created.data);
        setConversations((prev) => [created.data, ...prev]);
      }

      const res = await AXIOS_INSTANCE.post<AiSendMessageResponse>(
        `/api/v1/workspaces/${wsId}/ai-chat/conversations/${targetConvId}/messages`,
        {
          content: textToSend,
          use_knowledge_rag: useKnowledgeRag,
        }
      );

      const { conversation, user_message, assistant_message, knowledge_sources } =
        res.data;

      setActiveConversation((prev) => {
        const existingMsgs = prev?.id === conversation.id ? prev.messages : [];
        return {
          ...conversation,
          messages: [...existingMsgs, user_message, assistant_message],
        };
      });

      setConversations((prev) => {
        const others = prev.filter((c) => c.id !== conversation.id);
        return [conversation, ...others];
      });
      setLastSources(knowledge_sources || []);
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } } };
      setChatError(
        axiosErr?.response?.data?.detail ||
          "Não foi possível obter resposta do provedor de IA. Verifique a Chave de API e o modelo configurado."
      );
    } finally {
      setIsSending(false);
    }
  };

  const handleActivateDemoConnection = async () => {
    if (!wsId) return;
    try {
      const res = await AXIOS_INSTANCE.put<AiSettingsOverview>(
        `/api/v1/workspaces/${wsId}/ai-chat/settings/workspace`,
        {
          provider: "openai",
          model: "gpt-4o-mini",
          api_key: "sk-demo-softforge-workspace",
          system_prompt:
            "Você é o Assistente de Produtividade do SoftForge. Responda de forma estruturada e objetiva.",
          temperature: 0.7,
          is_active: true,
        }
      );
      setSettings(res.data);
      setChatError(null);
    } catch (err) {
      console.error("Erro ao ativar conexão de demonstração:", err);
    }
  };

  const handleSaveConfig = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!wsId) return;
    setIsSavingConfig(true);
    setConfigFeedback(null);

    try {
      const endpoint =
        configScope === "workspace"
          ? `/api/v1/workspaces/${wsId}/ai-chat/settings/workspace`
          : `/api/v1/workspaces/${wsId}/ai-chat/settings/me`;

      const res = await AXIOS_INSTANCE.put<AiSettingsOverview>(endpoint, {
        provider: cfgProvider,
        model: cfgModel.trim(),
        api_key: cfgApiKey.trim() || null,
        base_url: cfgBaseUrl.trim() || null,
        system_prompt: cfgSystemPrompt.trim() || null,
        temperature: cfgTemperature,
        is_active: true,
      });

      setSettings(res.data);
      setCfgApiKey("");
      setConfigFeedback({
        type: "success",
        text:
          configScope === "workspace"
            ? "Conexão Global do Workspace salva com sucesso!"
            : "Sua Chave de API Pessoal (override da sessão) foi salva com sucesso!",
      });
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } } };
      setConfigFeedback({
        type: "error",
        text:
          axiosErr?.response?.data?.detail ||
          "Falha ao salvar configuração de conexão de IA.",
      });
    } finally {
      setIsSavingConfig(false);
    }
  };

  const handleClearUserOverride = async () => {
    if (!wsId) return;
    setIsSavingConfig(true);
    setConfigFeedback(null);
    try {
      const res = await AXIOS_INSTANCE.delete<AiSettingsOverview>(
        `/api/v1/workspaces/${wsId}/ai-chat/settings/me`
      );
      setSettings(res.data);
      syncFormWithScope("user", res.data);
      setConfigFeedback({
        type: "success",
        text: "Override pessoal removido. Sua sessão voltou a seguir a conexão Global do Workspace.",
      });
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } } };
      setConfigFeedback({
        type: "error",
        text: axiosErr?.response?.data?.detail || "Erro ao remover override pessoal.",
      });
    } finally {
      setIsSavingConfig(false);
    }
  };

  const handleTestConnection = async () => {
    if (!wsId) return;
    setIsTestingConfig(true);
    setConfigFeedback(null);
    try {
      const res = await AXIOS_INSTANCE.post<AiTestConnectionResponse>(
        `/api/v1/workspaces/${wsId}/ai-chat/test-connection`,
        {
          scope: configScope,
          provider: cfgProvider,
          model: cfgModel.trim(),
          api_key: cfgApiKey.trim() || null,
          base_url: cfgBaseUrl.trim() || null,
        }
      );
      setConfigFeedback({
        type: "success",
        text: `${res.data.message} Resposta: "${res.data.reply_preview}"`,
      });
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } } };
      setConfigFeedback({
        type: "error",
        text:
          axiosErr?.response?.data?.detail ||
          "Falha ao testar conexão com o provedor de IA.",
      });
    } finally {
      setIsTestingConfig(false);
    }
  };

  const handleCopyMessage = async (msg: AiMessageItem) => {
    try {
      await navigator.clipboard.writeText(msg.content);
      setCopiedMsgId(msg.id);
      window.setTimeout(() => setCopiedMsgId(null), 1800);
    } catch {
      // Ignore clipboard errors
    }
  };

  const isConfigured = settings && settings.active_source !== "unconfigured";
  const currentScopeConfig =
    configScope === "workspace" ? settings?.workspace_config : settings?.user_config;

  const connectionSubtitle = useMemo(() => {
    if (!settings || settings.active_source === "unconfigured") {
      return "Nenhuma Chave de API configurada — configure a conexão do Workspace ou da sua sessão para iniciar.";
    }
    const prov = providerDisplayName(settings.effective_provider);
    const scopeText =
      settings.active_source === "user_override"
        ? "Minha Chave Pessoal (Override da Sessão)"
        : "Conexão Global do Workspace";
    return `Conectado a ${prov} · Modelo ${settings.effective_model} (${scopeText})`;
  }, [settings]);

  return (
    <div className="flex-1 flex min-w-0">
      {/* Sub-Sidebar Esquerda Colapsável: Histórico de Conversas do Chat de IA */}
      <aside
        aria-label="Histórico de conversas de IA"
        className={cn(
          "sticky top-14 h-[calc(100vh-3.5rem)] border-r border-border bg-muted/25 dark:bg-card/50 flex flex-col justify-between shrink-0 transition-all duration-200 z-10",
          sidebarCollapsed ? "w-13" : "w-60"
        )}
      >
        <div className="flex flex-col min-h-0">
          {/* Topo da Sub-Sidebar */}
          <div
            className={cn(
              "py-2 border-b border-border bg-card/70 flex items-center shrink-0",
              sidebarCollapsed ? "justify-center px-1" : "justify-between px-3"
            )}
          >
            {!sidebarCollapsed && (
              <div className="flex items-center gap-2 min-w-0 pr-2">
                <div className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-primary/10 text-primary border border-primary/20">
                  <IconMessages size={14} stroke={1.8} />
                </div>
                <div className="flex flex-col leading-tight min-w-0">
                  <span className="text-xs font-bold tracking-tight text-foreground truncate">
                    Conversas de IA
                  </span>
                  <span className="text-[9px] font-mono text-muted-foreground truncate">
                    /inicio • {conversations.length} salvas
                  </span>
                </div>
              </div>
            )}

            <button
              type="button"
              onClick={toggleSidebarCollapsed}
              title={
                sidebarCollapsed
                  ? "Expandir histórico de conversas"
                  : "Recolher histórico de conversas"
              }
              aria-label={
                sidebarCollapsed
                  ? "Expandir histórico de conversas"
                  : "Recolher histórico de conversas"
              }
              className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md border border-border bg-background text-muted-foreground hover:bg-muted hover:text-foreground transition-colors shadow-2xs"
            >
              {sidebarCollapsed ? (
                <IconLayoutSidebarLeftExpand size={14} stroke={1.8} />
              ) : (
                <IconLayoutSidebarLeftCollapse size={14} stroke={1.8} />
              )}
            </button>
          </div>

          {/* Botão + Nova Conversa & Busca Rápida */}
          {sidebarCollapsed ? (
            <div className="p-1.5 border-b border-border flex justify-center">
              <button
                type="button"
                onClick={handleCreateNewConversation}
                title="Nova Conversa"
                aria-label="Nova Conversa"
                className="flex h-8 w-8 items-center justify-center rounded-md bg-primary text-primary-foreground hover:bg-primary/90 transition-colors shadow-2xs"
              >
                <IconPlus size={16} stroke={2} />
              </button>
            </div>
          ) : (
            <div className="p-2.5 border-b border-border bg-card/40 space-y-2 shrink-0">
              <Button
                type="button"
                size="sm"
                onClick={handleCreateNewConversation}
                className="w-full h-8 text-xs gap-1.5 shadow-2xs"
              >
                <IconMessagePlus size={15} stroke={2} />
                Nova Conversa
              </Button>
              <ClearableInput
                value={historyFilter}
                onChange={(e) => setHistoryFilter(e.target.value)}
                onClear={() => setHistoryFilter("")}
                placeholder="Filtrar conversa..."
                leftIcon={<IconSearch size={12} />}
                className="h-7 text-xs"
              />
            </div>
          )}

          {/* Lista de Conversas */}
          <nav className="px-2 py-1.5 space-y-1">
            {!sidebarCollapsed && (
              <div className="px-2 pb-0.5 text-[10px] font-bold uppercase tracking-wider text-muted-foreground/85 truncate">
                Histórico Recente
              </div>
            )}

            {filteredConversations.length === 0 && !sidebarCollapsed && (
              <p className="px-2 py-4 text-xs text-muted-foreground text-center">
                {historyFilter
                  ? "Nenhuma conversa encontrada."
                  : "Nenhuma conversa iniciada ainda."}
              </p>
            )}

            {filteredConversations.map((conv) => {
              const isActive = activeConversation?.id === conv.id;

              if (sidebarCollapsed) {
                return (
                  <button
                    key={conv.id}
                    type="button"
                    onClick={() => loadConversationDetail(conv.id)}
                    title={conv.title}
                    className={cn(
                      "mx-auto flex h-7 w-7 items-center justify-center rounded-md text-[11px] font-bold transition-all",
                      isActive
                        ? "bg-primary text-primary-foreground shadow-2xs"
                        : "text-muted-foreground hover:bg-muted hover:text-foreground"
                    )}
                  >
                    {conv.title.slice(0, 2).toUpperCase()}
                  </button>
                );
              }

              if (renamingConvId === conv.id) {
                return (
                  <div
                    key={conv.id}
                    className="flex items-center gap-1 rounded-md bg-background p-1 border border-primary"
                  >
                    <input
                      type="text"
                      value={renamingTitle}
                      onChange={(e) => setRenamingTitle(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") handleRenameConversation(conv.id);
                        if (e.key === "Escape") setRenamingConvId(null);
                      }}
                      autoFocus
                      className="flex-1 min-w-0 bg-transparent px-1.5 py-0.5 text-xs focus:outline-none"
                    />
                    <button
                      type="button"
                      onClick={() => handleRenameConversation(conv.id)}
                      title="Salvar título"
                      className="p-1 text-primary hover:bg-primary/10 rounded"
                    >
                      <IconCheck size={13} />
                    </button>
                  </div>
                );
              }

              return (
                <div
                  key={conv.id}
                  className={cn(
                    "group flex items-center justify-between gap-1 rounded-md px-2 py-1 [@media(max-height:860px)]:py-0.5 text-[13px] transition-all",
                    isActive
                      ? "bg-primary/10 text-primary font-semibold border-l-2 border-primary shadow-2xs"
                      : "text-muted-foreground hover:bg-muted/70 hover:text-foreground"
                  )}
                >
                  <button
                    type="button"
                    onClick={() => loadConversationDetail(conv.id)}
                    title={conv.title}
                    className="flex-1 min-w-0 text-left truncate py-0.5"
                  >
                    <span className="truncate leading-tight block">{conv.title}</span>
                  </button>

                  <ActionMenu align="right" title="Ações da conversa">
                    <ActionMenuItem
                      icon={<IconEdit size={14} />}
                      label="Renomear Conversa"
                      onClick={() => {
                        setRenamingConvId(conv.id);
                        setRenamingTitle(conv.title);
                      }}
                    />
                    <ActionMenuSeparator />
                    <ActionMenuItem
                      icon={<IconTrash size={14} />}
                      label="Excluir Conversa"
                      variant="danger"
                      onClick={() => handleDeleteConversation(conv.id)}
                    />
                  </ActionMenu>
                </div>
              );
            })}
          </nav>
        </div>

        {/* Rodapé da Sub-Sidebar com status resumido da conexão */}
        {!sidebarCollapsed && (
          <div className="px-2.5 py-2 border-t border-border bg-card/50 flex items-center justify-between gap-2 text-[10px] text-muted-foreground shrink-0">
            <span className="truncate font-mono">
              {isConfigured
                ? `${providerDisplayName(settings?.effective_provider)} · ${settings?.effective_model}`
                : "API Key pendente"}
            </span>
            <button
              type="button"
              onClick={() => handleOpenConfigModal()}
              className="text-primary hover:underline font-semibold shrink-0"
            >
              Configurar
            </button>
          </div>
        )}
      </aside>

      {/* Área Principal 100% Focada no Chat de IA */}
      <main className="flex-1 p-6 bg-background min-w-0">
        <div className="max-w-5xl mx-auto space-y-5">
          <PageHeader
            pretitle="Dashboard de Produtividade & Assistente Inteligente"
            title={activeConversation?.title || "Chat de IA"}
            subtitle={connectionSubtitle}
            icon={<IconSparkles size={22} stroke={1.8} />}
            actions={
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="button"
                  variant={isConfigured ? "outline" : "default"}
                  size="sm"
                  onClick={() => handleOpenConfigModal()}
                  className="gap-1.5"
                >
                  <IconKey size={15} stroke={1.9} />
                  {isConfigured ? "Configurar Conexão de IA" : "Conectar Chave de API"}
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={handleCreateNewConversation}
                  className="gap-1.5"
                >
                  <IconPlus size={15} stroke={2} />
                  Nova Conversa
                </Button>
              </div>
            }
          />

          {/* Aviso de Conexão Pendente caso nenhuma chave esteja configurada */}
          {!isLoadingInitial && !isConfigured && (
            <Card className="border-primary/40 bg-primary/5 shadow-xs">
              <CardContent className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                <div className="space-y-1">
                  <p className="text-sm font-semibold text-foreground flex items-center gap-2">
                    <IconKey size={16} className="text-primary shrink-0" />
                    Conecte uma Chave de API para ativar o Chat de IA
                  </p>
                  <p className="text-xs text-muted-foreground">
                    Configure uma conexão Global para todo o Workspace (OpenAI, Google Gemini, Anthropic Claude ou OpenRouter) ou defina uma chave individual para a sua sessão.
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2 shrink-0">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={handleActivateDemoConnection}
                    className="gap-1.5"
                  >
                    <IconPlayerPlay size={14} />
                    Ativar Modo Demonstração
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    onClick={() => handleOpenConfigModal("workspace")}
                    className="gap-1.5"
                  >
                    <IconSettings size={15} />
                    Configurar Chave de API
                  </Button>
                </div>
              </CardContent>
            </Card>
          )}

          {/* Container Principal do Chat de IA */}
          <Card className="border-border shadow-xs">
            <CardContent className="p-5 space-y-6">
              {/* Estado Inicial da Conversa (Sugestões de Produtividade estilo ChatGPT) */}
              {(!activeConversation || activeConversation.messages.length === 0) && (
                <div className="py-6 space-y-6">
                  <div className="text-center max-w-xl mx-auto space-y-2">
                    <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-primary/10 text-primary border border-primary/20 shadow-2xs">
                      <IconSparkles size={24} stroke={1.8} />
                    </div>
                    <h2 className="text-lg font-bold tracking-tight text-foreground">
                      Como posso acelerar sua produtividade hoje?
                    </h2>
                    <p className="text-xs text-muted-foreground">
                      Escolha um ponto de partida abaixo ou digite sua instrução diretamente na caixa de mensagem.
                    </p>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    {STARTER_PROMPTS.map((item) => (
                      <button
                        key={item.title}
                        type="button"
                        onClick={() => handleSendMessage(item.prompt)}
                        disabled={isSending}
                        className="group text-left rounded-xl border border-border bg-card hover:bg-muted/50 hover:border-primary/40 p-3.5 transition-all space-y-1 shadow-2xs"
                      >
                        <p className="text-xs font-semibold text-foreground group-hover:text-primary transition-colors">
                          {item.title}
                        </p>
                        <p className="text-[11px] text-muted-foreground leading-relaxed">
                          {item.description}
                        </p>
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {/* Mensagens da Conversa Ativa (quebra de linha natural sem scroll interno artificial) */}
              {activeConversation && activeConversation.messages.length > 0 && (
                <div className="space-y-4">
                  {activeConversation.messages.map((msg) => {
                    const isUser = msg.role === "user";
                    return (
                      <div
                        key={msg.id}
                        className={cn(
                          "flex gap-3",
                          isUser ? "justify-end" : "justify-start"
                        )}
                      >
                        {!isUser && (
                          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary border border-primary/20 mt-0.5">
                            <IconRobot size={17} stroke={1.8} />
                          </div>
                        )}

                        <div
                          className={cn(
                            "max-w-3xl rounded-2xl px-4 py-3 text-sm space-y-2 shadow-2xs",
                            isUser
                              ? "bg-primary text-primary-foreground rounded-tr-xs"
                              : "bg-muted/40 border border-border text-foreground rounded-tl-xs"
                          )}
                        >
                          <div className="whitespace-pre-wrap break-words leading-relaxed">
                            {msg.content}
                          </div>

                          {!isUser && (
                            <div className="pt-1.5 border-t border-border/60 flex items-center justify-between gap-4 text-[10px] text-muted-foreground">
                              <span className="font-mono">
                                {providerDisplayName(msg.provider)} · {msg.model}
                              </span>
                              <button
                                type="button"
                                onClick={() => handleCopyMessage(msg)}
                                className="inline-flex items-center gap-1 hover:text-foreground transition-colors"
                                title="Copiar resposta"
                              >
                                {copiedMsgId === msg.id ? (
                                  <>
                                    <IconCheck size={12} className="text-primary" />
                                    Copiado
                                  </>
                                ) : (
                                  <>
                                    <IconCopy size={12} />
                                    Copiar
                                  </>
                                )}
                              </button>
                            </div>
                          )}
                        </div>
                      </div>
                    );
                  })}

                  {isSending && (
                    <div className="flex items-center gap-3 text-xs text-muted-foreground animate-pulse">
                      <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary border border-primary/20">
                        <IconRobot size={17} stroke={1.8} />
                      </div>
                      <span>Gerando resposta com {settings?.effective_model || "IA"}...</span>
                    </div>
                  )}
                </div>
              )}

              {/* Fontes RAG consultadas na última resposta */}
              {lastSources.length > 0 && (
                <div className="rounded-lg border border-border bg-muted/30 px-3 py-2 text-xs text-muted-foreground flex items-center gap-2">
                  <IconBrain size={14} className="text-primary shrink-0" />
                  <span className="whitespace-pre-wrap break-words">
                    Contexto da Base de Conhecimento utilizado:{" "}
                    <strong className="text-foreground">{lastSources.join(", ")}</strong>
                  </span>
                </div>
              )}

              {/* Erro de Envio / Conexão */}
              {chatError && (
                <div className="rounded-lg border border-destructive/40 bg-destructive/10 px-3.5 py-2.5 text-xs text-destructive flex items-center justify-between gap-3">
                  <span className="whitespace-pre-wrap break-words">{chatError}</span>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => handleOpenConfigModal()}
                    className="shrink-0 h-7 text-xs"
                  >
                    Revisar Chave de API
                  </Button>
                </div>
              )}

              {/* Caixa de Envio (Composer) */}
              <div className="rounded-xl border border-border bg-background p-3 shadow-2xs space-y-2.5 focus-within:ring-1 focus-within:ring-primary">
                <textarea
                  ref={composerRef}
                  rows={3}
                  value={messageInput}
                  onChange={(e) => setMessageInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      handleSendMessage();
                    }
                  }}
                  placeholder="Digite sua pergunta, comando ou peça para analisar dados do Workspace... (Enter para enviar, Shift+Enter para nova linha)"
                  disabled={isSending}
                  className="w-full resize-none bg-transparent text-sm text-foreground placeholder:text-muted-foreground focus:outline-none"
                />

                <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-border/60">
                  <div className="flex items-center gap-4">
                    <Switch
                      checked={useKnowledgeRag}
                      onCheckedChange={setUseKnowledgeRag}
                      label="Consultar Base de Conhecimento (RAG)"
                    />
                  </div>

                  <div className="flex items-center gap-2">
                    <Button
                      type="button"
                      size="sm"
                      disabled={isSending || !messageInput.trim()}
                      onClick={() => handleSendMessage()}
                      className="gap-1.5"
                    >
                      <IconSend size={15} stroke={1.9} />
                      {isSending ? "Enviando..." : "Enviar Mensagem"}
                    </Button>
                  </div>
                </div>
              </div>
            </CardContent>
          </Card>
        </div>
      </main>

      {/* Modal de Configuração Híbrida da Conexão de IA (Global do Workspace + Override Pessoal) */}
      {isConfigModalOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Configurar Conexão de IA"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4"
        >
          <Card className="w-full max-w-2xl border-border bg-card shadow-2xl animate-in fade-in-0 zoom-in-95 duration-150">
            <CardHeader className="border-b border-border pb-4 flex flex-row items-start justify-between gap-4">
              <div className="space-y-1">
                <CardTitle className="text-base font-bold flex items-center gap-2">
                  <IconKey size={18} className="text-primary" />
                  Configurar Conexão & Chave de API de IA
                </CardTitle>
                <CardDescription className="text-xs">
                  Configure a conexão compartilhada com todo o Workspace ou defina uma Chave de API exclusiva para a sua sessão.
                </CardDescription>
              </div>
              <button
                type="button"
                onClick={() => setIsConfigModalOpen(false)}
                className="flex h-7 w-7 items-center justify-center rounded-md border border-border text-muted-foreground hover:bg-muted hover:text-foreground transition-colors"
                title="Fechar"
              >
                <IconX size={15} />
              </button>
            </CardHeader>

            <form onSubmit={handleSaveConfig}>
              <CardContent className="p-5 space-y-4">
                {/* Seletor de Escopo: Global do Workspace vs. Minha Chave Pessoal */}
                <div className="grid grid-cols-2 gap-2 p-1 rounded-lg bg-muted/50 border border-border">
                  <button
                    type="button"
                    onClick={() => {
                      setConfigScope("workspace");
                      syncFormWithScope("workspace", settings);
                    }}
                    className={cn(
                      "flex items-center justify-center gap-2 rounded-md py-2 px-3 text-xs font-semibold transition-all",
                      configScope === "workspace"
                        ? "bg-card text-primary shadow-2xs border border-border"
                        : "text-muted-foreground hover:text-foreground"
                    )}
                  >
                    <IconWorld size={15} />
                    Padrão Global do Workspace
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setConfigScope("user");
                      syncFormWithScope("user", settings);
                    }}
                    className={cn(
                      "flex items-center justify-center gap-2 rounded-md py-2 px-3 text-xs font-semibold transition-all",
                      configScope === "user"
                        ? "bg-card text-primary shadow-2xs border border-border"
                        : "text-muted-foreground hover:text-foreground"
                    )}
                  >
                    <IconUser size={15} />
                    Minha Chave Pessoal (Sessão)
                  </button>
                </div>

                {/* Resumo da chave salva neste escopo */}
                <div className="rounded-lg border border-border bg-muted/25 px-3.5 py-2.5 text-xs flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="text-muted-foreground">Status neste escopo: </span>
                    {currentScopeConfig?.has_api_key ? (
                      <strong className="text-foreground font-mono">
                        Ativo ({providerDisplayName(currentScopeConfig.provider)} ·{" "}
                        {currentScopeConfig.model} · Chave {currentScopeConfig.api_key_masked})
                      </strong>
                    ) : (
                      <span className="text-muted-foreground font-medium">
                        Nenhuma chave salva neste escopo
                      </span>
                    )}
                  </div>

                  {configScope === "user" && settings?.user_config && (
                    <button
                      type="button"
                      onClick={handleClearUserOverride}
                      disabled={isSavingConfig}
                      className="text-xs font-semibold text-destructive hover:underline"
                    >
                      Usar Padrão do Workspace
                    </button>
                  )}
                </div>

                {/* Provedor e Modelo */}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <div className="space-y-1.5">
                    <label className="text-xs font-semibold text-foreground">
                      Provedor do Serviço de IA
                    </label>
                    <SearchableSelect
                      options={PROVIDER_OPTIONS}
                      value={cfgProvider}
                      onChange={(val) => {
                        const nextProv = (val || "openai") as AiProviderType;
                        setCfgProvider(nextProv);
                        const defaultMod = MODEL_SUGGESTIONS[nextProv]?.[0];
                        if (defaultMod) setCfgModel(defaultMod);
                      }}
                      placeholder="Selecione o provedor..."
                      clearable={false}
                    />
                  </div>

                  <div className="space-y-1.5">
                    <label className="text-xs font-semibold text-foreground">
                      Modelo (`model`)
                    </label>
                    <ClearableInput
                      value={cfgModel}
                      onChange={(e) => setCfgModel(e.target.value)}
                      onClear={() => setCfgModel("")}
                      placeholder="Ex: gpt-4o-mini, gemini-2.5-flash..."
                      required
                    />
                    <div className="flex flex-wrap gap-1 pt-0.5">
                      {MODEL_SUGGESTIONS[cfgProvider].map((m) => (
                        <button
                          key={m}
                          type="button"
                          onClick={() => setCfgModel(m)}
                          className={cn(
                            "px-1.5 py-0.5 rounded text-[10px] font-mono border transition-colors",
                            cfgModel === m
                              ? "border-primary bg-primary/10 text-primary font-semibold"
                              : "border-border bg-muted/40 text-muted-foreground hover:text-foreground"
                          )}
                        >
                          {m}
                        </button>
                      ))}
                    </div>
                  </div>
                </div>

                {/* Chave de API */}
                <div className="space-y-1.5">
                  <label className="text-xs font-semibold text-foreground">
                    Chave de API (`API Key`)
                  </label>
                  <ClearableInput
                    type="password"
                    value={cfgApiKey}
                    onChange={(e) => setCfgApiKey(e.target.value)}
                    onClear={() => setCfgApiKey("")}
                    leftIcon={<IconKey size={14} />}
                    placeholder={
                      currentScopeConfig?.has_api_key
                        ? `Chave atual salva (${currentScopeConfig.api_key_masked}) — digite apenas se quiser substituir`
                        : "Cole aqui sua chave de API (ex: sk-..., AIza..., sk-ant-... ou sk-demo para teste)"
                    }
                  />
                  <p className="text-[11px] text-muted-foreground">
                    A chave é armazenada de forma segura no servidor e nunca é exposta em texto aberto após salva. Para homologação rápida sem custo, você também pode usar <code className="font-mono text-foreground">sk-demo</code>.
                  </p>
                </div>

                {/* URL Base opcional (para OpenRouter / Groq / Ollama) */}
                {cfgProvider === "openai_compatible" && (
                  <div className="space-y-1.5">
                    <label className="text-xs font-semibold text-foreground">
                      Endpoint Base (`Base URL`)
                    </label>
                    <ClearableInput
                      value={cfgBaseUrl}
                      onChange={(e) => setCfgBaseUrl(e.target.value)}
                      onClear={() => setCfgBaseUrl("")}
                      placeholder="https://openrouter.ai/api/v1"
                    />
                  </div>
                )}

                {/* System Prompt Opcional */}
                <div className="space-y-1.5">
                  <label className="text-xs font-semibold text-foreground">
                    Instrução de Sistema (`System Prompt` opcional)
                  </label>
                  <textarea
                    rows={2}
                    value={cfgSystemPrompt}
                    onChange={(e) => setCfgSystemPrompt(e.target.value)}
                    placeholder="Você é o Assistente de Produtividade do SoftForge..."
                    className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-ring"
                  />
                </div>

                {/* Feedback do Teste ou Salvamento */}
                {configFeedback && (
                  <div
                    className={cn(
                      "rounded-lg border px-3.5 py-2.5 text-xs whitespace-pre-wrap break-words",
                      configFeedback.type === "success"
                        ? "border-primary/40 bg-primary/10 text-foreground"
                        : "border-destructive/40 bg-destructive/10 text-destructive"
                    )}
                  >
                    {configFeedback.text}
                  </div>
                )}

                {/* Ações do Modal */}
                <div className="pt-3 border-t border-border flex flex-wrap items-center justify-between gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={isTestingConfig || isSavingConfig}
                    onClick={handleTestConnection}
                    className="gap-1.5"
                  >
                    <IconRefresh
                      size={14}
                      className={cn(isTestingConfig && "animate-spin")}
                    />
                    {isTestingConfig ? "Testando..." : "Testar Conexão"}
                  </Button>

                  <div className="flex items-center gap-2">
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => setIsConfigModalOpen(false)}
                    >
                      Fechar
                    </Button>
                    <Button
                      type="submit"
                      size="sm"
                      disabled={isSavingConfig}
                      className="gap-1.5"
                    >
                      <IconCheck size={15} />
                      {isSavingConfig
                        ? "Salvando..."
                        : configScope === "workspace"
                          ? "Salvar no Workspace"
                          : "Salvar Minha Chave"}
                    </Button>
                  </div>
                </div>
              </CardContent>
            </form>
          </Card>
        </div>
      )}
    </div>
  );
};
