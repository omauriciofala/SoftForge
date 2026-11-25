import React, { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  IconBrain,
  IconCheck,
  IconEdit,
  IconRobot,
  IconStar,
  IconTrash,
} from "@tabler/icons-react";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { KpiCard, KpiGrid } from "@/components/ui/kpi-card";
import { Modal } from "@/components/ui/modal";
import { ListingFilters, ListingHeader } from "@/components/ui/page-header";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import { aiPromptsKeys, listAiPrompts } from "@/features/ai_prompts/aiPromptsApi";
import { aiProvidersKeys, getAiCatalog } from "@/features/ai_providers/aiProvidersApi";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import {
  type AiAssistantItem,
  type AiAssistantScope,
  aiAssistantsKeys,
  createAiAssistant,
  deleteAiAssistant,
  listAiAssistants,
  updateAiAssistant,
} from "./aiAssistantsApi";

export { FEATURE_META } from "./meta";

type AssistantModalTab = "config" | "interactions";

const INTERACTION_SCOPE_META: Array<{
  id: AiAssistantScope;
  label: string;
  routeHint: string;
  description: string;
}> = [
  {
    id: "ai_chat",
    label: "Chat IA",
    routeHint: "/home/chat",
    description:
      "Disponibiliza este assistente no seletor do Chat IA para conversas gerais e consultas RAG.",
  },
  {
    id: "dev_tasks",
    label: "Tarefas de IA",
    routeHint: "/ia/tarefas",
    description:
      "Captura automaticamente este assistente em Nova Tarefa e utiliza sua persona e modelo na Entrevista, Compilação e Plano.",
  },
];

function normalizeAssistantScopes(raw?: string[] | null): AiAssistantScope[] {
  if (!Array.isArray(raw)) return ["ai_chat"];
  const valid = raw.filter((s): s is AiAssistantScope => s === "ai_chat" || s === "dev_tasks");
  return Array.from(new Set(valid));
}

function formatInteractionScopesLabel(raw?: string[] | null): string {
  const scopes = normalizeAssistantScopes(raw);
  if (scopes.length === 0) return "Nenhum módulo";
  return scopes
    .map((s) => (s === "dev_tasks" ? "Tarefas de IA" : "Chat IA"))
    .join(" · ");
}

