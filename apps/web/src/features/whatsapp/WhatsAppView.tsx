import React, { useCallback, useEffect, useState } from "react";
import {
  IconBrandMeta,
  IconBrandWhatsapp,
  IconKey,
  IconMessageDots,
  IconPlus,
  IconRefresh,
  IconServer,
  IconTemplate,
  IconTrash,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { ActionMenu, ActionMenuItem } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { PageHeader } from "@/components/ui/page-header";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { useRouter } from "@/core/router";
import type { FeatureMetadata } from "@/features/registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { WhatsAppChatTab } from "./components/WhatsAppChatTab";
import { WhatsAppInstancesTab } from "./components/WhatsAppInstancesTab";
import { WhatsAppQRModal } from "./components/WhatsAppQRModal";
import type { WhatsAppInstance } from "./types";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "whatsapp",
  appId: "conversa",
  slug: "canais",
  aliases: ["whatsapp", "wpp", "conexoes", "channels"],
  label: "Canais & WhatsApp",
  icon: IconBrandWhatsapp,
  category: "addon",
  order: 90,
  showInSidebar: true,
  subNavSearchPlaceholder: "Filtrar seção de canais...",
  subNav: [
    {
      id: "conexoes",
      label: "Canais & Gateway",
      items: [
        {
          id: "instancias",
          title: "Instâncias & QR Code",
          summary: "Sessões Evolution GO / Whatsmeow e QR Code",
          icon: IconServer,
        },
        {
          id: "cloud-meta",
          title: "Cloud API & Meta",
          summary: "WhatsApp Cloud API, Instagram, Messenger e GBP",
          icon: IconBrandMeta,
        },
        {
          id: "templates",
          title: "Modelos HSM (24h)",
          summary: "Templates aprovados para envio fora da janela de 24h",
          icon: IconTemplate,
        },
        {
          id: "chat",
          title: "Console de Mensagens",
          summary: "Disparo direto e histórico em tempo real",
          icon: IconMessageDots,
        },
      ],
    },
  ],
};

type CanaisSubTab = "instancias" | "cloud-meta" | "templates" | "chat";

interface ConversaChannelItem {
  id: string;
  name: string;
  channel_type: string;
  external_account_id: string;
  token_last4?: string | null;
  webhook_verify_token: string;
  status: string;
  config_json: Record<string, any>;
  is_active: boolean;
  created_at: string;
}

interface ConversaTemplateItem {
  id: string;
  name: string;
  category: string;
  language: string;
  header_text?: string | null;
  body_text: string;
  footer_text?: string | null;
  variables_count: number;
  status: string;
  created_at: string;
}

const CHANNEL_TYPE_OPTIONS: SearchableOption[] = [
  { value: "whatsapp_cloud", label: "WhatsApp Cloud API (Oficial Meta)" },
  { value: "instagram", label: "Instagram Direct & Comentários" },
  { value: "messenger", label: "Facebook Page & Messenger" },
  { value: "gbp", label: "Google Meu Negócio (Avaliações)" },
];

const TEMPLATE_CATEGORY_OPTIONS: SearchableOption[] = [
  { value: "UTILITY", label: "UTILITY (Transacional / Avisos)" },
  { value: "MARKETING", label: "MARKETING (Ofertas / Retomada)" },
  { value: "AUTHENTICATION", label: "AUTHENTICATION (Códigos OTP)" },
];

