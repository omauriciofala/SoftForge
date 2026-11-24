import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  IconArrowRight,
  IconBrain,
  IconCheck,
  IconCopy,
  IconCpu,
  IconEdit,
  IconMessagePlus,
  IconPlayerStop,
  IconRefresh,
  IconRobot,
  IconSearch,
  IconSend,
  IconSettings,
  IconSparkles,
  IconTemplate,
  IconTrash,
} from "@tabler/icons-react";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { MarkdownRenderer } from "@/components/ui/markdown-renderer";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { SliceSettingsDrawer } from "@/components/ui/slice-settings-drawer";
import { Switch } from "@/components/ui/switch";
import { useRouter } from "@/core/router";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { cn } from "@/lib/utils";
import {
  extractPromptVariables,
  providerDisplayName,
  renderPromptTemplateLocally,
  streamAiChatMessage,
  type AiAssistantOption,
  type AiCatalogConnectionOverview,
  type AiCatalogModelOption,
  type AiCatalogPublicOverview,
  type AiConversationDetail,
  type AiConversationSummary,
  type AiMessageItem,
  type AiPromptTemplateOption,
  type AiSettingsOverview,
} from "./aiChatApi";
import { setAiChatConnectionSnapshot } from "./settings";

// customShellLayout: true (definido em ./meta.ts)
export { FEATURE_META } from "./meta";

const ROUTE_DEFAULT_MODEL_VALUE = "__route_default__";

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
      "Crie um template enxuto de especificação técnica para uma nova funcionalidade seguindo Vertical Slice Architecture (Modelos, Schemas, Service, Router e View).",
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

