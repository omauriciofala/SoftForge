import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  IconBrandFacebook,
  IconBrandGoogle,
  IconBrandInstagram,
  IconBrandWhatsapp,
  IconCheck,
  IconCopy,
  IconExternalLink,
  IconMessageDots,
  IconPlugConnected,
  IconRefresh,
  IconSparkles,
  IconStar,
  IconTemplate,
  IconTrash,
  IconWebhook,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import {
  ActionMenu,
  ActionMenuItem,
  ActionMenuSeparator,
} from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import {
  ChatMediaLightbox,
  type GalleryMediaItem,
} from "@/components/ui/chat-gallery-modal";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { ListingFilters } from "@/components/ui/listing-filters";
import { ListingHeader } from "@/components/ui/listing-header";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { useRouter } from "@/core/router";
import { parseAppRouteSegments } from "@/features/registry";
import { useExclusiveMediaPlayback } from "@/features/conversa_inbox/components/exclusiveMediaPlayback";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import {
  type ApiHubModalTab,
  WhatsAppApiHubModal,
} from "./components/WhatsAppApiHubModal";
import { WhatsAppInstanceSettingsModal } from "./components/WhatsAppInstanceSettingsModal";
import {
  WhatsAppCreateInstanceModal,
  WhatsAppInstanceRow,
  WhatsAppInstancesTab,
  renderConnectionStatusDot,
} from "./components/WhatsAppInstancesTab";
import { WhatsAppQRModal } from "./components/WhatsAppQRModal";
import type { WhatsAppInstance } from "./types";