export const WhatsAppView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const { segments, navigate } = useRouter();

  const rawSub =
    segments[0]?.toLowerCase() === "app" ? segments[3] : segments[1];
  const resolvedSub: CanaisSubTab =
    rawSub === "cloud-meta" || rawSub === "templates" || rawSub === "chat"
      ? rawSub
      : "instancias";

  const [activeSubTab, setActiveSubTab] = useState<CanaisSubTab>(resolvedSub);
  const [instances, setInstances] = useState<WhatsAppInstance[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [selectedInstanceId, setSelectedInstanceId] = useState<string | null>(null);
  const [connectingInstance, setConnectingInstance] = useState<WhatsAppInstance | null>(null);

  // Cloud & Meta channels state
  const [channels, setChannels] = useState<ConversaChannelItem[]>([]);
  const [chName, setChName] = useState("");
  const [chType, setChType] = useState("whatsapp_cloud");
  const [chPhoneId, setChPhoneId] = useState("");
  const [chWabaId, setChWabaId] = useState("");
  const [chToken, setChToken] = useState("");
  const [savingCh, setSavingCh] = useState(false);

  // HSM Templates state
  const [templates, setTemplates] = useState<ConversaTemplateItem[]>([]);
  const [tplName, setTplName] = useState("");
  const [tplCategory, setTplCategory] = useState("UTILITY");
  const [tplBody, setTplBody] = useState("");
  const [savingTpl, setSavingTpl] = useState(false);

  useEffect(() => {
    setActiveSubTab(resolvedSub);
  }, [resolvedSub]);

  const switchSubTab = (tab: CanaisSubTab) => {
    setActiveSubTab(tab);
    navigate(`/app/conversa/canais/${tab}`);
  };

  const fetchInstances = useCallback(async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    try {
      const res = await AXIOS_INSTANCE.get<WhatsAppInstance[]>(
        `/api/v1/workspaces/${activeWorkspace.id}/whatsapp/instances`
      );
      setInstances(res.data);

      if (!selectedInstanceId && res.data.length > 0) {
        const connected = res.data.find((i) => i.status === "connected");
        setSelectedInstanceId(connected ? connected.id : res.data[0].id);
      }
    } catch (err) {
      console.error("Erro ao carregar instâncias do WhatsApp:", err);
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, selectedInstanceId]);

  const fetchCloudChannelsAndTemplates = useCallback(async () => {
    if (!activeWorkspace) return;
    try {
      const [chRes, tplRes] = await Promise.all([
        AXIOS_INSTANCE.get<ConversaChannelItem[]>(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/channels`
        ),
        AXIOS_INSTANCE.get<ConversaTemplateItem[]>(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/templates`
        ),
      ]);
      setChannels(chRes.data);
      setTemplates(tplRes.data);
    } catch (err) {
      console.error("Erro ao carregar canais Cloud e templates HSM:", err);
    }
  }, [activeWorkspace]);

  useEffect(() => {
    fetchInstances();
    fetchCloudChannelsAndTemplates();
  }, [fetchInstances, fetchCloudChannelsAndTemplates, activeSubTab]);

  const handleOpenChat = (instanceId: string) => {
    setSelectedInstanceId(instanceId);
    switchSubTab("chat");
  };

  const handleOpenConnect = (instance: WhatsAppInstance) => {
    setConnectingInstance(instance);
  };

  const handleCreateChannel = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !chName.trim() || !chPhoneId.trim()) return;
    setSavingCh(true);
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/channels`,
        {
          name: chName.trim(),
          channel_type: chType,
          external_account_id: chPhoneId.trim(),
          access_token: chToken.trim() || undefined,
          config_json: chWabaId.trim() ? { waba_id: chWabaId.trim() } : {},
        }
      );
      setChName("");
      setChPhoneId("");
      setChWabaId("");
      setChToken("");
      await fetchCloudChannelsAndTemplates();
    } catch (err) {
      console.error("Erro ao cadastrar canal Cloud/Meta:", err);
    } finally {
      setSavingCh(false);
    }
  };

  const handleDeleteChannel = async (channelId: string) => {
    if (!activeWorkspace) return;
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/channels/${channelId}`
      );
      await fetchCloudChannelsAndTemplates();
    } catch (err) {
      console.error("Erro ao remover canal:", err);
    }
  };

  const handleCreateTemplate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !tplName.trim() || !tplBody.trim()) return;
    setSavingTpl(true);
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/templates`,
        {
          name: tplName.trim().toLowerCase().replace(/[^a-z0-9_]/g, "_"),
          category: tplCategory,
          language: "pt_BR",
          body_text: tplBody.trim(),
          status: "APPROVED",
        }
      );
      setTplName("");
      setTplBody("");
      await fetchCloudChannelsAndTemplates();
    } catch (err) {
      console.error("Erro ao criar modelo HSM:", err);
    } finally {
      setSavingTpl(false);
    }
  };

  const handleDeleteTemplate = async (templateId: string) => {
    if (!activeWorkspace) return;
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/templates/${templateId}`
      );
      await fetchCloudChannelsAndTemplates();
    } catch (err) {
      console.error("Erro ao excluir modelo HSM:", err);
    }
  };

  if (!activeWorkspace) {
    return (
      <div className="p-8 text-center text-muted-foreground text-sm">
        Selecione um workspace para gerenciar os Canais do Conversa.
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Canais & WhatsApp"
        subtitle="Instâncias Evolution GO, WhatsApp Cloud API e modelos HSM."
        actions={
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              fetchInstances();
              fetchCloudChannelsAndTemplates();
            }}
          >
            <IconRefresh className="mr-1.5 h-4 w-4" />
            Atualizar
          </Button>
        }
      />

      {activeSubTab === "instancias" && (
        <WhatsAppInstancesTab
          instances={instances}
          workspaceId={activeWorkspace.id}
          loading={loading}
          onRefresh={fetchInstances}
          onConnect={handleOpenConnect}
          onOpenChat={handleOpenChat}
        />
      )}

      {activeSubTab === "cloud-meta" && (
        <div className="space-y-6">
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-sm">
                Conectar Canal Oficial (WhatsApp Cloud, Meta ou Google Meu Negócio)
              </CardTitle>
              <CardDescription className="text-xs">
                Os tokens de acesso são criptografados em repouso e exibidos apenas com os 4 últimos caracteres.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form
                onSubmit={handleCreateChannel}
                className="grid grid-cols-1 gap-3 md:grid-cols-6"
              >
                <ClearableInput
                  placeholder="Nome da conexão"
                  value={chName}
                  onChange={(e) => setChName(e.target.value)}
                  onClear={() => setChName("")}
                />
                <SearchableSelect
                  options={CHANNEL_TYPE_OPTIONS}
                  value={chType}
                  onChange={setChType}
                  placeholder="Tipo de Canal"
                />
                <ClearableInput
                  placeholder="Phone Number ID / Page ID"
                  value={chPhoneId}
                  onChange={(e) => setChPhoneId(e.target.value)}
                  onClear={() => setChPhoneId("")}
                />
                <ClearableInput
                  placeholder="WABA ID / IG ID"
                  value={chWabaId}
                  onChange={(e) => setChWabaId(e.target.value)}
                  onClear={() => setChWabaId("")}
                />
                <ClearableInput
                  placeholder="Access Token Secreto"
                  value={chToken}
                  onChange={(e) => setChToken(e.target.value)}
                  onClear={() => setChToken("")}
                />
                <Button type="submit" size="sm" disabled={savingCh}>
                  <IconPlus className="mr-1.5 h-4 w-4" />
                  Salvar Conexão
                </Button>
              </form>
            </CardContent>
          </Card>

          <DataTableCard>
            {channels.length === 0 ? (
              <EmptyState
                icon={<IconKey className="h-5 w-5" />}
                title="Nenhuma conexão Cloud / Meta cadastrada"
                description="Utilize o formulário acima para registrar credenciais da Meta Graph API ou Google Meu Negócio."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border/60 bg-muted/30 text-[11px] uppercase tracking-wider text-muted-foreground">
                    <tr>
                      <th className="px-4 py-3 font-semibold">Conexão</th>
                      <th className="px-4 py-3 font-semibold">Tipo</th>
                      <th className="px-4 py-3 font-semibold">Conta Externa</th>
                      <th className="px-4 py-3 font-semibold">Token Mascarado</th>
                      <th className="px-4 py-3 font-semibold">Status</th>
                      <th className="px-4 py-3 text-right font-semibold">Ações</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/60">
                    {channels.map((ch) => (
                      <tr key={ch.id} className="hover:bg-muted/30 transition-colors">
                        <td className="px-4 py-3 font-medium text-foreground">
                          {ch.name}
                        </td>
                        <td className="px-4 py-3 text-muted-foreground">
                          {ch.channel_type}
                        </td>
                        <td className="px-4 py-3 font-mono text-[11px] text-muted-foreground">
                          {ch.external_account_id}
                        </td>
                        <td className="px-4 py-3 font-mono text-[11px] text-foreground">
                          {ch.token_last4 || "Sem token"}
                        </td>
                        <td className="px-4 py-3 text-emerald-600 dark:text-emerald-400 font-medium">
                          {ch.status}
                        </td>
                        <td className="px-4 py-3 text-right">
                          <ActionMenu align="right" title={`Ações do canal ${ch.name}`}>
                            <ActionMenuItem
                              icon={<IconTrash className="h-4 w-4" />}
                              variant="danger"
                              onClick={() => handleDeleteChannel(ch.id)}
                            >
                              Remover Conexão
                            </ActionMenuItem>
                          </ActionMenu>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </DataTableCard>
        </div>
      )}

      {activeSubTab === "templates" && (
        <div className="space-y-6">
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-sm">
                Cadastrar Modelo HSM (Retomada fora da Janela de 24h)
              </CardTitle>
              <CardDescription className="text-xs">
                Use marcadores posicionais como {"{{1}}"} e {"{{2}}"} no corpo do template para detecção automática de variáveis.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form
                onSubmit={handleCreateTemplate}
                className="grid grid-cols-1 gap-3 md:grid-cols-5"
              >
                <ClearableInput
                  placeholder="Nome (ex: boas_vindas_lead)"
                  value={tplName}
                  onChange={(e) => setTplName(e.target.value)}
                  onClear={() => setTplName("")}
                />
                <SearchableSelect
                  options={TEMPLATE_CATEGORY_OPTIONS}
                  value={tplCategory}
                  onChange={setTplCategory}
                  placeholder="Categoria"
                />
                <div className="md:col-span-2">
                  <ClearableInput
                    placeholder="Corpo (ex: Olá {{1}}, seu consultor {{2}} está disponível.)"
                    value={tplBody}
                    onChange={(e) => setTplBody(e.target.value)}
                    onClear={() => setTplBody("")}
                  />
                </div>
                <Button type="submit" size="sm" disabled={savingTpl}>
                  <IconPlus className="mr-1.5 h-4 w-4" />
                  Salvar Modelo HSM
                </Button>
              </form>
            </CardContent>
          </Card>

          <DataTableCard>
            {templates.length === 0 ? (
              <EmptyState
                icon={<IconTemplate className="h-5 w-5" />}
                title="Nenhum modelo HSM cadastrado"
                description="Cadastre modelos HSM para permitir o disparo de mensagens quando a janela de 24h estiver expirada."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border/60 bg-muted/30 text-[11px] uppercase tracking-wider text-muted-foreground">
                    <tr>
                      <th className="px-4 py-3 font-semibold">Template</th>
                      <th className="px-4 py-3 font-semibold">Categoria</th>
                      <th className="px-4 py-3 font-semibold">Corpo da Mensagem</th>
                      <th className="px-4 py-3 font-semibold">Variáveis</th>
                      <th className="px-4 py-3 font-semibold">Status</th>
                      <th className="px-4 py-3 text-right font-semibold">Ações</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/60">
                    {templates.map((tpl) => (
                      <tr key={tpl.id} className="hover:bg-muted/30 transition-colors">
                        <td className="px-4 py-3 font-mono font-medium text-foreground">
                          {tpl.name}
                        </td>
                        <td className="px-4 py-3 text-muted-foreground">
                          {tpl.category}
                        </td>
                        <td className="px-4 py-3 text-foreground max-w-md truncate">
                          {tpl.body_text}
                        </td>
                        <td className="px-4 py-3 font-mono text-muted-foreground">
                          {tpl.variables_count} var(s)
                        </td>
                        <td className="px-4 py-3 text-emerald-600 dark:text-emerald-400 font-medium">
                          {tpl.status}
                        </td>
                        <td className="px-4 py-3 text-right">
                          <ActionMenu align="right" title={`Ações do template ${tpl.name}`}>
                            <ActionMenuItem
                              icon={<IconTrash className="h-4 w-4" />}
                              variant="danger"
                              onClick={() => handleDeleteTemplate(tpl.id)}
                            >
                              Excluir Modelo HSM
                            </ActionMenuItem>
                          </ActionMenu>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </DataTableCard>
        </div>
      )}

      {activeSubTab === "chat" && (
        <WhatsAppChatTab
          instances={instances}
          workspaceId={activeWorkspace.id}
          selectedInstanceId={selectedInstanceId}
          onSelectInstance={setSelectedInstanceId}
          onGoToConnect={handleOpenConnect}
          onRefreshInstances={fetchInstances}
        />
      )}

      {connectingInstance && (
        <WhatsAppQRModal
          instance={connectingInstance}
          workspaceId={activeWorkspace.id}
          onClose={() => setConnectingInstance(null)}
          onGoToChat={handleOpenChat}
          onStatusUpdated={fetchInstances}
        />
      )}
    </div>
  );
};