export const AiAssistantsView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const wsId = activeWorkspace?.id || "";
  const queryClient = useQueryClient();

  const [statusFilter, setStatusFilter] = useState<"all" | "active">("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [modalTab, setModalTab] = useState<AssistantModalTab>("config");
  const [editing, setEditing] = useState<AiAssistantItem | null>(null);

  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [systemPrompt, setSystemPrompt] = useState("");
  const [promptTemplateId, setPromptTemplateId] = useState("");
  const [selectedConnectionId, setSelectedConnectionId] = useState("");
  const [selectedModelId, setSelectedModelId] = useState("");
  const [interactionScopes, setInteractionScopes] = useState<AiAssistantScope[]>(["ai_chat"]);
  const [temperature, setTemperature] = useState("0.7");
  const [ragEnabled, setRagEnabled] = useState(true);
  const [isDefault, setIsDefault] = useState(false);
  const [isActive, setIsActive] = useState(true);

  const assistantsQuery = useQuery({
    queryKey: aiAssistantsKeys.all(wsId),
    queryFn: () => listAiAssistants(wsId),
    enabled: Boolean(wsId),
  });

  const promptsQuery = useQuery({
    queryKey: aiPromptsKeys.all(wsId),
    queryFn: () => listAiPrompts(wsId, undefined, true),
    enabled: Boolean(wsId),
  });

  const catalogQuery = useQuery({
    queryKey: [...aiProvidersKeys.catalog(wsId), "chat"],
    queryFn: () => getAiCatalog(wsId, "chat"),
    enabled: Boolean(wsId),
  });

  const assistants = assistantsQuery.data || [];
  const prompts = promptsQuery.data || [];
  const catalogModels = catalogQuery.data?.models || [];
  const rawCatalogConnections = catalogQuery.data?.connections;

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: aiAssistantsKeys.all(wsId) });
  };

  const saveMutation = useMutation({
    mutationFn: async () => {
      const connId = selectedConnectionId.trim();
      const modelOverride = selectedModelId.trim();
      const parsedTemp = Math.min(2, Math.max(0, Number(temperature) || 0.7));

      const payload = {
        name: name.trim(),
        description: description.trim() || null,
        system_prompt: systemPrompt.trim(),
        prompt_template_id: promptTemplateId || null,
        provider_connection_id: connId,
        model_override: modelOverride,
        interaction_scopes: interactionScopes,
        temperature: parsedTemp,
        rag_enabled: ragEnabled,
        is_default: isDefault,
        is_active: isActive,
      };
      if (editing) {
        return updateAiAssistant(wsId, editing.id, payload);
      }
      return createAiAssistant(wsId, payload);
    },
    onSuccess: () => {
      setIsModalOpen(false);
      invalidate();
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => deleteAiAssistant(wsId, id),
    onSuccess: invalidate,
  });

  const setDefaultMutation = useMutation({
    mutationFn: (id: string) => updateAiAssistant(wsId, id, { is_default: true }),
    onSuccess: invalidate,
  });

  const filtered = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return assistants.filter((a) => {
      if (statusFilter === "active" && !a.is_active) return false;
      if (!q) return true;
      return (
        a.name.toLowerCase().includes(q) ||
        (a.description || "").toLowerCase().includes(q) ||
        a.system_prompt.toLowerCase().includes(q)
      );
    });
  }, [assistants, statusFilter, searchQuery]);

  const promptOptions: SearchableOption[] = useMemo(
    () =>
      prompts.map((p) => ({
        value: p.id,
        label: p.name,
        subtitle: p.category,
      })),
    [prompts]
  );

  const chatCatalogModels = useMemo(
    () =>
      catalogModels.filter(
        (m) => m.capabilities.includes("chat") || m.capabilities.length === 0
      ),
    [catalogModels]
  );

  const catalogConnections = useMemo(() => {
    if (Array.isArray(rawCatalogConnections) && rawCatalogConnections.length > 0) {
      return rawCatalogConnections;
    }
    const seen = new Map<string, { id: string; name: string; provider_slug: string; is_active: boolean }>();
    for (const m of chatCatalogModels) {
      if (!seen.has(m.connection_id)) {
        seen.set(m.connection_id, {
          id: m.connection_id,
          name: m.connection_name,
          provider_slug: m.provider_slug,
          is_active: true,
        });
      }
    }
    return Array.from(seen.values());
  }, [rawCatalogConnections, chatCatalogModels]);

  const connectionMap = useMemo(() => {
    const map = new Map<string, { name: string; provider_slug: string }>();
    for (const c of catalogConnections) {
      map.set(c.id, { name: c.name, provider_slug: c.provider_slug });
    }
    for (const m of catalogModels) {
      if (!map.has(m.connection_id)) {
        map.set(m.connection_id, { name: m.connection_name, provider_slug: m.provider_slug });
      }
    }
    return map;
  }, [catalogConnections, catalogModels]);

  const connectionOptions: SearchableOption[] = useMemo(
    () =>
      catalogConnections
        .filter((c) => c.is_active)
        .map((c) => ({
          value: c.id,
          label: c.name,
          subtitle: c.provider_slug.toUpperCase(),
        })),
    [catalogConnections]
  );

  const connectionModelOptions: SearchableOption[] = useMemo(() => {
    if (!selectedConnectionId) return [];
    return chatCatalogModels
      .filter((m) => m.connection_id === selectedConnectionId)
      .map((m) => ({
        value: m.model_id,
        label: m.display_name || m.model_id,
        subtitle: m.model_id,
      }));
  }, [chatCatalogModels, selectedConnectionId]);

  const handleConnectionChange = (nextConnId: string) => {
    setSelectedConnectionId(nextConnId);
    if (!nextConnId) {
      setSelectedModelId("");
      return;
    }
    const belongsToNext = chatCatalogModels.some(
      (m) => m.connection_id === nextConnId && m.model_id === selectedModelId
    );
    if (!belongsToNext) {
      setSelectedModelId("");
    }
  };

  const toggleInteractionScope = (scopeId: AiAssistantScope, checked: boolean) => {
    setInteractionScopes((prev) => {
      if (checked) {
        return prev.includes(scopeId) ? prev : [...prev, scopeId];
      }
      return prev.filter((item) => item !== scopeId);
    });
  };

  const openCreateModal = () => {
    setEditing(null);
    setModalTab("config");
    setName("");
    setDescription("");
    setSystemPrompt("Você é um assistente especialista do Workspace. Responda em português de forma clara.");
    setPromptTemplateId("");
    setSelectedConnectionId("");
    setSelectedModelId("");
    setInteractionScopes(["ai_chat"]);
    setTemperature("0.7");
    setRagEnabled(true);
    setIsDefault(false);
    setIsActive(true);
    setIsModalOpen(true);
  };

  const openEditModal = (a: AiAssistantItem) => {
    setEditing(a);
    setModalTab("config");
    setName(a.name);
    setDescription(a.description || "");
    setSystemPrompt(a.system_prompt);
    setPromptTemplateId(a.prompt_template_id || "");
    setSelectedConnectionId(a.provider_connection_id || "");
    setSelectedModelId(a.model_override || "");
    setInteractionScopes(normalizeAssistantScopes(a.interaction_scopes));
    setTemperature(String(a.temperature ?? 0.7));
    setRagEnabled(a.rag_enabled);
    setIsDefault(a.is_default);
    setIsActive(a.is_active);
    setIsModalOpen(true);
  };

  const activeCount = assistants.filter((a) => a.is_active).length;
  const ragCount = assistants.filter((a) => a.rag_enabled).length;
  const defaultAssistant = assistants.find((a) => a.is_default);

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Assistentes de IA"
        subtitle="Personas e agentes integrados ao Catálogo e Base RAG"
        primaryActionLabel="Novo Assistente"
        onPrimaryAction={openCreateModal}
      />

      <KpiGrid cols={4}>
        <KpiCard label="Total" value={assistants.length} icon={<IconRobot size={18} />} />
        <KpiCard
          label="Ativos"
          value={activeCount}
          icon={<IconCheck size={18} />}
          variant="success"
        />
        <KpiCard
          label="Com RAG"
          value={ragCount}
          icon={<IconBrain size={18} />}
        />
        <KpiCard
          label="Padrão"
          value={defaultAssistant?.name || "—"}
          icon={<IconStar size={18} />}
        />
      </KpiGrid>

      <ListingFilters
        tabs={[
          { id: "all", label: "Todos", count: assistants.length },
          { id: "active", label: "Ativos", count: activeCount },
        ]}
        activeTab={statusFilter}
        onTabChange={(id) => setStatusFilter(id as "all" | "active")}
        searchValue={searchQuery}
        onSearchChange={setSearchQuery}
        searchPlaceholder="Buscar assistentes..."
        tableKey="ai_assistants_list"
      />

      <DataTableCard tableKey="ai_assistants_list">
        {filtered.length === 0 ? (
          <EmptyState
            icon={<IconRobot size={24} />}
            title="Nenhum assistente encontrado"
            description="Crie assistentes com prompts especializados para usar no /home/chat."
            actionLabel="Novo Assistente"
            onAction={openCreateModal}
          />
        ) : (
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-border bg-muted/40 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                <th className="w-12 py-2.5 px-3 text-center">Ações</th>
                <th className="py-2.5 px-3">Nome</th>
                <th className="py-2.5 px-3">Provedor / Modelo</th>
                <th className="py-2.5 px-3">Interações</th>
                <th className="py-2.5 px-3">Temp</th>
                <th className="py-2.5 px-3">RAG</th>
                <th className="py-2.5 px-3">Padrão</th>
                <th className="py-2.5 px-3">Estado</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border text-xs">
              {filtered.map((item) => (
                <tr key={item.id} className="hover:bg-muted/40 transition-colors">
                  <td className="py-2 px-3 text-center">
                    <ActionMenu>
                      <ActionMenuItem
                        icon={<IconEdit size={14} />}
                        label="Editar"
                        onClick={() => openEditModal(item)}
                      />
                      {!item.is_default && (
                        <ActionMenuItem
                          icon={<IconStar size={14} />}
                          label="Definir como Padrão"
                          onClick={() => setDefaultMutation.mutate(item.id)}
                        />
                      )}
                      <ActionMenuSeparator />
                      <ActionMenuItem
                        icon={<IconTrash size={14} />}
                        label="Excluir"
                        variant="danger"
                        onClick={() => deleteMutation.mutate(item.id)}
                      />
                    </ActionMenu>
                  </td>
                  <td className="py-2 px-3">
                    <div className="font-semibold text-foreground">{item.name}</div>
                    {item.description && (
                      <div className="text-[11px] text-muted-foreground truncate max-w-md">
                        {item.description}
                      </div>
                    )}
                  </td>
                  <td className="py-2 px-3">
                    {(() => {
                      const connInfo = item.provider_connection_id
                        ? connectionMap.get(item.provider_connection_id)
                        : undefined;
                      if (item.provider_connection_id && item.model_override) {
                        return (
                          <div>
                            <div className="font-medium text-foreground">
                              {connInfo?.name || "Conexão vinculada"}
                            </div>
                            <div className="text-[11px] font-mono text-muted-foreground">
                              {item.model_override}
                            </div>
                          </div>
                        );
                      }
                      if (item.provider_connection_id) {
                        return (
                          <div>
                            <div className="font-medium text-foreground">
                              {connInfo?.name || "Conexão vinculada"}
                            </div>
                            <div className="text-[11px] text-amber-600 dark:text-amber-400 font-medium">
                              Modelo pendente
                            </div>
                          </div>
                        );
                      }
                      return (
                        <div>
                          <div className="text-amber-600 dark:text-amber-400 font-medium">
                            Provedor/modelo pendente
                          </div>
                          {item.model_override && (
                            <div className="text-[11px] font-mono text-muted-foreground">
                              {item.model_override}
                            </div>
                          )}
                        </div>
                      );
                    })()}
                  </td>
                  <td
                    className={`py-2 px-3 ${
                      normalizeAssistantScopes(item.interaction_scopes).length === 0
                        ? "text-muted-foreground"
                        : "text-foreground font-medium"
                    }`}
                  >
                    {formatInteractionScopesLabel(item.interaction_scopes)}
                  </td>
                  <td className="py-2 px-3 font-mono">{item.temperature.toFixed(1)}</td>
                  <td className="py-2 px-3">{item.rag_enabled ? "Sim" : "Não"}</td>
                  <td className="py-2 px-3 font-medium">{item.is_default ? "Padrão" : "—"}</td>
                  <td className="py-2 px-3">{item.is_active ? "Ativo" : "Inativo"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </DataTableCard>

      <Modal
        open={isModalOpen}
        onClose={() => setIsModalOpen(false)}
        title={editing ? "Editar Assistente" : "Novo Assistente de IA"}
        icon={<IconRobot size={16} />}
        size="lg"
        footer={
          <div className="flex items-center justify-end gap-2 w-full">
            <Button type="button" variant="outline" size="sm" onClick={() => setIsModalOpen(false)}>
              Cancelar
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={
                saveMutation.isPending ||
                !name.trim() ||
                !systemPrompt.trim() ||
                !selectedConnectionId.trim() ||
                !selectedModelId.trim()
              }
              onClick={() => saveMutation.mutate()}
            >
              {saveMutation.isPending ? "Salvando..." : "Salvar"}
            </Button>
          </div>
        }
      >
        <div className="space-y-4">
          <div role="tablist" className="flex items-center gap-1 border-b border-border">
            <button
              type="button"
              role="tab"
              aria-selected={modalTab === "config"}
              data-testid="assistant-tab-config"
              onClick={() => setModalTab("config")}
              className={`px-3 py-2 text-xs border-b-2 transition-colors -mb-px ${
                modalTab === "config"
                  ? "border-primary text-primary font-semibold"
                  : "border-transparent text-muted-foreground hover:text-foreground"
              }`}
            >
              Configuração
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={modalTab === "interactions"}
              data-testid="assistant-tab-interactions"
              onClick={() => setModalTab("interactions")}
              className={`px-3 py-2 text-xs border-b-2 transition-colors -mb-px ${
                modalTab === "interactions"
                  ? "border-primary text-primary font-semibold"
                  : "border-transparent text-muted-foreground hover:text-foreground"
              }`}
            >
              {`Interações (${interactionScopes.length})`}
            </button>
          </div>

          {modalTab === "config" && (
            <div className="space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="space-y-1">
                  <label className="text-xs font-normal text-muted-foreground">Nome</label>
                  <ClearableInput
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    onClear={() => setName("")}
                    placeholder="Ex: Analista Financeiro, Arquiteto"
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-xs font-normal text-muted-foreground">Temperatura (0.0 a 2.0)</label>
                  <ClearableInput
                    type="number"
                    value={temperature}
                    onChange={(e) => setTemperature(e.target.value)}
                    onClear={() => setTemperature("0.7")}
                    placeholder="0.7"
                  />
                </div>
              </div>

              <div className="space-y-1">
                <label className="text-xs font-normal text-muted-foreground">Descrição</label>
                <ClearableInput
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  onClear={() => setDescription("")}
                  placeholder="Resumo curto da finalidade do assistente"
                />
              </div>

              <div className="space-y-1">
                <label className="text-xs font-normal text-muted-foreground">
                  Prompt Base da Biblioteca (Opcional)
                </label>
                <SearchableSelect
                  options={promptOptions}
                  value={promptTemplateId}
                  onChange={(val) => {
                    setPromptTemplateId(val);
                    const found = prompts.find((p) => p.id === val);
                    if (found && !editing) {
                      setSystemPrompt(found.content);
                    }
                  }}
                  placeholder="Selecionar template..."
                />
              </div>

              <div className="space-y-1.5">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div className="space-y-1" data-testid="assistant-connection-field">
                    <label className="text-xs font-normal text-muted-foreground">
                      Provedor / Conexão *
                    </label>
                    <SearchableSelect
                      options={connectionOptions}
                      value={selectedConnectionId}
                      onChange={handleConnectionChange}
                      placeholder="Selecionar provedor..."
                      clearable={false}
                    />
                  </div>

                  <div className="space-y-1" data-testid="assistant-model-field">
                    <label className="text-xs font-normal text-muted-foreground">
                      Modelo *
                    </label>
                    {!selectedConnectionId ? (
                      <SearchableSelect
                        options={[]}
                        value=""
                        onChange={() => {}}
                        placeholder="Selecione um provedor para escolher modelo..."
                        disabled
                        clearable={false}
                      />
                    ) : connectionModelOptions.length > 0 ? (
                      <SearchableSelect
                        options={connectionModelOptions}
                        value={selectedModelId}
                        onChange={setSelectedModelId}
                        placeholder="Selecionar modelo de chat..."
                        clearable={false}
                      />
                    ) : (
                      <ClearableInput
                        value={selectedModelId}
                        onChange={(e) => setSelectedModelId(e.target.value)}
                        onClear={() => setSelectedModelId("")}
                        placeholder="Digite o ID do modelo manualmente..."
                      />
                    )}
                  </div>
                </div>
                {(!selectedConnectionId.trim() || !selectedModelId.trim()) && (
                  <p className="text-[11px] text-muted-foreground">
                    Provedor e Modelo são obrigatórios para salvar o assistente.
                  </p>
                )}
              </div>

              <div className="space-y-1">
                <label className="text-xs font-normal text-muted-foreground">
                  Prompt de Sistema
                </label>
                <textarea
                  rows={5}
                  value={systemPrompt}
                  onChange={(e) => setSystemPrompt(e.target.value)}
                  className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs text-foreground focus:outline-none focus:ring-1 focus:ring-ring"
                  placeholder="Defina comportamento, tom de voz e regras do assistente..."
                />
              </div>

              <div className="flex flex-wrap gap-6 pt-1">
                <Switch checked={ragEnabled} onCheckedChange={setRagEnabled} label="Consultar RAG por padrão" />
                <Switch checked={isDefault} onCheckedChange={setIsDefault} label="Assistente padrão" />
                <Switch checked={isActive} onCheckedChange={setIsActive} label="Ativo" />
              </div>
            </div>
          )}

          {modalTab === "interactions" && (
            <div className="space-y-3">
              <p className="text-xs text-muted-foreground">
                Selecione em quais módulos integrados do SoftForge este assistente deve aparecer e atuar:
              </p>
              {INTERACTION_SCOPE_META.map((scope) => (
                <div
                  key={scope.id}
                  data-testid={`assistant-scope-${scope.id}`}
                  className="rounded-md border border-border bg-card p-3.5 space-y-1.5"
                >
                  <div className="flex items-center justify-between gap-3">
                    <Switch
                      checked={interactionScopes.includes(scope.id)}
                      onCheckedChange={(checked) => toggleInteractionScope(scope.id, checked)}
                      label={scope.label}
                    />
                    <span className="font-mono text-[11px] text-muted-foreground">
                      {scope.routeHint}
                    </span>
                  </div>
                  <p className="text-[11px] text-muted-foreground leading-relaxed">
                    {scope.description}
                  </p>
                </div>
              ))}
            </div>
          )}
        </div>
      </Modal>
    </div>
  );
};
