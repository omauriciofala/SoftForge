import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  IconBrandGoogle,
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
import { StatusBadge } from "@/components/ui/status-badge";
import { Switch } from "@/components/ui/switch";
import { formatProviderLabel, toolboxApi, toolboxKeys } from "../toolboxApi";

interface ConnectionsPanelProps {
  workspaceId: string;
  onStartImportFromConnection: (connectionId: string) => void;
}

export const ConnectionsPanel: React.FC<ConnectionsPanelProps> = ({
  workspaceId,
  onStartImportFromConnection,
}) => {
  const queryClient = useQueryClient();
  const [clientId, setClientId] = useState("");
  const [clientSecret, setClientSecret] = useState("");
  const [oauthEnabled, setOauthEnabled] = useState(true);
  const [copiedUri, setCopiedUri] = useState(false);
  const [feedbackMsg, setFeedbackMsg] = useState<string | null>(null);

  const connectionsQuery = useQuery({
    queryKey: toolboxKeys.connections(workspaceId),
    queryFn: () => toolboxApi.listConnections(workspaceId),
    enabled: Boolean(workspaceId),
  });

  const oauthConfigQuery = useQuery({
    queryKey: toolboxKeys.oauthConfig(workspaceId),
    queryFn: () => toolboxApi.getGoogleOAuthConfig(workspaceId),
    enabled: Boolean(workspaceId),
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

  const testMutation = useMutation({
    mutationFn: (connId: string) => toolboxApi.testConnection(workspaceId, connId),
    onSuccess: (res) => {
      setFeedbackMsg(res.message);
      queryClient.invalidateQueries({ queryKey: toolboxKeys.connections(workspaceId) });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (connId: string) => toolboxApi.deleteConnection(workspaceId, connId),
    onSuccess: () => {
      setFeedbackMsg("Conexão removida e credenciais apagadas com segurança.");
      queryClient.invalidateQueries({ queryKey: toolboxKeys.connections(workspaceId) });
    },
  });

  const connections = connectionsQuery.data || [];
  const oauthCfg = oauthConfigQuery.data;

  const handleCopyRedirectUri = () => {
    if (!oauthCfg?.redirect_uri) return;
    navigator.clipboard?.writeText(oauthCfg.redirect_uri);
    setCopiedUri(true);
    setTimeout(() => setCopiedUri(false), 2000);
  };

  return (
    <div className="space-y-5">
      {feedbackMsg && (
        <div className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-foreground">
          {feedbackMsg}
        </div>
      )}

      {connections.length === 0 ? (
        <EmptyState
          title="Nenhuma conexão autenticada"
          description="Adicione uma conta Google Workspace via OAuth 2.0 ou IMAP + Senha de App para iniciar migrações."
        />
      ) : (
        <DataTableCard tableKey="toolbox-connections">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-border bg-muted/40 text-[11px] uppercase text-muted-foreground">
              <tr>
                <th className="px-4 py-2.5">Conexão</th>
                <th className="px-4 py-2.5">Provedor</th>
                <th className="px-4 py-2.5">Status</th>
                <th className="px-4 py-2.5">Pastas</th>
                <th className="px-4 py-2.5 text-right">Ações</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {connections.map((conn) => (
                <tr key={conn.id} className="hover:bg-muted/30">
                  <td className="px-4 py-3">
                    <div className="font-medium text-foreground">{conn.name}</div>
                    <div className="text-[11px] text-muted-foreground">{conn.source_email}</div>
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
                  <td className="px-4 py-3 text-muted-foreground">{conn.folders.length}</td>
                  <td className="px-4 py-3 text-right">
                    <ActionMenu>
                      <ActionMenuItem
                        icon={<IconPlayerPlay size={14} />}
                        label="Nova Importação"
                        onClick={() => onStartImportFromConnection(conn.id)}
                      />
                      <ActionMenuItem
                        icon={<IconRefresh size={14} />}
                        label="Testar Conexão"
                        onClick={() => testMutation.mutate(conn.id)}
                      />
                      <ActionMenuDivider />
                      <ActionMenuItem
                        icon={<IconTrash size={14} />}
                        label="Excluir Credenciais"
                        variant="danger"
                        onClick={() => deleteMutation.mutate(conn.id)}
                      />
                    </ActionMenu>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </DataTableCard>
      )}

      <div className="rounded-lg border border-border bg-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
          <div className="flex items-center gap-2.5">
            <IconBrandGoogle size={20} className="text-primary" stroke={1.75} />
            <div>
              <h2 className="text-sm font-semibold text-foreground">
                Credenciais Google OAuth 2.0 do Workspace
              </h2>
              <p className="text-xs text-muted-foreground">
                Configure um app OAuth próprio (ideal como app Interno no Google Workspace para evitar
                verificação externa).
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
              placeholder={oauthCfg?.client_id_preview || "123456789-xxxx.apps.googleusercontent.com"}
              value={clientId}
              onChange={(e) => setClientId(e.target.value)}
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-medium text-foreground">
              Google Client Secret {oauthCfg?.workspace_override_configured ? "(opcional ao atualizar)" : ""}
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
    </div>
  );
};
