import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  IconCheck,
  IconCopy,
  IconEye,
  IconEyeOff,
  IconRefresh,
  IconTrash,
  IconWebhook,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { ActionMenu, ActionMenuItem } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { ListingFilters } from "@/components/ui/listing-filters";
import { ListingHeader } from "@/components/ui/listing-header";
import { Modal } from "@/components/ui/modal";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";

interface WebhookEndpoint {
  id: string;
  url: string;
  description?: string;
  secret: string;
  events: string[];
  is_active: boolean;
  created_at: string;
}

export const WebhooksView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const [endpoints, setEndpoints] = useState<WebhookEndpoint[]>([]);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");
  const [isCreating, setIsCreating] = useState(false);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [revealedSecrets, setRevealedSecrets] = useState<Record<string, boolean>>({});
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const copyTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const [newUrl, setNewUrl] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [newEvents, setNewEvents] = useState("project.created, task.completed");

  const workspaceId = activeWorkspace?.id;

  useEffect(() => {
    return () => {
      if (copyTimerRef.current) {
        clearTimeout(copyTimerRef.current);
      }
    };
  }, []);

  const fetchWebhooks = useCallback(async () => {
    if (!workspaceId) return;
    setLoading(true);
    try {
      const res = await AXIOS_INSTANCE.get<WebhookEndpoint[]>(
        `/api/v1/workspaces/${workspaceId}/webhooks`
      );
      setEndpoints(res.data);
    } catch (err) {
      console.error("Erro ao carregar webhooks:", err);
    } finally {
      setLoading(false);
    }
  }, [workspaceId]);

  useEffect(() => {
    fetchWebhooks();
  }, [fetchWebhooks]);

  const filteredEndpoints = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return endpoints;
    return endpoints.filter(
      (ep) =>
        ep.url.toLowerCase().includes(q) ||
        (ep.description || "").toLowerCase().includes(q) ||
        ep.events.some((ev) => ev.toLowerCase().includes(q))
    );
  }, [endpoints, search]);

  const handleCreateWebhook = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !newUrl.trim()) return;

    const eventsList = newEvents
      .split(",")
      .map((ev) => ev.trim())
      .filter(Boolean);

    setSaving(true);
    setFormError(null);
    try {
      await AXIOS_INSTANCE.post(`/api/v1/workspaces/${workspaceId}/webhooks`, {
        url: newUrl.trim(),
        description: newDesc.trim() || null,
        events: eventsList.length > 0 ? eventsList : ["*"],
      });
      setNewUrl("");
      setNewDesc("");
      setIsCreating(false);
      await fetchWebhooks();
    } catch (err: unknown) {
      const apiErr = err as { response?: { data?: { message?: string } }; message?: string };
      setFormError(
        apiErr.response?.data?.message ||
          "Não foi possível salvar o endpoint de webhook."
      );
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (id: string) => {
    if (!workspaceId) return;
    if (!window.confirm("Tem certeza que deseja remover este endpoint de webhook?")) return;
    try {
      await AXIOS_INSTANCE.delete(`/api/v1/workspaces/${workspaceId}/webhooks/${id}`);
      await fetchWebhooks();
    } catch (err) {
      console.error("Erro ao remover webhook:", err);
    }
  };

  const toggleSecret = (id: string) => {
    setRevealedSecrets((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const copySecret = (id: string, secret: string) => {
    navigator.clipboard.writeText(secret).catch(() => {});
    setCopiedId(id);
    if (copyTimerRef.current) {
      clearTimeout(copyTimerRef.current);
    }
    copyTimerRef.current = setTimeout(() => setCopiedId(null), 2000);
  };

  return (
    <div className="space-y-4">
      <ListingHeader
        title="Webhooks Outbound"
        subtitle="Endpoints externos e disparo de eventos assinados com HMAC."
        primaryActionLabel="Novo Endpoint"
        onPrimaryAction={() => {
          setFormError(null);
          setIsCreating(true);
        }}
        actions={
          <Button
            variant="outline"
            size="sm"
            onClick={fetchWebhooks}
            disabled={loading}
            className="h-8 text-xs gap-1.5"
          >
            <IconRefresh className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            <span>Atualizar</span>
          </Button>
        }
      />

      <ListingFilters
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Filtrar por URL, descrição ou evento..."
        tableKey="webhooks-outbound"
      />

      <DataTableCard tableKey="webhooks-outbound">
        {loading && endpoints.length === 0 ? (
          <div className="py-12 text-center text-xs text-muted-foreground">
            Carregando endpoints...
          </div>
        ) : filteredEndpoints.length === 0 ? (
          <EmptyState
            icon={<IconWebhook className="h-5 w-5" />}
            title="Nenhum endpoint encontrado"
            description="Cadastre um endpoint externo para receber eventos assinados em tempo real."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border bg-muted/40 text-[11px] uppercase tracking-wider text-muted-foreground">
                <tr>
                  <th className="px-4 py-3 font-semibold">URL de Destino</th>
                  <th className="px-4 py-3 font-semibold">Descrição</th>
                  <th className="px-4 py-3 font-semibold">Eventos</th>
                  <th className="px-4 py-3 font-semibold">Segredo HMAC</th>
                  <th className="px-4 py-3 font-semibold">Status</th>
                  <th className="px-4 py-3 text-right font-semibold">Ações</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {filteredEndpoints.map((ep) => {
                  const isSecretVisible = Boolean(revealedSecrets[ep.id]);
                  return (
                    <tr key={ep.id} className="hover:bg-muted/30 transition-colors">
                      <td className="px-4 py-3 font-mono font-medium text-foreground max-w-xs truncate">
                        {ep.url}
                      </td>
                      <td className="px-4 py-3 text-muted-foreground max-w-xs truncate">
                        {ep.description || "—"}
                      </td>
                      <td className="px-4 py-3 font-mono text-[11px] text-muted-foreground max-w-xs truncate">
                        {ep.events.join(", ")}
                      </td>
                      <td className="px-4 py-3">
                        <div className="inline-flex items-center gap-1.5 font-mono text-[11px]">
                          <span className="text-foreground">
                            {isSecretVisible ? ep.secret : "••••••••••••••••"}
                          </span>
                          <button
                            type="button"
                            onClick={() => toggleSecret(ep.id)}
                            className="p-1 text-muted-foreground hover:text-foreground rounded"
                            title={isSecretVisible ? "Ocultar segredo" : "Revelar segredo"}
                            aria-label={
                              isSecretVisible ? "Ocultar segredo HMAC" : "Revelar segredo HMAC"
                            }
                          >
                            {isSecretVisible ? (
                              <IconEyeOff size={13} />
                            ) : (
                              <IconEye size={13} />
                            )}
                          </button>
                          <button
                            type="button"
                            onClick={() => copySecret(ep.id, ep.secret)}
                            className="p-1 text-muted-foreground hover:text-foreground rounded"
                            title="Copiar segredo HMAC"
                            aria-label="Copiar segredo HMAC"
                          >
                            {copiedId === ep.id ? (
                              <IconCheck size={13} className="text-emerald-600" />
                            ) : (
                              <IconCopy size={13} />
                            )}
                          </button>
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <span className="inline-flex items-center gap-1.5 text-xs font-medium">
                          <span
                            className={`h-2 w-2 rounded-full ${
                              ep.is_active ? "bg-emerald-500" : "bg-muted-foreground/40"
                            }`}
                          />
                          <span
                            className={
                              ep.is_active ? "text-foreground" : "text-muted-foreground"
                            }
                          >
                            {ep.is_active ? "Ativo" : "Inativo"}
                          </span>
                        </span>
                      </td>
                      <td className="px-4 py-3 text-right">
                        <ActionMenu align="right" title={`Ações do webhook ${ep.url}`}>
                          <ActionMenuItem
                            icon={<IconCopy size={14} />}
                            label="Copiar Segredo HMAC"
                            onClick={() => copySecret(ep.id, ep.secret)}
                          />
                          <ActionMenuItem
                            icon={<IconTrash size={14} />}
                            label="Remover Endpoint"
                            variant="danger"
                            onClick={() => handleDelete(ep.id)}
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

      <Modal
        open={isCreating}
        onClose={() => {
          setFormError(null);
          setIsCreating(false);
        }}
        size="md"
        icon={<IconWebhook size={18} />}
        title="Novo Endpoint de Webhook"
        subtitle="Requisições HTTP POST assinadas com X-SoftForge-Signature."
        footer={
          <div className="flex w-full items-center justify-end gap-2">
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                setFormError(null);
                setIsCreating(false);
              }}
            >
              Cancelar
            </Button>
            <Button
              type="submit"
              form="create-webhook-form"
              size="sm"
              disabled={saving || !newUrl.trim()}
            >
              {saving ? "Salvando..." : "Salvar"}
            </Button>
          </div>
        }
      >
        <form id="create-webhook-form" onSubmit={handleCreateWebhook} className="space-y-3.5">
          {formError ? (
            <div className="rounded-md border border-destructive/20 bg-destructive/10 p-2 text-xs text-destructive">
              {formError}
            </div>
          ) : null}
          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">
              URL de Destino *
            </label>
            <ClearableInput
              type="url"
              placeholder="https://api.seuservico.com/webhooks"
              value={newUrl}
              onChange={(e) => setNewUrl(e.target.value)}
              onClear={() => setNewUrl("")}
              required
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">
              Descrição (Opcional)
            </label>
            <ClearableInput
              placeholder="Ex: Integração ERP / CI-CD"
              value={newDesc}
              onChange={(e) => setNewDesc(e.target.value)}
              onClear={() => setNewDesc("")}
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">
              Eventos Assinados (separados por vírgula)
            </label>
            <ClearableInput
              value={newEvents}
              onChange={(e) => setNewEvents(e.target.value)}
              onClear={() => setNewEvents("")}
              placeholder="project.created, task.completed"
            />
          </div>
        </form>
      </Modal>
    </div>
  );
};
