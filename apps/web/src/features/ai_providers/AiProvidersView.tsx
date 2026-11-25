import React, { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  IconActivity,
  IconCheck,
  IconCpu,
  IconEdit,
  IconKey,
  IconMicrophone,
  IconPlugConnected,
  IconPlus,
  IconRefresh,
  IconRoute,
  IconSparkles,
  IconTrash,
} from "@tabler/icons-react";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { KpiCard, KpiGrid } from "@/components/ui/kpi-card";
import { Modal } from "@/components/ui/modal";
import { ListingFilters, ListingHeader } from "@/components/ui/page-header";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import {
  type AiCapability,
  type AiCapabilityRouteItem,
  type AiProviderConnectionItem,
  type AiProviderModelItem,
  type ProviderSlug,
  aiProvidersKeys,
  createAiConnection,
  createAiManualModel,
  deleteAiConnection,
  deleteAiModel,
  getAiUsageSummary,
  listAiCapabilityRoutes,
  listAiConnections,
  listAiDrivers,
  listAiModels,
  syncAiConnectionModels,
  testAiConnection,
  updateAiConnection,
  updateAiModel,
  upsertAiCapabilityRoute,
} from "./aiProvidersApi";

export { FEATURE_META } from "./meta";

type ProvidersTab = "connections" | "routes" | "models" | "usage";

const CAPABILITY_LABELS: Record<AiCapability, { title: string; desc: string }> = {
  chat: {
    title: "Chat & Assistentes",
    desc: "Conversas gerais, raciocínio e streaming no /home/chat.",
  },
  audio_transcription: {
    title: "Transcrição de Áudio",
    desc: "Transcrição sob demanda no Inbox e Grupos do Conversa.",
  },
  fast_task: {
    title: "Tarefas Rápidas",
    desc: "Resumos, extrações curtas e classificações econômicas.",
  },
  embeddings: {
    title: "Embeddings (RAG)",
    desc: "Indexação semântica futura da Base de Conhecimento.",
  },
};

