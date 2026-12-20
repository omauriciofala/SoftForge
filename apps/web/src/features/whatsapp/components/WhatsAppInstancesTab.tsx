import React, { useCallback, useMemo, useState } from "react";
import {
  IconBrandWhatsapp,
  IconDatabase,
  IconFolders,
  IconMessageDots,
  IconPlus,
  IconQrcode,
  IconRefresh,
  IconSettings,
  IconTrash,
  IconUnlink,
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
import { ContactAvatar } from "@/components/ui/contact-avatar";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { ListingFilters } from "@/components/ui/listing-filters";
import { Modal } from "@/components/ui/modal";
import { Switch } from "@/components/ui/switch";
import { useRouter } from "@/core/router";
import type { WhatsAppInstance } from "../types";
import type { ApiHubModalTab } from "./WhatsAppApiHubModal";
import { WhatsAppInstanceSettingsModal } from "./WhatsAppInstanceSettingsModal";

export interface ExtraWhatsAppCloudChannel {
  id: string;
  name: string;
  external_account_id: string;
  token_last4?: string | null;
  status: string;
  created_at: string;
}

export function renderConnectionStatusDot(status: string): React.ReactNode {
  if (status === "connected") {
    return (
      <span className="inline-flex items-center gap-1.5 text-xs font-medium text-emerald-600 dark:text-emerald-400">
        <span className="h-2 w-2 rounded-full bg-emerald-500 shrink-0" />
        <span>Conectado</span>
      </span>
    );
  }
  if (status === "qr_ready") {
    return (
      <span className="inline-flex items-center gap-1.5 text-xs font-medium text-amber-600 dark:text-amber-400">
        <span className="h-2 w-2 rounded-full bg-amber-500 animate-pulse shrink-0" />
        <span>Aguardando QR</span>
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
      <span className="h-2 w-2 rounded-full bg-muted-foreground/40 shrink-0" />
      <span>Desconectado</span>
    </span>
  );
}

function summarizeInstanceSettings(inst: WhatsAppInstance): string {
  const cfg = inst.settings;
  if (!cfg) return "Leitura: 3s ao visualizar";
  let readLabel = `Leitura: ${cfg.view_read_delay_seconds ?? 3}s no Inbox`;
  if (cfg.read_receipt_mode === "auto_delay") {
    readLabel = `Auto-leitura: ${cfg.auto_read_delay_seconds ?? 5}s`;
  } else if (cfg.read_receipt_mode === "on_reply_or_close") {
    readLabel = "Leitura ao responder/encerrar";
  } else if (cfg.read_receipt_mode === "never_on_phone") {
    readLabel = "Balão verde mantido no celular";
  }
  const extras: string[] = [readLabel];
  if (cfg.reject_calls) extras.push("Recusa chamadas");
  if (cfg.enable_voice_calls) extras.push("Voz 1:1 ativa");
  if (cfg.auto_view_status) extras.push("Vê Status");
  if (cfg.always_online) extras.push("Sempre online");
  if (cfg.ignore_groups) extras.push("Ignora grupos");
  return extras.join(" · ");
}

interface WhatsAppInstanceRowProps {
  instance: WhatsAppInstance;
  syncing: boolean;
  updatingObjKey: string | null;
  onToggleObjective: (
    instanceId: string,
    field: "enable_conversa" | "enable_external_api" | "enable_agentic",
    value: boolean
  ) => void;
  onOpenApiHub: (instance: WhatsAppInstance, initialTab?: ApiHubModalTab) => void;
  onOpenSettings: (instance: WhatsAppInstance) => void;
  onPreviewAvatar?: (
    instance: WhatsAppInstance,
    src: string,
    fallbackSrc?: string | null
  ) => void;
  onConnect: (instance: WhatsAppInstance) => void;
  onOpenChat: (instanceId: string) => void;
  onNavigateArq: () => void;
  onSync: (instanceId: string) => void;
  onDisconnect: (instanceId: string) => void;
  onDelete: (instanceId: string) => void;
}

export const WhatsAppInstanceRow: React.FC<WhatsAppInstanceRowProps> = ({
  instance: inst,
  syncing: isSyncing,
  updatingObjKey,
  onToggleObjective,
  onOpenApiHub,
  onOpenSettings,
  onPreviewAvatar,
  onConnect,
  onOpenChat,
  onNavigateArq,
  onSync,
  onDisconnect,
  onDelete,
}) => {
  const isConnected = inst.status === "connected";
  const [avatarState, setAvatarState] = useState<{
    hasImage: boolean;
    src: string | null;
    fallbackSrc: string | null;
  }>({ hasImage: false, src: null, fallbackSrc: null });

  const handleAvatarStatusChange = useCallback(
    (hasImage: boolean, resolvedSrc: string | null, fallbackSrc: string | null) => {
      setAvatarState((prev) =>
        prev.hasImage === hasImage &&
        prev.src === resolvedSrc &&
        prev.fallbackSrc === fallbackSrc
          ? prev
          : { hasImage, src: resolvedSrc, fallbackSrc }
      );
    },
    []
  );

  const avatarTarget = inst.phone_number || inst.jid || null;
  const avatarNode = (
    <ContactAvatar
      workspaceId={inst.workspace_id}
      instanceId={inst.id}
      name={inst.name}
      seed={avatarTarget || inst.id}
      avatarTarget={avatarTarget}
      size="md"
      preferFullRes
      onImageStatusChange={handleAvatarStatusChange}
    />
  );

  return (
    <tr className="hover:bg-muted/30 transition-colors">
      <td className="px-4 py-3">
        <div className="flex items-center gap-3">
          {avatarState.hasImage && avatarState.src && onPreviewAvatar ? (
            <button
              type="button"
              onClick={() =>
                onPreviewAvatar(inst, avatarState.src!, avatarState.fallbackSrc)
              }
              title={`Ampliar avatar de ${inst.name}`}
              aria-label={`Ampliar avatar de ${inst.name}`}
              className="rounded-full shrink-0 cursor-pointer transition-transform hover:scale-105 focus:outline-none focus:ring-2 focus:ring-primary/40"
            >
              {avatarNode}
            </button>
          ) : (
            <div className="shrink-0">{avatarNode}</div>
          )}
          <div className="min-w-0">
            <div className="font-semibold text-foreground truncate">{inst.name}</div>
            <div className="text-[11px] text-muted-foreground truncate">
              WhatsApp QR (Whatsmeow) · {summarizeInstanceSettings(inst)}
            </div>
          </div>
        </div>
      </td>

      <td className="px-4 py-3 font-mono">
        <div className="text-foreground">
          {inst.phone_number ? `+${inst.phone_number}` : "Não pareado"}
        </div>
        {inst.api_key_prefix ? (
          <div className="text-[11px] text-muted-foreground">{inst.api_key_prefix}</div>
        ) : null}
      </td>

      <td className="px-4 py-3 whitespace-nowrap">
        {renderConnectionStatusDot(inst.status)}
      </td>

      <td className="px-4 py-3">
        <div className="flex flex-wrap items-center gap-3">
          <span
            className="inline-flex items-center gap-1 text-[11px] font-medium text-emerald-700 dark:text-emerald-400"
            title="Repositório Único em Arquivos (ARQ-XXXX) sempre ativo"
          >
            <IconDatabase size={13} />
            <span>ARQ Sempre</span>
          </span>

          <Switch
            size="sm"
            label="Conversa"
            checked={inst.enable_conversa !== false}
            disabled={updatingObjKey === `${inst.id}:enable_conversa`}
            onCheckedChange={(val) => onToggleObjective(inst.id, "enable_conversa", val)}
            aria-label={`Conversação e OmniChannel em ${inst.name}`}
          />

          <Switch
            size="sm"
            label="API"
            checked={inst.enable_external_api !== false}
            disabled={updatingObjKey === `${inst.id}:enable_external_api`}
            onCheckedChange={(val) =>
              onToggleObjective(inst.id, "enable_external_api", val)
            }
            aria-label={`API Externa e Webhooks em ${inst.name}`}
          />

          <Switch
            size="sm"
            label="Agêntico"
            checked={Boolean(inst.enable_agentic)}
            disabled={updatingObjKey === `${inst.id}:enable_agentic`}
            onCheckedChange={(val) => onToggleObjective(inst.id, "enable_agentic", val)}
            aria-label={`Agêntico pelo WhatsApp em ${inst.name}`}
          />
        </div>
      </td>

      <td className="px-4 py-3 whitespace-nowrap">
        <button
          type="button"
          onClick={() => onOpenApiHub(inst, "webhooks")}
          className="font-mono text-xs text-primary hover:underline"
          title="Gerenciar assinantes Multi-Webhook"
        >
          {inst.webhooks_count || 0} assinante(s)
        </button>
      </td>

      <td className="px-4 py-3 text-right whitespace-nowrap">
        <div className="inline-flex items-center justify-end gap-1.5">
          {!isConnected ? (
            <Button
              size="sm"
              variant="outline"
              onClick={() => onConnect(inst)}
              className="h-7 px-2.5 text-xs gap-1"
            >
              <IconQrcode size={13} />
              <span>QR Code</span>
            </Button>
          ) : null}

          <Button
            size="sm"
            variant="ghost"
            onClick={() => onOpenSettings(inst)}
            className="h-7 w-7 p-0 text-muted-foreground hover:text-foreground"
            title="Configurar Conexão"
            aria-label={`Configurar conexão ${inst.name}`}
          >
            <IconSettings size={15} />
          </Button>

          <ActionMenu align="right" title={`Ações de ${inst.name}`}>
            <ActionMenuItem
              icon={<IconSettings size={14} />}
              label="Configurar Conexão"
              onClick={() => onOpenSettings(inst)}
            />
            <ActionMenuItem
              icon={<IconWebhook size={14} />}
              label={`API Hub & Webhooks (${inst.webhooks_count || 0})`}
              onClick={() => onOpenApiHub(inst, "credentials")}
            />
            {inst.enable_conversa !== false ? (
              <ActionMenuItem
                icon={<IconMessageDots size={14} />}
                label="Caixa de Entrada"
                onClick={() => onOpenChat(inst.id)}
              />
            ) : null}
            <ActionMenuItem
              icon={<IconFolders size={14} />}
              label="Repositório ARQ"
              onClick={onNavigateArq}
            />
            {isConnected ? (
              <ActionMenuItem
                icon={<IconRefresh size={14} />}
                label={isSyncing ? "Sincronizando..." : "Sincronizar Histórico"}
                disabled={isSyncing}
                onClick={() => onSync(inst.id)}
              />
            ) : (
              <ActionMenuItem
                icon={<IconQrcode size={14} />}
                label="Parear via QR Code"
                onClick={() => onConnect(inst)}
              />
            )}
            {isConnected ? (
              <ActionMenuItem
                icon={<IconUnlink size={14} />}
                label="Desconectar Sessão"
                onClick={() => onDisconnect(inst.id)}
              />
            ) : null}
            <ActionMenuSeparator />
            <ActionMenuItem
              icon={<IconTrash size={14} />}
              label="Excluir Instância"
              variant="danger"
              onClick={() => onDelete(inst.id)}
            />
          </ActionMenu>
        </div>
      </td>
    </tr>
  );
};

interface WhatsAppCreateInstanceModalProps {
  open: boolean;
  workspaceId: string;
  onClose: () => void;
  onCreated: () => void;
}

export const WhatsAppCreateInstanceModal: React.FC<
  WhatsAppCreateInstanceModalProps
> = ({ open, workspaceId, onClose, onCreated }) => {
  const [newInstanceName, setNewInstanceName] = useState("");
  const [newPhone, setNewPhone] = useState("");
  const [newEnableConversa, setNewEnableConversa] = useState(true);
  const [newEnableExternalApi, setNewEnableExternalApi] = useState(true);
  const [newEnableAgentic, setNewEnableAgentic] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const handleClose = () => {
    setErrorMessage(null);
    onClose();
  };

  const handleCreateInstance = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newInstanceName.trim()) return;

    setSubmitting(true);
    setErrorMessage(null);
    try {
      await AXIOS_INSTANCE.post(`/api/v1/workspaces/${workspaceId}/whatsapp/instances`, {
        name: newInstanceName.trim(),
        phone_number: newPhone.trim() || null,
        enable_conversa: newEnableConversa,
        enable_external_api: newEnableExternalApi,
        enable_agentic: newEnableAgentic,
      });
      setNewInstanceName("");
      setNewPhone("");
      setNewEnableConversa(true);
      setNewEnableExternalApi(true);
      setNewEnableAgentic(false);
      onCreated();
      onClose();
    } catch (err: unknown) {
      const apiErr = err as { response?: { data?: { message?: string } }; message?: string };
      setErrorMessage(
        apiErr.response?.data?.message || apiErr.message || "Erro ao salvar instância"
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={handleClose}
      size="md"
      icon={<IconBrandWhatsapp size={18} />}
      title="Nova Instância WhatsApp (QR Code)"
      subtitle="Sessão dedicada no SoftForge WhatsApp API com chave apikey e 3 Objetivos."
      footer={
        <div className="flex w-full items-center justify-end gap-2">
          <Button variant="ghost" size="sm" onClick={handleClose}>
            Cancelar
          </Button>
          <Button
            type="submit"
            form="create-wa-instance-form"
            size="sm"
            disabled={submitting || !newInstanceName.trim()}
          >
            {submitting ? "Salvando..." : "Salvar"}
          </Button>
        </div>
      }
    >
      <form
        id="create-wa-instance-form"
        onSubmit={handleCreateInstance}
        className="space-y-4"
      >
        <div className="space-y-3">
          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">
              Nome da Instância *
            </label>
            <ClearableInput
              placeholder="Ex: M&M Representações, SAC, Coleta RDO"
              value={newInstanceName}
              onChange={(e) => setNewInstanceName(e.target.value)}
              onClear={() => setNewInstanceName("")}
              required
            />
          </div>

          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">
              Telefone (Opcional — preenchido ao ler o QR Code)
            </label>
            <ClearableInput
              placeholder="Ex: 5511999998888"
              value={newPhone}
              onChange={(e) => setNewPhone(e.target.value)}
              onClear={() => setNewPhone("")}
            />
          </div>
        </div>

        <div className="rounded-lg border border-border bg-muted/20 p-3 space-y-2.5">
          <div className="flex items-center justify-between text-xs">
            <span className="font-semibold text-foreground">Objetivos Iniciais</span>
            <span className="text-[11px] font-medium text-emerald-700 dark:text-emerald-400">
              ARQ Sempre Ativo
            </span>
          </div>
          <div className="space-y-2 pt-0.5">
            <Switch
              size="sm"
              label="1. Conversação & OmniChannel"
              description="Caixa de Entrada, Grupos, Negócios, Tickets e Agenda"
              checked={newEnableConversa}
              onCheckedChange={setNewEnableConversa}
              aria-label="Habilitar Conversação e OmniChannel na nova instância"
            />
            <Switch
              size="sm"
              label="2. API & Webhooks Externos (/api/wa)"
              description="Consumo M2M via apikey e Multi-Webhook Fan-Out"
              checked={newEnableExternalApi}
              onCheckedChange={setNewEnableExternalApi}
              aria-label="Habilitar API e Webhooks Externos na nova instância"
            />
            <Switch
              size="sm"
              label="3. Agêntico pelo WhatsApp (Preparado)"
              description="Reservado para operação autônoma de agentes IA"
              checked={newEnableAgentic}
              onCheckedChange={setNewEnableAgentic}
              aria-label="Preparar slot Agêntico pelo WhatsApp na nova instância"
            />
          </div>
        </div>

        {errorMessage ? (
          <div className="rounded-md border border-destructive/20 bg-destructive/10 p-2 text-xs text-destructive">
            {errorMessage}
          </div>
        ) : null}
      </form>
    </Modal>
  );
};

interface WhatsAppInstancesTabProps {
  instances: WhatsAppInstance[];
  workspaceId: string;
  loading: boolean;
  onRefresh: () => void;
  onConnect: (instance: WhatsAppInstance) => void;
  onOpenChat: (instanceId: string) => void;
  onOpenApiHub: (instance: WhatsAppInstance, initialTab?: ApiHubModalTab) => void;
  cloudChannels?: ExtraWhatsAppCloudChannel[];
  syncingChannelId?: string | null;
  onSyncCloudChannel?: (channelId: string) => void;
  onDeleteCloudChannel?: (channelId: string, name?: string) => void;
  createModalOpen?: boolean;
  onCreateModalOpenChange?: (open: boolean) => void;
  onOpenCreateCloudModal?: () => void;
}

export const WhatsAppInstancesTab: React.FC<WhatsAppInstancesTabProps> = ({
  instances,
  workspaceId,
  loading,
  onRefresh,
  onConnect,
  onOpenChat,
  onOpenApiHub,
  cloudChannels = [],
  syncingChannelId = null,
  onSyncCloudChannel,
  onDeleteCloudChannel,
  createModalOpen,
  onCreateModalOpenChange,
  onOpenCreateCloudModal,
}) => {
  const { navigate } = useRouter();
  const [internalCreateOpen, setInternalCreateOpen] = useState(false);
  const isCreating =
    createModalOpen !== undefined ? createModalOpen : internalCreateOpen;
  const setIsCreating = (open: boolean) => {
    if (onCreateModalOpenChange) {
      onCreateModalOpenChange(open);
    } else {
      setInternalCreateOpen(open);
    }
  };

  const [search, setSearch] = useState("");
  const [syncingId, setSyncingId] = useState<string | null>(null);
  const [updatingObjKey, setUpdatingObjKey] = useState<string | null>(null);
  const [syncFeedback, setSyncFeedback] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [settingsInstance, setSettingsInstance] = useState<WhatsAppInstance | null>(null);
  const [avatarLightboxItems, setAvatarLightboxItems] = useState<GalleryMediaItem[]>([]);
  const [avatarLightboxIndex, setAvatarLightboxIndex] = useState<number | null>(null);

  const handleOpenSettings = useCallback((inst: WhatsAppInstance) => {
    setSettingsInstance(inst);
  }, []);

  const handlePreviewAvatar = useCallback(
    (inst: WhatsAppInstance, src: string, _fallbackSrc?: string | null) => {
      setAvatarLightboxItems([
        {
          index: 0,
          messageId: `wa-inst-avatar-${inst.id}`,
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

  const filteredInstances = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return instances;
    return instances.filter(
      (i) =>
        i.name.toLowerCase().includes(q) ||
        (i.phone_number || "").toLowerCase().includes(q) ||
        (i.api_key_prefix || "").toLowerCase().includes(q)
    );
  }, [instances, search]);

  const filteredCloud = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return cloudChannels;
    return cloudChannels.filter(
      (c) =>
        c.name.toLowerCase().includes(q) ||
        c.external_account_id.toLowerCase().includes(q)
    );
  }, [cloudChannels, search]);

  const handleToggleObjective = async (
    instanceId: string,
    field: "enable_conversa" | "enable_external_api" | "enable_agentic",
    value: boolean
  ) => {
    const busyKey = `${instanceId}:${field}`;
    setUpdatingObjKey(busyKey);
    setErrorMessage(null);
    try {
      await AXIOS_INSTANCE.patch(
        `/api/v1/workspaces/${workspaceId}/whatsapp/instances/${instanceId}`,
        { [field]: value }
      );
      onRefresh();
    } catch (err: unknown) {
      const apiErr = err as { response?: { data?: { message?: string } }; message?: string };
      setErrorMessage(
        apiErr.response?.data?.message ||
          "Não foi possível atualizar os objetivos desta conexão."
      );
    } finally {
      setUpdatingObjKey(null);
    }
  };

  const handleSyncInstance = async (instanceId: string) => {
    setSyncingId(instanceId);
    setSyncFeedback(null);
    setErrorMessage(null);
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
      setSyncFeedback(
        `Sincronização concluída: ${gateway_contacts} contato(s), ${gateway_groups} grupo(s), ${backfilled_messages} mensagem(ns)${historyNote}.`
      );
      onRefresh();
    } catch (err: unknown) {
      const apiErr = err as { response?: { data?: { message?: string } }; message?: string };
      setErrorMessage(
        apiErr.response?.data?.message ||
          "Falha ao sincronizar conversas e grupos da instância."
      );
      onRefresh();
    } finally {
      setSyncingId(null);
    }
  };

  const handleDisconnect = async (instanceId: string) => {
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${workspaceId}/whatsapp/instances/${instanceId}/disconnect`
      );
      onRefresh();
    } catch (err) {
      console.error("Erro ao desconectar instância:", err);
    }
  };

  const handleDelete = async (instanceId: string) => {
    if (!window.confirm("Tem certeza que deseja remover esta instância do WhatsApp?")) return;
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${workspaceId}/whatsapp/instances/${instanceId}`
      );
      onRefresh();
    } catch (err) {
      console.error("Erro ao excluir instância:", err);
    }
  };

  const totalRows = filteredInstances.length + filteredCloud.length;

  return (
    <div className="space-y-4">
      <ListingFilters
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Filtrar instância por nome, número ou apikey..."
        tableKey="whatsapp-instances-grid"
        rightSlot={
          createModalOpen === undefined ? (
            <div className="flex items-center gap-1.5">
              <Button
                variant="outline"
                size="sm"
                onClick={onRefresh}
                disabled={loading}
                className="h-8 text-xs gap-1.5"
              >
                <IconRefresh className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
                <span>Atualizar</span>
              </Button>
              <Button
                size="sm"
                onClick={() => setIsCreating(true)}
                className="h-8 text-xs gap-1.5"
              >
                <IconPlus className="h-3.5 w-3.5" />
                <span>Nova Instância</span>
              </Button>
            </div>
          ) : onOpenCreateCloudModal ? (
            <Button
              variant="outline"
              size="sm"
              onClick={onOpenCreateCloudModal}
              className="h-8 text-xs gap-1.5"
            >
              <IconPlus className="h-3.5 w-3.5" />
              <span>Conectar Cloud API</span>
            </Button>
          ) : undefined
        }
      />

      {syncFeedback ? (
        <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3.5 py-2.5 text-xs font-medium text-emerald-700 dark:text-emerald-300">
          {syncFeedback}
        </div>
      ) : null}

      {errorMessage ? (
        <div className="rounded-lg border border-destructive/30 bg-destructive/10 px-3.5 py-2.5 text-xs font-medium text-destructive">
          {errorMessage}
        </div>
      ) : null}

      <DataTableCard tableKey="whatsapp-instances-grid">
        {loading && totalRows === 0 ? (
          <div className="py-12 text-center text-xs text-muted-foreground">
            Carregando conexões do WhatsApp...
          </div>
        ) : totalRows === 0 ? (
          <EmptyState
            icon={<IconBrandWhatsapp className="h-5 w-5" />}
            title="Nenhuma instância encontrada"
            description="Cadastre uma instância WhatsApp QR Code (Whatsmeow) ou Cloud API Oficial."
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
                {filteredInstances.map((inst) => (
                  <WhatsAppInstanceRow
                    key={inst.id}
                    instance={inst}
                    syncing={syncingId === inst.id}
                    updatingObjKey={updatingObjKey}
                    onToggleObjective={handleToggleObjective}
                    onOpenApiHub={onOpenApiHub}
                    onOpenSettings={handleOpenSettings}
                    onPreviewAvatar={handlePreviewAvatar}
                    onConnect={onConnect}
                    onOpenChat={onOpenChat}
                    onNavigateArq={() => navigate("/arq/modulos")}
                    onSync={handleSyncInstance}
                    onDisconnect={handleDisconnect}
                    onDelete={handleDelete}
                  />
                ))}

                {filteredCloud.map((ch) => {
                  const isConnected = ch.status.toLowerCase() === "connected";
                  const isSyncingCh = syncingChannelId === ch.id;
                  return (
                    <tr key={`waba-${ch.id}`} className="hover:bg-muted/30 transition-colors">
                      <td className="px-4 py-3">
                        <div className="font-semibold text-foreground">{ch.name}</div>
                        <div className="text-[11px] text-muted-foreground">
                          WhatsApp Cloud API (Oficial)
                        </div>
                      </td>
                      <td className="px-4 py-3 font-mono text-foreground">
                        {ch.external_account_id}
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap">
                        {renderConnectionStatusDot(isConnected ? "connected" : "disconnected")}
                      </td>
                      <td className="px-4 py-3 text-[11px] text-muted-foreground">
                        Conversa · HSM (24h)
                      </td>
                      <td className="px-4 py-3 font-mono text-muted-foreground">
                        Meta Webhook
                      </td>
                      <td className="px-4 py-3 text-right">
                        <ActionMenu align="right" title={`Ações de ${ch.name}`}>
                          <ActionMenuItem
                            icon={<IconMessageDots size={14} />}
                            label="Caixa de Entrada"
                            onClick={() => onOpenChat(ch.id)}
                          />
                          {onSyncCloudChannel ? (
                            <ActionMenuItem
                              icon={<IconRefresh size={14} />}
                              label={isSyncingCh ? "Sincronizando..." : "Sincronizar"}
                              disabled={isSyncingCh}
                              onClick={() => onSyncCloudChannel(ch.id)}
                            />
                          ) : null}
                          {onDeleteCloudChannel ? (
                            <>
                              <ActionMenuSeparator />
                              <ActionMenuItem
                                icon={<IconTrash size={14} />}
                                label="Remover Conexão"
                                variant="danger"
                                onClick={() => onDeleteCloudChannel(ch.id, ch.name)}
                              />
                            </>
                          ) : null}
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

      <WhatsAppCreateInstanceModal
        open={isCreating}
        workspaceId={workspaceId}
        onClose={() => setIsCreating(false)}
        onCreated={onRefresh}
      />

      <WhatsAppInstanceSettingsModal
        open={Boolean(settingsInstance)}
        workspaceId={workspaceId}
        instance={settingsInstance}
        onClose={() => setSettingsInstance(null)}
        onSaved={() => onRefresh()}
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