export { FEATURE_META } from "./meta";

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
  channel_type: "whatsapp_cloud" | "instagram" | "messenger" | "gbp" | string;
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
  useExclusiveMediaPlayback();

  const rawSub = parseAppRouteSegments(segments).subSegment;
  const activeSubTab: CanaisSubTab =
    rawSub === "whatsapp" ||
    rawSub === "instagram" ||
    rawSub === "messenger" ||
    rawSub === "gbp" ||
    rawSub === "templates"
      ? rawSub
      : rawSub === "cloud-meta"
        ? "instagram"
        : "instancias";

  const workspaceId = activeWorkspace?.id;

  const [instances, setInstances] = useState<WhatsAppInstance[]>([]);
  const [channels, setChannels] = useState<ConversaChannelItem[]>([]);
  const [templates, setTemplates] = useState<ConversaTemplateItem[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [overviewFilter, setOverviewFilter] = useState<string>("all");

  const [connectingInstance, setConnectingInstance] = useState<WhatsAppInstance | null>(null);
  const [settingsInstance, setSettingsInstance] = useState<WhatsAppInstance | null>(null);
  const [avatarLightboxItems, setAvatarLightboxItems] = useState<GalleryMediaItem[]>([]);
  const [avatarLightboxIndex, setAvatarLightboxIndex] = useState<number | null>(null);
  const [apiHubInstanceId, setApiHubInstanceId] = useState<string | null>(null);
  const [apiHubInitialTab, setApiHubInitialTab] = useState<ApiHubModalTab>("credentials");

  const [feedbackBanner, setFeedbackBanner] = useState<string | null>(null);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [syncingChannelId, setSyncingChannelId] = useState<string | null>(null);
  const [syncingWaId, setSyncingWaId] = useState<string | null>(null);
  const [updatingObjKey, setUpdatingObjKey] = useState<string | null>(null);
  const [copiedWebhook, setCopiedWebhook] = useState(false);
  const copyTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Modals per section (zero fixed forms on page!)
  const [isWaQrModalOpen, setIsWaQrModalOpen] = useState(false);
  const [isWabaModalOpen, setIsWabaModalOpen] = useState(false);
  const [isIgModalOpen, setIsIgModalOpen] = useState(false);
  const [igModalMode, setIgModalMode] = useState<"discover" | "manual" | "webhook">("discover");
  const [isFbModalOpen, setIsFbModalOpen] = useState(false);
  const [fbModalMode, setFbModalMode] = useState<"discover" | "manual" | "webhook">("discover");
  const [isGbpModalOpen, setIsGbpModalOpen] = useState(false);
  const [isTplModalOpen, setIsTplModalOpen] = useState(false);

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
  const [tplName, setTplName] = useState("");
  const [tplCategory, setTplCategory] = useState("UTILITY");
  const [tplBody, setTplBody] = useState("");
  const [savingTpl, setSavingTpl] = useState(false);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current) {
        clearTimeout(copyTimerRef.current);
      }
    };
  }, []);

  useEffect(() => {
    setSearchQuery("");
    setFeedbackBanner(null);
    setErrorBanner(null);
  }, [activeSubTab]);

  const fetchInstances = useCallback(async () => {
    if (!workspaceId) return;
    setLoading(true);
    try {
      const res = await AXIOS_INSTANCE.get<WhatsAppInstance[]>(
        `/api/v1/workspaces/${workspaceId}/whatsapp/instances`
      );
      setInstances(res.data);
    } catch (err) {
      console.error("Erro ao carregar instâncias do WhatsApp:", err);
    } finally {
      setLoading(false);
    }
  }, [workspaceId]);

  const fetchCloudChannelsAndTemplates = useCallback(async () => {
    if (!workspaceId) return;
    try {
      const [chRes, tplRes] = await Promise.all([
        AXIOS_INSTANCE.get<ConversaChannelItem[]>(
          `/api/v1/workspaces/${workspaceId}/conversa/channels`
        ),
        AXIOS_INSTANCE.get<ConversaTemplateItem[]>(
          `/api/v1/workspaces/${workspaceId}/conversa/templates`
        ),
      ]);
      setChannels(chRes.data);
      setTemplates(tplRes.data);
    } catch (err) {
      console.error("Erro ao carregar canais Omnichannel e templates HSM:", err);
    }
  }, [workspaceId]);

  const refreshAll = useCallback(() => {
    fetchInstances();
    fetchCloudChannelsAndTemplates();
  }, [fetchInstances, fetchCloudChannelsAndTemplates]);

  useEffect(() => {
    refreshAll();
  }, [refreshAll]);

  const activeApiHubInstance = useMemo(
    () => instances.find((i) => i.id === apiHubInstanceId) || null,
    [instances, apiHubInstanceId]
  );

  const isAnyCustomModalOpen =
    isWabaModalOpen || isIgModalOpen || isFbModalOpen || isGbpModalOpen || isTplModalOpen;

  const handleOpenChat = (_instanceId?: string) => {
    navigate("/crm/inbox");
  };

  const handleOpenSocial = () => {
    navigate("/crm/social");
  };

  const handleOpenApiHub = (inst: WhatsAppInstance, tab: ApiHubModalTab = "credentials") => {
    setApiHubInitialTab(tab);
    setApiHubInstanceId(inst.id);
  };

  const handlePreviewAvatar = useCallback(
    (inst: WhatsAppInstance, src: string, _fallbackSrc?: string | null) => {
      setAvatarLightboxItems([
        {
          index: 0,
          messageId: `wa-overview-avatar-${inst.id}`,
          kind: "image",
          url: src,
          fileName: `avatar-${inst.phone_number || inst.name}.jpg`,
          caption: inst.name,
          senderName: inst.phone_number ? `+${inst.phone_number}` : "WhatsApp QR",
          createdAt: inst.updated_at || inst.created_at || new Date().toISOString(),
        },
      ]);
      setAvatarLightboxIndex(0);
    },
    []
  );

  const handleCopyWebhookUrl = () => {
    const url = `${window.location.origin}/api/v1/webhooks/meta`;
    navigator.clipboard.writeText(url).catch(() => {});
    setCopiedWebhook(true);
    if (copyTimerRef.current) {
      clearTimeout(copyTimerRef.current);
    }
    copyTimerRef.current = setTimeout(() => setCopiedWebhook(false), 2000);
  };

  const handleToggleWaObjective = async (
    instanceId: string,
    field: "enable_conversa" | "enable_external_api" | "enable_agentic",
    value: boolean
  ) => {
    if (!workspaceId) return;
    const key = `${instanceId}:${field}`;
    setUpdatingObjKey(key);
    try {
      await AXIOS_INSTANCE.patch(
        `/api/v1/workspaces/${workspaceId}/whatsapp/instances/${instanceId}`,
        { [field]: value }
      );
      await fetchInstances();
    } catch (err: any) {
      setErrorBanner(
        err?.response?.data?.message || "Não foi possível atualizar o objetivo da instância."
      );
    } finally {
      setUpdatingObjKey(null);
    }
  };

  const handleSyncWaInstance = async (instanceId: string) => {
    if (!workspaceId) return;
    setSyncingWaId(instanceId);
    setFeedbackBanner(null);
    setErrorBanner(null);
    try {
      const res = await AXIOS_INSTANCE.post<{
        backfilled_messages: number;
        gateway_groups: number;
        gateway_contacts: number;
        history_requests_sent?: number;
      }>(`/api/v1/workspaces/${workspaceId}/whatsapp/instances/${instanceId}/sync`);
      const {
        backfilled_messages,
        gateway_groups,
        gateway_contacts,
        history_requests_sent = 0,
      } = res.data;
      const historyNote =
        history_requests_sent > 0
          ? ` e ${history_requests_sent} lote(s) de histórico solicitados`
          : "";
      setFeedbackBanner(
        `WhatsApp sincronizado: ${gateway_contacts} contato(s), ${gateway_groups} grupo(s), ${backfilled_messages} mensagem(ns)${historyNote}.`
      );
      await fetchInstances();
    } catch (err: any) {
      setErrorBanner(
        err?.response?.data?.message ||
          "Falha ao sincronizar conversas e grupos da instância WhatsApp."
      );
    } finally {
      setSyncingWaId(null);
    }
  };

  const handleDisconnectWaInstance = async (instanceId: string) => {
    if (!workspaceId) return;
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${workspaceId}/whatsapp/instances/${instanceId}/disconnect`
      );
      await fetchInstances();
    } catch (err) {
      console.error("Erro ao desconectar instância WhatsApp:", err);
    }
  };

  const handleDeleteWaInstance = async (instanceId: string) => {
    if (!workspaceId) return;
    if (!window.confirm("Tem certeza que deseja remover esta instância do WhatsApp?")) return;
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${workspaceId}/whatsapp/instances/${instanceId}`
      );
      await fetchInstances();
    } catch (err) {
      console.error("Erro ao excluir instância WhatsApp:", err);
    }
  };

  const handleMetaDiscover = async (targetTypes: ("instagram" | "messenger")[]) => {
    if (!workspaceId || !metaDiscoverToken.trim()) return;
    setDiscoveringMeta(true);
    setFeedbackBanner(null);
    setErrorBanner(null);
    try {
      const res = await AXIOS_INSTANCE.post<{
        discovered_pages: number;
        connected_count: number;
      }>(`/api/v1/workspaces/${workspaceId}/conversa/channels/meta-discover`, {
        user_access_token: metaDiscoverToken.trim(),
        channel_types: targetTypes,
      });
      setMetaDiscoverToken("");
      setIsIgModalOpen(false);
      setIsFbModalOpen(false);
      setFeedbackBanner(
        `Descoberta concluída na Meta Graph API: ${res.data.connected_count} conexão(ões) configurada(s) em ${res.data.discovered_pages} página(s).`
      );
      await fetchCloudChannelsAndTemplates();
    } catch (err: any) {
      setErrorBanner(
        err?.response?.data?.message ||
          "Falha ao consultar a Meta Graph API. Verifique as permissões do User Access Token."
      );
    } finally {
      setDiscoveringMeta(false);
    }
  };

  const handleSaveWaba = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !wabaName.trim() || !wabaPhoneId.trim()) return;
    setSavingWaba(true);
    setErrorBanner(null);
    try {
      await AXIOS_INSTANCE.post(`/api/v1/workspaces/${workspaceId}/conversa/channels`, {
        name: wabaName.trim(),
        channel_type: "whatsapp_cloud",
        external_account_id: wabaPhoneId.trim(),
        access_token: wabaToken.trim() || undefined,
        config_json: {
          waba_id: wabaAccountId.trim() || undefined,
          platform_label: "WhatsApp Cloud API (Oficial)",
        },
      });
      setWabaName("");
      setWabaPhoneId("");
      setWabaAccountId("");
      setWabaToken("");
      setIsWabaModalOpen(false);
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
    if (!workspaceId || !igName.trim() || !igAccountId.trim()) return;
    setSavingIg(true);
    setErrorBanner(null);
    try {
      const formattedHandle = igName.trim().startsWith("@")
        ? igName.trim()
        : `@${igName.trim()}`;
      await AXIOS_INSTANCE.post(`/api/v1/workspaces/${workspaceId}/conversa/channels`, {
        name: formattedHandle,
        channel_type: "instagram",
        external_account_id: igAccountId.trim(),
        access_token: igToken.trim() || undefined,
        config_json: {
          username: formattedHandle.replace(/^@/, ""),
          page_id: igPageId.trim() || undefined,
          source: "manual",
        },
      });
      setIgName("");
      setIgAccountId("");
      setIgPageId("");
      setIgToken("");
      setIsIgModalOpen(false);
      setFeedbackBanner(`Conta ${formattedHandle} conectada com sucesso.`);
      await fetchCloudChannelsAndTemplates();
    } catch (err: any) {
      setErrorBanner(err?.response?.data?.message || "Erro ao conectar Instagram.");
    } finally {
      setSavingIg(false);
    }
  };

  const handleSaveMessengerManual = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !fbPageName.trim() || !fbPageId.trim()) return;
    setSavingFb(true);
    setErrorBanner(null);
    try {
      await AXIOS_INSTANCE.post(`/api/v1/workspaces/${workspaceId}/conversa/channels`, {
        name: fbPageName.trim(),
        channel_type: "messenger",
        external_account_id: fbPageId.trim(),
        access_token: fbPageToken.trim() || undefined,
        config_json: { page_id: fbPageId.trim(), source: "manual" },
      });
      setFbPageName("");
      setFbPageId("");
      setFbPageToken("");
      setIsFbModalOpen(false);
      setFeedbackBanner(`Página "${fbPageName.trim()}" conectada com sucesso.`);
      await fetchCloudChannelsAndTemplates();
    } catch (err: any) {
      setErrorBanner(err?.response?.data?.message || "Erro ao conectar Facebook Messenger.");
    } finally {
      setSavingFb(false);
    }
  };

  const handleSaveGbp = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !gbpLocationName.trim() || !gbpLocationId.trim()) return;
    setSavingGbp(true);
    setErrorBanner(null);
    try {
      await AXIOS_INSTANCE.post(`/api/v1/workspaces/${workspaceId}/conversa/channels`, {
        name: gbpLocationName.trim(),
        channel_type: "gbp",
        external_account_id: gbpLocationId.trim(),
        access_token: gbpRefreshToken.trim() || undefined,
        config_json: {
          google_email: gbpEmail.trim() || undefined,
          client_id: gbpClientId.trim() || undefined,
          has_client_secret: Boolean(gbpClientSecret.trim()),
        },
      });
      setGbpLocationName("");
      setGbpLocationId("");
      setGbpEmail("");
      setGbpClientId("");
      setGbpClientSecret("");
      setGbpRefreshToken("");
      setIsGbpModalOpen(false);
      setFeedbackBanner(
        `Ficha "${gbpLocationName.trim()}" conectada ao Google Meu Negócio com sucesso.`
      );
      await fetchCloudChannelsAndTemplates();
    } catch (err: any) {
      setErrorBanner(
        err?.response?.data?.message || "Erro ao conectar ficha do Google Meu Negócio."
      );
    } finally {
      setSavingGbp(false);
    }
  };

  const handleSyncChannel = async (channelId: string) => {
    if (!workspaceId) return;
    setSyncingChannelId(channelId);
    setFeedbackBanner(null);
    setErrorBanner(null);
    try {
      const res = await AXIOS_INSTANCE.post<{
        synced_items?: number;
        message?: string;
      }>(`/api/v1/workspaces/${workspaceId}/conversa/channels/${channelId}/sync`);
      setFeedbackBanner(
        res.data?.message ||
          `Sincronização concluída (${res.data?.synced_items ?? 0} item(ns)).`
      );
      await fetchCloudChannelsAndTemplates();
    } catch (err: any) {
      setErrorBanner(
        err?.response?.data?.message || "Falha ao sincronizar canal."
      );
    } finally {
      setSyncingChannelId(null);
    }
  };

  const handleDeleteChannel = async (channelId: string, channelName?: string) => {
    if (!workspaceId) return;
    if (
      channelName &&
      !window.confirm(`Deseja realmente remover a conexão "${channelName}"?`)
    ) {
      return;
    }
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${workspaceId}/conversa/channels/${channelId}`
      );
      await fetchCloudChannelsAndTemplates();
    } catch (err) {
      console.error("Erro ao remover canal:", err);
    }
  };

  const handleCreateTemplate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !tplName.trim() || !tplBody.trim()) return;
    setSavingTpl(true);
    setErrorBanner(null);
    try {
      await AXIOS_INSTANCE.post(`/api/v1/workspaces/${workspaceId}/conversa/templates`, {
        name: tplName.trim().toLowerCase().replace(/[^a-z0-9_]/g, "_"),
        category: tplCategory,
        language: "pt_BR",
        body_text: tplBody.trim(),
        status: "APPROVED",
      });
      setTplName("");
      setTplBody("");
      setIsTplModalOpen(false);
      setFeedbackBanner("Modelo HSM cadastrado com sucesso.");
      await fetchCloudChannelsAndTemplates();
    } catch (err: any) {
      setErrorBanner(err?.response?.data?.message || "Erro ao criar modelo HSM.");
    } finally {
      setSavingTpl(false);
    }
  };

  const handleDeleteTemplate = async (templateId: string) => {
    if (!workspaceId) return;
    if (!window.confirm("Tem certeza que deseja excluir este modelo HSM?")) return;
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${workspaceId}/conversa/templates/${templateId}`
      );
      await fetchCloudChannelsAndTemplates();
    } catch (err) {
      console.error("Erro ao excluir modelo HSM:", err);
    }
  };

  const wabaChannels = useMemo(
    () => channels.filter((c) => c.channel_type === "whatsapp_cloud"),
    [channels]
  );
  const igChannels = useMemo(
    () => channels.filter((c) => c.channel_type === "instagram"),
    [channels]
  );
  const fbChannels = useMemo(
    () => channels.filter((c) => c.channel_type === "messenger"),
    [channels]
  );
  const gbpChannels = useMemo(
    () => channels.filter((c) => c.channel_type === "gbp"),
    [channels]
  );

  const qLower = searchQuery.trim().toLowerCase();

  const overviewInstances = useMemo(() => {
    return instances.filter((i) => {
      if (overviewFilter === "connected" && i.status !== "connected") return false;
      if (!qLower) return true;
      return (
        i.name.toLowerCase().includes(qLower) ||
        (i.phone_number || "").toLowerCase().includes(qLower) ||
        (i.api_key_prefix || "").toLowerCase().includes(qLower)
      );
    });
  }, [instances, overviewFilter, qLower]);

  const overviewChannels = useMemo(() => {
    return channels.filter((c) => {
      const isConn = c.status.toLowerCase() === "connected";
      if (overviewFilter === "connected" && !isConn) return false;
      if (!qLower) return true;
      return (
        c.name.toLowerCase().includes(qLower) ||
        c.external_account_id.toLowerCase().includes(qLower) ||
        c.channel_type.toLowerCase().includes(qLower)
      );
    });
  }, [channels, overviewFilter, qLower]);

  const filteredTemplates = useMemo(() => {
    if (!qLower) return templates;
    return templates.filter(
      (t) =>
        t.name.toLowerCase().includes(qLower) ||
        t.category.toLowerCase().includes(qLower) ||
        t.body_text.toLowerCase().includes(qLower)
    );
  }, [templates, qLower]);

  if (!activeWorkspace) {
    return (
      <div className="p-8 text-center text-muted-foreground text-sm">
        Selecione um workspace para gerenciar os Canais.
      </div>
    );
  }

  const totalAllCount = instances.length + channels.length;
  const totalConnectedCount =
    instances.filter((i) => i.status === "connected").length +
    channels.filter((c) => c.status.toLowerCase() === "connected").length;

  const getChannelLabel = (channelType: string) => {
    switch (channelType) {
      case "whatsapp_cloud":
        return "WhatsApp Cloud API";
      case "instagram":
        return "Instagram Direct";
      case "messenger":
        return "Facebook Messenger";
      case "gbp":
        return "Google Meu Negócio";
      default:
        return channelType;
    }
  };

  const renderModalErrorBanner = () =>
    errorBanner ? (
      <div className="rounded-md border border-destructive/20 bg-destructive/10 p-2 text-xs text-destructive">
        {errorBanner}
      </div>
    ) : null;

  const renderSocialChannelGrid = (
    list: ConversaChannelItem[],
    emptyIcon: React.ReactNode,
    emptyTitle: string,
    emptyDesc: string,
    tableKey: string
  ) => {
    const filtered = list.filter(
      (c) =>
        !qLower ||
        c.name.toLowerCase().includes(qLower) ||
        c.external_account_id.toLowerCase().includes(qLower)
    );
    return (
      <DataTableCard tableKey={tableKey}>
        {filtered.length === 0 ? (
          <EmptyState icon={emptyIcon} title={emptyTitle} description={emptyDesc} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border bg-muted/40 text-[11px] uppercase tracking-wider text-muted-foreground">
                <tr>
                  <th className="px-4 py-3 font-semibold">Conexão</th>
                  <th className="px-4 py-3 font-semibold">Identificador Externo</th>
                  <th className="px-4 py-3 font-semibold">Status</th>
                  <th className="px-4 py-3 font-semibold">Token / Última Sync</th>
                  <th className="px-4 py-3 text-right font-semibold">Ações</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {filtered.map((ch) => {
                  const isConnected = ch.status.toLowerCase() === "connected";
                  const isSyncing = syncingChannelId === ch.id;
                  const lastSync = ch.config_json?.last_sync_at
                    ? new Date(ch.config_json.last_sync_at).toLocaleString("pt-BR", {
                        day: "2-digit",
                        month: "2-digit",
                        hour: "2-digit",
                        minute: "2-digit",
                      })
                    : new Date(ch.created_at).toLocaleDateString("pt-BR");

                  return (
                    <tr key={ch.id} className="hover:bg-muted/30 transition-colors">
                      <td className="px-4 py-3">
                        <div className="font-semibold text-foreground">{ch.name}</div>
                        <div className="text-[11px] text-muted-foreground">
                          {getChannelLabel(ch.channel_type)}
                        </div>
                      </td>
                      <td className="px-4 py-3 font-mono text-foreground">
                        {ch.external_account_id}
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap">
                        {renderConnectionStatusDot(isConnected ? "connected" : "disconnected")}
                      </td>
                      <td className="px-4 py-3 font-mono text-[11px] text-muted-foreground">
                        {ch.channel_type === "gbp"
                          ? ch.config_json?.google_email || ch.token_last4 || "OAuth2"
                          : `${ch.token_last4 || "Configurado"} · ${lastSync}`}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <ActionMenu align="right" title={`Ações de ${ch.name}`}>
                          {ch.channel_type === "gbp" ? (
                            <ActionMenuItem
                              icon={<IconStar size={14} />}
                              label="Ver Avaliações"
                              onClick={handleOpenSocial}
                            />
                          ) : (
                            <ActionMenuItem
                              icon={<IconMessageDots size={14} />}
                              label="Caixa de Entrada"
                              onClick={() => handleOpenChat(ch.id)}
                            />
                          )}
                          {ch.channel_type === "instagram" ||
                          ch.channel_type === "messenger" ? (
                            <ActionMenuItem
                              icon={<IconExternalLink size={14} />}
                              label="Comentários & Social"
                              onClick={handleOpenSocial}
                            />
                          ) : null}
                          <ActionMenuItem
                            icon={<IconRefresh size={14} />}
                            label={isSyncing ? "Sincronizando..." : "Sincronizar"}
                            disabled={isSyncing}
                            onClick={() => handleSyncChannel(ch.id)}
                          />
                          <ActionMenuSeparator />
                          <ActionMenuItem
                            icon={<IconTrash size={14} />}
                            label="Remover Conexão"
                            variant="danger"
                            onClick={() => handleDeleteChannel(ch.id, ch.name)}
                          />
                        </ActionMenu>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </DataTableCard>
    );
  };

  const handlePrimaryHeaderAction = () => {
    setErrorBanner(null);
    if (activeSubTab === "instagram") {
      setIgModalMode("discover");
      setIsIgModalOpen(true);
    } else if (activeSubTab === "messenger") {
      setFbModalMode("discover");
      setIsFbModalOpen(true);
    } else if (activeSubTab === "gbp") {
      setIsGbpModalOpen(true);
    } else if (activeSubTab === "templates") {
      setIsTplModalOpen(true);
    } else {
      setIsWaQrModalOpen(true);
    }
  };

  const primaryActionLabel =
    activeSubTab === "instagram"
      ? "Conectar Instagram"
      : activeSubTab === "messenger"
        ? "Conectar Página"
        : activeSubTab === "gbp"
          ? "Conectar Ficha Google"
          : activeSubTab === "templates"
            ? "Novo Modelo HSM"
            : "Nova Instância";

  return (
    <div className="space-y-4">
      <ListingHeader
        title="Canais"
        subtitle="Conexões de WhatsApp, Instagram, Messenger, Google e HSM."
        primaryActionLabel={primaryActionLabel}
        onPrimaryAction={handlePrimaryHeaderAction}
        actions={
          <Button
            variant="outline"
            size="sm"
            onClick={refreshAll}
            disabled={loading}
            className="h-8 text-xs gap-1.5"
          >
            <IconRefresh className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            <span>Atualizar</span>
          </Button>
        }
      />

      {feedbackBanner ? (
        <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3.5 py-2.5 text-xs font-medium text-emerald-700 dark:text-emerald-300">
          {feedbackBanner}
        </div>
      ) : null}

      {errorBanner && !isAnyCustomModalOpen ? (
        <div className="rounded-lg border border-destructive/30 bg-destructive/10 px-3.5 py-2.5 text-xs font-medium text-destructive">
          {errorBanner}
        </div>
      ) : null}

      {/* ===================================================================
          1. VISÃO GERAL (APENAS 1 GRID UNIFICADA DE TODAS AS CONEXÕES)
         =================================================================== */}
      {activeSubTab === "instancias" && (
        <div className="space-y-4">
          <ListingFilters
            tabs={[
              { id: "all", label: "Todos", count: totalAllCount },
              { id: "connected", label: "Conectados", count: totalConnectedCount },
            ]}
            activeTab={overviewFilter}
            onTabChange={setOverviewFilter}
            search={searchQuery}
            onSearchChange={setSearchQuery}
            searchPlaceholder="Filtrar conexão por nome, número ou canal..."
            tableKey="canais-overview-grid"
          />

          <DataTableCard tableKey="canais-overview-grid">
            {loading && totalAllCount === 0 ? (
              <div className="py-12 text-center text-xs text-muted-foreground">
                Carregando conexões...
              </div>
            ) : overviewInstances.length === 0 && overviewChannels.length === 0 ? (
              <EmptyState
                icon={<IconPlugConnected className="h-5 w-5" />}
                title="Nenhum canal encontrado"
                description="Conecte seu WhatsApp (QR Code ou Cloud API), Instagram, Messenger ou Google Meu Negócio."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border bg-muted/40 text-[11px] uppercase tracking-wider text-muted-foreground">
                    <tr>
                      <th className="px-4 py-3 font-semibold">Conexão</th>
                      <th className="px-4 py-3 font-semibold">Número / ID</th>
                      <th className="px-4 py-3 font-semibold">Status</th>
                      <th className="px-4 py-3 font-semibold">Objetivos</th>
                      <th className="px-4 py-3 font-semibold">Webhooks</th>
                      <th className="px-4 py-3 text-right font-semibold">Ações</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/60">
                    {overviewInstances.map((inst) => (
                      <WhatsAppInstanceRow
                        key={`wa-${inst.id}`}
                        instance={inst}
                        syncing={syncingWaId === inst.id}
                        updatingObjKey={updatingObjKey}
                        onToggleObjective={handleToggleWaObjective}
                        onOpenApiHub={handleOpenApiHub}
                        onOpenSettings={(target) => setSettingsInstance(target)}
                        onPreviewAvatar={handlePreviewAvatar}
                        onConnect={(target) => setConnectingInstance(target)}
                        onOpenChat={handleOpenChat}
                        onNavigateArq={() => navigate("/arq/modulos")}
                        onSync={handleSyncWaInstance}
                        onDisconnect={handleDisconnectWaInstance}
                        onDelete={handleDeleteWaInstance}
                      />
                    ))}

                    {overviewChannels.map((ch) => {
                      const isConnected = ch.status.toLowerCase() === "connected";
                      const isSyncing = syncingChannelId === ch.id;
                      return (
                        <tr
                          key={`ch-${ch.id}`}
                          className="hover:bg-muted/30 transition-colors"
                        >
                          <td className="px-4 py-3">
                            <div className="font-semibold text-foreground">{ch.name}</div>
                            <div className="text-[11px] text-muted-foreground">
                              {getChannelLabel(ch.channel_type)}
                            </div>
                          </td>
                          <td className="px-4 py-3 font-mono text-foreground">
                            {ch.external_account_id}
                          </td>
                          <td className="px-4 py-3 whitespace-nowrap">
                            {renderConnectionStatusDot(
                              isConnected ? "connected" : "disconnected"
                            )}
                          </td>
                          <td className="px-4 py-3 text-[11px] text-muted-foreground">
                            {ch.channel_type === "whatsapp_cloud"
                              ? "Conversa · HSM (24h)"
                              : ch.channel_type === "gbp"
                                ? "Social · Avaliações"
                                : "Conversa · Social"}
                          </td>
                          <td className="px-4 py-3 font-mono text-[11px] text-muted-foreground">
                            {ch.channel_type === "gbp" ? "OAuth2" : "Meta Webhook"}
                          </td>
                          <td className="px-4 py-3 text-right">
                            <ActionMenu align="right" title={`Ações de ${ch.name}`}>
                              {ch.channel_type === "gbp" ? (
                                <ActionMenuItem
                                  icon={<IconStar size={14} />}
                                  label="Ver Avaliações"
                                  onClick={handleOpenSocial}
                                />
                              ) : (
                                <ActionMenuItem
                                  icon={<IconMessageDots size={14} />}
                                  label="Caixa de Entrada"
                                  onClick={() => handleOpenChat(ch.id)}
                                />
                              )}
                              {ch.channel_type === "instagram" ||
                              ch.channel_type === "messenger" ? (
                                <ActionMenuItem
                                  icon={<IconExternalLink size={14} />}
                                  label="Comentários & Social"
                                  onClick={handleOpenSocial}
                                />
                              ) : null}
                              <ActionMenuItem
                                icon={<IconRefresh size={14} />}
                                label={isSyncing ? "Sincronizando..." : "Sincronizar"}
                                disabled={isSyncing}
                                onClick={() => handleSyncChannel(ch.id)}
                              />
                              <ActionMenuSeparator />
                              <ActionMenuItem
                                icon={<IconTrash size={14} />}
                                label="Remover Conexão"
                                variant="danger"
                                onClick={() => handleDeleteChannel(ch.id, ch.name)}
                              />
                            </ActionMenu>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </DataTableCard>
        </div>
      )}

      {/* ===================================================================
          2. WHATSAPP (APENAS 1 GRID UNIFICADA QR + CLOUD API)
         =================================================================== */}
      {activeSubTab === "whatsapp" && (
        <WhatsAppInstancesTab
          instances={instances}
          workspaceId={activeWorkspace.id}
          loading={loading}
          onRefresh={refreshAll}
          onConnect={(inst) => setConnectingInstance(inst)}
          onOpenChat={handleOpenChat}
          onOpenApiHub={handleOpenApiHub}
          cloudChannels={wabaChannels}
          syncingChannelId={syncingChannelId}
          onSyncCloudChannel={handleSyncChannel}
          onDeleteCloudChannel={handleDeleteChannel}
          createModalOpen={isWaQrModalOpen}
          onCreateModalOpenChange={setIsWaQrModalOpen}
          onOpenCreateCloudModal={() => {
            setErrorBanner(null);
            setIsWabaModalOpen(true);
          }}
        />
      )}

      {/* Modal de Nova Instância quando acionado fora da aba "whatsapp" (ex.: Visão Geral) */}
      {activeSubTab !== "whatsapp" ? (
        <WhatsAppCreateInstanceModal
          open={isWaQrModalOpen}
          workspaceId={activeWorkspace.id}
          onClose={() => setIsWaQrModalOpen(false)}
          onCreated={fetchInstances}
        />
      ) : null}

      {/* ===================================================================
          3. INSTAGRAM (APENAS 1 GRID SIMPLES)
         =================================================================== */}
      {activeSubTab === "instagram" && (
        <div className="space-y-4">
          <ListingFilters
            search={searchQuery}
            onSearchChange={setSearchQuery}
            searchPlaceholder="Filtrar conta do Instagram..."
            tableKey="canais-instagram-grid"
            rightSlot={
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  setErrorBanner(null);
                  setIgModalMode("webhook");
                  setIsIgModalOpen(true);
                }}
                className="h-8 text-xs gap-1.5"
              >
                <IconWebhook size={14} />
                <span>Webhook Meta</span>
              </Button>
            }
          />
          {renderSocialChannelGrid(
            igChannels,
            <IconBrandInstagram className="h-5 w-5" />,
            "Nenhuma conta do Instagram conectada",
            "Clique em Conectar Instagram para vincular via Meta Graph API ou token manual.",
            "canais-instagram-grid"
          )}
        </div>
      )}

      {/* ===================================================================
          4. FACEBOOK MESSENGER (APENAS 1 GRID SIMPLES)
         =================================================================== */}
      {activeSubTab === "messenger" && (
        <div className="space-y-4">
          <ListingFilters
            search={searchQuery}
            onSearchChange={setSearchQuery}
            searchPlaceholder="Filtrar página do Facebook..."
            tableKey="canais-messenger-grid"
            rightSlot={
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  setErrorBanner(null);
                  setFbModalMode("webhook");
                  setIsFbModalOpen(true);
                }}
                className="h-8 text-xs gap-1.5"
              >
                <IconWebhook size={14} />
                <span>Webhook Meta</span>
              </Button>
            }
          />
          {renderSocialChannelGrid(
            fbChannels,
            <IconBrandFacebook className="h-5 w-5" />,
            "Nenhuma Página do Facebook conectada",
            "Clique em Conectar Página para importar via Meta Graph API ou Page ID manual.",
            "canais-messenger-grid"
          )}
        </div>
      )}

      {/* ===================================================================
          5. GOOGLE MEU NEGÓCIO (APENAS 1 GRID SIMPLES)
         =================================================================== */}
      {activeSubTab === "gbp" && (
        <div className="space-y-4">
          <ListingFilters
            search={searchQuery}
            onSearchChange={setSearchQuery}
            searchPlaceholder="Filtrar ficha do Google Meu Negócio..."
            tableKey="canais-gbp-grid"
          />
          {renderSocialChannelGrid(
            gbpChannels,
            <IconBrandGoogle className="h-5 w-5" />,
            "Nenhuma ficha do Google Meu Negócio conectada",
            "Clique em Conectar Ficha Google para sincronizar avaliações com OAuth2.",
            "canais-gbp-grid"
          )}
        </div>
      )}

      {/* ===================================================================
          6. MODELOS HSM (APENAS 1 GRID SIMPLES)
         =================================================================== */}
      {activeSubTab === "templates" && (
        <div className="space-y-4">
          <ListingFilters
            search={searchQuery}
            onSearchChange={setSearchQuery}
            searchPlaceholder="Filtrar template por nome, categoria ou corpo..."
            tableKey="canais-templates-grid"
          />

          <DataTableCard tableKey="canais-templates-grid">
            {filteredTemplates.length === 0 ? (
              <EmptyState
                icon={<IconTemplate className="h-5 w-5" />}
                title="Nenhum modelo HSM encontrado"
                description="Cadastre modelos HSM para disparo de mensagens fora da janela de 24h."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border bg-muted/40 text-[11px] uppercase tracking-wider text-muted-foreground">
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
                    {filteredTemplates.map((tpl) => (
                      <tr key={tpl.id} className="hover:bg-muted/30 transition-colors">
                        <td className="px-4 py-3 font-mono font-medium text-foreground">
                          {tpl.name}
                        </td>
                        <td className="px-4 py-3 text-muted-foreground">{tpl.category}</td>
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
                              icon={<IconTrash size={14} />}
                              label="Excluir Modelo HSM"
                              variant="danger"
                              onClick={() => handleDeleteTemplate(tpl.id)}
                            />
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

      {/* ===================================================================
          MODAIS DE CONEXÃO / CADASTRO (ZERO POLUIÇÃO FIXA NA PÁGINA)
         =================================================================== */}

      {/* Modal: WhatsApp Cloud API (WABA) */}
      <Modal
        open={isWabaModalOpen}
        onClose={() => {
          setErrorBanner(null);
          setIsWabaModalOpen(false);
        }}
        size="md"
        icon={<IconBrandWhatsapp size={18} />}
        title="Conectar WhatsApp Cloud API (Oficial)"
        subtitle="Informe Phone Number ID, WABA ID e System User Access Token."
        footer={
          <div className="flex w-full items-center justify-end gap-2">
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                setErrorBanner(null);
                setIsWabaModalOpen(false);
              }}
            >
              Cancelar
            </Button>
            <Button
              type="submit"
              form="waba-connect-form"
              size="sm"
              disabled={savingWaba || !wabaName.trim() || !wabaPhoneId.trim()}
            >
              {savingWaba ? "Salvando..." : "Salvar"}
            </Button>
          </div>
        }
      >
        <form id="waba-connect-form" onSubmit={handleSaveWaba} className="space-y-3">
          {renderModalErrorBanner()}
          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">
              Nome da Conexão *
            </label>
            <ClearableInput
              placeholder="Ex: WABA Oficial"
              value={wabaName}
              onChange={(e) => setWabaName(e.target.value)}
              onClear={() => setWabaName("")}
              required
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">
              Phone Number ID *
            </label>
            <ClearableInput
              placeholder="Ex: 1092837465"
              value={wabaPhoneId}
              onChange={(e) => setWabaPhoneId(e.target.value)}
              onClear={() => setWabaPhoneId("")}
              required
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">
              WABA Account ID (Opcional)
            </label>
            <ClearableInput
              placeholder="Ex: 9876543210"
              value={wabaAccountId}
              onChange={(e) => setWabaAccountId(e.target.value)}
              onClear={() => setWabaAccountId("")}
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">
              System User Access Token
            </label>
            <ClearableInput
              type="password"
              autoComplete="off"
              placeholder="EAA..."
              value={wabaToken}
              onChange={(e) => setWabaToken(e.target.value)}
              onClear={() => setWabaToken("")}
            />
          </div>
        </form>
      </Modal>

      {/* Modal: Conectar Instagram (3 abas internas enxutas) */}
      <Modal
        open={isIgModalOpen}
        onClose={() => {
          setErrorBanner(null);
          setMetaDiscoverToken("");
          setIsIgModalOpen(false);
        }}
        size="md"
        icon={<IconBrandInstagram size={18} />}
        title="Conectar Instagram Profissional"
        subtitle="Descoberta Meta Graph API, conexão manual ou Webhook."
        subHeader={
          <div
            role="tablist"
            aria-label="Modos de conexão do Instagram"
            className="flex items-center gap-1"
          >
            {(
              [
                { id: "discover", label: "Descoberta Automática" },
                { id: "manual", label: "Manual" },
                { id: "webhook", label: "Webhook Meta" },
              ] as const
            ).map((t) => (
              <button
                key={t.id}
                type="button"
                role="tab"
                aria-selected={igModalMode === t.id}
                onClick={() => {
                  setErrorBanner(null);
                  setIgModalMode(t.id);
                }}
                className={`rounded-md px-2.5 py-1 text-xs font-semibold transition-colors ${
                  igModalMode === t.id
                    ? "bg-background text-primary border border-border shadow-2xs"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>
        }
        footer={
          <div className="flex w-full items-center justify-end gap-2">
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                setErrorBanner(null);
                setMetaDiscoverToken("");
                setIsIgModalOpen(false);
              }}
            >
              Fechar
            </Button>
            {igModalMode === "discover" ? (
              <Button
                size="sm"
                disabled={discoveringMeta || !metaDiscoverToken.trim()}
                onClick={() => handleMetaDiscover(["instagram"])}
              >
                <IconSparkles size={14} className="mr-1.5" />
                {discoveringMeta ? "Descobrindo..." : "Descobrir Contas"}
              </Button>
            ) : null}
            {igModalMode === "manual" ? (
              <Button
                type="submit"
                form="ig-manual-form"
                size="sm"
                disabled={savingIg || !igName.trim() || !igAccountId.trim()}
              >
                {savingIg ? "Salvando..." : "Salvar"}
              </Button>
            ) : null}
          </div>
        }
      >
        {igModalMode === "discover" && (
          <div className="space-y-3">
            {renderModalErrorBanner()}
            <p className="text-xs text-muted-foreground">
              Cole seu User Access Token da Meta com permissões{" "}
              <code>pages_show_list</code>, <code>instagram_basic</code> e{" "}
              <code>instagram_manage_messages</code>.
            </p>
            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground">
                User Access Token *
              </label>
              <ClearableInput
                type="password"
                autoComplete="off"
                placeholder="EAA..."
                value={metaDiscoverToken}
                onChange={(e) => setMetaDiscoverToken(e.target.value)}
                onClear={() => setMetaDiscoverToken("")}
              />
            </div>
          </div>
        )}
        {igModalMode === "manual" && (
          <form id="ig-manual-form" onSubmit={handleSaveInstagramManual} className="space-y-3">
            {renderModalErrorBanner()}
            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground">
                @usuario da Conta *
              </label>
              <ClearableInput
                placeholder="Ex: @suaempresa"
                value={igName}
                onChange={(e) => setIgName(e.target.value)}
                onClear={() => setIgName("")}
                required
              />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground">
                IG Business Account ID *
              </label>
              <ClearableInput
                placeholder="Ex: 17841400000000"
                value={igAccountId}
                onChange={(e) => setIgAccountId(e.target.value)}
                onClear={() => setIgAccountId("")}
                required
              />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground">
                Facebook Page ID Vinculada (Opcional)
              </label>
              <ClearableInput
                placeholder="Ex: 1020304050"
                value={igPageId}
                onChange={(e) => setIgPageId(e.target.value)}
                onClear={() => setIgPageId("")}
              />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground">
                Access Token Permanente
              </label>
              <ClearableInput
                type="password"
                autoComplete="off"
                placeholder="EAA..."
                value={igToken}
                onChange={(e) => setIgToken(e.target.value)}
                onClear={() => setIgToken("")}
              />
            </div>
          </form>
        )}
        {igModalMode === "webhook" && (
          <div className="space-y-2.5">
            <p className="text-xs text-muted-foreground">
              Configure a URL de Callback abaixo em Meta for Developers (eventos{" "}
              <code>messages</code> e <code>comments</code>):
            </p>
            <div className="flex items-center justify-between gap-2 rounded-lg border border-border bg-muted/40 px-3 py-2 text-xs font-mono">
              <span className="truncate">
                {`${window.location.origin}/api/v1/webhooks/meta`}
              </span>
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="h-7 px-2 text-xs shrink-0"
                onClick={handleCopyWebhookUrl}
                title="Copiar URL de Webhook Meta"
                aria-label="Copiar URL de Webhook Meta"
              >
                {copiedWebhook ? (
                  <IconCheck size={14} className="text-emerald-600" />
                ) : (
                  <IconCopy size={14} />
                )}
              </Button>
            </div>
          </div>
        )}
      </Modal>

      {/* Modal: Conectar Facebook Messenger */}
      <Modal
        open={isFbModalOpen}
        onClose={() => {
          setErrorBanner(null);
          setMetaDiscoverToken("");
          setIsFbModalOpen(false);
        }}
        size="md"
        icon={<IconBrandFacebook size={18} />}
        title="Conectar Facebook Messenger"
        subtitle="Descoberta de Páginas, registro manual ou Webhook."
        subHeader={
          <div
            role="tablist"
            aria-label="Modos de conexão do Facebook Messenger"
            className="flex items-center gap-1"
          >
            {(
              [
                { id: "discover", label: "Descoberta Automática" },
                { id: "manual", label: "Manual" },
                { id: "webhook", label: "Webhook Meta" },
              ] as const
            ).map((t) => (
              <button
                key={t.id}
                type="button"
                role="tab"
                aria-selected={fbModalMode === t.id}
                onClick={() => {
                  setErrorBanner(null);
                  setFbModalMode(t.id);
                }}
                className={`rounded-md px-2.5 py-1 text-xs font-semibold transition-colors ${
                  fbModalMode === t.id
                    ? "bg-background text-primary border border-border shadow-2xs"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>
        }
        footer={
          <div className="flex w-full items-center justify-end gap-2">
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                setErrorBanner(null);
                setMetaDiscoverToken("");
                setIsFbModalOpen(false);
              }}
            >
              Fechar
            </Button>
            {fbModalMode === "discover" ? (
              <Button
                size="sm"
                disabled={discoveringMeta || !metaDiscoverToken.trim()}
                onClick={() => handleMetaDiscover(["messenger"])}
              >
                <IconSparkles size={14} className="mr-1.5" />
                {discoveringMeta ? "Descobrindo..." : "Descobrir Páginas"}
              </Button>
            ) : null}
            {fbModalMode === "manual" ? (
              <Button
                type="submit"
                form="fb-manual-form"
                size="sm"
                disabled={savingFb || !fbPageName.trim() || !fbPageId.trim()}
              >
                {savingFb ? "Salvando..." : "Salvar"}
              </Button>
            ) : null}
          </div>
        }
      >
        {fbModalMode === "discover" && (
          <div className="space-y-3">
            {renderModalErrorBanner()}
            <p className="text-xs text-muted-foreground">
              Cole seu User Access Token com permissões <code>pages_show_list</code>,{" "}
              <code>pages_messaging</code> e <code>pages_read_engagement</code>.
            </p>
            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground">
                User Access Token *
              </label>
              <ClearableInput
                type="password"
                autoComplete="off"
                placeholder="EAA..."
                value={metaDiscoverToken}
                onChange={(e) => setMetaDiscoverToken(e.target.value)}
                onClear={() => setMetaDiscoverToken("")}
              />
            </div>
          </div>
        )}
        {fbModalMode === "manual" && (
          <form id="fb-manual-form" onSubmit={handleSaveMessengerManual} className="space-y-3">
            {renderModalErrorBanner()}
            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground">
                Nome da Página *
              </label>
              <ClearableInput
                placeholder="Ex: Página Oficial"
                value={fbPageName}
                onChange={(e) => setFbPageName(e.target.value)}
                onClear={() => setFbPageName("")}
                required
              />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground">
                Facebook Page ID *
              </label>
              <ClearableInput
                placeholder="Ex: 1020304050"
                value={fbPageId}
                onChange={(e) => setFbPageId(e.target.value)}
                onClear={() => setFbPageId("")}
                required
              />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground">
                Page Access Token Permanente
              </label>
              <ClearableInput
                type="password"
                autoComplete="off"
                placeholder="EAA..."
                value={fbPageToken}
                onChange={(e) => setFbPageToken(e.target.value)}
                onClear={() => setFbPageToken("")}
              />
            </div>
          </form>
        )}
        {fbModalMode === "webhook" && (
          <div className="space-y-2.5">
            <p className="text-xs text-muted-foreground">
              Assine <code>messages</code>, <code>messaging_postbacks</code> e{" "}
              <code>feed</code> apontando para:
            </p>
            <div className="flex items-center justify-between gap-2 rounded-lg border border-border bg-muted/40 px-3 py-2 text-xs font-mono">
              <span className="truncate">
                {`${window.location.origin}/api/v1/webhooks/meta`}
              </span>
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="h-7 px-2 text-xs shrink-0"
                onClick={handleCopyWebhookUrl}
                title="Copiar URL de Webhook Meta"
                aria-label="Copiar URL de Webhook Meta"
              >
                {copiedWebhook ? (
                  <IconCheck size={14} className="text-emerald-600" />
                ) : (
                  <IconCopy size={14} />
                )}
              </Button>
            </div>
          </div>
        )}
      </Modal>

      {/* Modal: Conectar Ficha Google Meu Negócio */}
      <Modal
        open={isGbpModalOpen}
        onClose={() => {
          setErrorBanner(null);
          setIsGbpModalOpen(false);
        }}
        size="md"
        icon={<IconBrandGoogle size={18} />}
        title="Conectar Ficha Google Meu Negócio"
        subtitle="Credenciais OAuth2 da Google Business Profile API."
        footer={
          <div className="flex w-full items-center justify-end gap-2">
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                setErrorBanner(null);
                setIsGbpModalOpen(false);
              }}
            >
              Cancelar
            </Button>
            <Button
              type="submit"
              form="gbp-connect-form"
              size="sm"
              disabled={savingGbp || !gbpLocationName.trim() || !gbpLocationId.trim()}
            >
              {savingGbp ? "Salvando..." : "Salvar"}
            </Button>
          </div>
        }
      >
        <form id="gbp-connect-form" onSubmit={handleSaveGbp} className="space-y-3">
          {renderModalErrorBanner()}
          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">
              Nome da Ficha / Unidade *
            </label>
            <ClearableInput
              placeholder="Ex: Matriz SP"
              value={gbpLocationName}
              onChange={(e) => setGbpLocationName(e.target.value)}
              onClear={() => setGbpLocationName("")}
              required
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">
              Location ID *
            </label>
            <ClearableInput
              placeholder="Ex: locations/123456789"
              value={gbpLocationId}
              onChange={(e) => setGbpLocationId(e.target.value)}
              onClear={() => setGbpLocationId("")}
              required
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">
              E-mail da Conta Google Gestora
            </label>
            <ClearableInput
              type="email"
              placeholder="gestao@empresa.com"
              value={gbpEmail}
              onChange={(e) => setGbpEmail(e.target.value)}
              onClear={() => setGbpEmail("")}
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">
              Google OAuth2 Client ID
            </label>
            <ClearableInput
              placeholder="Client ID..."
              value={gbpClientId}
              onChange={(e) => setGbpClientId(e.target.value)}
              onClear={() => setGbpClientId("")}
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">
              Google OAuth2 Client Secret
            </label>
            <ClearableInput
              type="password"
              autoComplete="off"
              placeholder="Client Secret..."
              value={gbpClientSecret}
              onChange={(e) => setGbpClientSecret(e.target.value)}
              onClear={() => setGbpClientSecret("")}
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">
              Google OAuth2 Refresh Token
            </label>
            <ClearableInput
              type="password"
              autoComplete="off"
              placeholder="1//0g..."
              value={gbpRefreshToken}
              onChange={(e) => setGbpRefreshToken(e.target.value)}
              onClear={() => setGbpRefreshToken("")}
            />
          </div>
        </form>
      </Modal>

      {/* Modal: Novo Modelo HSM */}
      <Modal
        open={isTplModalOpen}
        onClose={() => {
          setErrorBanner(null);
          setIsTplModalOpen(false);
        }}
        size="md"
        icon={<IconTemplate size={18} />}
        title="Novo Modelo HSM (Janela de 24h)"
        subtitle="Use {{1}}, {{2}} no corpo para detecção automática de variáveis."
        footer={
          <div className="flex w-full items-center justify-end gap-2">
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                setErrorBanner(null);
                setIsTplModalOpen(false);
              }}
            >
              Cancelar
            </Button>
            <Button
              type="submit"
              form="create-hsm-form"
              size="sm"
              disabled={savingTpl || !tplName.trim() || !tplBody.trim()}
            >
              {savingTpl ? "Salvando..." : "Salvar"}
            </Button>
          </div>
        }
      >
        <form id="create-hsm-form" onSubmit={handleCreateTemplate} className="space-y-3">
          {renderModalErrorBanner()}
          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">
              Nome do Template *
            </label>
            <ClearableInput
              placeholder="Ex: boas_vindas_lead"
              value={tplName}
              onChange={(e) => setTplName(e.target.value)}
              onClear={() => setTplName("")}
              required
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">
              Categoria
            </label>
            <SearchableSelect
              options={TEMPLATE_CATEGORY_OPTIONS}
              value={tplCategory}
              onChange={setTplCategory}
              placeholder="Categoria"
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">
              Corpo da Mensagem *
            </label>
            <ClearableInput
              placeholder="Ex: Olá {{1}}, seu consultor {{2}} está disponível."
              value={tplBody}
              onChange={(e) => setTplBody(e.target.value)}
              onClear={() => setTplBody("")}
              required
            />
          </div>
        </form>
      </Modal>

      {connectingInstance ? (
        <WhatsAppQRModal
          instance={connectingInstance}
          workspaceId={activeWorkspace.id}
          onClose={() => setConnectingInstance(null)}
          onGoToChat={handleOpenChat}
          onStatusUpdated={fetchInstances}
        />
      ) : null}

      <WhatsAppApiHubModal
        open={Boolean(activeApiHubInstance)}
        workspaceId={activeWorkspace.id}
        instance={activeApiHubInstance}
        initialTab={apiHubInitialTab}
        onClose={() => setApiHubInstanceId(null)}
        onUpdated={fetchInstances}
      />

      <WhatsAppInstanceSettingsModal
        open={Boolean(settingsInstance)}
        workspaceId={activeWorkspace.id}
        instance={settingsInstance}
        onClose={() => setSettingsInstance(null)}
        onSaved={() => fetchInstances()}
      />

      {avatarLightboxIndex !== null && avatarLightboxItems.length > 0 ? (
        <ChatMediaLightbox
          items={avatarLightboxItems}
          activeIndex={avatarLightboxIndex}
          onChangeIndex={(next) => setAvatarLightboxIndex(next)}
          onClose={() => {
            setAvatarLightboxIndex(null);
            setAvatarLightboxItems([]);
          }}
        />
      ) : null}
    </div>
  );
};