export const AiProvidersView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const wsId = activeWorkspace?.id || "";
  const queryClient = useQueryClient();

  const [activeTab, setActiveTab] = useState<ProvidersTab>("connections");
  const [searchQuery, setSearchQuery] = useState("");
  const [feedback, setFeedback] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  // Modal de Conexão
  const [isConnModalOpen, setIsConnModalOpen] = useState(false);
  const [editingConn, setEditingConn] = useState<AiProviderConnectionItem | null>(null);
  const [connName, setConnName] = useState("");
  const [connSlug, setConnSlug] = useState<ProviderSlug>("openrouter");
  const [connApiKey, setConnApiKey] = useState("");
  const [connBaseUrl, setConnBaseUrl] = useState("");
  const [connActive, setConnActive] = useState(true);

  // Modal de Modelo Manual
  const [isModelModalOpen, setIsModelModalOpen] = useState(false);
  const [manualConnId, setManualConnId] = useState("");
  const [manualModelId, setManualModelId] = useState("");
  const [manualDisplayName, setManualDisplayName] = useState("");
  const [manualCap, setManualCap] = useState<AiCapability>("chat");

  // Estado local de edição de rotas por capacidade
  const [routeDrafts, setRouteDrafts] = useState<
    Record<
      string,
      {
        primary_connection_id: string;
        primary_model: string;
        fallback_connection_id: string;
        fallback_model: string;
        language: string;
      }
    >
  >({});

  const driversQuery = useQuery({
    queryKey: aiProvidersKeys.drivers(wsId),
    queryFn: () => listAiDrivers(wsId),
    enabled: Boolean(wsId),
  });

  const connectionsQuery = useQuery({
    queryKey: aiProvidersKeys.connections(wsId),
    queryFn: () => listAiConnections(wsId),
    enabled: Boolean(wsId),
  });

  const modelsQuery = useQuery({
    queryKey: aiProvidersKeys.models(wsId),
    queryFn: () => listAiModels(wsId),
    enabled: Boolean(wsId),
  });

  const routesQuery = useQuery({
    queryKey: aiProvidersKeys.routes(wsId),
    queryFn: () => listAiCapabilityRoutes(wsId),
    enabled: Boolean(wsId),
  });

  const usageQuery = useQuery({
    queryKey: aiProvidersKeys.usage(wsId),
    queryFn: () => getAiUsageSummary(wsId),
    enabled: Boolean(wsId),
  });

  const drivers = driversQuery.data || [];
  const connections = connectionsQuery.data || [];
  const models = modelsQuery.data || [];
  const routes = routesQuery.data || [];
  const usage = usageQuery.data;

  const invalidateAll = () => {
    void queryClient.invalidateQueries({ queryKey: aiProvidersKeys.all(wsId) });
  };

  const saveConnMutation = useMutation({
    mutationFn: async () => {
      if (editingConn) {
        return updateAiConnection(wsId, editingConn.id, {
          name: connName.trim(),
          provider_slug: connSlug,
          api_key: connApiKey.trim() || undefined,
          base_url: connBaseUrl.trim() || null,
          is_active: connActive,
        });
      }
      return createAiConnection(wsId, {
        name: connName.trim(),
        provider_slug: connSlug,
        api_key: connApiKey.trim(),
        base_url: connBaseUrl.trim() || null,
        is_active: connActive,
      });
    },
    onSuccess: (saved) => {
      setIsConnModalOpen(false);
      setFeedback({ type: "ok", text: `Conexão '${saved.name}' salva.` });
      invalidateAll();
    },
    onError: (err: unknown) => {
      const msg =
        (err as { response?: { data?: { detail?: string; error?: { message?: string } } } })
          ?.response?.data?.detail ||
        (err as { response?: { data?: { error?: { message?: string } } } })?.response?.data?.error
          ?.message ||
        "Falha ao gravar conexão.";
      setFeedback({ type: "err", text: msg });
    },
  });

  const testConnMutation = useMutation({
    mutationFn: (connId: string) => testAiConnection(wsId, connId),
    onSuccess: (res) => {
      setFeedback({ type: res.ok ? "ok" : "err", text: res.message });
      invalidateAll();
    },
  });

  const syncModelsMutation = useMutation({
    mutationFn: (connId: string) => syncAiConnectionModels(wsId, connId),
    onSuccess: (res) => {
      setFeedback({
        type: "ok",
        text: `Sincronização concluída: ${res.total_discovered} modelos (${res.created_count} novos).`,
      });
      invalidateAll();
    },
    onError: (err: unknown) => {
      const msg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Erro ao sincronizar modelos do provedor.";
      setFeedback({ type: "err", text: msg });
    },
  });

  const deleteConnMutation = useMutation({
    mutationFn: (connId: string) => deleteAiConnection(wsId, connId),
    onSuccess: () => {
      setFeedback({ type: "ok", text: "Conexão removida." });
      invalidateAll();
    },
  });

  const toggleModelMutation = useMutation({
    mutationFn: ({ id, enabled }: { id: string; enabled: boolean }) =>
      updateAiModel(wsId, id, { is_enabled: enabled }),
    onSuccess: () => invalidateAll(),
  });

  const deleteModelMutation = useMutation({
    mutationFn: (id: string) => deleteAiModel(wsId, id),
    onSuccess: () => invalidateAll(),
  });

  const createManualModelMutation = useMutation({
    mutationFn: () =>
      createAiManualModel(wsId, {
        connection_id: manualConnId,
        model_id: manualModelId.trim(),
        display_name: manualDisplayName.trim() || manualModelId.trim(),
        capabilities_json: [manualCap],
        is_enabled: true,
      }),
    onSuccess: () => {
      setIsModelModalOpen(false);
      setManualModelId("");
      setManualDisplayName("");
      setFeedback({ type: "ok", text: "Modelo adicionado ao catálogo." });
      invalidateAll();
    },
  });

  const saveRouteMutation = useMutation({
    mutationFn: ({
      cap,
      payload,
    }: {
      cap: AiCapability;
      payload: {
        primary_connection_id: string | null;
        primary_model: string | null;
        fallback_connection_id: string | null;
        fallback_model: string | null;
        config_json: Record<string, unknown>;
      };
    }) => upsertAiCapabilityRoute(wsId, cap, payload),
    onSuccess: (saved) => {
      setFeedback({
        type: "ok",
        text: `Rota '${CAPABILITY_LABELS[saved.capability].title}' atualizada.`,
      });
      invalidateAll();
    },
  });

  const driverOptions: SearchableOption[] = useMemo(
    () =>
      drivers.map((d) => ({
        value: d.slug,
        label: d.label,
        subtitle: d.default_base_url || d.description,
      })),
    [drivers]
  );

  const connectionOptions: SearchableOption[] = useMemo(
    () =>
      connections
        .filter((c) => c.is_active)
        .map((c) => ({
          value: c.id,
          label: c.name,
          subtitle: `${c.provider_slug} · ${c.api_key_masked}`,
        })),
    [connections]
  );

  const filteredConnections = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return connections;
    return connections.filter(
      (c) =>
        c.name.toLowerCase().includes(q) ||
        c.provider_slug.toLowerCase().includes(q) ||
        (c.base_url || "").toLowerCase().includes(q)
    );
  }, [connections, searchQuery]);

  const filteredModels = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return models;
    return models.filter(
      (m) =>
        m.model_id.toLowerCase().includes(q) ||
        m.display_name.toLowerCase().includes(q) ||
        (m.connection_name || "").toLowerCase().includes(q) ||
        m.capabilities_json.some((cap) => cap.toLowerCase().includes(q))
    );
  }, [models, searchQuery]);

  const filteredLogs = useMemo(() => {
    const logs = usage?.recent_logs || [];
    const q = searchQuery.trim().toLowerCase();
    if (!q) return logs;
    return logs.filter(
      (l) =>
        l.provider_slug.toLowerCase().includes(q) ||
        l.model_id.toLowerCase().includes(q) ||
        l.source_module.toLowerCase().includes(q) ||
        l.capability.toLowerCase().includes(q)
    );
  }, [usage, searchQuery]);

  const openCreateModal = () => {
    setEditingConn(null);
    setConnName("");
    setConnSlug("openrouter");
    const orDriver = drivers.find((d) => d.slug === "openrouter");
    setConnBaseUrl(orDriver?.default_base_url || "https://openrouter.ai/api/v1");
    setConnApiKey("");
    setConnActive(true);
    setIsConnModalOpen(true);
  };

  const openEditModal = (conn: AiProviderConnectionItem) => {
    setEditingConn(conn);
    setConnName(conn.name);
    setConnSlug(conn.provider_slug);
    setConnBaseUrl(conn.base_url || "");
    setConnApiKey("");
    setConnActive(conn.is_active);
    setIsConnModalOpen(true);
  };

  const getDraftForRoute = (route: AiCapabilityRouteItem) => {
    const existing = routeDrafts[route.capability];
    if (existing) return existing;
    return {
      primary_connection_id: route.primary_connection_id || "",
      primary_model: route.primary_model || "",
      fallback_connection_id: route.fallback_connection_id || "",
      fallback_model: route.fallback_model || "",
      language: String(route.config_json?.language || "pt"),
    };
  };

  const updateRouteDraft = (
    cap: AiCapability,
    patch: Partial<{
      primary_connection_id: string;
      primary_model: string;
      fallback_connection_id: string;
      fallback_model: string;
      language: string;
    }>,
    baseRoute: AiCapabilityRouteItem
  ) => {
    const current = getDraftForRoute(baseRoute);
    setRouteDrafts((prev) => ({
      ...prev,
      [cap]: { ...current, ...patch },
    }));
  };

  const modelOptionsForConn = (connId: string, cap?: AiCapability): SearchableOption[] => {
    if (!connId) return [];
    const list = models.filter((m) => m.connection_id === connId && m.is_enabled);
    const prioritized = cap
      ? [
          ...list.filter((m) => m.capabilities_json.includes(cap)),
          ...list.filter((m) => !m.capabilities_json.includes(cap)),
        ]
      : list;
    return prioritized.map((m) => ({
      value: m.model_id,
      label: m.display_name,
      subtitle: `${m.model_id} (${m.capabilities_json.join(", ") || "chat"})`,
    }));
  };

  const activeConnectionsCount = connections.filter((c) => c.is_active).length;
  const enabledModelsCount = models.filter((m) => m.is_enabled).length;
  const visibleRoutes = useMemo(
    () => routes.filter((r) => r.capability !== "chat"),
    [routes]
  );
  const configuredRoutesCount = visibleRoutes.filter((r) => r.is_configured).length;

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Provedores de IA"
        subtitle="Conexões, modelos, roteamento e telemetria do Workspace"
        primaryActionLabel="Nova Conexão"
        onPrimaryAction={openCreateModal}
        actions={
          activeTab === "models" && connections.length > 0 ? (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => {
                setManualConnId(connections[0]?.id || "");
                setIsModelModalOpen(true);
              }}
              className="gap-1.5 h-8 text-xs"
            >
              <IconPlus size={14} />
              Adicionar Modelo
            </Button>
          ) : undefined
        }
      />

      <KpiGrid cols={4}>
        <KpiCard
          label="Conexões Ativas"
          value={activeConnectionsCount}
          subtitle={`${connections.length} cadastradas`}
          icon={<IconPlugConnected size={18} />}
        />
        <KpiCard
          label="Modelos Habilitados"
          value={enabledModelsCount}
          subtitle={`${models.length} no catálogo`}
          icon={<IconCpu size={18} />}
        />
        <KpiCard
          label="Capacidades Roteadas"
          value={`${configuredRoutesCount} / 3`}
          subtitle="Áudio, Rápida, RAG"
          icon={<IconRoute size={18} />}
          variant={configuredRoutesCount > 0 ? "success" : "warning"}
        />
        <KpiCard
          label="Chamadas Registradas"
          value={usage?.total_calls ?? 0}
          subtitle={`${(usage?.total_tokens ?? 0).toLocaleString("pt-BR")} tokens`}
          icon={<IconActivity size={18} />}
        />
      </KpiGrid>

      {feedback && (
        <div
          className={`rounded-lg border px-3.5 py-2.5 text-xs flex items-center justify-between gap-3 ${
            feedback.type === "ok"
              ? "border-primary/40 bg-primary/10 text-foreground"
              : "border-destructive/40 bg-destructive/10 text-destructive"
          }`}
        >
          <span>{feedback.text}</span>
          <button
            type="button"
            onClick={() => setFeedback(null)}
            className="text-[11px] font-semibold underline"
          >
            Fechar
          </button>
        </div>
      )}

      <ListingFilters
        tabs={[
          { id: "connections", label: "Conexões", count: connections.length },
          { id: "routes", label: "Roteamento", count: configuredRoutesCount },
          { id: "models", label: "Modelos", count: models.length },
          { id: "usage", label: "Telemetria", count: usage?.total_calls ?? 0 },
        ]}
        activeTab={activeTab}
        onTabChange={(id) => setActiveTab(id as ProvidersTab)}
        searchValue={searchQuery}
        onSearchChange={setSearchQuery}
        searchPlaceholder="Filtrar conexões, modelos ou logs..."
        tableKey={`ai_providers_${activeTab}`}
      />

      {activeTab === "connections" && (
        <DataTableCard tableKey="ai_providers_connections">
          {filteredConnections.length === 0 ? (
            <EmptyState
              icon={<IconKey size={24} />}
              title="Nenhuma conexão configurada"
              description="Cadastre uma conexão OpenRouter, Groq ou OpenAI para habilitar Chat e Transcrição."
              actionLabel="Nova Conexão"
              onAction={openCreateModal}
            />
          ) : (
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-muted/40 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                  <th className="w-12 py-2.5 px-3 text-center">Ações</th>
                  <th className="py-2.5 px-3">Nome</th>
                  <th className="py-2.5 px-3">Driver</th>
                  <th className="py-2.5 px-3">Chave</th>
                  <th className="py-2.5 px-3">Modelos</th>
                  <th className="py-2.5 px-3">Teste</th>
                  <th className="py-2.5 px-3">Estado</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-xs">
                {filteredConnections.map((conn) => (
                  <tr key={conn.id} className="hover:bg-muted/40 transition-colors">
                    <td className="py-2 px-3 text-center">
                      <ActionMenu>
                        <ActionMenuItem
                          icon={<IconRefresh size={14} />}
                          label="Testar Conexão"
                          onClick={() => testConnMutation.mutate(conn.id)}
                        />
                        <ActionMenuItem
                          icon={<IconSparkles size={14} />}
                          label="Sincronizar Modelos"
                          onClick={() => syncModelsMutation.mutate(conn.id)}
                        />
                        <ActionMenuItem
                          icon={<IconEdit size={14} />}
                          label="Editar"
                          onClick={() => openEditModal(conn)}
                        />
                        <ActionMenuSeparator />
                        <ActionMenuItem
                          icon={<IconTrash size={14} />}
                          label="Excluir"
                          variant="danger"
                          onClick={() => deleteConnMutation.mutate(conn.id)}
                        />
                      </ActionMenu>
                    </td>
                    <td className="py-2 px-3 font-semibold text-foreground">{conn.name}</td>
                    <td className="py-2 px-3 font-mono text-muted-foreground">
                      {conn.provider_slug}
                    </td>
                    <td className="py-2 px-3 font-mono text-muted-foreground">
                      {conn.api_key_masked}
                    </td>
                    <td className="py-2 px-3 font-mono">{conn.models_count}</td>
                    <td className="py-2 px-3 text-muted-foreground">
                      {conn.last_test_status === "ok"
                        ? "Validada"
                        : conn.last_test_status === "error"
                          ? "Falha"
                          : "Não testada"}
                    </td>
                    <td className="py-2 px-3 font-medium">
                      {conn.is_active ? "Ativa" : "Inativa"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </DataTableCard>
      )}

      {activeTab === "routes" && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {visibleRoutes.map((route) => {
            const meta = CAPABILITY_LABELS[route.capability];
            const draft = getDraftForRoute(route);
            const primaryModelOpts = modelOptionsForConn(
              draft.primary_connection_id,
              route.capability
            );
            const fallbackModelOpts = modelOptionsForConn(
              draft.fallback_connection_id,
              route.capability
            );
            return (
              <Card key={route.capability} className="border-border shadow-2xs">
                <CardHeader className="pb-3 border-b border-border/60">
                  <CardTitle className="text-sm font-bold flex items-center gap-2">
                    {route.capability === "audio_transcription" ? (
                      <IconMicrophone size={16} className="text-primary" />
                    ) : (
                      <IconRoute size={16} className="text-primary" />
                    )}
                    {meta.title}
                  </CardTitle>
                  <CardDescription className="text-xs">{meta.desc}</CardDescription>
                </CardHeader>
                <CardContent className="p-4 space-y-3">
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div className="space-y-1">
                      <label className="text-xs font-normal text-muted-foreground">
                        Conexão Primária
                      </label>
                      <SearchableSelect
                        options={connectionOptions}
                        value={draft.primary_connection_id}
                        onChange={(val) =>
                          updateRouteDraft(
                            route.capability,
                            { primary_connection_id: val },
                            route
                          )
                        }
                        placeholder="Selecione a conexão..."
                      />
                    </div>
                    <div className="space-y-1">
                      <label className="text-xs font-normal text-muted-foreground">
                        Modelo Primário
                      </label>
                      {primaryModelOpts.length > 0 ? (
                        <SearchableSelect
                          options={primaryModelOpts}
                          value={draft.primary_model}
                          onChange={(val) =>
                            updateRouteDraft(route.capability, { primary_model: val }, route)
                          }
                          placeholder="Selecione o modelo..."
                        />
                      ) : (
                        <ClearableInput
                          value={draft.primary_model}
                          onChange={(e) =>
                            updateRouteDraft(
                              route.capability,
                              { primary_model: e.target.value },
                              route
                            )
                          }
                          onClear={() =>
                            updateRouteDraft(route.capability, { primary_model: "" }, route)
                          }
                          placeholder="Ex: openai/gpt-4o-mini"
                        />
                      )}
                    </div>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div className="space-y-1">
                      <label className="text-xs font-normal text-muted-foreground">
                        Conexão Fallback
                      </label>
                      <SearchableSelect
                        options={connectionOptions}
                        value={draft.fallback_connection_id}
                        onChange={(val) =>
                          updateRouteDraft(
                            route.capability,
                            { fallback_connection_id: val },
                            route
                          )
                        }
                        placeholder="Opcional..."
                      />
                    </div>
                    <div className="space-y-1">
                      <label className="text-xs font-normal text-muted-foreground">
                        Modelo Fallback
                      </label>
                      {fallbackModelOpts.length > 0 ? (
                        <SearchableSelect
                          options={fallbackModelOpts}
                          value={draft.fallback_model}
                          onChange={(val) =>
                            updateRouteDraft(route.capability, { fallback_model: val }, route)
                          }
                          placeholder="Opcional..."
                        />
                      ) : (
                        <ClearableInput
                          value={draft.fallback_model}
                          onChange={(e) =>
                            updateRouteDraft(
                              route.capability,
                              { fallback_model: e.target.value },
                              route
                            )
                          }
                          onClear={() =>
                            updateRouteDraft(route.capability, { fallback_model: "" }, route)
                          }
                          placeholder="Opcional..."
                        />
                      )}
                    </div>
                  </div>

                  {route.capability === "audio_transcription" && (
                    <div className="space-y-1">
                      <label className="text-xs font-normal text-muted-foreground">
                        Idioma Padrão
                      </label>
                      <ClearableInput
                        value={draft.language}
                        onChange={(e) =>
                          updateRouteDraft(route.capability, { language: e.target.value }, route)
                        }
                        onClear={() =>
                          updateRouteDraft(route.capability, { language: "" }, route)
                        }
                        placeholder="pt"
                      />
                    </div>
                  )}

                  <div className="pt-2 flex justify-end">
                    <Button
                      type="button"
                      size="sm"
                      disabled={saveRouteMutation.isPending}
                      onClick={() =>
                        saveRouteMutation.mutate({
                          cap: route.capability,
                          payload: {
                            primary_connection_id: draft.primary_connection_id || null,
                            primary_model: draft.primary_model.trim() || null,
                            fallback_connection_id: draft.fallback_connection_id || null,
                            fallback_model: draft.fallback_model.trim() || null,
                            config_json:
                              route.capability === "audio_transcription" && draft.language.trim()
                                ? { language: draft.language.trim() }
                                : {},
                          },
                        })
                      }
                      className="gap-1.5"
                    >
                      <IconCheck size={14} />
                      {saveRouteMutation.isPending ? "Salvando..." : "Salvar"}
                    </Button>
                  </div>
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}

      {activeTab === "models" && (
        <DataTableCard tableKey="ai_providers_models">
          {filteredModels.length === 0 ? (
            <EmptyState
              icon={<IconCpu size={24} />}
              title="Nenhum modelo no catálogo"
              description="Sincronize os modelos de uma conexão ativa ou adicione um identificador manualmente."
            />
          ) : (
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-muted/40 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                  <th className="w-12 py-2.5 px-3 text-center">Ações</th>
                  <th className="py-2.5 px-3">Modelo</th>
                  <th className="py-2.5 px-3">Conexão</th>
                  <th className="py-2.5 px-3">Capacidades</th>
                  <th className="py-2.5 px-3">Contexto</th>
                  <th className="py-2.5 px-3">Habilitado</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-xs">
                {filteredModels.map((m: AiProviderModelItem) => (
                  <tr key={m.id} className="hover:bg-muted/40 transition-colors">
                    <td className="py-2 px-3 text-center">
                      <ActionMenu>
                        <ActionMenuItem
                          icon={<IconTrash size={14} />}
                          label="Excluir"
                          variant="danger"
                          onClick={() => deleteModelMutation.mutate(m.id)}
                        />
                      </ActionMenu>
                    </td>
                    <td className="py-2 px-3">
                      <div className="font-semibold text-foreground">{m.display_name}</div>
                      <div className="font-mono text-[11px] text-muted-foreground">{m.model_id}</div>
                    </td>
                    <td className="py-2 px-3 text-muted-foreground">
                      {m.connection_name} ({m.provider_slug})
                    </td>
                    <td className="py-2 px-3 font-mono text-muted-foreground">
                      {m.capabilities_json.join(", ") || "chat"}
                    </td>
                    <td className="py-2 px-3 font-mono text-muted-foreground">
                      {m.context_window ? m.context_window.toLocaleString("pt-BR") : "—"}
                    </td>
                    <td className="py-2 px-3">
                      <Switch
                        checked={m.is_enabled}
                        onCheckedChange={(checked) =>
                          toggleModelMutation.mutate({ id: m.id, enabled: checked })
                        }
                        aria-label={`Habilitar modelo ${m.display_name}`}
                        size="sm"
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </DataTableCard>
      )}

      {activeTab === "usage" && (
        <DataTableCard tableKey="ai_providers_usage">
          {filteredLogs.length === 0 ? (
            <EmptyState
              icon={<IconActivity size={24} />}
              title="Sem execuções registradas"
              description="As chamadas de Chat, Assistentes e Transcrição aparecerão aqui com latência e tokens."
            />
          ) : (
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-muted/40 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                  <th className="w-12 py-2.5 px-3 text-center">Ações</th>
                  <th className="py-2.5 px-3">Módulo</th>
                  <th className="py-2.5 px-3">Capacidade</th>
                  <th className="py-2.5 px-3">Provedor / Modelo</th>
                  <th className="py-2.5 px-3">Tokens / Áudio</th>
                  <th className="py-2.5 px-3">Latência</th>
                  <th className="py-2.5 px-3">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-xs">
                {filteredLogs.map((log) => (
                  <tr key={log.id} className="hover:bg-muted/40 transition-colors">
                    <td className="py-2 px-3 text-center text-muted-foreground">—</td>
                    <td className="py-2 px-3 font-mono">{log.source_module}</td>
                    <td className="py-2 px-3 font-mono text-muted-foreground">{log.capability}</td>
                    <td className="py-2 px-3">
                      <span className="font-semibold">{log.provider_slug}</span> ·{" "}
                      <span className="font-mono text-muted-foreground">{log.model_id}</span>
                    </td>
                    <td className="py-2 px-3 font-mono">
                      {log.audio_seconds
                        ? `${log.audio_seconds.toFixed(1)}s`
                        : `${log.total_tokens} tok`}
                    </td>
                    <td className="py-2 px-3 font-mono">{log.latency_ms}ms</td>
                    <td className="py-2 px-3">
                      {log.status === "success" ? "Sucesso" : `Erro: ${log.error_message || ""}`}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </DataTableCard>
      )}

      <Modal
        open={isConnModalOpen}
        onClose={() => setIsConnModalOpen(false)}
        title={editingConn ? "Editar Conexão" : "Nova Conexão de Provedor"}
        subtitle="Credenciais cifradas em repouso (encv1:) para todo o Workspace"
        icon={<IconKey size={16} />}
        size="md"
        footer={
          <div className="flex items-center justify-end gap-2 w-full">
            <Button type="button" variant="outline" size="sm" onClick={() => setIsConnModalOpen(false)}>
              Cancelar
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={saveConnMutation.isPending || !connName.trim() || (!editingConn && !connApiKey.trim())}
              onClick={() => saveConnMutation.mutate()}
            >
              {saveConnMutation.isPending ? "Salvando..." : "Salvar"}
            </Button>
          </div>
        }
      >
        <div className="space-y-4">
          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">Nome da Conexão</label>
            <ClearableInput
              value={connName}
              onChange={(e) => setConnName(e.target.value)}
              onClear={() => setConnName("")}
              placeholder="Ex: OpenRouter Principal, Groq Áudio"
            />
          </div>

          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">Provedor (Driver)</label>
            <SearchableSelect
              options={driverOptions}
              value={connSlug}
              onChange={(val) => {
                const nextSlug = (val || "openrouter") as ProviderSlug;
                setConnSlug(nextSlug);
                const drv = drivers.find((d) => d.slug === nextSlug);
                if (drv?.default_base_url) {
                  setConnBaseUrl(drv.default_base_url);
                }
              }}
              clearable={false}
            />
          </div>

          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">Chave de API</label>
            <ClearableInput
              type="password"
              value={connApiKey}
              onChange={(e) => setConnApiKey(e.target.value)}
              onClear={() => setConnApiKey("")}
              placeholder={
                editingConn
                  ? `Atual: ${editingConn.api_key_masked} (deixe vazio para manter)`
                  : "Cole sua API Key (ou sk-demo-... para homologação)"
              }
            />
          </div>

          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">Base URL</label>
            <ClearableInput
              value={connBaseUrl}
              onChange={(e) => setConnBaseUrl(e.target.value)}
              onClear={() => setConnBaseUrl("")}
              placeholder="https://openrouter.ai/api/v1"
            />
          </div>

          <Switch checked={connActive} onCheckedChange={setConnActive} label="Conexão ativa" />
        </div>
      </Modal>

      <Modal
        open={isModelModalOpen}
        onClose={() => setIsModelModalOpen(false)}
        title="Adicionar Modelo Manual"
        size="sm"
        footer={
          <div className="flex items-center justify-end gap-2 w-full">
            <Button type="button" variant="outline" size="sm" onClick={() => setIsModelModalOpen(false)}>
              Cancelar
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={createManualModelMutation.isPending || !manualConnId || !manualModelId.trim()}
              onClick={() => createManualModelMutation.mutate()}
            >
              {createManualModelMutation.isPending ? "Salvando..." : "Salvar"}
            </Button>
          </div>
        }
      >
        <div className="space-y-3">
          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">Conexão</label>
            <SearchableSelect
              options={connectionOptions}
              value={manualConnId}
              onChange={setManualConnId}
              clearable={false}
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">Identificador do Modelo</label>
            <ClearableInput
              value={manualModelId}
              onChange={(e) => setManualModelId(e.target.value)}
              onClear={() => setManualModelId("")}
              placeholder="Ex: whisper-large-v3-turbo"
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">Nome de Exibição</label>
            <ClearableInput
              value={manualDisplayName}
              onChange={(e) => setManualDisplayName(e.target.value)}
              onClear={() => setManualDisplayName("")}
              placeholder="Opcional"
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">Capacidade Principal</label>
            <SearchableSelect
              options={[
                { value: "chat", label: "Chat" },
                { value: "audio_transcription", label: "Transcrição de Áudio" },
                { value: "fast_task", label: "Tarefa Rápida" },
                { value: "embeddings", label: "Embeddings" },
              ]}
              value={manualCap}
              onChange={(val) => setManualCap((val || "chat") as AiCapability)}
              clearable={false}
            />
          </div>
        </div>
      </Modal>
    </div>
  );
};
