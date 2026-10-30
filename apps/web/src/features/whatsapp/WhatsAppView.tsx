import React, { useEffect, useState } from "react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { PageHeader } from "@/components/ui/page-header";
import { useRouter } from "@/core/router";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import type { WhatsAppInstance } from "./types";
import { WhatsAppInstancesTab } from "./components/WhatsAppInstancesTab";
import { WhatsAppChatTab } from "./components/WhatsAppChatTab";
import { WhatsAppQRModal } from "./components/WhatsAppQRModal";
import {
  IconBrandWhatsapp,
  IconMessageDots,
  IconServer,
} from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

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
          summary: "Sessões de WhatsApp, webhooks e status de conexão",
          icon: IconServer,
        },
        {
          id: "chat",
          title: "Console de Mensagens",
          summary: "Disparo e histórico de mensagens em tempo real",
          icon: IconMessageDots,
        },
      ],
    },
  ],
};

export const WhatsAppView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const { segments, navigate } = useRouter();
  const rawSub =
    segments[0]?.toLowerCase() === "app" ? segments[3] : segments[1];
  const subRoute = rawSub === "chat" ? "chat" : "instancias";
  const [activeSubTab, setActiveSubTab] = useState<"instancias" | "chat">(subRoute);
  const [instances, setInstances] = useState<WhatsAppInstance[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [selectedInstanceId, setSelectedInstanceId] = useState<string | null>(null);
  const [connectingInstance, setConnectingInstance] = useState<WhatsAppInstance | null>(null);

  useEffect(() => {
    setActiveSubTab(subRoute);
  }, [subRoute]);

  const switchSubTab = (tab: "instancias" | "chat") => {
    setActiveSubTab(tab);
    navigate(
      tab === "chat"
        ? "/app/conversa/canais/chat"
        : "/app/conversa/canais/instancias"
    );
  };

  const fetchInstances = async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    try {
      const res = await AXIOS_INSTANCE.get<WhatsAppInstance[]>(
        `/api/v1/workspaces/${activeWorkspace.id}/whatsapp/instances`
      );
      setInstances(res.data);

      // Se houver uma conectada e nenhuma selecionada, seleciona a primeira
      if (!selectedInstanceId && res.data.length > 0) {
        const connected = res.data.find((i) => i.status === "connected");
        setSelectedInstanceId(connected ? connected.id : res.data[0].id);
      }
    } catch (err) {
      console.error("Erro ao carregar instâncias do WhatsApp:", err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchInstances();
  }, [activeWorkspace?.id, activeSubTab]);

  const handleOpenChat = (instanceId: string) => {
    setSelectedInstanceId(instanceId);
    switchSubTab("chat");
  };

  const handleOpenConnect = (instance: WhatsAppInstance) => {
    setConnectingInstance(instance);
  };

  if (!activeWorkspace) {
    return (
      <div className="p-8 text-center text-muted-foreground text-sm">
        Selecione um workspace para gerenciar o WhatsApp.
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="WhatsApp & Atendimento"
        subtitle="Instâncias conectadas, QR Code e envio de mensagens."
        actions={
          <div className="flex items-center space-x-1 bg-muted/40 p-1 rounded-lg border border-border/60">
            <button
              type="button"
              onClick={() => switchSubTab("instancias")}
              className={`flex items-center space-x-2 px-3 py-1.5 rounded-md text-xs font-semibold transition-all ${
                activeSubTab === "instancias"
                  ? "bg-card text-foreground shadow-xs border border-border"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              <IconServer className="h-4 w-4" />
              <span>Gerenciar Instâncias</span>
              {instances.length > 0 && (
                <span className="ml-1.5 font-mono text-[10px] opacity-75">
                  ({instances.length})
                </span>
              )}
            </button>

            <button
              type="button"
              onClick={() => switchSubTab("chat")}
              className={`flex items-center space-x-2 px-3 py-1.5 rounded-md text-xs font-semibold transition-all ${
                activeSubTab === "chat"
                  ? "bg-card text-foreground shadow-xs border border-border text-emerald-600"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              <IconMessageDots className="h-4 w-4 text-emerald-600" />
              <span>Chat de Teste</span>
            </button>
          </div>
        }
      />

      {/* Tab Content */}
      {activeSubTab === "instancias" ? (
        <WhatsAppInstancesTab
          instances={instances}
          workspaceId={activeWorkspace.id}
          loading={loading}
          onRefresh={fetchInstances}
          onConnect={handleOpenConnect}
          onOpenChat={handleOpenChat}
        />
      ) : (
        <WhatsAppChatTab
          instances={instances}
          workspaceId={activeWorkspace.id}
          selectedInstanceId={selectedInstanceId}
          onSelectInstance={setSelectedInstanceId}
          onGoToConnect={handleOpenConnect}
          onRefreshInstances={fetchInstances}
        />
      )}

      {/* Modal de Conexão com QR Code */}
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
