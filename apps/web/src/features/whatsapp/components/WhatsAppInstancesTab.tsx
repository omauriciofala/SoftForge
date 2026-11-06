import React, { useState } from "react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import type { WhatsAppInstance } from "../types";
import {
  IconMessageDots,
  IconPlus,
  IconQrcode,
  IconRefresh,
  IconTrash,
  IconUnlink,
} from "@tabler/icons-react";

interface WhatsAppInstancesTabProps {
  instances: WhatsAppInstance[];
  workspaceId: string;
  loading: boolean;
  onRefresh: () => void;
  onConnect: (instance: WhatsAppInstance) => void;
  onOpenChat: (instanceId: string) => void;
}

export const WhatsAppInstancesTab: React.FC<WhatsAppInstancesTabProps> = ({
  instances,
  workspaceId,
  loading,
  onRefresh,
  onConnect,
  onOpenChat,
}) => {
  const [isCreating, setIsCreating] = useState(false);
  const [newInstanceName, setNewInstanceName] = useState("");
  const [newPhone, setNewPhone] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [syncingId, setSyncingId] = useState<string | null>(null);
  const [syncFeedback, setSyncFeedback] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const handleSyncInstance = async (instanceId: string) => {
    setSyncingId(instanceId);
    setSyncFeedback(null);
    setErrorMessage(null);
    try {
      const res = await AXIOS_INSTANCE.post<{
        backfilled_messages: number;
        gateway_groups: number;
        gateway_contacts: number;
      }>(`/api/v1/workspaces/${workspaceId}/whatsapp/instances/${instanceId}/sync`);
      const { backfilled_messages, gateway_groups, gateway_contacts } = res.data;
      setSyncFeedback(
        `Sincronização concluída: ${gateway_contacts} contato(s), ${gateway_groups} grupo(s) e ${backfilled_messages} mensagem(ns) sincronizados com a Caixa de Entrada e Grupos.`
      );
      onRefresh();
    } catch (err) {
      console.error("Erro ao sincronizar instância:", err);
      setErrorMessage("Falha ao sincronizar conversas e grupos da instância.");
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
      });
      setNewInstanceName("");
      setNewPhone("");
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

  const getStatusBadge = (status: string, phone: string | null) => {
    switch (status) {
      case "connected":
        return (
          <div className="flex items-center space-x-2">
            <span className="flex h-2.5 w-2.5 relative">
              <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75" />
              <span className="relative inline-flex rounded-full h-2.5 w-2.5 bg-emerald-500" />
            </span>
            <Badge className="bg-emerald-500/10 text-emerald-600 border border-emerald-500/20 text-xs">
              Conectado {phone ? `(+${phone})` : ""}
            </Badge>
          </div>
        );
      case "qr_ready":
        return (
          <div className="flex items-center space-x-2">
            <span className="h-2 w-2 rounded-full bg-amber-500 animate-pulse" />
            <Badge className="bg-amber-500/10 text-amber-600 border border-amber-500/20 text-xs">
              Aguardando Leitura
            </Badge>
          </div>
        );
      default:
        return (
          <div className="flex items-center space-x-2">
            <span className="h-2 w-2 rounded-full bg-muted-foreground/40" />
            <Badge variant="outline" className="text-muted-foreground text-xs">
              Desconectado
            </Badge>
          </div>
        );
    }
  };

  return (
    <div className="space-y-6">
      {/* Top action bar */}
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold tracking-tight text-foreground">
            Instâncias do WhatsApp
          </h2>
          <p className="text-sm text-muted-foreground">
            Gerencie múltiplos números conectados via microserviço whatsmeow (Go).
          </p>
        </div>

        <div className="flex items-center space-x-2">
          <Button
            variant="outline"
            size="sm"
            onClick={onRefresh}
            disabled={loading}
            className="text-xs space-x-1"
          >
            <IconRefresh className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            <span>Atualizar</span>
          </Button>
          <Button
            size="sm"
            onClick={() => setIsCreating(!isCreating)}
            className="text-xs bg-emerald-600 hover:bg-emerald-700 text-white space-x-1 shadow-sm"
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

      {/* Formulário de Criação Rápida */}
      {isCreating && (
        <Card className="border-emerald-500/30 bg-card shadow-md animate-in slide-in-from-top-2 duration-200">
          <CardHeader className="pb-3">
            <CardTitle className="text-sm font-semibold">Adicionar Nova Instância</CardTitle>
            <CardDescription className="text-xs">
              Crie uma instância para conectar um número comercial via QR Code.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleCreateInstance} className="space-y-3">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="space-y-1">
                  <label className="text-xs font-normal text-muted-foreground">
                    Nome da Instância *
                  </label>
                  <Input
                    placeholder="Ex: Atendimento Comercial, SAC, Alertas"
                    value={newInstanceName}
                    onChange={(e) => setNewInstanceName(e.target.value)}
                    required
                    className="text-xs h-9"
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-xs font-normal text-muted-foreground">
                    Telefone (Opcional - preenchido ao ler o QR)
                  </label>
                  <Input
                    placeholder="Ex: +5511999998888"
                    value={newPhone}
                    onChange={(e) => setNewPhone(e.target.value)}
                    className="text-xs h-9"
                  />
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
                  className="text-xs bg-emerald-600 hover:bg-emerald-700 text-white"
                >
                  {submitting ? "Criando..." : "Salvar Instância"}
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      {/* Grid de Instâncias */}
      {instances.length === 0 && !loading ? (
        <Card className="border-dashed border-border bg-muted/10 p-12 text-center">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-emerald-500/10 text-emerald-600 mb-3">
            <IconBrandWhatsappIcon className="h-6 w-6" />
          </div>
          <h3 className="text-base font-semibold text-foreground">Nenhuma instância cadastrada</h3>
          <p className="text-xs text-muted-foreground mt-1 max-w-sm mx-auto">
            Crie sua primeira instância do WhatsApp para gerar o QR Code e começar a testar envio e
            recebimento em tempo real.
          </p>
          <Button
            size="sm"
            onClick={() => setIsCreating(true)}
            className="mt-4 bg-emerald-600 hover:bg-emerald-700 text-white text-xs"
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
                      ID: {inst.id}
                    </p>
                  </div>
                  <div className="shrink-0">
                    {getStatusBadge(inst.status, inst.phone_number)}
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
                      Criado em
                    </span>
                    <span className="font-medium text-foreground">
                      {new Date(inst.created_at).toLocaleDateString("pt-BR")}
                    </span>
                  </div>
                </div>

                {/* Ações da Instância */}
                <div className="flex items-center justify-between gap-2 pt-3 border-t border-border/60">
                  {inst.status === "connected" ? (
                    <>
                      <div className="flex items-center gap-2 flex-1 min-w-0">
                        <Button
                          size="sm"
                          className="bg-emerald-600 hover:bg-emerald-700 text-white text-xs gap-1.5 px-3.5"
                          onClick={() => onOpenChat(inst.id)}
                        >
                          <IconMessageDots className="h-3.5 w-3.5 shrink-0" />
                          <span>Caixa de Entrada</span>
                        </Button>
                        <Button
                          variant="outline"
                          size="sm"
                          disabled={syncingId === inst.id}
                          onClick={() => handleSyncInstance(inst.id)}
                          className="text-xs gap-1.5 px-3"
                          title="Sincronizar contatos, conversas e grupos para o Conversa"
                        >
                          <IconRefresh
                            className={`h-3.5 w-3.5 shrink-0 ${syncingId === inst.id ? "animate-spin" : ""}`}
                          />
                          <span>{syncingId === inst.id ? "Sincronizando..." : "Sincronizar"}</span>
                        </Button>
                      </div>
                      <div className="flex items-center gap-1.5 shrink-0">
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => handleDisconnect(inst.id)}
                          className="text-xs gap-1.5 text-amber-600 hover:text-amber-700 hover:bg-amber-50 dark:hover:bg-amber-950/20"
                          title="Desconectar sessão"
                        >
                          <IconUnlink className="h-3.5 w-3.5 shrink-0" />
                          <span className="hidden sm:inline">Desconectar</span>
                        </Button>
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
                    </>
                  ) : (
                    <>
                      <Button
                        size="sm"
                        className="flex-1 bg-emerald-600 hover:bg-emerald-700 text-white text-xs gap-1.5 shadow-sm"
                        onClick={() => onConnect(inst)}
                      >
                        <IconQrcode className="h-3.5 w-3.5 shrink-0" />
                        <span>Conectar QR Code</span>
                      </Button>

                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => handleDelete(inst.id)}
                        className="text-xs text-muted-foreground hover:text-destructive hover:bg-destructive/10 px-2.5 shrink-0"
                        title="Excluir instância"
                      >
                        <IconTrash className="h-3.5 w-3.5" />
                      </Button>
                    </>
                  )}
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
};

const IconBrandWhatsappIcon: React.FC<{ className?: string }> = ({ className }) => (
  <svg
    viewBox="0 0 24 24"
    width="24"
    height="24"
    stroke="currentColor"
    strokeWidth="2"
    fill="none"
    strokeLinecap="round"
    strokeLinejoin="round"
    className={className}
  >
    <path d="M3 21l1.65 -3.8a9 9 0 1 1 3.4 2.9l-5.05 .9" />
    <path d="M9 10a.5 .5 0 0 0 1 0v-1a.5 .5 0 0 0 -1 0v1a5 5 0 0 0 5 5h1a.5 .5 0 0 0 0 -1h-1a.5 .5 0 0 0 0 1" />
  </svg>
);
