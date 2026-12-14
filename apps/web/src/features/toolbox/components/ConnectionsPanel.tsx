import React, { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  IconAlertTriangle,
  IconBrandGoogle,
  IconBuildingBank,
  IconCheck,
  IconCopy,
  IconPlayerPlay,
  IconRefresh,
  IconTrash,
} from "@tabler/icons-react";
import { ActionMenu, ActionMenuDivider, ActionMenuItem } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { Input } from "@/components/ui/input";
import { ListingFilters } from "@/components/ui/page-header";
import { StatusBadge } from "@/components/ui/status-badge";
import { Switch } from "@/components/ui/switch";
import {
  formatProviderLabel,
  getToolboxErrorMessage,
  toolboxApi,
  toolboxKeys,
} from "../toolboxApi";

export type ToolboxConnectionService = "todas" | "email" | "conta-azul";

interface ConnectionsPanelProps {
  workspaceId: string;
  activeService?: ToolboxConnectionService;
  onStartImportFromConnection: (connectionId: string) => void;
  onStartContaAzulImportFromConnection?: (connectionId: string) => void;
}

export const ConnectionsPanel: React.FC<ConnectionsPanelProps> = ({
  workspaceId,
  activeService = "todas",
  onStartImportFromConnection,
  onStartContaAzulImportFromConnection,
}) => {
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");

  const [clientId, setClientId] = useState("");
  const [clientSecret, setClientSecret] = useState("");
  const [oauthEnabled, setOauthEnabled] = useState(true);
  const [copiedUri, setCopiedUri] = useState(false);

  const [caClientId, setCaClientId] = useState("");
  const [caClientSecret, setCaClientSecret] = useState("");
  const [caOauthEnabled, setCaOauthEnabled] = useState(true);
  const [copiedCaUri, setCopiedCaUri] = useState(false);

  const [feedbackMsg, setFeedbackMsg] = useState<string | null>(null);

  const showMail = activeService === "todas" || activeService === "email";
  const showContaAzul = activeService === "todas" || activeService === "conta-azul";

  const connectionsQuery = useQuery({
    queryKey: toolboxKeys.connections(workspaceId),
    queryFn: () => toolboxApi.listConnections(workspaceId),
    enabled: Boolean(workspaceId) && showMail,
  });

  const caConnectionsQuery = useQuery({
    queryKey: toolboxKeys.contaAzulConnections(workspaceId),
    queryFn: () => toolboxApi.listContaAzulConnections(workspaceId),
    enabled: Boolean(workspaceId) && showContaAzul,
  });

  const oauthConfigQuery = useQuery({
    queryKey: toolboxKeys.oauthConfig(workspaceId),
    queryFn: () => toolboxApi.getGoogleOAuthConfig(workspaceId),
    enabled: Boolean(workspaceId) && activeService === "email",
  });

  const caOauthConfigQuery = useQuery({
    queryKey: toolboxKeys.contaAzulOAuthConfig(workspaceId),
    queryFn: () => toolboxApi.getContaAzulOAuthConfig(workspaceId),
    enabled: Boolean(workspaceId) && activeService === "conta-azul",
  });

  const saveOAuthMutation = useMutation({
    mutationFn: () =>
      toolboxApi.updateGoogleOAuthConfig(workspaceId, {
        client_id: clientId.trim(),
        client_secret: clientSecret.trim() || undefined,
        is_enabled: oauthEnabled,
      }),
    onSuccess: () => {
      setClientSecret("");
      setFeedbackMsg("Configuração Google OAuth 2.0 salva com sucesso.");
      queryClient.invalidateQueries({ queryKey: toolboxKeys.oauthConfig(workspaceId) });
    },
  });

  const saveCaOAuthMutation = useMutation({
    mutationFn: () =>
      toolboxApi.updateContaAzulOAuthConfig(workspaceId, {
        client_id: caClientId.trim(),
        client_secret: caClientSecret.trim() || undefined,
        is_enabled: caOauthEnabled,
      }),
    onSuccess: () => {
      setCaClientSecret("");
      setFeedbackMsg("Configuração Conta Azul OAuth 2.0 salva com sucesso.");
      queryClient.invalidateQueries({ queryKey: toolboxKeys.contaAzulOAuthConfig(workspaceId) });
    },
  });

  const testMailMutation = useMutation({
    mutationFn: (connId: string) => toolboxApi.testConnection(workspaceId, connId),
    onSuccess: (res) => {
      setFeedbackMsg(res.message);
      queryClient.invalidateQueries({ queryKey: toolboxKeys.connections(workspaceId) });
    },
  });

  const deleteMailMutation = useMutation({
    mutationFn: (connId: string) => toolboxApi.deleteConnection(workspaceId, connId),
    onSuccess: () => {
      setFeedbackMsg("Conexão de e-mail removida e credenciais apagadas com segurança.");
      queryClient.invalidateQueries({ queryKey: toolboxKeys.connections(workspaceId) });
    },
  });

  const testCaMutation = useMutation({
    mutationFn: (connId: string) => toolboxApi.testContaAzulConnection(workspaceId, connId),
    onSuccess: (res) => {
      setFeedbackMsg(res.message);
      queryClient.invalidateQueries({ queryKey: toolboxKeys.contaAzulConnections(workspaceId) });
    },
  });

  const deleteCaMutation = useMutation({
    mutationFn: (connId: string) => toolboxApi.deleteContaAzulConnection(workspaceId, connId),
    onSuccess: () => {
      setFeedbackMsg("Conexão Conta Azul removida e tokens apagados com segurança.");
      queryClient.invalidateQueries({ queryKey: toolboxKeys.contaAzulConnections(workspaceId) });
    },
  });

  const mailConnections = useMemo(
    () => (Array.isArray(connectionsQuery.data) ? connectionsQuery.data : []),
    [connectionsQuery.data]
  );
  const caConnections = useMemo(
    () => (Array.isArray(caConnectionsQuery.data) ? caConnectionsQuery.data : []),
    [caConnectionsQuery.data]
  );
  const oauthCfg = oauthConfigQuery.data;
  const caOauthCfg = caOauthConfigQuery.data;

  const mailErr = showMail && connectionsQuery.isError ? connectionsQuery.error : null;
  const caErr = showContaAzul && caConnectionsQuery.isError ? caConnectionsQuery.error : null;
  const googleCfgErr =
    activeService === "email" && oauthConfigQuery.isError ? oauthConfigQuery.error : null;
  const caCfgErr =
    activeService === "conta-azul" && caOauthConfigQuery.isError ? caOauthConfigQuery.error : null;
  const firstError = mailErr || caErr || googleCfgErr || caCfgErr;
  const hasLoadError = Boolean(firstError);
  const connectionsBlocked =
    activeService === "email"
      ? connectionsQuery.isError
      : activeService === "conta-azul"
        ? caConnectionsQuery.isError
        : connectionsQuery.isError && caConnectionsQuery.isError;

  const unifiedRows = useMemo(() => {
    const q = search.trim().toLowerCase();
    const all = [
      ...(showMail ? mailConnections : []).map((c) => ({
        kind: "email" as const,
        id: c.id,
        name: c.name,
        subtitle: c.source_email,
        provider: c.provider,
        status: c.status,
        metaLabel: `${Array.isArray(c.folders) ? c.folders.length : 0} pasta(s)`,
      })),
      ...(showContaAzul ? caConnections : []).map((c) => ({
        kind: "conta_azul" as const,
        id: c.id,
        name: c.name,
        subtitle: c.company_name || "API v2 Conta Azul",
        provider: c.provider,
        status: c.status,
        metaLabel: "ERP Financeiro",
      })),
    ];
    return all.filter((row) => {
      if (!q) return true;
      return (
        row.name.toLowerCase().includes(q) ||
        row.subtitle.toLowerCase().includes(q) ||
        formatProviderLabel(row.provider).toLowerCase().includes(q)
      );
    });
  }, [showMail, showContaAzul, mailConnections, caConnections, search]);

  const handleCopyRedirectUri = () => {
    if (!oauthCfg?.redirect_uri) return;
    navigator.clipboard?.writeText(oauthCfg.redirect_uri);
    setCopiedUri(true);
    setTimeout(() => setCopiedUri(false), 2000);
  };

  const handleCopyCaRedirectUri = () => {
    if (!caOauthCfg?.redirect_uri) return;
    navigator.clipboard?.writeText(caOauthCfg.redirect_uri);
    setCopiedCaUri(true);
    setTimeout(() => setCopiedCaUri(false), 2000);
  };

  return (
    <div className="space-y-5">
      {feedbackMsg && (
        <div className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-foreground">
          {feedbackMsg}
        </div>
      )}

      <ListingFilters
        searchValue={search}
        onSearchChange={setSearch}
        searchPlaceholder={
          activeService === "email"
            ? "Buscar conexão de e-mail..."
            : activeService === "conta-azul"
              ? "Buscar empresa Conta Azul..."
              : "Buscar por nome, e-mail ou empresa..."
        }
      />

      {hasLoadError && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2.5 text-xs text-destructive"
        >
          <div className="flex items-center gap-2">
            <IconAlertTriangle size={16} className="shrink-0" />
            <span>
              {getToolboxErrorMessage(
                firstError,
                "Não foi possível carregar as conexões e configurações OAuth."
              )}
            </span>
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => {
              if (showMail && connectionsQuery.isError) connectionsQuery.refetch();
              if (showContaAzul && caConnectionsQuery.isError) caConnectionsQuery.refetch();
              if (activeService === "email" && oauthConfigQuery.isError) oauthConfigQuery.refetch();
              if (activeService === "conta-azul" && caOauthConfigQuery.isError) {
                caOauthConfigQuery.refetch();
              }
            }}
          >
            Tentar novamente
          </Button>
        </div>
      )}

      {!connectionsBlocked && unifiedRows.length === 0 ? (
        <EmptyState
          title={
            activeService === "email"
              ? "Nenhuma conexão de e-mail autenticada"
              : activeService === "conta-azul"
                ? "Nenhuma empresa Conta Azul conectada"
                : "Nenhuma conexão autenticada"
          }
          description={
            activeService === "email"
              ? "Conecte uma conta Google Workspace, Gmail ou IMAP para iniciar importações de e-mail."
              : activeService === "conta-azul"
                ? "Conecte uma empresa via OAuth 2.0 para importar Pessoas e Finanças do Conta Azul."
                : "Conecte uma conta Google/IMAP ou uma empresa do Conta Azul para iniciar importações."
          }
        />
      ) : connectionsBlocked && unifiedRows.length === 0 ? null : (
        <DataTableCard tableKey="toolbox-connections">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-border bg-muted/40 text-[11px] uppercase text-muted-foreground">
              <tr>
                <th className="px-4 py-2.5">Conexão</th>
                <th className="px-4 py-2.5">Provedor</th>
                <th className="px-4 py-2.5">Status</th>
                <th className="px-4 py-2.5">Detalhes</th>
                <th className="px-4 py-2.5 text-right">Ações</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {unifiedRows.map((conn) => (
                <tr key={`${conn.kind}-${conn.id}`} className="hover:bg-muted/30">
                  <td className="px-4 py-3">
                    <div className="font-medium text-foreground">{conn.name}</div>
                    <div className="text-[11px] text-muted-foreground">{conn.subtitle}</div>
                  </td>
                  <td className="px-4 py-3 text-muted-foreground">
                    {formatProviderLabel(conn.provider)}
                  </td>
                  <td className="px-4 py-3">
                    <StatusBadge
                      variant={conn.status === "connected" ? "success" : "danger"}
                      dot
                    >
                      {conn.status === "connected" ? "Conectado" : "Erro"}
                    </StatusBadge>
                  </td>
                  <td className="px-4 py-3 text-muted-foreground">{conn.metaLabel}</td>
                  <td className="px-4 py-3 text-right">
                    <ActionMenu>
                      <ActionMenuItem
                        icon={<IconPlayerPlay size={14} />}
                        label="Nova Importação"
                        onClick={() => {
                          if (conn.kind === "conta_azul") {
                            onStartContaAzulImportFromConnection?.(conn.id);
                          } else {
                            onStartImportFromConnection(conn.id);
                          }
                        }}
                      />
                      <ActionMenuItem
                        icon={<IconRefresh size={14} />}
                        label="Testar Conexão"
                        onClick={() => {
                          if (conn.kind === "conta_azul") {
                            testCaMutation.mutate(conn.id);
                          } else {
                            testMailMutation.mutate(conn.id);
                          }
                        }}
                      />
                      <ActionMenuDivider />
                      <ActionMenuItem
                        icon={<IconTrash size={14} />}
                        label="Excluir Credenciais"
                        variant="danger"
                        onClick={() => {
                          if (conn.kind === "conta_azul") {
                            deleteCaMutation.mutate(conn.id);
                          } else {
                            deleteMailMutation.mutate(conn.id);
                          }
                        }}
                      />
                    </ActionMenu>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </DataTableCard>
      )}

      {activeService === "email" && (
        <div className="rounded-lg border border-border bg-card p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
            <div className="flex items-center gap-2.5">
              <IconBrandGoogle size={20} className="text-primary" stroke={1.75} />
              <div>
                <h2 className="text-sm font-semibold text-foreground">
                  Credenciais Google OAuth 2.0 do Workspace
                </h2>
                <p className="text-xs text-muted-foreground">
                  Configure um app OAuth próprio (ideal como app Interno no Google Workspace para
                  evitar verificação externa).
                </p>
              </div>
            </div>
            <StatusBadge variant={oauthCfg?.effective_configured ? "success" : "neutral"} dot>
              {oauthCfg?.effective_configured ? "Ativo" : "Não configurado"}
            </StatusBadge>
          </div>

          {oauthCfg?.redirect_uri && (
            <div className="space-y-1">
              <label className="text-xs font-medium text-foreground">
                Redirect URI autorizada (copie para o Google Cloud Console)
              </label>
              <div className="flex items-center gap-2">
                <Input readOnly value={oauthCfg.redirect_uri} className="font-mono text-xs" />
                <Button type="button" variant="outline" size="sm" onClick={handleCopyRedirectUri}>
                  {copiedUri ? <IconCheck size={14} /> : <IconCopy size={14} />}
                </Button>
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="space-y-1">
              <label className="text-xs font-medium text-foreground">Google Client ID</label>
              <Input
                placeholder={
                  oauthCfg?.client_id_preview || "123456789-xxxx.apps.googleusercontent.com"
                }
                value={clientId}
                onChange={(e) => setClientId(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-medium text-foreground">
                Google Client Secret{" "}
                {oauthCfg?.workspace_override_configured ? "(opcional ao atualizar)" : ""}
              </label>
              <Input
                type="password"
                placeholder="GOCSPX-..."
                value={clientSecret}
                onChange={(e) => setClientSecret(e.target.value)}
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <label className="flex items-center gap-2 text-xs text-foreground">
              <Switch checked={oauthEnabled} onCheckedChange={setOauthEnabled} />
              <span>Usar credenciais OAuth deste workspace</span>
            </label>
            <Button
              type="button"
              size="sm"
              disabled={saveOAuthMutation.isPending || !clientId.trim()}
              onClick={() => saveOAuthMutation.mutate()}
            >
              {saveOAuthMutation.isPending ? "Salvando..." : "Salvar"}
            </Button>
          </div>
        </div>
      )}

      {activeService === "conta-azul" && (
        <div className="rounded-lg border border-border bg-card p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
            <div className="flex items-center gap-2.5">
              <IconBuildingBank size={20} className="text-primary" stroke={1.75} />
              <div>
                <h2 className="text-sm font-semibold text-foreground">
                  Credenciais Conta Azul OAuth 2.0 (API v2)
                </h2>
                <p className="text-xs text-muted-foreground">
                  Configure o Client ID e Secret do seu aplicativo no Portal de Desenvolvedores do
                  Conta Azul (ou use as credenciais globais do servidor).
                </p>
              </div>
            </div>
            <StatusBadge variant={caOauthCfg?.effective_configured ? "success" : "neutral"} dot>
              {caOauthCfg?.effective_configured ? "Ativo" : "Não configurado"}
            </StatusBadge>
          </div>

          {caOauthCfg?.redirect_uri && (
            <div className="space-y-1">
              <label className="text-xs font-medium text-foreground">
                Redirect URI autorizada (copie para o Portal Conta Azul)
              </label>
              <div className="flex items-center gap-2">
                <Input readOnly value={caOauthCfg.redirect_uri} className="font-mono text-xs" />
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={handleCopyCaRedirectUri}
                >
                  {copiedCaUri ? <IconCheck size={14} /> : <IconCopy size={14} />}
                </Button>
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="space-y-1">
              <label className="text-xs font-medium text-foreground">Conta Azul Client ID</label>
              <Input
                placeholder={caOauthCfg?.client_id_preview || "Client ID do aplicativo Conta Azul"}
                value={caClientId}
                onChange={(e) => setCaClientId(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-medium text-foreground">
                Conta Azul Client Secret{" "}
                {caOauthCfg?.workspace_override_configured ? "(opcional ao atualizar)" : ""}
              </label>
              <Input
                type="password"
                placeholder="Client Secret do aplicativo Conta Azul"
                value={caClientSecret}
                onChange={(e) => setCaClientSecret(e.target.value)}
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <label className="flex items-center gap-2 text-xs text-foreground">
              <Switch checked={caOauthEnabled} onCheckedChange={setCaOauthEnabled} />
              <span>Usar credenciais Conta Azul deste workspace</span>
            </label>
            <Button
              type="button"
              size="sm"
              disabled={saveCaOAuthMutation.isPending || !caClientId.trim()}
              onClick={() => saveCaOAuthMutation.mutate()}
            >
              {saveCaOAuthMutation.isPending ? "Salvando..." : "Salvar"}
            </Button>
          </div>
        </div>
      )}
    </div>
  );
};
