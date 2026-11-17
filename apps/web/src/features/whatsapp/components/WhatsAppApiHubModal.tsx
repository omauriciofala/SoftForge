import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  IconCheck,
  IconCode,
  IconCopy,
  IconDatabase,
  IconEye,
  IconEyeOff,
  IconHistory,
  IconKey,
  IconPlayerPlay,
  IconPlus,
  IconRefresh,
  IconTrash,
  IconWebhook,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { Modal } from "@/components/ui/modal";
import { Switch } from "@/components/ui/switch";
import type {
  WhatsAppInstance,
  WhatsAppInstanceWebhook,
  WhatsAppWebhookDelivery,
} from "../types";

export type ApiHubModalTab = "credentials" | "webhooks" | "media";

interface WhatsAppApiHubModalProps {
  open: boolean;
  workspaceId: string;
  instance: WhatsAppInstance | null;
  initialTab?: ApiHubModalTab;
  onClose: () => void;
  onUpdated: () => void;
}

const AVAILABLE_EVENT_OPTIONS = [
  { id: "ALL", label: "Todos os eventos (ALL)" },
  { id: "MESSAGE", label: "Mensagens Recebidas" },
  { id: "SEND_MESSAGE", label: "Mensagens Enviadas" },
  { id: "READ_RECEIPT", label: "Confirmações de Leitura" },
  { id: "PRESENCE", label: "Digitando / Gravando" },
  { id: "HISTORY_SYNC", label: "Sincronização de Histórico" },
  { id: "CONNECTION", label: "Status de Conexão" },
  { id: "GROUP", label: "Grupos" },
  { id: "QRCODE", label: "QR Code" },
  { id: "PICTURE", label: "Foto de Perfil" },
];