export const AiChatView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const { navigate } = useRouter();
  const wsId = activeWorkspace?.id;

  // Sub-Sidebar de Histórico de Conversas
  const [historyFilter, setHistoryFilter] = useState("");

  // Estado das Configurações, Assistentes, Prompts, Catálogo e Conversas
  const [settings, setSettings] = useState<AiSettingsOverview | null>(null);
  const [conversations, setConversations] = useState<AiConversationSummary[]>([]);
  const [activeConversation, setActiveConversation] = useState<AiConversationDetail | null>(null);
  const [assistants, setAssistants] = useState<AiAssistantOption[]>([]);
  const [selectedAssistantId, setSelectedAssistantId] = useState<string>("");
  const [catalogModels, setCatalogModels] = useState<AiCatalogModelOption[]>([]);
  const [catalogConnections, setCatalogConnections] = useState<AiCatalogConnectionOverview[]>([]);
  const [selectedModelKey, setSelectedModelKey] = useState<string>(ROUTE_DEFAULT_MODEL_VALUE);
  const [promptTemplates, setPromptTemplates] = useState<AiPromptTemplateOption[]>([]);
  const [isLoadingInitial, setIsLoadingInitial] = useState(true);
  const [initError, setInitError] = useState<string | null>(null);

  // Composer e Streaming SSE
  const [messageInput, setMessageInput] = useState(() => {
    if (typeof window === "undefined") return "";
    const params = new URLSearchParams(window.location.search);
    return params.get("q") || "";
  });
  const [useKnowledgeRag, setUseKnowledgeRag] = useState(true);
  const [isSending, setIsSending] = useState(false);
  const [streamingText, setStreamingText] = useState("");
  const [streamingMetaLabel, setStreamingMetaLabel] = useState<string | null>(null);
  const [chatError, setChatError] = useState<string | null>(null);
  const [lastSources, setLastSources] = useState<string[]>([]);
  const [copiedMsgId, setCopiedMsgId] = useState<string | null>(null);
  const composerRef = useRef<HTMLTextAreaElement>(null);
  const abortControllerRef = useRef<AbortController | null>(null);
  const streamingTextRef = useRef("");

  // Biblioteca de Prompts modal & variáveis
  const [isPromptModalOpen, setIsPromptModalOpen] = useState(false);
  const [promptSearch, setPromptSearch] = useState("");
  const [selectedPrompt, setSelectedPrompt] = useState<AiPromptTemplateOption | null>(null);
  const [promptVarValues, setPromptVarValues] = useState<Record<string, string>>({});

  // Drawer de Slice Settings (Owner)
  const [isSliceDrawerOpen, setIsSliceDrawerOpen] = useState(false);

  // Edição inline de título de conversa
  const [renamingConvId, setRenamingConvId] = useState<string | null>(null);
  const [renamingTitle, setRenamingTitle] = useState("");

  useEffect(() => {
    if (typeof window === "undefined") return;
    const params = new URLSearchParams(window.location.search);
    if (params.has("q")) {
      params.delete("q");
      const nextSearch = params.toString();
      const nextUrl = `${window.location.pathname}${nextSearch ? `?${nextSearch}` : ""}`;
      window.history.replaceState({}, "", nextUrl);
      window.setTimeout(() => composerRef.current?.focus(), 80);
    }
  }, []);

  const loadConversationDetail = useCallback(
    async (convId: string) => {
      if (!wsId) return;
      try {
        const res = await AXIOS_INSTANCE.get<AiConversationDetail>(
          `/api/v1/workspaces/${wsId}/ai-chat/conversations/${convId}`
        );
        setActiveConversation(res.data);
        if (res.data.assistant_id) {
          setSelectedAssistantId(res.data.assistant_id);
        }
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
    setInitError(null);
    try {
      const [settingsRes, convsRes, assistantsRes, catalogRes, promptsRes] =
        await Promise.allSettled([
          AXIOS_INSTANCE.get<AiSettingsOverview>(`/api/v1/workspaces/${wsId}/ai-chat/settings`),
          AXIOS_INSTANCE.get<AiConversationSummary[]>(
            `/api/v1/workspaces/${wsId}/ai-chat/conversations`
          ),
          AXIOS_INSTANCE.get<AiAssistantOption[]>(
            `/api/v1/workspaces/${wsId}/ai-assistants?active_only=true`
          ),
          AXIOS_INSTANCE.get<AiCatalogPublicOverview>(
            `/api/v1/workspaces/${wsId}/ai-providers/catalog?capability=chat`
          ),
          AXIOS_INSTANCE.get<AiPromptTemplateOption[]>(
            `/api/v1/workspaces/${wsId}/ai-prompts?active_only=true`
          ),
        ]);

      if (settingsRes.status === "fulfilled") {
        setSettings(settingsRes.value.data);
      } else {
        console.error("Falha ao carregar configurações de IA:", settingsRes.reason);
        setSettings(null);
        setInitError(
          "Não foi possível verificar as configurações dos provedores de IA. Tente novamente."
        );
      }

      if (convsRes.status === "fulfilled") {
        const convList = Array.isArray(convsRes.value.data) ? convsRes.value.data : [];
        setConversations(convList);
        setChatError(null);
        if (convList.length > 0) {
          await loadConversationDetail(convList[0].id);
        } else {
          setActiveConversation(null);
        }
      } else {
        console.error("Erro ao carregar conversas de IA:", convsRes.reason);
        setConversations([]);
        setActiveConversation(null);
        setChatError("Não foi possível carregar o histórico de conversas do Chat de IA.");
      }

      if (assistantsRes.status === "fulfilled") {
        const asstList = Array.isArray(assistantsRes.value.data) ? assistantsRes.value.data : [];
        setAssistants(asstList);
        const defaultAsst = asstList.find((a) => a.is_default) || asstList[0];
        if (defaultAsst) {
          setSelectedAssistantId((curr) => curr || defaultAsst.id);
        }
      } else {
        setAssistants([]);
      }

      if (catalogRes.status === "fulfilled") {
        const rawModels = Array.isArray(catalogRes.value.data?.models)
          ? catalogRes.value.data.models
          : [];
        const chatModels = rawModels.filter(
          (m) =>
            !Array.isArray(m.capabilities) ||
            m.capabilities.length === 0 ||
            m.capabilities.includes("chat")
        );
        setCatalogModels(chatModels);
        setCatalogConnections(
          Array.isArray(catalogRes.value.data?.connections)
            ? catalogRes.value.data.connections
            : []
        );
      } else {
        setCatalogModels([]);
        setCatalogConnections([]);
      }

      if (promptsRes.status === "fulfilled") {
        const promptList = Array.isArray(promptsRes.value.data) ? promptsRes.value.data : [];
        setPromptTemplates(promptList);
      } else {
        setPromptTemplates([]);
      }
    } catch (err) {
      console.error("Falha inesperada ao inicializar Assistente IA:", err);
      setInitError("Erro inesperado ao inicializar o Chat de IA.");
    } finally {
      setIsLoadingInitial(false);
    }
  }, [wsId, loadConversationDetail]);

  useEffect(() => {
    void loadWorkspaceAiData();
  }, [loadWorkspaceAiData]);

  useEffect(() => {
    return () => {
      abortControllerRef.current?.abort();
    };
  }, []);

  const filteredConversations = useMemo(() => {
    const q = historyFilter.trim().toLowerCase();
    if (!q) return conversations;
    return conversations.filter((c) => c.title.toLowerCase().includes(q));
  }, [conversations, historyFilter]);

  const assistantOptions = useMemo<SearchableOption[]>(() => {
    return assistants.map((a) => ({
      value: a.id,
      label: a.is_default ? `${a.name} (Padrão)` : a.name,
      subtitle: a.description || a.model_override || undefined,
    }));
  }, [assistants]);

  const selectedAssistant = useMemo(
    () => assistants.find((a) => a.id === selectedAssistantId) ?? null,
    [assistants, selectedAssistantId]
  );

  const modelOptions = useMemo<SearchableOption[]>(() => {
    const assistantModel = (selectedAssistant?.model_override || "").trim();
    const baseLabel = assistantModel
      ? `Padrão do Assistente (${assistantModel})`
      : settings?.effective_model
        ? `Padrão (${providerDisplayName(settings.effective_provider)} · ${settings.effective_model})`
        : "Padrão da Rota (Chat)";
    const list: SearchableOption[] = [
      {
        value: ROUTE_DEFAULT_MODEL_VALUE,
        label: baseLabel,
        subtitle: assistantModel
          ? "Usa conexão e modelo definidos no Assistente selecionado"
          : "Usa a rota configurada em /ia/provedores ou do Assistente",
      },
    ];
    for (const m of catalogModels) {
      list.push({
        value: `${m.connection_id}::${m.model_id}`,
        label: m.display_name || m.model_id,
        subtitle: `${m.connection_name} · ${providerDisplayName(m.provider_slug)}`,
      });
    }
    return list;
  }, [
    catalogModels,
    selectedAssistant?.model_override,
    settings?.effective_model,
    settings?.effective_provider,
  ]);

  const parsedModelSelection = useMemo(() => {
    if (!selectedModelKey || selectedModelKey === ROUTE_DEFAULT_MODEL_VALUE) {
      return { connectionId: null as string | null, modelId: null as string | null };
    }
    const sepIdx = selectedModelKey.indexOf("::");
    if (sepIdx === -1) {
      return { connectionId: null, modelId: selectedModelKey };
    }
    return {
      connectionId: selectedModelKey.slice(0, sepIdx) || null,
      modelId: selectedModelKey.slice(sepIdx + 2) || null,
    };
  }, [selectedModelKey]);

  const isConfigured = Boolean(settings && settings.active_source !== "unconfigured");

  const assistantHasProvider = useMemo(() => {
    if (!selectedAssistant) return false;
    const connId = selectedAssistant.provider_connection_id;
    if (connId) {
      if (catalogConnections.length > 0) {
        return catalogConnections.some((c) => c.id === connId && c.is_active);
      }
      return true;
    }
    const asstModel = (selectedAssistant.model_override || "").trim();
    if (asstModel) {
      return catalogModels.some((m) => m.model_id === asstModel);
    }
    return false;
  }, [selectedAssistant, catalogConnections, catalogModels]);

  const manualModelSelected = Boolean(
    parsedModelSelection.connectionId && parsedModelSelection.modelId
  );

  const isReadyToChat = isConfigured || assistantHasProvider || manualModelSelected;

  useEffect(() => {
    if (isConfigured) {
      const modelSuffix = settings?.effective_model ? ` · ${settings.effective_model}` : "";
      setAiChatConnectionSnapshot({
        isConfigured: true,
        statusText: `Ativo: ${providerDisplayName(settings?.effective_provider)}${modelSuffix}`,
      });
      return;
    }
    if (assistantHasProvider) {
      const asstModel = (selectedAssistant?.model_override || "").trim();
      setAiChatConnectionSnapshot({
        isConfigured: true,
        statusText: asstModel
          ? `Ativo via Assistente · ${asstModel}`
          : "Ativo via conexão do Assistente",
      });
      return;
    }
    if (manualModelSelected) {
      setAiChatConnectionSnapshot({
        isConfigured: true,
        statusText: `Ativo via seleção: ${parsedModelSelection.modelId}`,
      });
      return;
    }
    setAiChatConnectionSnapshot({
      isConfigured: false,
      statusText: isLoadingInitial
        ? "Carregando catálogo de provedores..."
        : initError
          ? "Falha ao verificar provedores de IA"
          : "Rota de chat não configurada em /ia/provedores",
    });
  }, [
    isConfigured,
    assistantHasProvider,
    manualModelSelected,
    isLoadingInitial,
    initError,
    settings?.effective_provider,
    settings?.effective_model,
    selectedAssistant?.model_override,
    parsedModelSelection.modelId,
  ]);

  const handleAssistantChange = (assistantId: string) => {
    setSelectedAssistantId(assistantId);
    const chosen = assistants.find((a) => a.id === assistantId);
    if (chosen) {
      setUseKnowledgeRag(chosen.rag_enabled);
    }
  };

  const handleCreateNewConversation = async () => {
    if (!wsId) return;
    try {
      const res = await AXIOS_INSTANCE.post<AiConversationDetail>(
        `/api/v1/workspaces/${wsId}/ai-chat/conversations`,
        {
          title: "Nova Conversa",
          assistant_id: selectedAssistantId || null,
          provider_connection_id: parsedModelSelection.connectionId,
          model: parsedModelSelection.modelId,
        }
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
      setConversations((prev) => prev.map((c) => (c.id === convId ? res.data : c)));
      if (activeConversation?.id === convId) {
        setActiveConversation((prev) => (prev ? { ...prev, title: res.data.title } : null));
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
      await AXIOS_INSTANCE.delete(`/api/v1/workspaces/${wsId}/ai-chat/conversations/${convId}`);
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

  const handleStopGeneration = () => {
    abortControllerRef.current?.abort();
  };

  const handleSendMessage = async (customPrompt?: string) => {
    if (!wsId || isSending) return;
    const textToSend = (customPrompt ?? messageInput).trim();
    if (!textToSend) return;

    if (!isReadyToChat) {
      navigate("/ia/provedores");
      return;
    }

    setIsSending(true);
    setChatError(null);
    setStreamingText("");
    streamingTextRef.current = "";
    setStreamingMetaLabel(null);
    if (!customPrompt) {
      setMessageInput("");
    }

    const controller = new AbortController();
    abortControllerRef.current = controller;

    let optimisticUserMsgId: string | null = null;
    let targetConvId = activeConversation?.id || "";

    try {
      if (!targetConvId) {
        const created = await AXIOS_INSTANCE.post<AiConversationDetail>(
          `/api/v1/workspaces/${wsId}/ai-chat/conversations`,
          {
            title: "Nova Conversa",
            assistant_id: selectedAssistantId || null,
            provider_connection_id: parsedModelSelection.connectionId,
            model: parsedModelSelection.modelId,
          }
        );
        targetConvId = created.data.id;
        setActiveConversation(created.data);
        setConversations((prev) => [created.data, ...prev]);
      }

      optimisticUserMsgId = `temp-user-${Date.now()}`;
      const tempMsg: AiMessageItem = {
        id: optimisticUserMsgId,
        conversation_id: targetConvId,
        workspace_id: wsId,
        role: "user",
        content: textToSend,
        created_at: new Date().toISOString(),
      };
      setActiveConversation((prev) =>
        prev
          ? {
              ...prev,
              messages: [...prev.messages, tempMsg],
            }
          : prev
      );

      let receivedDone = false;
      let streamErrorMsg: string | null = null;

      await streamAiChatMessage({
        workspaceId: wsId,
        conversationId: targetConvId,
        content: textToSend,
        useKnowledgeRag,
        assistantId: selectedAssistantId || null,
        providerConnectionId: parsedModelSelection.connectionId,
        modelOverride: parsedModelSelection.modelId,
        signal: controller.signal,
        onMeta: (meta) => {
          setStreamingMetaLabel(
            `${providerDisplayName(meta.provider)}${meta.model ? ` · ${meta.model}` : ""}`
          );
          if (meta.knowledge_sources) {
            setLastSources(meta.knowledge_sources);
          }
          if (meta.user_message) {
            setActiveConversation((prev) => {
              if (!prev || prev.id !== targetConvId) return prev;
              const filtered = prev.messages.filter((m) => m.id !== optimisticUserMsgId);
              return {
                ...prev,
                messages: [...filtered, meta.user_message],
              };
            });
          }
        },
        onDelta: (delta) => {
          if (delta.text) {
            streamingTextRef.current += delta.text;
            setStreamingText(streamingTextRef.current);
          }
          if (delta.provider || delta.model) {
            setStreamingMetaLabel(
              `${providerDisplayName(delta.provider)}${delta.model ? ` · ${delta.model}` : ""}`
            );
          }
        },
        onDone: (done) => {
          receivedDone = true;
          const { conversation, user_message, assistant_message, knowledge_sources } = done;
          setActiveConversation((prev) => {
            const baseMsgs =
              prev?.id === conversation.id
                ? prev.messages.filter(
                    (m) => m.id !== optimisticUserMsgId && m.id !== user_message.id
                  )
                : [];
            return {
              ...conversation,
              messages: [...baseMsgs, user_message, assistant_message],
            };
          });
          setConversations((prev) => {
            const others = prev.filter((c) => c.id !== conversation.id);
            return [conversation, ...others];
          });
          setLastSources(knowledge_sources || []);
          setStreamingText("");
          streamingTextRef.current = "";
        },
        onError: (msg) => {
          streamErrorMsg = msg;
        },
      });

      if (streamErrorMsg) {
        setChatError(streamErrorMsg);
      } else if (!receivedDone && streamingTextRef.current.trim()) {
        const partialContent = streamingTextRef.current.trim();
        setActiveConversation((prev) => {
          if (!prev || prev.id !== targetConvId) return prev;
          return {
            ...prev,
            messages: [
              ...prev.messages,
              {
                id: `partial-asst-${Date.now()}`,
                conversation_id: targetConvId,
                workspace_id: wsId,
                role: "assistant",
                content: partialContent,
                created_at: new Date().toISOString(),
              },
            ],
          };
        });
      }
    } catch (err: unknown) {
      const isAbort =
        (err instanceof DOMException && err.name === "AbortError") ||
        (err as { name?: string })?.name === "AbortError";

      if (isAbort) {
        const partialContent = streamingTextRef.current.trim();
        if (partialContent && targetConvId) {
          setActiveConversation((prev) => {
            if (!prev || prev.id !== targetConvId) return prev;
            return {
              ...prev,
              messages: [
                ...prev.messages,
                {
                  id: `aborted-asst-${Date.now()}`,
                  conversation_id: targetConvId,
                  workspace_id: wsId,
                  role: "assistant",
                  content: `${partialContent}\n\n*(Geração interrompida pelo usuário)*`,
                  created_at: new Date().toISOString(),
                },
              ],
            };
          });
        }
      } else {
        const errMsg =
          err instanceof Error
            ? err.message
            : "Não foi possível obter resposta do provedor de IA.";
        setChatError(errMsg);
      }
    } finally {
      abortControllerRef.current = null;
      setIsSending(false);
      setStreamingText("");
      streamingTextRef.current = "";
      setStreamingMetaLabel(null);
    }
  };

  const handleCopyMessage = async (msg: AiMessageItem) => {
    try {
      await navigator.clipboard.writeText(msg.content);
      setCopiedMsgId(msg.id);
      window.setTimeout(() => setCopiedMsgId(null), 1800);
    } catch {
      // ignora erro de clipboard
    }
  };

  const filteredPrompts = useMemo(() => {
    const q = promptSearch.trim().toLowerCase();
    if (!q) return promptTemplates;
    return promptTemplates.filter(
      (p) =>
        p.name.toLowerCase().includes(q) ||
        p.category.toLowerCase().includes(q) ||
        (p.description || "").toLowerCase().includes(q)
    );
  }, [promptTemplates, promptSearch]);

  const insertPromptIntoComposer = (text: string) => {
    setMessageInput((prev) => (prev.trim() ? `${prev.trimEnd()}\n\n${text}` : text));
    setIsPromptModalOpen(false);
    setSelectedPrompt(null);
    setPromptVarValues({});
    window.setTimeout(() => composerRef.current?.focus(), 40);
  };

  const handleSelectPromptTemplate = (tpl: AiPromptTemplateOption) => {
    const vars =
      tpl.variables_json && tpl.variables_json.length > 0
        ? tpl.variables_json
        : extractPromptVariables(tpl.content);

    if (vars.length === 0) {
      insertPromptIntoComposer(tpl.content);
      return;
    }
    const initialVars: Record<string, string> = {};
    for (const v of vars) {
      initialVars[v] = "";
    }
    setSelectedPrompt(tpl);
    setPromptVarValues(initialVars);
  };

  const selectedPromptVars = useMemo(() => {
    if (!selectedPrompt) return [];
    return selectedPrompt.variables_json && selectedPrompt.variables_json.length > 0
      ? selectedPrompt.variables_json
      : extractPromptVariables(selectedPrompt.content);
  }, [selectedPrompt]);

  const renderedPromptPreview = useMemo(() => {
    if (!selectedPrompt) return "";
    return renderPromptTemplateLocally(selectedPrompt.content, promptVarValues);
  }, [selectedPrompt, promptVarValues]);

  return (
    <div className="flex-1 flex min-w-0">
      {/* Sub-Sidebar Esquerda Fixa e Minimalista: Nova Conversa + Busca + Histórico */}
      <aside
        aria-label="Histórico de conversas de IA"
        className="w-60 sticky top-[var(--sf-shell-top-offset,48px)] h-[calc(100vh-var(--sf-shell-top-offset,48px))] border-r border-border bg-muted/20 dark:bg-card/40 flex flex-col shrink-0 z-10"
      >
        <div className="flex-1 flex flex-col min-h-0">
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

          <nav className="flex-1 overflow-y-auto px-2 py-2 space-y-1">
            <div className="px-2 pb-0.5 text-[10px] font-bold uppercase tracking-wider text-muted-foreground/85 truncate">
              Histórico Recente
            </div>

            {filteredConversations.length === 0 && (
              <p className="px-2 py-4 text-xs text-muted-foreground text-center">
                {historyFilter ? "Nenhuma conversa encontrada." : "Nenhuma conversa iniciada ainda."}
              </p>
            )}

            {filteredConversations.map((conv) => {
              const isActive = activeConversation?.id === conv.id;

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
                        if (e.key === "Enter") void handleRenameConversation(conv.id);
                        if (e.key === "Escape") setRenamingConvId(null);
                      }}
                      autoFocus
                      className="flex-1 min-w-0 bg-transparent px-1.5 py-0.5 text-xs focus:outline-none"
                    />
                    <button
                      type="button"
                      onClick={() => handleRenameConversation(conv.id)}
                      title="Confirmar título"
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
      </aside>

      {/* Canvas Principal Limpo */}
      <main className="relative flex-1 px-6 pt-4 pb-6 bg-background min-w-0">
        <div className="max-w-4xl mx-auto space-y-4">
          {/* Barra Superior de Contexto: Assistente + Modelo do Catálogo + Engrenagem Owner */}
          <div className="flex flex-wrap items-center justify-between gap-3 pb-2 border-b border-border/70">
            <div className="flex flex-wrap items-center gap-3 flex-1 min-w-0">
              {assistants.length > 0 && (
                <div className="w-56 min-w-0" data-testid="ai-chat-assistant-selector">
                  <SearchableSelect
                    options={assistantOptions}
                    value={selectedAssistantId}
                    onChange={handleAssistantChange}
                    placeholder="Selecionar Assistente..."
                    clearable={false}
                  />
                </div>
              )}

              <div className="w-64 min-w-0" data-testid="ai-chat-model-selector">
                <SearchableSelect
                  options={modelOptions}
                  value={selectedModelKey}
                  onChange={(val) => setSelectedModelKey(val || ROUTE_DEFAULT_MODEL_VALUE)}
                  placeholder="Modelo..."
                  clearable={false}
                />
              </div>
            </div>

            {activeWorkspace?.role === "owner" && (
              <button
                type="button"
                onClick={() => setIsSliceDrawerOpen(true)}
                title="Configurações do Slice: Assistente IA (Exclusivo Owner)"
                aria-label="Configurações do Slice Assistente IA"
                className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-border bg-card text-muted-foreground hover:text-primary hover:border-primary/40 transition-colors shadow-2xs"
              >
                <IconSettings size={16} stroke={1.8} />
              </button>
            )}
          </div>

          {/* Alerta de falha ao verificar configurações sem mascarar como "não configurado" */}
          {!isLoadingInitial && initError && (
            <Card
              data-testid="ai-chat-init-error"
              className="border-destructive/40 bg-destructive/10 shadow-xs"
            >
              <CardContent className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                <div className="space-y-1">
                  <p className="text-sm font-semibold text-destructive">
                    Falha ao inicializar o Chat de IA
                  </p>
                  <p className="text-xs text-destructive/90">{initError}</p>
                </div>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => void loadWorkspaceAiData()}
                  className="gap-1.5 shrink-0"
                >
                  <IconRefresh size={14} />
                  Tentar novamente
                </Button>
              </CardContent>
            </Card>
          )}

          {/* CTA de Provedor não configurado — direciona para /ia/provedores sem modal duplicado */}
          {!isLoadingInitial && !initError && settings !== null && !isReadyToChat && (
            <Card
              data-testid="ai-chat-unconfigured-cta"
              className="border-primary/40 bg-primary/5 shadow-xs"
            >
              <CardContent className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                <div className="space-y-1">
                  <p className="text-sm font-semibold text-foreground flex items-center gap-2">
                    <IconCpu size={16} className="text-primary shrink-0" />
                    Configure um Provedor de IA para ativar o Chat
                  </p>
                  <p className="text-xs text-muted-foreground">
                    As credenciais e modelos deste Workspace são centralizados no Catálogo de
                    Provedores do Agêntico (OpenRouter, Groq, OpenAI, Gemini ou Anthropic).
                  </p>
                </div>
                <Button
                  type="button"
                  size="sm"
                  onClick={() => navigate("/ia/provedores")}
                  className="gap-1.5 shrink-0"
                >
                  <IconCpu size={15} />
                  Configurar Provedores de IA
                  <IconArrowRight size={14} />
                </Button>
              </CardContent>
            </Card>
          )}

          {/* Container Principal do Chat de IA */}
          <Card className="border-border shadow-xs">
            <CardContent className="p-5 space-y-6">
              {(!activeConversation || activeConversation.messages.length === 0) &&
                !streamingText && (
                  <div className="py-6 space-y-6">
                    <div className="text-center max-w-xl mx-auto space-y-2">
                      <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-primary/10 text-primary border border-primary/20 shadow-2xs">
                        <IconSparkles size={24} stroke={1.8} />
                      </div>
                      <h2 className="text-lg font-bold tracking-tight text-foreground">
                        Como posso acelerar sua produtividade hoje?
                      </h2>
                      <p className="text-xs text-muted-foreground">
                        Escolha um ponto de partida, carregue um template da Biblioteca de Prompts
                        ou digite sua instrução abaixo.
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

              {/* Mensagens da Conversa Ativa */}
              {((activeConversation && activeConversation.messages.length > 0) ||
                streamingText ||
                isSending) && (
                <div className="space-y-4">
                  {activeConversation?.messages.map((msg) => {
                    const isUser = msg.role === "user";
                    return (
                      <div
                        key={msg.id}
                        className={cn("flex gap-3", isUser ? "justify-end" : "justify-start")}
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
                          <MarkdownRenderer
                            content={msg.content}
                            variant={isUser ? "inverted" : "default"}
                          />

                          {!isUser && (
                            <div className="pt-1.5 border-t border-border/60 flex items-center justify-between gap-4 text-[10px] text-muted-foreground">
                              <span className="font-mono">
                                {providerDisplayName(msg.provider)} · {msg.model || "IA"}
                                {typeof msg.latency_ms === "number" ? ` · ${msg.latency_ms}ms` : ""}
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

                  {/* Bolha progressiva durante streaming SSE */}
                  {isSending && (
                    <div className="flex gap-3 justify-start" data-testid="ai-chat-streaming-bubble">
                      <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary border border-primary/20 mt-0.5">
                        <IconRobot size={17} stroke={1.8} />
                      </div>
                      <div className="max-w-3xl rounded-2xl rounded-tl-xs px-4 py-3 text-sm bg-muted/40 border border-border text-foreground space-y-2 shadow-2xs min-w-[200px]">
                        {streamingText ? (
                          <MarkdownRenderer content={streamingText} variant="default" />
                        ) : (
                          <span className="text-xs text-muted-foreground animate-pulse">
                            Gerando resposta com{" "}
                            {streamingMetaLabel || settings?.effective_model || "IA"}...
                          </span>
                        )}
                        <div className="pt-1 border-t border-border/50 text-[10px] text-muted-foreground font-mono">
                          {streamingMetaLabel || "Conectando stream SSE..."}
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              )}

              {/* Fontes RAG consultadas */}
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
                <div className="rounded-lg border border-destructive/40 bg-destructive/10 px-3.5 py-2.5 text-xs text-destructive flex flex-wrap items-center justify-between gap-3">
                  <span className="whitespace-pre-wrap break-words">{chatError}</span>
                  <div className="flex items-center gap-2 shrink-0">
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => void loadWorkspaceAiData()}
                      className="h-7 text-xs gap-1"
                    >
                      <IconRefresh size={13} />
                      Tentar novamente
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => navigate("/ia/provedores")}
                      className="h-7 text-xs"
                    >
                      Abrir Provedores
                    </Button>
                  </div>
                </div>
              )}

              {/* Composer */}
              <div className="rounded-xl border border-border bg-background p-3 shadow-2xs space-y-2.5 focus-within:ring-1 focus-within:ring-primary">
                <textarea
                  ref={composerRef}
                  rows={3}
                  value={messageInput}
                  onChange={(e) => setMessageInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      void handleSendMessage();
                    }
                  }}
                  placeholder="Digite sua pergunta, comando ou use um template da Biblioteca de Prompts... (Enter para enviar, Shift+Enter para nova linha)"
                  disabled={isSending}
                  className="w-full resize-none bg-transparent text-sm text-foreground placeholder:text-muted-foreground focus:outline-none"
                />

                <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-border/60">
                  <div className="flex flex-wrap items-center gap-3">
                    <Switch
                      checked={useKnowledgeRag}
                      onCheckedChange={setUseKnowledgeRag}
                      label="Consultar Base de Conhecimento (RAG)"
                    />
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      data-testid="ai-chat-open-prompts-btn"
                      onClick={() => {
                        setSelectedPrompt(null);
                        setPromptVarValues({});
                        setIsPromptModalOpen(true);
                      }}
                      className="h-7 text-xs gap-1.5"
                    >
                      <IconTemplate size={14} />
                      Prompts
                    </Button>
                  </div>

                  <div className="flex items-center gap-2">
                    {isSending ? (
                      <Button
                        type="button"
                        variant="destructive"
                        size="sm"
                        data-testid="ai-chat-stop-btn"
                        onClick={handleStopGeneration}
                        className="gap-1.5"
                      >
                        <IconPlayerStop size={15} />
                        Parar
                      </Button>
                    ) : (
                      <Button
                        type="button"
                        size="sm"
                        disabled={!messageInput.trim()}
                        onClick={() => handleSendMessage()}
                        className="gap-1.5"
                      >
                        <IconSend size={15} stroke={1.9} />
                        Enviar Mensagem
                      </Button>
                    )}
                  </div>
                </div>
              </div>
            </CardContent>
          </Card>
        </div>
      </main>

      {/* Modal da Biblioteca de Prompts (/ai-prompts) com preenchimento de {{variáveis}} */}
      <Modal
        open={isPromptModalOpen}
        onClose={() => {
          setIsPromptModalOpen(false);
          setSelectedPrompt(null);
          setPromptVarValues({});
        }}
        title={selectedPrompt ? `Preencher Prompt: ${selectedPrompt.name}` : "Biblioteca de Prompts"}
        icon={<IconTemplate size={16} />}
        size="lg"
        footer={
          selectedPrompt ? (
            <div className="flex items-center justify-between w-full gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => {
                  setSelectedPrompt(null);
                  setPromptVarValues({});
                }}
              >
                Voltar
              </Button>
              <Button
                type="button"
                size="sm"
                data-testid="ai-chat-insert-rendered-prompt-btn"
                onClick={() => insertPromptIntoComposer(renderedPromptPreview)}
                className="gap-1.5"
              >
                <IconCheck size={14} />
                Inserir no Chat
              </Button>
            </div>
          ) : (
            <div className="flex items-center justify-between w-full gap-2">
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => {
                  setIsPromptModalOpen(false);
                  navigate("/ia/prompts");
                }}
              >
                Gerenciar Prompts no Agêntico
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setIsPromptModalOpen(false)}
              >
                Fechar
              </Button>
            </div>
          )
        }
      >
        {selectedPrompt ? (
          <div className="space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {selectedPromptVars.map((varName) => (
                <div key={varName} className="space-y-1">
                  <label
                    htmlFor={`prompt-var-${varName}`}
                    className="text-xs font-mono text-muted-foreground"
                  >
                    {`{{${varName}}}`}
                  </label>
                  <ClearableInput
                    id={`prompt-var-${varName}`}
                    value={promptVarValues[varName] || ""}
                    onChange={(e) =>
                      setPromptVarValues((prev) => ({
                        ...prev,
                        [varName]: e.target.value,
                      }))
                    }
                    onClear={() =>
                      setPromptVarValues((prev) => ({
                        ...prev,
                        [varName]: "",
                      }))
                    }
                    placeholder={`Informe ${varName}...`}
                  />
                </div>
              ))}
            </div>
            <div className="space-y-1">
              <div className="text-xs text-muted-foreground">Pré-visualização renderizada</div>
              <pre className="rounded-lg border border-border bg-muted/40 p-3 text-xs whitespace-pre-wrap break-words font-sans text-foreground max-h-48 overflow-y-auto">
                {renderedPromptPreview}
              </pre>
            </div>
          </div>
        ) : (
          <div className="space-y-3">
            <ClearableInput
              value={promptSearch}
              onChange={(e) => setPromptSearch(e.target.value)}
              onClear={() => setPromptSearch("")}
              placeholder="Buscar template de prompt..."
              leftIcon={<IconSearch size={14} />}
            />

            {filteredPrompts.length === 0 ? (
              <div className="rounded-lg border border-dashed border-border p-6 text-center space-y-2">
                <p className="text-xs text-muted-foreground">
                  Nenhum template de prompt encontrado neste Workspace.
                </p>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => {
                    setIsPromptModalOpen(false);
                    navigate("/ia/prompts");
                  }}
                >
                  Criar Prompt em /ia/prompts
                </Button>
              </div>
            ) : (
              <div className="space-y-2 max-h-80 overflow-y-auto pr-1">
                {filteredPrompts.map((tpl) => (
                  <button
                    key={tpl.id}
                    type="button"
                    data-testid={`ai-chat-prompt-option-${tpl.slug}`}
                    onClick={() => handleSelectPromptTemplate(tpl)}
                    className="w-full text-left rounded-lg border border-border bg-card hover:bg-muted/50 hover:border-primary/40 p-3 transition-all space-y-1"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-foreground">{tpl.name}</span>
                      <span className="text-[10px] font-mono text-muted-foreground">
                        {tpl.category}
                      </span>
                    </div>
                    {tpl.description && (
                      <p className="text-[11px] text-muted-foreground whitespace-pre-wrap break-words">
                        {tpl.description}
                      </p>
                    )}
                    <p className="text-[11px] font-mono text-muted-foreground truncate">
                      {tpl.content}
                    </p>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
      </Modal>

      {activeWorkspace?.role === "owner" && (
        <SliceSettingsDrawer
          open={isSliceDrawerOpen}
          onClose={() => setIsSliceDrawerOpen(false)}
          sliceId="ai_chat"
          sliceLabel="Assistente IA"
          sliceSlug="home/chat"
        />
      )}
    </div>
  );
};
