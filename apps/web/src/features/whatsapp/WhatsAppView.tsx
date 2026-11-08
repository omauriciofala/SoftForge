import React, { useCallback, useEffect, useState } from "react";
import {
  IconBrandFacebook,
  IconBrandGoogle,
  IconBrandInstagram,
  IconBrandMeta,
  IconBrandWhatsapp,
  IconCheck,
  IconCopy,
  IconExternalLink,
  IconMessageDots,
  IconPlugConnected,
  IconPlus,
  IconQrcode,
  IconRefresh,
  IconServer,
  IconSparkles,
  IconStar,
  IconTemplate,
  IconTrash,
  IconUnlink,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { ActionMenu, ActionMenuItem } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { ColumnSelector } from "@/components/ui/column-selector";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { PageHeader } from "@/components/ui/page-header";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { useRouter } from "@/core/router";
import type { FeatureMetadata } from "@/features/registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { WhatsAppInstancesTab } from "./components/WhatsAppInstancesTab";
import { WhatsAppQRModal } from "./components/WhatsAppQRModal";
import type { WhatsAppInstance } from "./types";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "whatsapp",
  appId: "conversa",
  slug: "canais",
  aliases: ["whatsapp", "wpp", "conexoes", "channels"],
  label: "Canais",
  icon: IconPlugConnected,
  category: "addon",
  order: 90,
  showInSidebar: true,
  subNavSearchPlaceholder: "Filtrar canal ou plataforma...",
  subNav: [
    {
      id: "conexoes",
      label: "Omnichannel & Conexões",
      items: [
        {
          id: "instancias",
          title: "Visão Geral",
          summary: "Todas as conexões ativas de WhatsApp, Instagram, Facebook e Google",
          icon: IconServer,
        },
        {
          id: "whatsapp",
          title: "WhatsApp",
          summary: "Gateway QR Code (Whatsmeow) e WhatsApp Cloud API Oficial",
          icon: IconBrandWhatsapp,
        },
        {
          id: "instagram",
          title: "Instagram",
          summary: "Descoberta via Meta Graph API, Direct e Comentários",
          icon: IconBrandInstagram,
        },
        {
          id: "messenger",
          title: "Facebook Messenger",
          summary: "Páginas do Facebook, Messenger e Comentários",
          icon: IconBrandFacebook,
        },
        {
          id: "gbp",
          title: "Google Meu Negócio",
          summary: "Fichas OAuth2 e sincronização de avaliações (⭐)",
          icon: IconBrandGoogle,
        },
        {
          id: "templates",
          title: "Modelos HSM (24h)",
          summary: "Templates aprovados para envio fora da janela de 24h",
          icon: IconTemplate,
        },
      ],
    },
  ],
};

type CanaisSubTab =
  | "instancias"
  | "whatsapp"
  | "instagram"
  | "messenger"
  | "gbp"
  | "templates";

interface ConversaChannelItem {
  id: string;
  name: string;
  channel_type: "whatsapp_cloud" | "evolution" | "instagram" | "messenger" | "gbp" | string;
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
    rawSub === "whatsapp" ||
    rawSub === "instagram" ||
    rawSub === "messenger" ||
    rawSub === "gbp" ||
    rawSub === "templates"
      ? rawSub
      : rawSub === "cloud-meta"
        ? "instagram"
        : "instancias";