export const WhatsAppApiHubModal: React.FC<WhatsAppApiHubModalProps> = ({
  open,
  workspaceId,
  instance,
  initialTab = "credentials",
  onClose,
  onUpdated,
}) => {
  const [activeTab, setActiveTab] = useState<ApiHubModalTab>(initialTab);
  const [currentKey, setCurrentKey] = useState<string>("");
  const [currentPrefix, setCurrentPrefix] = useState<string>("");
  const [revealKey, setRevealKey] = useState(false);
  const [copiedField, setCopiedField] = useState<string | null>(null);
  const [rotatingKey, setRotatingKey] = useState(false);

  const [webhooks, setWebhooks] = useState<WhatsAppInstanceWebhook[]>([]);
  const [loadingWebhooks, setLoadingWebhooks] = useState(false);
  const [whName, setWhName] = useState("");
  const [whUrl, setWhUrl] = useState("");
  const [whEvents, setWhEvents] = useState<string[]>(["ALL"]);
  const [savingWebhook, setSavingWebhook] = useState(false);

  const [testingId, setTestingId] = useState<string | null>(null);
  const [selectedLogsWhId, setSelectedLogsWhId] = useState<string | null>(null);
  const [deliveries, setDeliveries] = useState<WhatsAppWebhookDelivery[]>([]);
  const [loadingDeliveries, setLoadingDeliveries] = useState(false);

  const [feedback, setFeedback] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const prevSessionKeyRef = useRef<string>("");
  const copyTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const baseUrl =
    typeof window !== "undefined" ? `${window.location.origin}/api/wa` : "/api/wa";

  const instanceId = instance?.id;
  const instanceApiKey = instance?.api_key || "";
  const instanceApiKeyPrefix = instance?.api_key_prefix || "";

  useEffect(() => {
    return () => {
      if (copyTimerRef.current) {
        clearTimeout(copyTimerRef.current);
      }
    };
  }, []);

  const loadWebhooks = useCallback(async () => {
    if (!instanceId) return;
    setLoadingWebhooks(true);
    try {
      const res = await AXIOS_INSTANCE.get<WhatsAppInstanceWebhook[]>(
        `/api/v1/workspaces/${workspaceId}/whatsapp/instances/${instanceId}/webhooks`
      );
      setWebhooks(res.data);
    } catch (err) {
      console.error("Erro ao carregar assinaturas Multi-Webhook:", err);
    } finally {
      setLoadingWebhooks(false);
    }
  }, [workspaceId, instanceId]);

  useEffect(() => {
    const sessionKey = open && instanceId ? `${instanceId}` : "";
    if (!sessionKey) {
      prevSessionKeyRef.current = "";
      return;
    }

    if (prevSessionKeyRef.current !== sessionKey) {
      prevSessionKeyRef.current = sessionKey;
      setActiveTab(initialTab);
      setCurrentKey(instanceApiKey);
      setCurrentPrefix(instanceApiKeyPrefix);
      setRevealKey(false);
      setFeedback(null);
      setErrorMsg(null);
      setSelectedLogsWhId(null);
      setDeliveries([]);
      loadWebhooks();
    } else {
      if (instanceApiKey) {
        setCurrentKey(instanceApiKey);
      }
      if (instanceApiKeyPrefix) {
        setCurrentPrefix(instanceApiKeyPrefix);
      }
    }
  }, [open, instanceId, instanceApiKey, instanceApiKeyPrefix, initialTab, loadWebhooks]);

  if (!instance) return null;

  const copyText = (field: string, value: string) => {
    if (!value) return;
    navigator.clipboard.writeText(value).catch(() => {});
    setCopiedField(field);
    if (copyTimerRef.current) {
      clearTimeout(copyTimerRef.current);
    }
    copyTimerRef.current = setTimeout(() => setCopiedField(null), 2000);
  };

  const handleRotateKey = async () => {
    if (
      !window.confirm(
        "Rotacionar a apikey invalidará imediatamente a chave atual nos sistemas externos conectados. Deseja continuar?"
      )
    ) {
      return;
    }
    setRotatingKey(true);
    setFeedback(null);
    setErrorMsg(null);
    try {
      const res = await AXIOS_INSTANCE.post<{
        instance_id: string;
        api_key_prefix: string;
        api_key: string;
      }>(
        `/api/v1/workspaces/${workspaceId}/whatsapp/instances/${instance.id}/rotate-key`
      );
      setCurrentKey(res.data.api_key);
      setCurrentPrefix(res.data.api_key_prefix);
      setRevealKey(true);
      setFeedback("Nova apikey gerada com sucesso. Atualize os sistemas consumidores.");
      onUpdated();
    } catch (err: unknown) {
      const apiErr = err as { response?: { data?: { message?: string } } };
      setErrorMsg(apiErr.response?.data?.message || "Não foi possível rotacionar a apikey.");
    } finally {
      setRotatingKey(false);
    }
  };

  const toggleEventOption = (evId: string) => {
    if (evId === "ALL") {
      setWhEvents(["ALL"]);
      return;
    }
    setWhEvents((prev) => {
      const withoutAll = prev.filter((item) => item !== "ALL");
      if (withoutAll.includes(evId)) {
        const next = withoutAll.filter((item) => item !== evId);
        return next.length === 0 ? ["ALL"] : next;
      }
      return [...withoutAll, evId];
    });
  };

  const handleAddWebhook = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!whUrl.trim()) return;
    setSavingWebhook(true);
    setFeedback(null);
    setErrorMsg(null);
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${workspaceId}/whatsapp/instances/${instance.id}/webhooks`,
        {
          name: whName.trim() || "Sistema Externo",
          url: whUrl.trim(),
          subscribed_events: whEvents,
          is_active: true,
        }
      );
      setWhName("");
      setWhUrl("");
      setWhEvents(["ALL"]);
      setFeedback("Sistema assinante registrado no Fan-Out desta instância.");
      await loadWebhooks();
      onUpdated();
    } catch (err: unknown) {
      const apiErr = err as { response?: { data?: { message?: string } } };
      setErrorMsg(
        apiErr.response?.data?.message || "Erro ao registrar webhook assinante."
      );
    } finally {
      setSavingWebhook(false);
    }
  };

  const handleToggleWebhookActive = async (
    wh: WhatsAppInstanceWebhook,
    checked: boolean
  ) => {
    try {
      await AXIOS_INSTANCE.patch(
        `/api/v1/workspaces/${workspaceId}/whatsapp/instances/${instance.id}/webhooks/${wh.id}`,
        { is_active: checked }
      );
      await loadWebhooks();
    } catch (err) {
      console.error("Erro ao alternar status do webhook:", err);
    }
  };

  const handleDeleteWebhook = async (wh: WhatsAppInstanceWebhook) => {
    if (!window.confirm(`Remover o webhook "${wh.name}" (${wh.url})?`)) return;
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${workspaceId}/whatsapp/instances/${instance.id}/webhooks/${wh.id}`
      );
      if (selectedLogsWhId === wh.id) {
        setSelectedLogsWhId(null);
        setDeliveries([]);
      }
      await loadWebhooks();
      onUpdated();
    } catch (err) {
      console.error("Erro ao excluir webhook:", err);
    }
  };

  const handleTestWebhook = async (wh: WhatsAppInstanceWebhook) => {
    setTestingId(wh.id);
    setFeedback(null);
    setErrorMsg(null);
    try {
      const res = await AXIOS_INSTANCE.post<WhatsAppWebhookDelivery>(
        `/api/v1/workspaces/${workspaceId}/whatsapp/instances/${instance.id}/webhooks/${wh.id}/test`
      );
      const d = res.data;
      if (d.status === "success") {
        setFeedback(
          `Ping entregue com sucesso para "${wh.name}" (HTTP ${d.response_status_code || 200}).`
        );
      } else {
        setErrorMsg(
          `Falha ao entregar ping para "${wh.name}": ${d.error_message || "erro de conexão"}.`
        );
      }
      await loadWebhooks();
      if (selectedLogsWhId === wh.id) {
        await handleViewDeliveries(wh.id);
      }
    } catch (err: unknown) {
      const apiErr = err as { response?: { data?: { message?: string } } };
      setErrorMsg(apiErr.response?.data?.message || "Erro ao disparar ping de teste.");
    } finally {
      setTestingId(null);
    }
  };

  const handleViewDeliveries = async (whId: string) => {
    if (selectedLogsWhId === whId && deliveries.length > 0 && !testingId) {
      setSelectedLogsWhId(null);
      setDeliveries([]);
      return;
    }
    setSelectedLogsWhId(whId);
    setLoadingDeliveries(true);
    try {
      const res = await AXIOS_INSTANCE.get<WhatsAppWebhookDelivery[]>(
        `/api/v1/workspaces/${workspaceId}/whatsapp/instances/${instance.id}/webhooks/${whId}/deliveries?limit=15`
      );
      setDeliveries(res.data);
    } catch (err) {
      console.error("Erro ao carregar entregas:", err);
    } finally {
      setLoadingDeliveries(false);
    }
  };

  const snippetDisplayKey = currentKey
    ? revealKey
      ? currentKey
      : `${currentPrefix || currentKey.slice(0, 14)}••••••••`
    : "<SUA_APIKEY>";

  const buildCurlSnippet = (keyToken: string) => `curl -s "${baseUrl}/instance/status" \\
  -H "apikey: ${keyToken}"

curl -s -X POST "${baseUrl}/send/text" \\
  -H "apikey: ${keyToken}" \\
  -H "Content-Type: application/json" \\
  -d '{"number":"5511999998888","text":"Olá via SoftForge WhatsApp API!"}'

# Repositório Único de Mídias (deduplicação SHA-256 + streaming Range + vínculo Zero-Cópia)
curl -s "${baseUrl}/data/media?limit=20&media_type=image" \\
  -H "apikey: ${keyToken}"

curl -s -X POST "${baseUrl}/data/media/ARQ-0001/links" \\
  -H "apikey: ${keyToken}" \\
  -H "Content-Type: application/json" \\
  -d '{"module_key":"tickets","context_group":"chamados","context_id":"TKT-104","context_label":"Chamado #104"}'`;

  const curlSnippet = buildCurlSnippet(snippetDisplayKey);
  const copyableCurlSnippet = buildCurlSnippet(currentKey || "<SUA_APIKEY>");

  const tabBar = (
    <div
      role="tablist"
      aria-label="Seções do API Hub e Webhooks"
      className="flex flex-wrap items-center gap-1"
    >
      <button
        id="tab-apihub-credentials"
        type="button"
        role="tab"
        aria-selected={activeTab === "credentials"}
        aria-controls="panel-apihub-credentials"
        onClick={() => setActiveTab("credentials")}
        className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
          activeTab === "credentials"
            ? "bg-background text-primary border border-border shadow-2xs"
            : "text-muted-foreground hover:text-foreground"
        }`}
      >
        <IconKey size={14} />
        <span>1. Credenciais</span>
      </button>

      <button
        id="tab-apihub-webhooks"
        type="button"
        role="tab"
        aria-selected={activeTab === "webhooks"}
        aria-controls="panel-apihub-webhooks"
        onClick={() => setActiveTab("webhooks")}
        className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
          activeTab === "webhooks"
            ? "bg-background text-primary border border-border shadow-2xs"
            : "text-muted-foreground hover:text-foreground"
        }`}
      >
        <IconWebhook size={14} />
        <span>2. Webhooks & Logs ({webhooks.length})</span>
      </button>

      <button
        id="tab-apihub-media"
        type="button"
        role="tab"
        aria-selected={activeTab === "media"}
        aria-controls="panel-apihub-media"
        onClick={() => setActiveTab("media")}
        className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
          activeTab === "media"
            ? "bg-background text-primary border border-border shadow-2xs"
            : "text-muted-foreground hover:text-foreground"
        }`}
      >
        <IconDatabase size={14} />
        <span>3. Repositório de Mídias & cURL</span>
      </button>
    </div>
  );

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="lg"
      icon={<IconWebhook size={18} />}
      title={`API Hub & Webhooks — ${instance.name}`}
      subtitle="Credenciais M2M, assinantes Multi-Webhook e Repositório Único."
      subHeader={tabBar}
      footer={
        <div className="flex w-full items-center justify-between gap-3">
          <span className="text-xs text-muted-foreground">
            SoftForge WhatsApp API — consumo via apikey e Multi-Webhook Fan-Out.
          </span>
          <Button variant="outline" size="sm" onClick={onClose}>
            Fechar
          </Button>
        </div>
      }
    >
      <div className="space-y-4">
        {feedback && (
          <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3.5 py-2 text-xs font-medium text-emerald-700 dark:text-emerald-300">
            {feedback}
          </div>
        )}
        {errorMsg && (
          <div className="rounded-lg border border-destructive/30 bg-destructive/10 px-3.5 py-2 text-xs font-medium text-destructive">
            {errorMsg}
          </div>
        )}

        {/* ABA 1: CREDENCIAIS */}
        {activeTab === "credentials" && (
          <section
            id="panel-apihub-credentials"
            role="tabpanel"
            aria-labelledby="tab-apihub-credentials"
            className="space-y-4"
          >
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <div>
                <h4 className="text-sm font-semibold text-foreground">
                  Credenciais Dedicadas da Instância
                </h4>
                <p className="text-xs text-muted-foreground mt-0.5">
                  Conecte sistemas externos, automações ou forks usando o Base URL e o cabeçalho{" "}
                  <code className="font-mono text-foreground">apikey</code>.
                </p>
              </div>
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={rotatingKey}
                onClick={handleRotateKey}
                className="text-xs shrink-0"
              >
                <IconRefresh
                  size={14}
                  className={`mr-1.5 ${rotatingKey ? "animate-spin" : ""}`}
                />
                {rotatingKey ? "Rotacionando..." : "Rotacionar Chave"}
              </Button>
            </div>

            <div className="space-y-3 rounded-lg border border-border bg-muted/20 p-4">
              <div className="space-y-1">
                <label className="text-[11px] font-medium text-muted-foreground block">
                  Base URL do Hub (HTTP REST)
                </label>
                <div className="flex items-center gap-1.5">
                  <code className="flex-1 rounded-md border border-border bg-background px-3 py-2 font-mono text-xs text-foreground truncate">
                    {baseUrl}
                  </code>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => copyText("base_url", baseUrl)}
                    title="Copiar Base URL"
                    aria-label="Copiar Base URL"
                  >
                    {copiedField === "base_url" ? (
                      <IconCheck size={14} className="text-emerald-600" />
                    ) : (
                      <IconCopy size={14} />
                    )}
                  </Button>
                </div>
              </div>

              <div className="space-y-1">
                <label className="text-[11px] font-medium text-muted-foreground block">
                  Chave da Instância (cabeçalho apikey)
                </label>
                <div className="flex items-center gap-1.5">
                  <code className="flex-1 rounded-md border border-border bg-background px-3 py-2 font-mono text-xs text-foreground truncate">
                    {currentKey
                      ? revealKey
                        ? currentKey
                        : `${currentPrefix || currentKey.slice(0, 14)}••••••••••••••••`
                      : currentPrefix || "Restrito ao papel do usuário"}
                  </code>
                  {currentKey ? (
                    <>
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        onClick={() => setRevealKey((v) => !v)}
                        title={revealKey ? "Ocultar chave" : "Revelar chave"}
                        aria-label={revealKey ? "Ocultar chave" : "Revelar chave"}
                      >
                        {revealKey ? <IconEyeOff size={14} /> : <IconEye size={14} />}
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => copyText("api_key", currentKey)}
                        title="Copiar apikey"
                        aria-label="Copiar apikey"
                      >
                        {copiedField === "api_key" ? (
                          <IconCheck size={14} className="text-emerald-600" />
                        ) : (
                          <IconCopy size={14} />
                        )}
                      </Button>
                    </>
                  ) : null}
                </div>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-xs">
              <div className="rounded-md border border-border bg-card px-3 py-2">
                <span className="text-[11px] text-muted-foreground block">Número Pareado</span>
                <span className="font-mono font-semibold text-foreground">
                  {instance.phone_number ? `+${instance.phone_number}` : "Não pareado"}
                </span>
              </div>
              <div className="rounded-md border border-border bg-card px-3 py-2">
                <span className="text-[11px] text-muted-foreground block">API Externa</span>
                <span className="font-medium text-foreground">
                  {instance.enable_external_api !== false ? "Habilitada" : "Suspensa"}
                </span>
              </div>
              <div className="rounded-md border border-border bg-card px-3 py-2">
                <span className="text-[11px] text-muted-foreground block">Webhooks Ativos</span>
                <span className="font-mono font-semibold text-foreground">
                  {webhooks.filter((w) => w.is_active).length} / {webhooks.length}
                </span>
              </div>
            </div>
          </section>
        )}

        {/* ABA 2: WEBHOOKS & LOGS */}
        {activeTab === "webhooks" && (
          <section
            id="panel-apihub-webhooks"
            role="tabpanel"
            aria-labelledby="tab-apihub-webhooks"
            className="space-y-3.5"
          >
            <form
              onSubmit={handleAddWebhook}
              className="rounded-lg border border-border bg-muted/20 p-3.5 space-y-2.5"
            >
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                <ClearableInput
                  aria-label="Sistema assinante"
                  placeholder="Sistema (ex: Conversa, RDO)"
                  value={whName}
                  onChange={(e) => setWhName(e.target.value)}
                  onClear={() => setWhName("")}
                />
                <div className="sm:col-span-2 flex items-center gap-2">
                  <div className="flex-1">
                    <ClearableInput
                      type="url"
                      aria-label="URL do webhook assinante"
                      placeholder="https://sistema.redepronta.com/api/webhooks/whatsapp"
                      value={whUrl}
                      onChange={(e) => setWhUrl(e.target.value)}
                      onClear={() => setWhUrl("")}
                    />
                  </div>
                  <Button
                    type="submit"
                    size="sm"
                    disabled={savingWebhook || !whUrl.trim()}
                    className="shrink-0"
                  >
                    <IconPlus size={14} className="mr-1" />
                    {savingWebhook ? "Salvando..." : "Adicionar"}
                  </Button>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-1.5">
                {AVAILABLE_EVENT_OPTIONS.map((opt) => {
                  const selected = whEvents.includes(opt.id);
                  return (
                    <button
                      key={opt.id}
                      type="button"
                      aria-pressed={selected}
                      onClick={() => toggleEventOption(opt.id)}
                      className={`rounded-md border px-2 py-0.5 text-[11px] font-medium transition-colors ${
                        selected
                          ? "border-primary bg-primary/10 text-primary"
                          : "border-border bg-background text-muted-foreground hover:text-foreground"
                      }`}
                    >
                      {opt.label}
                    </button>
                  );
                })}
              </div>
            </form>

            {loadingWebhooks ? (
              <div className="py-6 text-center text-xs text-muted-foreground">
                Carregando assinaturas de webhook...
              </div>
            ) : webhooks.length === 0 ? (
              <div className="rounded-lg border border-dashed border-border bg-muted/10 p-6 text-center text-xs text-muted-foreground">
                Nenhum webhook externo registrado. Sistemas que chamarem{" "}
                <code className="font-mono text-foreground">POST /api/wa/instance/connect</code>{" "}
                aparecerão automaticamente aqui.
              </div>
            ) : (
              <div className="rounded-lg border border-border bg-card divide-y divide-border">
                {webhooks.map((wh) => {
                  const isLogsOpen = selectedLogsWhId === wh.id;
                  const statusOk =
                    wh.last_status_code !== null &&
                    wh.last_status_code >= 200 &&
                    wh.last_status_code < 300;
                  return (
                    <div key={wh.id} className="p-3 space-y-2">
                      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                        <div className="min-w-0 space-y-0.5">
                          <div className="flex items-center gap-2 flex-wrap">
                            <span className="text-xs font-semibold text-foreground">
                              {wh.name}
                            </span>
                            <span className="font-mono text-[11px] text-muted-foreground">
                              [{wh.subscribed_events.join(", ")}]
                            </span>
                            {wh.last_status_code !== null && (
                              <span
                                className={`text-[11px] font-mono ${
                                  statusOk ? "text-emerald-600" : "text-destructive"
                                }`}
                              >
                                • HTTP {wh.last_status_code}
                              </span>
                            )}
                          </div>
                          <p className="font-mono text-xs text-muted-foreground truncate">
                            {wh.url}
                          </p>
                        </div>

                        <div className="flex items-center gap-1.5 shrink-0">
                          <Switch
                            size="sm"
                            checked={wh.is_active}
                            onCheckedChange={(checked) =>
                              handleToggleWebhookActive(wh, checked)
                            }
                            aria-label={`Ativar webhook ${wh.name}`}
                          />
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            disabled={testingId === wh.id}
                            onClick={() => handleTestWebhook(wh)}
                            className="h-7 px-2 text-[11px]"
                            title="Enviar evento de teste"
                          >
                            <IconPlayerPlay size={12} className="mr-1" />
                            {testingId === wh.id ? "Testando..." : "Testar"}
                          </Button>
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            onClick={() => handleViewDeliveries(wh.id)}
                            className="h-7 px-2 text-[11px]"
                            title="Ver entregas recentes"
                          >
                            <IconHistory size={12} className="mr-1" />
                            Logs
                          </Button>
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            onClick={() => handleDeleteWebhook(wh)}
                            className="h-7 w-7 p-0 text-muted-foreground hover:text-destructive"
                            title={`Remover assinatura ${wh.name}`}
                            aria-label={`Remover assinatura ${wh.name}`}
                          >
                            <IconTrash size={14} />
                          </Button>
                        </div>
                      </div>

                      {isLogsOpen && (
                        <div className="rounded-md border border-border bg-muted/20 p-2.5 space-y-1.5">
                          <div className="text-[11px] font-semibold text-foreground">
                            Últimas entregas HTTP ({deliveries.length})
                          </div>
                          {loadingDeliveries ? (
                            <p className="text-[11px] text-muted-foreground">
                              Carregando histórico...
                            </p>
                          ) : deliveries.length === 0 ? (
                            <p className="text-[11px] text-muted-foreground">
                              Nenhuma entrega registrada ainda.
                            </p>
                          ) : (
                            <div className="space-y-1">
                              {deliveries.map((d) => (
                                <div
                                  key={d.id}
                                  className="flex items-center justify-between gap-2 rounded bg-background px-2.5 py-1 text-[11px] border border-border/60"
                                >
                                  <div className="flex items-center gap-2 min-w-0">
                                    <span
                                      className={`h-2 w-2 rounded-full shrink-0 ${
                                        d.status === "success"
                                          ? "bg-emerald-500"
                                          : "bg-destructive"
                                      }`}
                                    />
                                    <span className="font-mono font-medium text-foreground">
                                      {d.event_type}
                                    </span>
                                    <span className="text-muted-foreground truncate">
                                      {d.error_message ||
                                        d.response_excerpt ||
                                        "Entregue"}
                                    </span>
                                  </div>
                                  <span className="font-mono text-muted-foreground shrink-0">
                                    HTTP {d.response_status_code ?? "ERR"} • #{d.attempt} •{" "}
                                    {new Date(d.created_at).toLocaleTimeString("pt-BR")}
                                  </span>
                                </div>
                              ))}
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </section>
        )}

        {/* ABA 3: REPOSITÓRIO DE MÍDIAS & cURL */}
        {activeTab === "media" && (
          <section
            id="panel-apihub-media"
            role="tabpanel"
            aria-labelledby="tab-apihub-media"
            className="space-y-4"
          >
            <div className="rounded-lg border border-border bg-muted/20 p-3.5 space-y-2.5">
              <div>
                <h4 className="text-sm font-semibold text-foreground flex items-center gap-1.5">
                  <IconDatabase size={16} className="text-emerald-600" />
                  Repositório Único de Mídias na API (Arquivos · ARQ-XXXX)
                </h4>
                <p className="text-xs text-muted-foreground mt-0.5">
                  Deduplicação por SHA-256, streaming HTTP Range (206), ETag (304), miniatura WebP (?thumb=1) e URL assinada temporária nos webhooks (softforge.media.signed_url).
                </p>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-[11px] font-mono">
                <div className="rounded border border-border bg-background px-2.5 py-1.5 text-foreground">
                  GET /api/wa/data/media/by-sha256/&#123;sha256&#125;
                </div>
                <div className="rounded border border-border bg-background px-2.5 py-1.5 text-foreground">
                  POST /api/wa/data/media (multipart | base64)
                </div>
                <div className="rounded border border-border bg-background px-2.5 py-1.5 text-foreground">
                  GET /api/wa/data/media/&#123;ARQ-XXXX&#125;?thumb=1
                </div>
                <div className="rounded border border-border bg-background px-2.5 py-1.5 text-foreground">
                  POST /api/wa/data/media/&#123;ARQ-XXXX&#125;/links
                </div>
              </div>
            </div>

            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <h4 className="text-sm font-semibold text-foreground flex items-center gap-1.5">
                  <IconCode size={16} className="text-primary" />
                  Exemplos HTTP / cURL
                </h4>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => copyText("curl", copyableCurlSnippet)}
                >
                  {copiedField === "curl" ? (
                    <IconCheck size={14} className="mr-1 text-emerald-600" />
                  ) : (
                    <IconCopy size={14} />
                  )}
                  Copiar exemplos
                </Button>
              </div>
              <pre className="rounded-lg border border-border bg-muted/40 p-3 font-mono text-[11px] text-foreground whitespace-pre-wrap break-words leading-relaxed">
                {curlSnippet}
              </pre>
            </div>
          </section>
        )}
      </div>
    </Modal>
  );
};
