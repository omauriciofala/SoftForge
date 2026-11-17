import React, { useState } from "react";
import {
  IconBrandWhatsapp,
  IconDatabase,
  IconFolders,
  IconMessageDots,
  IconPlus,
  IconQrcode,
  IconRefresh,
  IconRobot,
  IconTrash,
  IconUnlink,
  IconWebhook,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { Switch } from "@/components/ui/switch";
import { useRouter } from "@/core/router";
import type { WhatsAppInstance } from "../types";

interface WhatsAppInstancesTabProps {
  instances: WhatsAppInstance[];
  workspaceId: string;
  loading: boolean;
  onRefresh: () => void;
  onConnect: (instance: WhatsAppInstance) => void;
  onOpenChat: (instanceId: string) => void;
  onOpenApiHub: (instance: WhatsAppInstance) => void;
}

export const WhatsAppInstancesTab: React.FC<WhatsAppInstancesTabProps> = ({
  instances,
  workspaceId,
  loading,
  onRefresh,
  onConnect,
  onOpenChat,
  onOpenApiHub,
}) => {
  const { navigate } = useRouter();
  const [isCreating, setIsCreating] = useState(false);
  const [newInstanceName, setNewInstanceName] = useState("");
  const [newPhone, setNewPhone] = useState("");
  const [newEnableConversa, setNewEnableConversa] = useState(true);
  const [newEnableExternalApi, setNewEnableExternalApi] = useState(true);
  const [newEnableAgentic, setNewEnableAgentic] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [syncingId, setSyncingId] = useState<string | null>(null);
  const [updatingObjKey, setUpdatingObjKey] = useState<string | null>(null);
  const [syncFeedback, setSyncFeedback] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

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
          ? ` e ${history_requests_sent} lote(s) de histórico solicitados ao celular (chegam automaticamente em segundo plano)`
          : "";
      setSyncFeedback(
        `Sincronização concluída: ${gateway_contacts} contato(s), ${gateway_groups} grupo(s), ${backfilled_messages} mensagem(ns) espelhada(s)${historyNote}.`
      );
      onRefresh();
    } catch (err: unknown) {
      console.error("Erro ao sincronizar instância:", err);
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
      setIsCreating(false);
      onRefresh();
    } catch (err: unknown) {
      console.error("Erro ao criar instância do WhatsApp:", err);
      const apiErr = err as { response?: { data?: { message?: string } }; message?: string };
      setErrorMessage(apiErr.response?.data?.message || apiErr.message || "Erro ao salvar instância");
    } finally {
      setSubmitting(false);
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

  const renderStatusPill = (status: string, phone: string | null) => {
    if (status === "connected") {
      return (
        <span className="inline-flex items-center gap-1.5 rounded-md border border-emerald-500/20 bg-emerald-500/10 px-2.5 py-1 text-xs font-medium text-emerald-600 dark:text-emerald-400">
          <span className="h-2 w-2 rounded-full bg-emerald-500" />
          Conectado {phone ? `(+${phone})` : ""}
        </span>
      );
    }
    if (status === "qr_ready") {
      return (
        <span className="inline-flex items-center gap-1.5 rounded-md border border-amber-500/20 bg-amber-500/10 px-2.5 py-1 text-xs font-medium text-amber-600 dark:text-amber-400">
          <span className="h-2 w-2 rounded-full bg-amber-500 animate-pulse" />
          Aguardando Leitura
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1.5 rounded-md border border-border bg-muted px-2.5 py-1 text-xs font-medium text-muted-foreground">
        <span className="h-2 w-2 rounded-full bg-muted-foreground/40" />
        Desconectado
      </span>
    );
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold tracking-tight text-foreground">
            Instâncias do WhatsApp API Hub
          </h2>
          <p className="text-sm text-muted-foreground">
            Gerencie sessões whatsmeow (PostgreSQL) com chave de API dedicada e Multi-Webhook Fan-Out.
          </p>
        </div>

        <div className="flex items-center space-x-2">
          <Button
            variant="outline"
            size="sm"
            onClick={onRefresh}
            disabled={loading}
            className="text-xs gap-1.5"
          >
            <IconRefresh className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            <span>Atualizar</span>
          </Button>
          <Button
            size="sm"
            onClick={() => setIsCreating(!isCreating)}
            className="text-xs gap-1.5"
          >
            <IconPlus className="h-4 w-4" />
            <span>Nova Instância</span>
          </Button>
        </div>
      </div>

      {syncFeedback && (
        <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-xs font-medium text-emerald-700 dark:text-emerald-300">
          {syncFeedback}
        </div>
      )}

      {isCreating && (
        <Card className="border-primary/30 bg-card shadow-sm">
          <CardHeader className="pb-3">
            <CardTitle className="text-sm font-semibold">Adicionar Nova Instância</CardTitle>
            <CardDescription className="text-xs">
              Crie uma instância para conectar um número comercial via QR Code e expor via /api/wa.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleCreateInstance} className="space-y-3">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="space-y-1">
                  <label className="text-xs font-normal text-muted-foreground">
                    Nome da Instância *
                  </label>
                  <ClearableInput
                    placeholder="Ex: Atendimento Comercial, SAC, Alertas"
                    value={newInstanceName}
                    onChange={(e) => setNewInstanceName(e.target.value)}
                    onClear={() => setNewInstanceName("")}
                    required
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-xs font-normal text-muted-foreground">
                    Telefone (Opcional - preenchido ao ler o QR)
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
                <div className="text-xs font-semibold text-foreground">
                  Objetivos do Motor SoftForge WhatsApp API
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-xs">
                  <div className="flex items-center justify-between gap-3 rounded-md border border-border/70 bg-background px-3 py-2">
                    <div className="min-w-0">
                      <span className="font-medium text-foreground block">
                        Acervo Único em Arquivos (ARQ-XXXX)
                      </span>
                      <span className="text-[11px] text-muted-foreground block">
                        Sempre ativo — deduplicação SHA-256 e preservação
                      </span>
                    </div>
                    <Switch
                      checked={true}
                      onCheckedChange={() => {}}
                      disabled
                      aria-label="Acervo Único em Arquivos sempre ativo"
                    />
                  </div>
                  <div className="flex items-center justify-between gap-3 rounded-md border border-border/70 bg-background px-3 py-2">
                    <div className="min-w-0">
                      <span className="font-medium text-foreground block">
                        1. Conversação & OmniChannel
                      </span>
                      <span className="text-[11px] text-muted-foreground block">
                        Caixa de Entrada, Grupos, Negócios, Tickets e Agenda
                      </span>
                    </div>
                    <Switch
                      checked={newEnableConversa}
                      onCheckedChange={setNewEnableConversa}
                      aria-label="Habilitar Conversação e OmniChannel na nova instância"
                    />
                  </div>
                  <div className="flex items-center justify-between gap-3 rounded-md border border-border/70 bg-background px-3 py-2">
                    <div className="min-w-0">
                      <span className="font-medium text-foreground block">
                        2. API & Webhooks Externos (/api/wa)
                      </span>
                      <span className="text-[11px] text-muted-foreground block">
                        Consumo M2M via apikey e Multi-Webhook Fan-Out
                      </span>
                    </div>
                    <Switch
                      checked={newEnableExternalApi}
                      onCheckedChange={setNewEnableExternalApi}
                      aria-label="Habilitar API e Webhooks Externos na nova instância"
                    />
                  </div>
                  <div className="flex items-center justify-between gap-3 rounded-md border border-border/70 bg-background px-3 py-2">
                    <div className="min-w-0">
                      <span className="font-medium text-foreground block">
                        3. Agêntico pelo WhatsApp (Futuro)
                      </span>
                      <span className="text-[11px] text-muted-foreground block">
                        Slot preparado para operação autônoma de agentes IA
                      </span>
                    </div>
                    <Switch
                      checked={newEnableAgentic}
                      onCheckedChange={setNewEnableAgentic}
                      aria-label="Preparar slot Agêntico pelo WhatsApp na nova instância"
                    />
                  </div>
                </div>
              </div>
              {errorMessage && (
                <div className="p-2 text-xs rounded-md bg-destructive/10 text-destructive border border-destructive/20">
                  {errorMessage}
                </div>
              )}
              <div className="flex justify-end space-x-2 pt-2">
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => setIsCreating(false)}
                  className="text-xs"
                >
                  Cancelar
                </Button>
                <Button
                  type="submit"
                  size="sm"
                  disabled={submitting || !newInstanceName.trim()}
                  className="text-xs"
                >
                  {submitting ? "Salvando..." : "Salvar"}
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      {instances.length === 0 && !loading ? (
        <Card className="border-dashed border-border bg-muted/10 p-12 text-center">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-emerald-500/10 text-emerald-600 mb-3">
            <IconBrandWhatsapp className="h-6 w-6" />
          </div>
          <h3 className="text-base font-semibold text-foreground">Nenhuma instância cadastrada</h3>
          <p className="text-xs text-muted-foreground mt-1 max-w-sm mx-auto">
            Crie sua primeira instância do WhatsApp para parear via QR Code e disponibilizar a API Hub central.
          </p>
          <Button
            size="sm"
            onClick={() => setIsCreating(true)}
            className="mt-4 text-xs"
          >
            <IconPlus className="h-4 w-4 mr-1" />
            Criar Instância Agora
          </Button>
        </Card>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          {instances.map((inst) => (
            <Card
              key={inst.id}
              className="border-border bg-card shadow-sm hover:shadow-md transition-shadow flex flex-col justify-between"
            >
              <CardHeader className="pb-3">
                <div className="flex items-start justify-between gap-3">
                  <div className="space-y-1 min-w-0">
                    <CardTitle className="text-base font-semibold text-foreground truncate">
                      {inst.name}
                    </CardTitle>
                    <p className="text-xs text-muted-foreground font-mono truncate">
                      {inst.api_key_prefix
                        ? `apikey: ${inst.api_key_prefix}`
                        : `ID: ${inst.id}`}
                    </p>
                  </div>
                  <div className="shrink-0">
                    {renderStatusPill(inst.status, inst.phone_number)}
                  </div>
                </div>
              </CardHeader>

              <CardContent className="space-y-4 pt-0">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 bg-muted/40 p-3 rounded-lg text-xs border border-border/50">
                  <div className="space-y-0.5">
                    <span className="text-[11px] text-muted-foreground block">
                      Telefone Conectado
                    </span>
                    <span className="font-semibold text-foreground font-mono">
                      {inst.phone_number ? `+${inst.phone_number}` : "Aguardando pareamento"}
                    </span>
                  </div>
                  <div className="space-y-0.5 sm:text-right">
                    <span className="text-[11px] text-muted-foreground block">
                      API Hub & Webhooks
                    </span>
                    <span className="font-medium text-foreground">
                      {inst.webhooks_count || 0} assinante(s)
                    </span>
                  </div>
                </div>

                {/* Motor OmniChannel — 3 Objetivos + Repositório Único de Mídias (ADR-0010) */}
                <div className="rounded-lg border border-border/70 bg-muted/20 p-3 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                      Motor OmniChannel & Acervo Único
                    </span>
                    <button
                      type="button"
                      onClick={() => navigate("/arq/modulos")}
                      className="inline-flex items-center gap-1 text-[11px] font-medium text-primary hover:underline"
                    >
                      <IconFolders className="h-3.5 w-3.5" />
                      <span>Repositório ARQ</span>
                    </button>
                  </div>

                  <div className="space-y-1.5 text-xs">
                    <div className="flex items-center justify-between gap-3 rounded-md border border-border/60 bg-background px-2.5 py-1.5">
                      <div className="flex items-center gap-2 min-w-0">
                        <IconDatabase className="h-3.5 w-3.5 text-emerald-600 shrink-0" />
                        <div className="min-w-0">
                          <span className="font-medium text-foreground block truncate">
                            Repositório Único de Mídias (Arquivos)
                          </span>
                          <span className="text-[11px] text-muted-foreground block truncate">
                            Sempre ativo — SHA-256, Range HTTP e acervo protegido
                          </span>
                        </div>
                      </div>
                      <Switch
                        checked={true}
                        onCheckedChange={() => {}}
                        disabled
                        aria-label={`Acervo Único sempre ativo em ${inst.name}`}
                      />
                    </div>

                    <div className="flex items-center justify-between gap-3 rounded-md border border-border/60 bg-background px-2.5 py-1.5">
                      <div className="flex items-center gap-2 min-w-0">
                        <IconMessageDots className="h-3.5 w-3.5 text-primary shrink-0" />
                        <div className="min-w-0">
                          <span className="font-medium text-foreground block truncate">
                            Conversação & OmniChannel
                          </span>
                          <span className="text-[11px] text-muted-foreground block truncate">
                            Conversa, Grupos, Negócios, Tickets e Agendamentos
                          </span>
                        </div>
                      </div>
                      <Switch
                        checked={inst.enable_conversa !== false}
                        disabled={updatingObjKey === `${inst.id}:enable_conversa`}
                        onCheckedChange={(val) =>
                          handleToggleObjective(inst.id, "enable_conversa", val)
                        }
                        aria-label={`Conversação e OmniChannel em ${inst.name}`}
                      />
                    </div>

                    <div className="flex items-center justify-between gap-3 rounded-md border border-border/60 bg-background px-2.5 py-1.5">
                      <div className="flex items-center gap-2 min-w-0">
                        <IconWebhook className="h-3.5 w-3.5 text-primary shrink-0" />
                        <div className="min-w-0">
                          <span className="font-medium text-foreground block truncate">
                            API Externa & Multi-Webhook (/api/wa)
                          </span>
                          <span className="text-[11px] text-muted-foreground block truncate">
                            Consumo M2M via apikey e Fan-Out com URL assinada
                          </span>
                        </div>
                      </div>
                      <Switch
                        checked={inst.enable_external_api !== false}
                        disabled={updatingObjKey === `${inst.id}:enable_external_api`}
                        onCheckedChange={(val) =>
                          handleToggleObjective(inst.id, "enable_external_api", val)
                        }
                        aria-label={`API Externa e Webhooks em ${inst.name}`}
                      />
                    </div>

                    <div className="flex items-center justify-between gap-3 rounded-md border border-border/60 bg-background px-2.5 py-1.5">
                      <div className="flex items-center gap-2 min-w-0">
                        <IconRobot className="h-3.5 w-3.5 text-muted-foreground shrink-0" />
                        <div className="min-w-0">
                          <span className="font-medium text-foreground block truncate">
                            Agêntico pelo WhatsApp (Preparado)
                          </span>
                          <span className="text-[11px] text-muted-foreground block truncate">
                            Reservado para orquestração agêntica futura
                          </span>
                        </div>
                      </div>
                      <Switch
                        checked={Boolean(inst.enable_agentic)}
                        disabled={updatingObjKey === `${inst.id}:enable_agentic`}
                        onCheckedChange={(val) =>
                          handleToggleObjective(inst.id, "enable_agentic", val)
                        }
                        aria-label={`Agêntico pelo WhatsApp em ${inst.name}`}
                      />
                    </div>
                  </div>
                </div>

                <div className="flex items-center justify-between gap-2 pt-3 border-t border-border/60 flex-wrap">
                  <div className="flex items-center gap-2 flex-wrap">
                    {inst.status === "connected" ? (
                      <>
                        {inst.enable_conversa !== false ? (
                          <Button
                            size="sm"
                            className="text-xs gap-1.5"
                            onClick={() => onOpenChat(inst.id)}
                          >
                            <IconMessageDots className="h-3.5 w-3.5 shrink-0" />
                            <span>Caixa de Entrada</span>
                          </Button>
                        ) : (
                          <Button
                            size="sm"
                            variant="outline"
                            className="text-xs gap-1.5"
                            onClick={() => navigate("/arq/modulos")}
                          >
                            <IconFolders className="h-3.5 w-3.5 shrink-0" />
                            <span>Acervo de Mídias</span>
                          </Button>
                        )}
                        <Button
                          variant="outline"
                          size="sm"
                          disabled={syncingId === inst.id}
                          onClick={() => handleSyncInstance(inst.id)}
                          className="text-xs gap-1.5"
                        >
                          <IconRefresh
                            className={`h-3.5 w-3.5 shrink-0 ${syncingId === inst.id ? "animate-spin" : ""}`}
                          />
                          <span>{syncingId === inst.id ? "Sincronizando..." : "Sincronizar"}</span>
                        </Button>
                      </>
                    ) : (
                      <Button
                        size="sm"
                        className="text-xs gap-1.5"
                        onClick={() => onConnect(inst)}
                      >
                        <IconQrcode className="h-3.5 w-3.5 shrink-0" />
                        <span>Conectar QR Code</span>
                      </Button>
                    )}

                    <Button
                      variant="outline"
                      size="sm"
                      className="text-xs gap-1.5"
                      onClick={() => onOpenApiHub(inst)}
                    >
                      <IconWebhook className="h-3.5 w-3.5 shrink-0" />
                      <span>API & Webhooks ({inst.webhooks_count || 0})</span>
                    </Button>
                  </div>

                  <div className="flex items-center gap-1.5 shrink-0">
                    {inst.status === "connected" && (
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => handleDisconnect(inst.id)}
                        className="text-xs gap-1.5 text-amber-600 hover:text-amber-700"
                        title="Desconectar sessão"
                      >
                        <IconUnlink className="h-3.5 w-3.5 shrink-0" />
                        <span className="hidden sm:inline">Desconectar</span>
                      </Button>
                    )}
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => handleDelete(inst.id)}
                      className="text-xs text-muted-foreground hover:text-destructive hover:bg-destructive/10 px-2.5"
                      title="Excluir instância"
                    >
                      <IconTrash className="h-3.5 w-3.5" />
                    </Button>
                  </div>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
};