  const [activeSubTab, setActiveSubTab] = useState<CanaisSubTab>(resolvedSub);
  const [instances, setInstances] = useState<WhatsAppInstance[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [selectedInstanceId, setSelectedInstanceId] = useState<string | null>(null);
  const [connectingInstance, setConnectingInstance] = useState<WhatsAppInstance | null>(null);

  // All Omnichannel connections
  const [channels, setChannels] = useState<ConversaChannelItem[]>([]);
  const [feedbackBanner, setFeedbackBanner] = useState<string | null>(null);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [syncingChannelId, setSyncingChannelId] = useState<string | null>(null);
  const [syncingWaId, setSyncingWaId] = useState<string | null>(null);
  const [copiedWebhook, setCopiedWebhook] = useState(false);

  // Quick WhatsApp QR creation on Overview tab
  const [showNewQrForm, setShowNewQrForm] = useState(false);
  const [newQrName, setNewQrName] = useState("");
  const [newQrPhone, setNewQrPhone] = useState("");
  const [creatingQr, setCreatingQr] = useState(false);

  // WhatsApp Cloud API form state
  const [wabaName, setWabaName] = useState("");
  const [wabaPhoneId, setWabaPhoneId] = useState("");
  const [wabaAccountId, setWabaAccountId] = useState("");
  const [wabaToken, setWabaToken] = useState("");
  const [savingWaba, setSavingWaba] = useState(false);

  // Meta Auto-Discovery state (Instagram & Facebook)
  const [metaDiscoverToken, setMetaDiscoverToken] = useState("");
  const [discoveringMeta, setDiscoveringMeta] = useState(false);

  // Instagram Manual form state
  const [igName, setIgName] = useState("");
  const [igAccountId, setIgAccountId] = useState("");
  const [igPageId, setIgPageId] = useState("");
  const [igToken, setIgToken] = useState("");
  const [savingIg, setSavingIg] = useState(false);

  // Facebook Messenger Manual form state
  const [fbPageName, setFbPageName] = useState("");
  const [fbPageId, setFbPageId] = useState("");
  const [fbPageToken, setFbPageToken] = useState("");
  const [savingFb, setSavingFb] = useState(false);

  // Google Meu Negócio (GBP) form state
  const [gbpLocationName, setGbpLocationName] = useState("");
  const [gbpLocationId, setGbpLocationId] = useState("");
  const [gbpEmail, setGbpEmail] = useState("");
  const [gbpClientId, setGbpClientId] = useState("");
  const [gbpClientSecret, setGbpClientSecret] = useState("");
  const [gbpRefreshToken, setGbpRefreshToken] = useState("");
  const [savingGbp, setSavingGbp] = useState(false);

  // HSM Templates state
  const [templates, setTemplates] = useState<ConversaTemplateItem[]>([]);
  const [tplName, setTplName] = useState("");
  const [tplCategory, setTplCategory] = useState("UTILITY");
  const [tplBody, setTplBody] = useState("");
  const [savingTpl, setSavingTpl] = useState(false);

  useEffect(() => {
    setActiveSubTab(resolvedSub);
    setFeedbackBanner(null);
    setErrorBanner(null);
  }, [resolvedSub]);

  const navigateSubTab = (tab: CanaisSubTab) => {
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
      console.error("Erro ao carregar canais Omnichannel e templates HSM:", err);
    }
  }, [activeWorkspace]);

  useEffect(() => {
    fetchInstances();
    fetchCloudChannelsAndTemplates();
  }, [fetchInstances, fetchCloudChannelsAndTemplates, activeSubTab]);

  const handleOpenChat = (_instanceId?: string) => {
    navigate("/app/conversa/caixa-de-entrada");
  };

  const handleOpenSocial = () => {
    navigate("/app/conversa/social");
  };

  const handleOpenConnect = (instance: WhatsAppInstance) => {
    setConnectingInstance(instance);
  };

  const handleCopyWebhookUrl = () => {
    const url = `${window.location.origin}/api/v1/webhooks/meta`;
    navigator.clipboard.writeText(url);
    setCopiedWebhook(true);
    setTimeout(() => setCopiedWebhook(false), 2000);
  };

  const handleCreateQrInstance = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !newQrName.trim()) return;
    setCreatingQr(true);
    setErrorBanner(null);
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/whatsapp/instances`,
        {
          name: newQrName.trim(),
          phone_number: newQrPhone.trim() || null,
        }
      );
      setNewQrName("");
      setNewQrPhone("");
      setShowNewQrForm(false);
      setFeedbackBanner("Nova instância de WhatsApp criada. Clique em Conectar via QR Code para parear.");
      await fetchInstances();
    } catch (err: any) {
      setErrorBanner(
        err?.response?.data?.message || "Não foi possível criar a instância de WhatsApp."
      );
    } finally {
      setCreatingQr(false);
    }
  };

  const handleSyncWaInstance = async (instanceId: string) => {
    if (!activeWorkspace) return;
    setSyncingWaId(instanceId);
    setFeedbackBanner(null);
    setErrorBanner(null);
    try {
      const res = await AXIOS_INSTANCE.post<{
        backfilled_messages: number;
        gateway_groups: number;
        gateway_contacts: number;
      }>(`/api/v1/workspaces/${activeWorkspace.id}/whatsapp/instances/${instanceId}/sync`);
      const { backfilled_messages, gateway_groups, gateway_contacts } = res.data;
      setFeedbackBanner(
        `WhatsApp sincronizado: ${gateway_contacts} contato(s), ${gateway_groups} grupo(s) e ${backfilled_messages} mensagem(ns).`
      );
      await fetchInstances();
    } catch {
      setErrorBanner("Falha ao sincronizar conversas e grupos da instância WhatsApp.");
    } finally {
      setSyncingWaId(null);
    }
  };

  const handleDisconnectWaInstance = async (instanceId: string) => {
    if (!activeWorkspace) return;
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/whatsapp/instances/${instanceId}/disconnect`
      );
      await fetchInstances();
    } catch (err) {
      console.error("Erro ao desconectar instância WhatsApp:", err);
    }
  };

  const handleDeleteWaInstance = async (instanceId: string) => {
    if (!activeWorkspace) return;
    if (!window.confirm("Tem certeza que deseja remover esta instância do WhatsApp?")) return;
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/whatsapp/instances/${instanceId}`
      );
      await fetchInstances();
    } catch (err) {
      console.error("Erro ao excluir instância WhatsApp:", err);
    }
  };

  const handleMetaDiscover = async (targetTypes: ("instagram" | "messenger")[]) => {
    if (!activeWorkspace || !metaDiscoverToken.trim()) return;
    setDiscoveringMeta(true);
    setFeedbackBanner(null);
    setErrorBanner(null);
    try {
      const res = await AXIOS_INSTANCE.post<{
        discovered_pages: number;
        connected_count: number;
        connections: Array<{ channel_type: string; name: string; external_account_id: string }>;
      }>(`/api/v1/workspaces/${activeWorkspace.id}/conversa/channels/meta-discover`, {
        user_access_token: metaDiscoverToken.trim(),
        channel_types: targetTypes,
      });
      setMetaDiscoverToken("");
      setFeedbackBanner(
        `Descoberta concluída na Meta Graph API: ${res.data.connected_count} conexão(ões) configurada(s) em ${res.data.discovered_pages} página(s).`
      );
      await fetchCloudChannelsAndTemplates();
    } catch (err: any) {
      setErrorBanner(
        err?.response?.data?.message ||
          "Falha ao consultar a Meta Graph API. Verifique se o User Access Token possui permissões pages_show_list e instagram_basic."
      );
    } finally {
      setDiscoveringMeta(false);
    }
  };

  const handleSaveWaba = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !wabaName.trim() || !wabaPhoneId.trim()) return;
    setSavingWaba(true);
    setFeedbackBanner(null);
    setErrorBanner(null);
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/channels`,
        {
          name: wabaName.trim(),
          channel_type: "whatsapp_cloud",
          external_account_id: wabaPhoneId.trim(),
          access_token: wabaToken.trim() || undefined,
          config_json: {
            waba_id: wabaAccountId.trim() || undefined,
            platform_label: "WhatsApp Cloud API (Oficial)",
          },
        }
      );
      setWabaName("");
      setWabaPhoneId("");
      setWabaAccountId("");
      setWabaToken("");
      setFeedbackBanner("Conexão oficial WhatsApp Cloud API salva com sucesso.");
      await fetchCloudChannelsAndTemplates();
    } catch (err: any) {
      setErrorBanner(err?.response?.data?.message || "Erro ao salvar WhatsApp Cloud API.");
    } finally {
      setSavingWaba(false);
    }
  };

  const handleSaveInstagramManual = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !igName.trim() || !igAccountId.trim()) return;
    setSavingIg(true);
    setFeedbackBanner(null);
    setErrorBanner(null);
    try {
      const formattedHandle = igName.trim().startsWith("@")
        ? igName.trim()
        : `@${igName.trim()}`;
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/channels`,
        {
          name: formattedHandle,
          channel_type: "instagram",
          external_account_id: igAccountId.trim(),
          access_token: igToken.trim() || undefined,
          config_json: {
            username: formattedHandle.replace(/^@/, ""),
            page_id: igPageId.trim() || undefined,
            source: "manual",
          },
        }
      );
      setIgName("");
      setIgAccountId("");
      setIgPageId("");
      setIgToken("");
      setFeedbackBanner(`Conta do Instagram ${formattedHandle} conectada com sucesso.`);
      await fetchCloudChannelsAndTemplates();
    } catch (err: any) {
      setErrorBanner(err?.response?.data?.message || "Erro ao conectar conta do Instagram.");
    } finally {
      setSavingIg(false);
    }
  };

  const handleSaveMessengerManual = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !fbPageName.trim() || !fbPageId.trim()) return;
    setSavingFb(true);
    setFeedbackBanner(null);
    setErrorBanner(null);
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/channels`,
        {
          name: fbPageName.trim(),
          channel_type: "messenger",
          external_account_id: fbPageId.trim(),
          access_token: fbPageToken.trim() || undefined,
          config_json: {
            page_id: fbPageId.trim(),
            page_name: fbPageName.trim(),
            source: "manual",
          },
        }
      );
      setFbPageName("");
      setFbPageId("");
      setFbPageToken("");
      setFeedbackBanner(`Página do Facebook "${fbPageName.trim()}" conectada com sucesso.`);
      await fetchCloudChannelsAndTemplates();
    } catch (err: any) {
      setErrorBanner(err?.response?.data?.message || "Erro ao conectar Página do Facebook.");
    } finally {
      setSavingFb(false);
    }
  };

  const handleSaveGbp = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !gbpLocationName.trim() || !gbpLocationId.trim()) return;
    setSavingGbp(true);
    setFeedbackBanner(null);
    setErrorBanner(null);
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/channels`,
        {
          name: gbpLocationName.trim(),
          channel_type: "gbp",
          external_account_id: gbpLocationId.trim(),
          access_token: gbpRefreshToken.trim() || undefined,
          config_json: {
            google_email: gbpEmail.trim() || undefined,
            client_id: gbpClientId.trim() || undefined,
            has_client_secret: Boolean(gbpClientSecret.trim()),
            location_id: gbpLocationId.trim(),
          },
        }
      );
      setGbpLocationName("");
      setGbpLocationId("");
      setGbpEmail("");
      setGbpClientId("");
      setGbpClientSecret("");
      setGbpRefreshToken("");
      setFeedbackBanner("Ficha do Google Meu Negócio conectada com sucesso.");
      await fetchCloudChannelsAndTemplates();
    } catch (err: any) {
      setErrorBanner(err?.response?.data?.message || "Erro ao conectar Google Meu Negócio.");
    } finally {
      setSavingGbp(false);
    }
  };

  const handleSyncChannel = async (channelId: string) => {
    if (!activeWorkspace) return;
    setSyncingChannelId(channelId);
    setFeedbackBanner(null);
    setErrorBanner(null);
    try {
      const res = await AXIOS_INSTANCE.post<{ message: string }>(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/channels/${channelId}/sync`
      );
      setFeedbackBanner(res.data.message || "Canal sincronizado com sucesso.");
      await fetchCloudChannelsAndTemplates();
    } catch {
      setErrorBanner("Falha ao sincronizar o canal selecionado.");
    } finally {
      setSyncingChannelId(null);
    }
  };

  const handleDeleteChannel = async (channelId: string, channelName?: string) => {
    if (!activeWorkspace) return;
    if (
      channelName &&
      !window.confirm(`Deseja realmente remover a conexão "${channelName}"?`)
    ) {
      return;
    }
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

  const wabaChannels = channels.filter((c) => c.channel_type === "whatsapp_cloud");
  const igChannels = channels.filter((c) => c.channel_type === "instagram");
  const fbChannels = channels.filter((c) => c.channel_type === "messenger");
  const gbpChannels = channels.filter((c) => c.channel_type === "gbp");

  const totalWaCount = instances.length + wabaChannels.length;
  const totalConnectedCount =
    instances.filter((i) => i.status === "connected").length +
    channels.filter((c) => c.status.toLowerCase() === "connected").length;

  const getChannelPlatformMeta = (channelType: string) => {
    switch (channelType) {
      case "whatsapp_cloud":
        return {
          label: "WhatsApp Cloud API (Oficial)",
          icon: <IconBrandWhatsapp className="h-5 w-5 text-emerald-600 dark:text-emerald-400" />,
          bgClass: "bg-emerald-500/10 border-emerald-500/20",
          subTab: "whatsapp" as CanaisSubTab,
          idLabel: "Phone Number ID",
        };
      case "instagram":
        return {
          label: "Instagram Direct & Comentários",
          icon: <IconBrandInstagram className="h-5 w-5 text-pink-600 dark:text-pink-400" />,
          bgClass: "bg-pink-500/10 border-pink-500/20",
          subTab: "instagram" as CanaisSubTab,
          idLabel: "IG Business Account ID",
        };
      case "messenger":
        return {
          label: "Facebook Page & Messenger",
          icon: <IconBrandFacebook className="h-5 w-5 text-blue-600 dark:text-blue-400" />,
          bgClass: "bg-blue-500/10 border-blue-500/20",
          subTab: "messenger" as CanaisSubTab,
          idLabel: "Facebook Page ID",
        };
      case "gbp":
        return {
          label: "Google Meu Negócio",
          icon: <IconBrandGoogle className="h-5 w-5 text-amber-600 dark:text-amber-400" />,
          bgClass: "bg-amber-500/10 border-amber-500/20",
          subTab: "gbp" as CanaisSubTab,
          idLabel: "Location ID (Ficha)",
        };
      default:
        return {
          label: channelType,
          icon: <IconPlugConnected className="h-5 w-5 text-primary" />,
          bgClass: "bg-primary/10 border-primary/20",
          subTab: "instancias" as CanaisSubTab,
          idLabel: "Identificador Externo",
        };
    }
  };

  const renderChannelCard = (ch: ConversaChannelItem) => {
    const meta = getChannelPlatformMeta(ch.channel_type);
    const isConnected = ch.status.toLowerCase() === "connected";
    const lastSync = ch.config_json?.last_sync_at
      ? new Date(ch.config_json.last_sync_at).toLocaleString("pt-BR", {
          day: "2-digit",
          month: "2-digit",
          hour: "2-digit",
          minute: "2-digit",
        })
      : new Date(ch.created_at).toLocaleDateString("pt-BR");

    return (
      <Card
        key={ch.id}
        className="border-border bg-card shadow-sm hover:shadow-md transition-shadow flex flex-col justify-between"
      >
        <CardHeader className="pb-3">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-center gap-3 min-w-0">
              <div
                className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border ${meta.bgClass}`}
              >
                {meta.icon}
              </div>
              <div className="min-w-0">
                <CardTitle className="text-base font-semibold text-foreground truncate">
                  {ch.name}
                </CardTitle>
                <p className="text-xs text-muted-foreground truncate">{meta.label}</p>
              </div>
            </div>
            <div className="flex items-center gap-2 shrink-0">
              <span
                className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium border ${
                  isConnected
                    ? "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/20"
                    : "bg-muted text-muted-foreground border-border"
                }`}
              >
                <span
                  className={`h-2 w-2 rounded-full ${
                    isConnected ? "bg-emerald-500" : "bg-muted-foreground/50"
                  }`}
                />
                {isConnected ? "Conectado" : ch.status}
              </span>
            </div>
          </div>
        </CardHeader>

        <CardContent className="space-y-4 pt-0">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 bg-muted/40 p-3 rounded-lg text-xs border border-border/50">
            <div className="space-y-0.5 min-w-0">
              <span className="text-[11px] text-muted-foreground block">
                {meta.idLabel}
              </span>
              <span className="font-semibold text-foreground font-mono truncate block">
                {ch.external_account_id}
              </span>
            </div>
            <div className="space-y-0.5 sm:text-right">
              <span className="text-[11px] text-muted-foreground block">
                {ch.channel_type === "gbp" ? "Conta Google / OAuth" : "Token / Sincronização"}
              </span>
              <span className="font-medium text-foreground font-mono">
                {ch.channel_type === "gbp"
                  ? ch.config_json?.google_email || ch.token_last4 || "OAuth2 Ativo"
                  : `${ch.token_last4 || "Configurado"} • ${lastSync}`}
              </span>
            </div>
          </div>

          <div className="flex items-center justify-between gap-2 pt-3 border-t border-border/60">
            <div className="flex items-center gap-2 flex-wrap">
              {ch.channel_type === "gbp" ? (
                <Button
                  size="sm"
                  className="text-xs gap-1.5"
                  onClick={handleOpenSocial}
                >
                  <IconStar className="h-3.5 w-3.5 shrink-0" />
                  <span>Ver Avaliações</span>
                </Button>
              ) : (
                <Button
                  size="sm"
                  className="text-xs gap-1.5"
                  onClick={() => handleOpenChat(ch.id)}
                >
                  <IconMessageDots className="h-3.5 w-3.5 shrink-0" />
                  <span>Caixa de Entrada</span>
                </Button>
              )}

              {(ch.channel_type === "instagram" || ch.channel_type === "messenger") && (
                <Button
                  variant="outline"
                  size="sm"
                  className="text-xs gap-1.5"
                  onClick={handleOpenSocial}
                >
                  <IconExternalLink className="h-3.5 w-3.5 shrink-0" />
                  <span>Comentários</span>
                </Button>
              )}

              <Button
                variant="outline"
                size="sm"
                disabled={syncingChannelId === ch.id}
                onClick={() => handleSyncChannel(ch.id)}
                className="text-xs gap-1.5"
              >
                <IconRefresh
                  className={`h-3.5 w-3.5 shrink-0 ${
                    syncingChannelId === ch.id ? "animate-spin" : ""
                  }`}
                />
                <span>
                  {syncingChannelId === ch.id ? "Sincronizando..." : "Sincronizar"}
                </span>
              </Button>
            </div>

            <div className="flex items-center gap-1.5 shrink-0">
              <Button
                variant="ghost"
                size="sm"
                onClick={() => handleDeleteChannel(ch.id, ch.name)}
                className="text-muted-foreground hover:text-destructive hover:bg-destructive/10 px-2.5"
                title="Remover conexão"
              >
                <IconTrash className="h-4 w-4" />
              </Button>
            </div>
          </div>
        </CardContent>
      </Card>
    );
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Canais"
        subtitle="Conexões de WhatsApp, Instagram, Messenger, Google e HSM."
        actions={
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                fetchInstances();
                fetchCloudChannelsAndTemplates();
              }}
            >
              <IconRefresh className="mr-1.5 h-4 w-4" />
              Atualizar Tudo
            </Button>
          </div>
        }
      />

      {feedbackBanner && (
        <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-xs font-medium text-emerald-700 dark:text-emerald-300">
          {feedbackBanner}
        </div>
      )}

      {errorBanner && (
        <div className="rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-3 text-xs font-medium text-destructive">
          {errorBanner}
        </div>
      )}

      {/* ===================================================================
          1. VISÃO GERAL & INSTÂNCIAS (TODOS OS CANAIS EM 2 COLUNAS)
         =================================================================== */}
      {activeSubTab === "instancias" && (
        <div className="space-y-6">
          {/* Atalhos Rápidos por Plataforma */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <Card
              className="cursor-pointer border-border hover:border-emerald-500/50 transition-colors"
              onClick={() => navigateSubTab("whatsapp")}
            >
              <CardContent className="p-4 flex items-center justify-between gap-3">
                <div className="flex items-center gap-3 min-w-0">
                  <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/20">
                    <IconBrandWhatsapp className="h-5 w-5" />
                  </div>
                  <div className="min-w-0">
                    <p className="text-sm font-semibold text-foreground truncate">
                      WhatsApp
                    </p>
                    <p className="text-xs text-muted-foreground truncate">
                      {totalWaCount} conexão(ões) • QR & Cloud
                    </p>
                  </div>
                </div>
                <Button variant="outline" size="sm" className="text-xs shrink-0">
                  Configurar
                </Button>
              </CardContent>
            </Card>

            <Card
              className="cursor-pointer border-border hover:border-pink-500/50 transition-colors"
              onClick={() => navigateSubTab("instagram")}
            >
              <CardContent className="p-4 flex items-center justify-between gap-3">
                <div className="flex items-center gap-3 min-w-0">
                  <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-pink-500/10 text-pink-600 dark:text-pink-400 border border-pink-500/20">
                    <IconBrandInstagram className="h-5 w-5" />
                  </div>
                  <div className="min-w-0">
                    <p className="text-sm font-semibold text-foreground truncate">
                      Instagram
                    </p>
                    <p className="text-xs text-muted-foreground truncate">
                      {igChannels.length} conta(s) • Direct & Posts
                    </p>
                  </div>
                </div>
                <Button variant="outline" size="sm" className="text-xs shrink-0">
                  Configurar
                </Button>
              </CardContent>
            </Card>

            <Card
              className="cursor-pointer border-border hover:border-blue-500/50 transition-colors"
              onClick={() => navigateSubTab("messenger")}
            >
              <CardContent className="p-4 flex items-center justify-between gap-3">
                <div className="flex items-center gap-3 min-w-0">
                  <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-blue-500/10 text-blue-600 dark:text-blue-400 border border-blue-500/20">
                    <IconBrandFacebook className="h-5 w-5" />
                  </div>
                  <div className="min-w-0">
                    <p className="text-sm font-semibold text-foreground truncate">
                      Facebook
                    </p>
                    <p className="text-xs text-muted-foreground truncate">
                      {fbChannels.length} página(s) • Messenger
                    </p>
                  </div>
                </div>
                <Button variant="outline" size="sm" className="text-xs shrink-0">
                  Configurar
                </Button>
              </CardContent>
            </Card>

            <Card
              className="cursor-pointer border-border hover:border-amber-500/50 transition-colors"
              onClick={() => navigateSubTab("gbp")}
            >
              <CardContent className="p-4 flex items-center justify-between gap-3">
                <div className="flex items-center gap-3 min-w-0">
                  <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-amber-500/10 text-amber-600 dark:text-amber-400 border border-amber-500/20">
                    <IconBrandGoogle className="h-5 w-5" />
                  </div>
                  <div className="min-w-0">
                    <p className="text-sm font-semibold text-foreground truncate">
                      Google Meu Negócio
                    </p>
                    <p className="text-xs text-muted-foreground truncate">
                      {gbpChannels.length} ficha(s) • Avaliações ⭐
                    </p>
                  </div>
                </div>
                <Button variant="outline" size="sm" className="text-xs shrink-0">
                  Configurar
                </Button>
              </CardContent>
            </Card>
          </div>

          {/* Barra de Título das Conexões Ativas + Botões de Adição Rápida */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-1">
            <div>
              <h2 className="text-lg font-bold tracking-tight text-foreground">
                Canais Conectados ({totalConnectedCount} ativo
                {totalConnectedCount === 1 ? "" : "s"})
              </h2>
              <p className="text-xs text-muted-foreground">
                Visualize e opere todas as conexões de WhatsApp, Instagram, Facebook Messenger e Google Meu Negócio em um só lugar.
              </p>
            </div>
            <div className="flex items-center gap-2 flex-wrap">
              <Button
                size="sm"
                variant="outline"
                className="text-xs gap-1.5"
                onClick={() => setShowNewQrForm(!showNewQrForm)}
              >
                <IconQrcode className="h-3.5 w-3.5" />
                <span>Nova Instância WhatsApp QR</span>
              </Button>
              <Button
                size="sm"
                 variant="outline"
                className="text-xs gap-1.5"
                onClick={() => navigateSubTab("instagram")}
              >
                <IconBrandMeta className="h-3.5 w-3.5" />
                <span>Conectar Meta / Google</span>
              </Button>
            </div>
          </div>

          {showNewQrForm && (
            <Card className="border-emerald-500/30 bg-card shadow-sm">
              <CardHeader className="pb-3">
                <CardTitle className="text-sm font-semibold">
                  Adicionar Nova Instância WhatsApp (QR Code)
                </CardTitle>
                <CardDescription className="text-xs">
                  Crie uma sessão no Gateway Whatsmeow (Go) para parear seu número comercial via QR Code.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <form
                  onSubmit={handleCreateQrInstance}
                  className="grid grid-cols-1 sm:grid-cols-3 gap-3"
                >
                  <ClearableInput
                    placeholder="Nome da instância (ex: Comercial)"
                    value={newQrName}
                    onChange={(e) => setNewQrName(e.target.value)}
                    onClear={() => setNewQrName("")}
                  />
                  <ClearableInput
                    placeholder="Telefone opcional (ex: 5511999998888)"
                    value={newQrPhone}
                    onChange={(e) => setNewQrPhone(e.target.value)}
                    onClear={() => setNewQrPhone("")}
                  />
                  <div className="flex items-center justify-end gap-2">
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => setShowNewQrForm(false)}
                    >
                      Cancelar
                    </Button>
                    <Button
                      type="submit"
                      size="sm"
                      disabled={creatingQr || !newQrName.trim()}
                    >
                      <IconPlus className="mr-1.5 h-4 w-4" />
                      {creatingQr ? "Criando..." : "Criar Instância"}
                    </Button>
                  </div>
                </form>
              </CardContent>
            </Card>
          )}

          {/* Grid unificado de 2 colunas com TODAS as conexões (WhatsApp QR + Cloud + IG + Messenger + GBP) */}
          {instances.length === 0 && channels.length === 0 && !loading ? (
            <Card className="border-dashed border-border bg-muted/10 p-10 text-center">
              <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-primary/10 text-primary mb-3">
                <IconPlugConnected className="h-6 w-6" />
              </div>
              <h3 className="text-base font-semibold text-foreground">
                Nenhum canal conectado neste workspace
              </h3>
              <p className="text-xs text-muted-foreground mt-1 max-w-md mx-auto">
                Escolha uma das plataformas acima para conectar seu WhatsApp (QR Code ou Cloud API), Instagram Direct, Facebook Messenger ou Google Meu Negócio.
              </p>
            </Card>
          ) : (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
              {/* Cards de Instâncias WhatsApp Gateway (QR Code) */}
              {instances.map((inst) => {
                const isConnected = inst.status === "connected";
                const isQrReady = inst.status === "qr_ready";
                return (
                  <Card
                    key={`wa-${inst.id}`}
                    className="border-border bg-card shadow-sm hover:shadow-md transition-shadow flex flex-col justify-between"
                  >
                    <CardHeader className="pb-3">
                      <div className="flex items-start justify-between gap-3">
                        <div className="flex items-center gap-3 min-w-0">
                          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border bg-emerald-500/10 border-emerald-500/20 text-emerald-600 dark:text-emerald-400">
                            <IconBrandWhatsapp className="h-5 w-5" />
                          </div>
                          <div className="min-w-0">
                            <CardTitle className="text-base font-semibold text-foreground truncate">
                              {inst.name}
                            </CardTitle>
                            <p className="text-xs text-muted-foreground truncate">
                              WhatsApp Gateway • QR Code (Whatsmeow)
                            </p>
                          </div>
                        </div>
                        <div className="shrink-0">
                          <span
                            className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium border ${
                              isConnected
                                ? "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/20"
                                : isQrReady
                                  ? "bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/20"
                                  : "bg-muted text-muted-foreground border-border"
                            }`}
                          >
                            <span
                              className={`h-2 w-2 rounded-full ${
                                isConnected
                                  ? "bg-emerald-500"
                                  : isQrReady
                                    ? "bg-amber-500 animate-pulse"
                                    : "bg-muted-foreground/50"
                              }`}
                            />
                            {isConnected
                              ? `Conectado ${inst.phone_number ? `(+${inst.phone_number})` : ""}`
                              : isQrReady
                                ? "Aguardando QR"
                                : "Desconectado"}
                          </span>
                        </div>
                      </div>
                    </CardHeader>

                    <CardContent className="space-y-4 pt-0">
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 bg-muted/40 p-3 rounded-lg text-xs border border-border/50">
                        <div className="space-y-0.5 min-w-0">
                          <span className="text-[11px] text-muted-foreground block">
                            Telefone Conectado
                          </span>
                          <span className="font-semibold text-foreground font-mono truncate block">
                            {inst.phone_number
                              ? `+${inst.phone_number}`
                              : "Aguardando pareamento"}
                          </span>
                        </div>
                        <div className="space-y-0.5 sm:text-right">
                          <span className="text-[11px] text-muted-foreground block">
                            Criado em
                          </span>
                          <span className="font-medium text-foreground">
                            {new Date(inst.created_at).toLocaleDateString("pt-BR")}
                          </span>
                        </div>
                      </div>

                      <div className="flex items-center justify-between gap-2 pt-3 border-t border-border/60">
                        {isConnected ? (
                          <>
                            <div className="flex items-center gap-2 flex-wrap">
                              <Button
                                size="sm"
                                className="text-xs gap-1.5"
                                onClick={() => handleOpenChat(inst.id)}
                              >
                                <IconMessageDots className="h-3.5 w-3.5 shrink-0" />
                                <span>Caixa de Entrada</span>
                              </Button>
                              <Button
                                variant="outline"
                                size="sm"
                                disabled={syncingWaId === inst.id}
                                onClick={() => handleSyncWaInstance(inst.id)}
                                className="text-xs gap-1.5"
                              >
                                <IconRefresh
                                  className={`h-3.5 w-3.5 shrink-0 ${
                                    syncingWaId === inst.id ? "animate-spin" : ""
                                  }`}
                                />
                                <span>
                                  {syncingWaId === inst.id
                                    ? "Sincronizando..."
                                    : "Sincronizar"}
                                </span>
                              </Button>
                            </div>
                            <div className="flex items-center gap-1.5 shrink-0">
                              <Button
                                variant="outline"
                                size="sm"
                                onClick={() => handleDisconnectWaInstance(inst.id)}
                                className="text-xs gap-1.5 text-amber-600 hover:text-amber-700"
                              >
                                <IconUnlink className="h-3.5 w-3.5 shrink-0" />
                                <span>Desconectar</span>
                              </Button>
                              <Button
                                variant="ghost"
                                size="sm"
                                onClick={() => handleDeleteWaInstance(inst.id)}
                                className="text-muted-foreground hover:text-destructive hover:bg-destructive/10 px-2.5"
                                title="Excluir instância"
                              >
                                <IconTrash className="h-4 w-4" />
                              </Button>
                            </div>
                          </>
                        ) : (
                          <>
                            <Button
                              size="sm"
                              variant="outline"
                              className="text-xs gap-1.5"
                              onClick={() => handleOpenConnect(inst)}
                            >
                              <IconQrcode className="h-4 w-4 shrink-0" />
                              <span>Conectar via QR Code</span>
                            </Button>
                            <Button
                              variant="ghost"
                              size="sm"
                              onClick={() => handleDeleteWaInstance(inst.id)}
                              className="text-muted-foreground hover:text-destructive hover:bg-destructive/10 px-2.5"
                              title="Excluir instância"
                            >
                              <IconTrash className="h-4 w-4" />
                            </Button>
                          </>
                        )}
                      </div>
                    </CardContent>
                  </Card>
                );
              })}

              {/* Cards de Conexões Oficiais (WhatsApp Cloud, Instagram, Facebook Messenger, Google Meu Negócio) */}
              {channels.map((ch) => renderChannelCard(ch))}
            </div>
          )}
        </div>
      )}

      {/* ===================================================================
          2. WHATSAPP (GATEWAY QR CODE + WHATSAPP CLOUD API OFICIAL)
         =================================================================== */}
      {activeSubTab === "whatsapp" && (
        <div className="space-y-8">
          <WhatsAppInstancesTab
            instances={instances}
            workspaceId={activeWorkspace.id}
            loading={loading}
            onRefresh={fetchInstances}
            onConnect={handleOpenConnect}
            onOpenChat={handleOpenChat}
          />

          <div className="space-y-4 pt-4 border-t border-border">
            <div>
              <h3 className="text-base font-bold text-foreground">
                WhatsApp Cloud API Oficial (Meta Graph API)
              </h3>
              <p className="text-xs text-muted-foreground">
                Conecte números oficiais da Meta (WABA) para disparo de modelos HSM e operação sem aparelho conectado.
              </p>
            </div>

            <Card>
              <CardHeader className="pb-3">
                <CardTitle className="text-sm">
                  Adicionar Número WhatsApp Cloud API (WABA)
                </CardTitle>
                <CardDescription className="text-xs">
                  Informe o Phone Number ID, o WABA ID e o System User Access Token permanente gerado no Meta Business Suite.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <form
                  onSubmit={handleSaveWaba}
                  className="grid grid-cols-1 gap-3 md:grid-cols-5"
                >
                  <ClearableInput
                    placeholder="Nome da conexão (ex: WABA Oficial)"
                    value={wabaName}
                    onChange={(e) => setWabaName(e.target.value)}
                    onClear={() => setWabaName("")}
                  />
                  <ClearableInput
                    placeholder="Phone Number ID *"
                    value={wabaPhoneId}
                    onChange={(e) => setWabaPhoneId(e.target.value)}
                    onClear={() => setWabaPhoneId("")}
                  />
                  <ClearableInput
                    placeholder="WABA Account ID"
                    value={wabaAccountId}
                    onChange={(e) => setWabaAccountId(e.target.value)}
                    onClear={() => setWabaAccountId("")}
                  />
                  <ClearableInput
                    placeholder="System User Access Token *"
                    value={wabaToken}
                    onChange={(e) => setWabaToken(e.target.value)}
                    onClear={() => setWabaToken("")}
                  />
                  <Button type="submit" size="sm" disabled={savingWaba}>
                    <IconPlus className="mr-1.5 h-4 w-4" />
                    {savingWaba ? "Salvando..." : "Conectar Cloud API"}
                  </Button>
                </form>
              </CardContent>
            </Card>

            {wabaChannels.length > 0 && (
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
                {wabaChannels.map((ch) => renderChannelCard(ch))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* ===================================================================
          3. INSTAGRAM (DESCOBERTA AUTOMÁTICA META + MANUAL + WEBHOOK)
         =================================================================== */}
      {activeSubTab === "instagram" && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            {/* Card 1: Descoberta Automática via Meta Graph API */}
            <Card className="border-pink-500/30">
              <CardHeader className="pb-3">
                <div className="flex items-center gap-2.5">
                  <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-pink-500/10 text-pink-600 dark:text-pink-400 border border-pink-500/20">
                    <IconSparkles className="h-5 w-5" />
                  </div>
                  <div>
                    <CardTitle className="text-sm">
                      Descoberta Automática via Meta Graph API
                    </CardTitle>
                    <CardDescription className="text-xs">
                      Cole seu User Access Token da Meta para localizar e vincular automaticamente todas as contas Instagram Profissional.
                    </CardDescription>
                  </div>
                </div>
              </CardHeader>
              <CardContent className="space-y-3">
                <ClearableInput
                  placeholder="Cole o User Access Token (EAA...)"
                  value={metaDiscoverToken}
                  onChange={(e) => setMetaDiscoverToken(e.target.value)}
                  onClear={() => setMetaDiscoverToken("")}
                />
                <div className="flex items-center justify-between gap-2 pt-1">
                  <span className="text-[11px] text-muted-foreground">
                    Permissões: <code>pages_show_list</code>, <code>instagram_basic</code>, <code>instagram_manage_messages</code>
                  </span>
                  <Button
                    size="sm"
                    disabled={discoveringMeta || !metaDiscoverToken.trim()}
                    onClick={() => handleMetaDiscover(["instagram"])}
                  >
                    <IconSparkles className="mr-1.5 h-4 w-4" />
                    {discoveringMeta ? "Descobrindo..." : "Descobrir Instagram"}
                  </Button>
                </div>
              </CardContent>
            </Card>

            {/* Card 2: Configuração de Webhook Meta */}
            <Card>
              <CardHeader className="pb-3">
                <CardTitle className="text-sm">
                  Webhook de Recebimento em Tempo Real (Meta for Developers)
                </CardTitle>
                <CardDescription className="text-xs">
                  Configure a URL de Callback abaixo no painel da Meta em Instagram → Webhooks (eventos <code>messages</code> e <code>comments</code>).
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3">
                <div className="flex items-center justify-between gap-2 rounded-lg border border-border bg-muted/40 px-3 py-2 text-xs font-mono">
                  <span className="truncate">
                    {`${window.location.origin}/api/v1/webhooks/meta`}
                  </span>
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    className="h-7 px-2 text-xs shrink-0"
                    onClick={handleCopyWebhookUrl}
                  >
                    {copiedWebhook ? (
                      <>
                        <IconCheck className="mr-1 h-3.5 w-3.5 text-emerald-500" />
                        Copiado
                      </>
                    ) : (
                      <>
                        <IconCopy className="mr-1 h-3.5 w-3.5" />
                        Copiar URL
                      </>
                    )}
                  </Button>
                </div>
                <p className="text-[11px] text-muted-foreground">
                  Cada conta conectada gera automaticamente seu próprio <code>webhook_verify_token</code> exibido nos detalhes da conexão.
                </p>
              </CardContent>
            </Card>
          </div>

          {/* Card de Conexão Manual do Instagram */}
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-sm">
                Conectar Conta do Instagram Manualmente
              </CardTitle>
              <CardDescription className="text-xs">
                Caso prefira informar diretamente o ID da conta Instagram Business e o Token de Acesso da Página vinculada.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form
                onSubmit={handleSaveInstagramManual}
                className="grid grid-cols-1 gap-3 md:grid-cols-5"
              >
                <ClearableInput
                  placeholder="@usuario da conta *"
                  value={igName}
                  onChange={(e) => setIgName(e.target.value)}
                  onClear={() => setIgName("")}
                />
                <ClearableInput
                  placeholder="IG Business Account ID *"
                  value={igAccountId}
                  onChange={(e) => setIgAccountId(e.target.value)}
                  onClear={() => setIgAccountId("")}
                />
                <ClearableInput
                  placeholder="Facebook Page ID vinculada"
                  value={igPageId}
                  onChange={(e) => setIgPageId(e.target.value)}
                  onClear={() => setIgPageId("")}
                />
                <ClearableInput
                  placeholder="Access Token Permanente *"
                  value={igToken}
                  onChange={(e) => setIgToken(e.target.value)}
                  onClear={() => setIgToken("")}
                />
                <Button type="submit" size="sm" disabled={savingIg}>
                  <IconPlus className="mr-1.5 h-4 w-4" />
                  {savingIg ? "Salvando..." : "Conectar Instagram"}
                </Button>
              </form>
            </CardContent>
          </Card>

          {/* Lista de Contas do Instagram em 2 Colunas */}
          {igChannels.length === 0 ? (
            <Card className="border-dashed border-border bg-muted/10 p-10 text-center">
              <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-pink-500/10 text-pink-600 mb-3">
                <IconBrandInstagram className="h-6 w-6" />
              </div>
              <h3 className="text-base font-semibold text-foreground">
                Nenhuma conta do Instagram conectada
              </h3>
              <p className="text-xs text-muted-foreground mt-1 max-w-md mx-auto">
                Use a Descoberta Automática com seu token da Meta ou preencha os dados manualmente acima para receber Directs e comentários.
              </p>
            </Card>
          ) : (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
              {igChannels.map((ch) => renderChannelCard(ch))}
            </div>
          )}
        </div>
      )}

      {/* ===================================================================
          4. FACEBOOK MESSENGER (DESCOBERTA AUTOMÁTICA + MANUAL + WEBHOOK)
         =================================================================== */}
      {activeSubTab === "messenger" && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            {/* Card 1: Descoberta Automática de Páginas */}
            <Card className="border-blue-500/30">
              <CardHeader className="pb-3">
                <div className="flex items-center gap-2.5">
                  <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-blue-500/10 text-blue-600 dark:text-blue-400 border border-blue-500/20">
                    <IconBrandFacebook className="h-5 w-5" />
                  </div>
                  <div>
                    <CardTitle className="text-sm">
                      Descoberta Automática de Páginas do Facebook
                    </CardTitle>
                    <CardDescription className="text-xs">
                      Cole seu User Access Token da Meta para importar todas as Páginas do Facebook e tokens de Messenger automaticamente.
                    </CardDescription>
                  </div>
                </div>
              </CardHeader>
              <CardContent className="space-y-3">
                <ClearableInput
                  placeholder="Cole o User Access Token (EAA...)"
                  value={metaDiscoverToken}
                  onChange={(e) => setMetaDiscoverToken(e.target.value)}
                  onClear={() => setMetaDiscoverToken("")}
                />
                <div className="flex items-center justify-between gap-2 pt-1">
                  <span className="text-[11px] text-muted-foreground">
                    Permissões: <code>pages_show_list</code>, <code>pages_messaging</code>, <code>pages_read_engagement</code>
                  </span>
                  <Button
                    size="sm"
                    disabled={discoveringMeta || !metaDiscoverToken.trim()}
                    onClick={() => handleMetaDiscover(["messenger"])}
                  >
                    <IconSparkles className="mr-1.5 h-4 w-4" />
                    {discoveringMeta ? "Descobrindo..." : "Descobrir Páginas"}
                  </Button>
                </div>
              </CardContent>
            </Card>

            {/* Card 2: Webhook Messenger */}
            <Card>
              <CardHeader className="pb-3">
                <CardTitle className="text-sm">
                  Webhook do Facebook Messenger & Comentários
                </CardTitle>
                <CardDescription className="text-xs">
                  Assine os eventos <code>messages</code>, <code>messaging_postbacks</code> e <code>feed</code> no painel Meta for Developers.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3">
                <div className="flex items-center justify-between gap-2 rounded-lg border border-border bg-muted/40 px-3 py-2 text-xs font-mono">
                  <span className="truncate">
                    {`${window.location.origin}/api/v1/webhooks/meta`}
                  </span>
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    className="h-7 px-2 text-xs shrink-0"
                    onClick={handleCopyWebhookUrl}
                  >
                    {copiedWebhook ? (
                      <>
                        <IconCheck className="mr-1 h-3.5 w-3.5 text-emerald-500" />
                        Copiado
                      </>
                    ) : (
                      <>
                        <IconCopy className="mr-1 h-3.5 w-3.5" />
                        Copiar URL
                      </>
                    )}
                  </Button>
                </div>
                <p className="text-[11px] text-muted-foreground">
                  As mensagens do Messenger caem diretamente na Caixa de Entrada e os comentários das publicações em Social & Avaliações.
                </p>
              </CardContent>
            </Card>
          </div>

          {/* Card de Conexão Manual de Página do Facebook */}
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-sm">
                Conectar Página do Facebook Manualmente
              </CardTitle>
              <CardDescription className="text-xs">
                Registre diretamente o Page ID e o Page Access Token permanente da Página do Facebook.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form
                onSubmit={handleSaveMessengerManual}
                className="grid grid-cols-1 gap-3 md:grid-cols-4"
              >
                <ClearableInput
                  placeholder="Nome da Página *"
                  value={fbPageName}
                  onChange={(e) => setFbPageName(e.target.value)}
                  onClear={() => setFbPageName("")}
                />
                <ClearableInput
                  placeholder="Facebook Page ID *"
                  value={fbPageId}
                  onChange={(e) => setFbPageId(e.target.value)}
                  onClear={() => setFbPageId("")}
                />
                <ClearableInput
                  placeholder="Page Access Token Permanente *"
                  value={fbPageToken}
                  onChange={(e) => setFbPageToken(e.target.value)}
                  onClear={() => setFbPageToken("")}
                />
                <Button type="submit" size="sm" disabled={savingFb}>
                  <IconPlus className="mr-1.5 h-4 w-4" />
                  {savingFb ? "Salvando..." : "Conectar Página"}
                </Button>
              </form>
            </CardContent>
          </Card>

          {/* Lista de Páginas do Facebook em 2 Colunas */}
          {fbChannels.length === 0 ? (
            <Card className="border-dashed border-border bg-muted/10 p-10 text-center">
              <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-blue-500/10 text-blue-600 mb-3">
                <IconBrandFacebook className="h-6 w-6" />
              </div>
              <h3 className="text-base font-semibold text-foreground">
                Nenhuma Página do Facebook conectada
              </h3>
              <p className="text-xs text-muted-foreground mt-1 max-w-md mx-auto">
                Use a Descoberta Automática acima ou insira o Page ID manualmente para centralizar o Messenger e os comentários.
              </p>
            </Card>
          ) : (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
              {fbChannels.map((ch) => renderChannelCard(ch))}
            </div>
          )}
        </div>
      )}

      {/* ===================================================================
          5. GOOGLE MEU NEGÓCIO (GOOGLE BUSINESS PROFILE OAUTH2)
         =================================================================== */}
      {activeSubTab === "gbp" && (
        <div className="space-y-6">
          <Card className="border-amber-500/30">
            <CardHeader className="pb-3">
              <div className="flex items-center gap-2.5">
                <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-amber-500/10 text-amber-600 dark:text-amber-400 border border-amber-500/20">
                  <IconBrandGoogle className="h-5 w-5" />
                </div>
                <div>
                  <CardTitle className="text-sm">
                    Conectar Ficha do Google Meu Negócio (Business Profile API)
                  </CardTitle>
                  <CardDescription className="text-xs">
                    Configure as credenciais OAuth2 da sua conta Google Business Profile para sincronizar e responder avaliações (⭐ 1 a 5 estrelas) com apoio de IA.
                  </CardDescription>
                </div>
              </div>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleSaveGbp} className="space-y-3">
                <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                  <ClearableInput
                    placeholder="Nome da Ficha / Unidade (ex: Matriz SP) *"
                    value={gbpLocationName}
                    onChange={(e) => setGbpLocationName(e.target.value)}
                    onClear={() => setGbpLocationName("")}
                  />
                  <ClearableInput
                    placeholder="Location ID (ex: locations/123456789) *"
                    value={gbpLocationId}
                    onChange={(e) => setGbpLocationId(e.target.value)}
                    onClear={() => setGbpLocationId("")}
                  />
                  <ClearableInput
                    placeholder="E-mail da Conta Google gestora"
                    value={gbpEmail}
                    onChange={(e) => setGbpEmail(e.target.value)}
                    onClear={() => setGbpEmail("")}
                  />
                </div>
                <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
                  <ClearableInput
                    placeholder="Google OAuth2 Client ID"
                    value={gbpClientId}
                    onChange={(e) => setGbpClientId(e.target.value)}
                    onClear={() => setGbpClientId("")}
                  />
                  <ClearableInput
                    placeholder="Google OAuth2 Client Secret"
                    value={gbpClientSecret}
                    onChange={(e) => setGbpClientSecret(e.target.value)}
                    onClear={() => setGbpClientSecret("")}
                  />
                  <ClearableInput
                    placeholder="Google OAuth2 Refresh Token *"
                    value={gbpRefreshToken}
                    onChange={(e) => setGbpRefreshToken(e.target.value)}
                    onClear={() => setGbpRefreshToken("")}
                  />
                  <Button type="submit" size="sm" disabled={savingGbp}>
                    <IconPlus className="mr-1.5 h-4 w-4" />
                    {savingGbp ? "Conectando..." : "Conectar Ficha Google"}
                  </Button>
                </div>
              </form>
            </CardContent>
          </Card>

          {gbpChannels.length === 0 ? (
            <Card className="border-dashed border-border bg-muted/10 p-10 text-center">
              <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-amber-500/10 text-amber-600 mb-3">
                <IconBrandGoogle className="h-6 w-6" />
              </div>
              <h3 className="text-base font-semibold text-foreground">
                Nenhuma ficha do Google Meu Negócio conectada
              </h3>
              <p className="text-xs text-muted-foreground mt-1 max-w-md mx-auto">
                Cadastre sua ficha acima para sincronizar avaliações do Google Maps e respondê-las diretamente pelo módulo Social & Avaliações.
              </p>
            </Card>
          ) : (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
              {gbpChannels.map((ch) => renderChannelCard(ch))}
            </div>
          )}
        </div>
      )}

      {/* ===================================================================
          6. MODELOS HSM (JANELA DE 24H)
         =================================================================== */}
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

          <div className="flex justify-end">
            <ColumnSelector />
          </div>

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
