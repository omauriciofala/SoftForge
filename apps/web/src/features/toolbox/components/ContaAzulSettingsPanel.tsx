import React, { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  IconAlertTriangle,
  IconBuildingBank,
  IconCheck,
  IconChevronDown,
  IconChevronRight,
  IconCopy,
  IconExternalLink,
  IconKey,
  IconPlayerPlay,
  IconPlugConnected,
  IconRefresh,
  IconShieldLock,
  IconTrash,
} from "@tabler/icons-react";
import { ActionMenu, ActionMenuDivider, ActionMenuItem } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { Input } from "@/components/ui/input";
import { ListingFilters } from "@/components/ui/page-header";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { StatusBadge } from "@/components/ui/status-badge";
import { Switch } from "@/components/ui/switch";
import {
  DEFAULT_CONTA_AZUL_CAPABILITIES,
  formatProviderLabel,
  getToolboxErrorMessage,
  resolveContaAzulCapabilities,
  toolboxApi,
  toolboxKeys,
  type ToolboxContaAzulCapabilities,
} from "../toolboxApi";
import { ContaAzulAttachmentsPanel } from "./ContaAzulAttachmentsPanel";
import { ContaAzulJobsPanel } from "./ContaAzulJobsPanel";
import { SecretInput } from "./SecretInput";

export type ContaAzulTab = "conexao" | "importacoes" | "anexos";

interface ContaAzulSettingsPanelProps {
  workspaceId: string;
  activeTab?: ContaAzulTab;
  onTabChange?: (tab: ContaAzulTab) => void;
  onStartContaAzulImportFromConnection?: (connectionId?: string) => void;
}

const MODULE_ITEMS: Array<{
  key: keyof Pick<
    ToolboxContaAzulCapabilities,
    | "import_pessoas"
    | "import_accounts"
    | "import_categories"
    | "import_cost_centers"
    | "import_payables"
    | "import_receivables"
    | "import_transfers"
  >;
  label: string;
  description: string;
}> = [
  {
    key: "import_pessoas",
    label: "Pessoas",
    description: "Clientes, fornecedores e transportadoras.",
  },
  {
    key: "import_accounts",
    label: "Contas Financeiras",
    description: "Contas correntes, caixas e carteiras.",
  },
  {
    key: "import_categories",
    label: "Categorias Financeiras",
    description: "Plano de contas de receitas e despesas.",
  },
  {
    key: "import_cost_centers",
    label: "Centros de Custo",
    description: "Estrutura de rateio departamental.",
  },
  {
    key: "import_payables",
    label: "Contas a Pagar",
    description: "Parcelas, rateios e baixas de despesas.",
  },
  {
    key: "import_receivables",
    label: "Contas a Receber",
    description: "Parcelas, rateios e baixas de receitas.",
  },
  {
    key: "import_transfers",
    label: "Transferências entre Contas",
    description: "Movimentações internas efetivadas entre contas bancárias e caixas.",
  },
];

const OPERATION_ITEMS: Array<{
  key: keyof Pick<
    ToolboxContaAzulCapabilities,
    "allow_import" | "allow_delta_sync" | "allow_reconcile_balances" | "allow_revert"
  >;
  label: string;
  description: string;
}> = [
  {
    key: "allow_import",
    label: "Importação de Dados",
    description: "Permite gerar prévias, criar e retomar importações.",
  },
  {
    key: "allow_delta_sync",
    label: "Sincronização Delta",
    description: "Permite reexecutar jobs concluídos para capturar novidades.",
  },
  {
    key: "allow_reconcile_balances",
    label: "Reconciliação de Saldos",
    description: "Ajusta saldo inicial das contas com base nas baixas importadas.",
  },
  {
    key: "allow_revert",
    label: "Reversão de Importações",
    description: "Permite desfazer registros criados que não foram editados.",
  },
];

export const ContaAzulSettingsPanel: React.FC<ContaAzulSettingsPanelProps> = ({
  workspaceId,
  activeTab: controlledTab,
  onTabChange,
  onStartContaAzulImportFromConnection,
}) => {
  const queryClient = useQueryClient();
  const [internalTab, setInternalTab] = useState<ContaAzulTab>("conexao");
  const activeTab = controlledTab ?? internalTab;
  const setTab = (next: ContaAzulTab) => {
    setInternalTab(next);
    onTabChange?.(next);
  };

  const [caClientId, setCaClientId] = useState("");
  const [caClientSecret, setCaClientSecret] = useState("");
  const [caRevealedSnapshot, setCaRevealedSnapshot] = useState<string | null>(null);
  const [caOauthEnabled, setCaOauthEnabled] = useState(false);
  const [capabilities, setCapabilities] = useState<ToolboxContaAzulCapabilities>(
    DEFAULT_CONTA_AZUL_CAPABILITIES
  );
  const [secretResetKey, setSecretResetKey] = useState(0);
  const [copiedCaUri, setCopiedCaUri] = useState(false);

  const [newCompanyName, setNewCompanyName] = useState("");
  const [showManualTokenForm, setShowManualTokenForm] = useState(false);
  const [manualCompanyName, setManualCompanyName] = useState("");
  const [manualAccessToken, setManualAccessToken] = useState("");
  const [manualRefreshToken, setManualRefreshToken] = useState("");
  const [manualTokenResetKey, setManualTokenResetKey] = useState(0);

  const [selectedTestConnId, setSelectedTestConnId] = useState("");
  const [apiTestResult, setApiTestResult] = useState<{
    ok: boolean;
    message: string;
  } | null>(null);

  const [search, setSearch] = useState("");
  const [feedbackMsg, setFeedbackMsg] = useState<string | null>(null);
  const [saveErrorMsg, setSaveErrorMsg] = useState<string | null>(null);

  const caConnectionsQuery = useQuery({
    queryKey: toolboxKeys.contaAzulConnections(workspaceId),
    queryFn: () => toolboxApi.listContaAzulConnections(workspaceId),
    enabled: Boolean(workspaceId),
  });

  const caOauthConfigQuery = useQuery({
    queryKey: toolboxKeys.contaAzulOAuthConfig(workspaceId),
    queryFn: () => toolboxApi.getContaAzulOAuthConfig(workspaceId),
    enabled: Boolean(workspaceId),
  });

  const caOauthCfg = caOauthConfigQuery.data;
  const caConnections = useMemo(
    () => (Array.isArray(caConnectionsQuery.data) ? caConnectionsQuery.data : []),
    [caConnectionsQuery.data]
  );

  useEffect(() => {
    setCaClientSecret("");
    setCaRevealedSnapshot(null);
    setApiTestResult(null);
    setFeedbackMsg(null);
    setSaveErrorMsg(null);
    setSelectedTestConnId("");
    setSecretResetKey((k) => k + 1);
    setManualAccessToken("");
    setManualRefreshToken("");
    setManualTokenResetKey((k) => k + 1);
  }, [workspaceId]);

  useEffect(() => {
    if (!caOauthCfg || Array.isArray(caOauthCfg)) return;
    setCaClientId(caOauthCfg.client_id || "");
    setCaOauthEnabled(Boolean(caOauthCfg.is_enabled));
    setCapabilities(resolveContaAzulCapabilities(caOauthCfg.capabilities));
  }, [workspaceId, caOauthCfg]);

  useEffect(() => {
    if (caConnections.length === 0) {
      setSelectedTestConnId("");
      return;
    }
    if (!selectedTestConnId || !caConnections.some((c) => c.id === selectedTestConnId)) {
      setSelectedTestConnId(caConnections[0].id);
    }
  }, [caConnections, selectedTestConnId]);

  const saveCaOAuthMutation = useMutation({
    mutationFn: () => {
      const secretToSend =
        caRevealedSnapshot !== null && caClientSecret === caRevealedSnapshot
          ? undefined
          : caClientSecret.trim() || undefined;
      return toolboxApi.updateContaAzulOAuthConfig(workspaceId, {
        client_id: caClientId.trim(),
        client_secret: secretToSend,
        is_enabled: caOauthEnabled,
        capabilities,
      });
    },
    onSuccess: (updated) => {
      setCaClientSecret("");
      setCaRevealedSnapshot(null);
      setSecretResetKey((k) => k + 1);
      setSaveErrorMsg(null);
      setFeedbackMsg(
        updated.is_enabled
          ? "Configurações e permissões do Conta Azul salvas com sucesso."
          : "Integração Conta Azul salva e desativada para este workspace."
      );
      queryClient.invalidateQueries({ queryKey: toolboxKeys.contaAzulOAuthConfig(workspaceId) });
    },
    onError: (err) => {
      setFeedbackMsg(null);
      setSaveErrorMsg(
        getToolboxErrorMessage(err, "Não foi possível salvar as configurações do Conta Azul.")
      );
    },
  });

  const authorizeDirectMutation = useMutation({
    mutationFn: (opts?: { reconnectConnectionId?: string; connectionName?: string }) =>
      toolboxApi.authorizeContaAzulOAuth(workspaceId, {
        connection_name: (opts?.connectionName ?? newCompanyName).trim() || undefined,
        return_path: "/tools/conexoes/conta-azul",
        reconnect_connection_id: opts?.reconnectConnectionId,
      }),
    onSuccess: (res) => {
      window.location.href = res.authorization_url;
    },
    onError: (err) => {
      setFeedbackMsg(null);
      setSaveErrorMsg(
        getToolboxErrorMessage(err, "Não foi possível iniciar a autorização OAuth com o Conta Azul.")
      );
    },
  });

  const manualTokenMutation = useMutation({
    mutationFn: () =>
      toolboxApi.createContaAzulManualTokenConnection(workspaceId, {
        name: manualCompanyName.trim() || "Matriz Conta Azul",
        access_token: manualAccessToken.trim(),
        refresh_token: manualRefreshToken.trim() || undefined,
      }),
    onSuccess: (conn) => {
      setSaveErrorMsg(null);
      setFeedbackMsg(
        `Empresa '${conn.name}' validada e conectada na API v2 do Conta Azul.`
      );
      setManualCompanyName("");
      setManualAccessToken("");
      setManualRefreshToken("");
      setManualTokenResetKey((k) => k + 1);
      setShowManualTokenForm(false);
      queryClient.invalidateQueries({ queryKey: toolboxKeys.contaAzulConnections(workspaceId) });
    },
    onError: (err) => {
      setFeedbackMsg(null);
      setSaveErrorMsg(
        getToolboxErrorMessage(err, "Token rejeitado pela API v2 do Conta Azul.")
      );
    },
  });

  const testApiMutation = useMutation({
    mutationFn: (connId: string) => toolboxApi.testContaAzulConnection(workspaceId, connId),
    onSuccess: (res) => {
      setApiTestResult({ ok: res.ok, message: res.message });
      queryClient.invalidateQueries({ queryKey: toolboxKeys.contaAzulConnections(workspaceId) });
    },
    onError: (err) => {
      setApiTestResult({
        ok: false,
        message: getToolboxErrorMessage(err, "Falha ao testar comunicação com a API Conta Azul."),
      });
    },
  });

  const deleteCaMutation = useMutation({
    mutationFn: (connId: string) => toolboxApi.deleteContaAzulConnection(workspaceId, connId),
    onSuccess: () => {
      setFeedbackMsg("Conexão Conta Azul removida e tokens apagados com segurança.");
      queryClient.invalidateQueries({ queryKey: toolboxKeys.contaAzulConnections(workspaceId) });
    },
  });

  const filteredConnections = useMemo(() => {
    const q = search.trim().toLowerCase();
    return caConnections.filter((c) => {
      if (!q) return true;
      return (
        c.name.toLowerCase().includes(q) ||
        (c.company_name || "API v2 Conta Azul").toLowerCase().includes(q) ||
        formatProviderLabel(c.provider).toLowerCase().includes(q)
      );
    });
  }, [caConnections, search]);

  const testConnectionOptions: SearchableOption[] = useMemo(
    () =>
      caConnections.map((c) => ({
        value: c.id,
        label: c.name,
        subtitle: c.company_name || "API v2 Conta Azul",
      })),
    [caConnections]
  );

  const firstError =
    (caConnectionsQuery.isError ? caConnectionsQuery.error : null) ||
    (caOauthConfigQuery.isError ? caOauthConfigQuery.error : null);

  const hasSavedWorkspaceSecret = Boolean(caOauthCfg?.has_workspace_secret);
  const hasSavedOrTypedSecret = hasSavedWorkspaceSecret || Boolean(caClientSecret.trim());
  const canSaveConfig =
    !saveCaOAuthMutation.isPending &&
    (!caOauthEnabled || (caClientId.trim().length >= 4 && hasSavedOrTypedSecret));

  const savedEffectiveActive = Boolean(caOauthCfg?.effective_configured);
  const targetTestConnId = selectedTestConnId || caConnections[0]?.id || "";
  const canTestApi =
    savedEffectiveActive && Boolean(targetTestConnId) && !testApiMutation.isPending;

  const savedCaps = resolveContaAzulCapabilities(caOauthCfg?.capabilities);

  const badgeMeta = savedEffectiveActive
    ? { label: "Ativa", variant: "success" as const }
    : caOauthCfg &&
        !caOauthCfg.is_enabled &&
        (caOauthCfg.has_workspace_secret || Boolean(caOauthCfg.client_id))
      ? { label: "Desativada", variant: "warning" as const }
      : { label: "Não configurada", variant: "neutral" as const };

  const handleCopyCaRedirectUri = () => {
    if (!caOauthCfg?.redirect_uri) return;
    navigator.clipboard?.writeText(caOauthCfg.redirect_uri);
    setCopiedCaUri(true);
    setTimeout(() => setCopiedCaUri(false), 2000);
  };

  const toggleCapability = (key: keyof ToolboxContaAzulCapabilities, checked: boolean) => {
    setCapabilities((prev) => ({ ...prev, [key]: checked }));
  };

  return (
    <div className="space-y-5">
      {/* Barra de Abas Unificadas */}
      <div
        role="tablist"
        aria-label="Seções Conta Azul"
        className="flex items-center gap-1 border-b border-border"
      >
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "conexao"}
          data-testid="conta-azul-tab-conexao"
          onClick={() => setTab("conexao")}
          className={`px-3.5 py-2 text-xs font-medium border-b-2 transition-colors ${
            activeTab === "conexao"
              ? "border-primary text-primary"
              : "border-transparent text-muted-foreground hover:text-foreground"
          }`}
        >
          Conexão & Permissões
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "importacoes"}
          data-testid="conta-azul-tab-importacoes"
          onClick={() => setTab("importacoes")}
          className={`px-3.5 py-2 text-xs font-medium border-b-2 transition-colors ${
            activeTab === "importacoes"
              ? "border-primary text-primary"
              : "border-transparent text-muted-foreground hover:text-foreground"
          }`}
        >
          Importações
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "anexos"}
          data-testid="conta-azul-tab-anexos"
          onClick={() => setTab("anexos")}
          className={`px-3.5 py-2 text-xs font-medium border-b-2 transition-colors ${
            activeTab === "anexos"
              ? "border-primary text-primary"
              : "border-transparent text-muted-foreground hover:text-foreground"
          }`}
        >
          Anexos
        </button>
      </div>

      {activeTab === "anexos" ? (
        <ContaAzulAttachmentsPanel
          workspaceId={workspaceId}
          connections={caConnections}
          integrationActive={savedEffectiveActive}
          allowImport={savedCaps.allow_import}
        />
      ) : activeTab === "importacoes" ? (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-card px-4 py-3">
            <div>
              <h2 className="text-sm font-semibold text-foreground">
                Importações Conta Azul (API v2)
              </h2>
              <p className="text-xs text-muted-foreground">
                {caConnections.length === 0
                  ? "Conecte uma empresa na aba Conexão & Permissões antes de importar."
                  : "Acompanhe o progresso dos jobs ou dispare uma nova migração assistida."}
              </p>
            </div>
            {caConnections.length === 0 ? (
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => setTab("conexao")}
              >
                Ir para Conexão
              </Button>
            ) : (
              <Button
                type="button"
                size="sm"
                disabled={!savedEffectiveActive || !savedCaps.allow_import}
                data-testid="conta-azul-new-import-btn"
                onClick={() => onStartContaAzulImportFromConnection?.(caConnections[0]?.id)}
              >
                <IconPlayerPlay size={14} className="mr-1.5" />
                Nova Importação
              </Button>
            )}
          </div>

          <ContaAzulJobsPanel workspaceId={workspaceId} />
        </div>
      ) : (
        <div className="space-y-5">
          {feedbackMsg && (
            <div className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-foreground">
              {feedbackMsg}
            </div>
          )}

          {saveErrorMsg && (
            <div
              role="alert"
              className="flex items-center gap-2 rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
            >
              <IconAlertTriangle size={15} className="shrink-0" />
              <span>{saveErrorMsg}</span>
            </div>
          )}

          {firstError && (
            <div
              role="alert"
              className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2.5 text-xs text-destructive"
            >
              <div className="flex items-center gap-2">
                <IconAlertTriangle size={16} className="shrink-0" />
                <span>
                  {getToolboxErrorMessage(
                    firstError,
                    "Não foi possível carregar as conexões e configurações Conta Azul."
                  )}
                </span>
              </div>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => {
                  if (caConnectionsQuery.isError) caConnectionsQuery.refetch();
                  if (caOauthConfigQuery.isError) caOauthConfigQuery.refetch();
                }}
              >
                Tentar novamente
              </Button>
            </div>
          )}

          {/* Seção 1: Ativação, Credenciais, Conexão Direta e Testar API */}
          <div className="rounded-lg border border-border bg-card p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
              <div className="flex items-center gap-2.5">
                <IconBuildingBank size={20} className="text-primary" stroke={1.75} />
                <div>
                  <h2 className="text-sm font-semibold text-foreground">
                    Credenciais & Conexão Conta Azul (API v2)
                  </h2>
                  <p className="text-xs text-muted-foreground">
                    Configure Client ID e Client Secret do Portal Conta Azul e autorize a empresa
                    diretamente nesta tela.
                  </p>
                </div>
              </div>
              <StatusBadge variant={badgeMeta.variant} dot>
                {badgeMeta.label}
              </StatusBadge>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-border bg-muted/30 px-3.5 py-2.5">
              <Switch
                checked={caOauthEnabled}
                onCheckedChange={setCaOauthEnabled}
                label="Integração Conta Azul ativa neste workspace"
                description="Quando desativada, autorizações, testes de API, importações, sincronizações e reversões ficam bloqueados neste workspace."
              />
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
                    aria-label="Copiar Redirect URI"
                  >
                    {copiedCaUri ? <IconCheck size={14} /> : <IconCopy size={14} />}
                  </Button>
                </div>
              </div>
            )}

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="space-y-1">
                <label htmlFor="ca-client-id" className="text-xs font-medium text-foreground">
                  Conta Azul Client ID
                </label>
                <Input
                  id="ca-client-id"
                  placeholder={caOauthCfg?.client_id_preview || "Client ID do aplicativo Conta Azul"}
                  value={caClientId}
                  onChange={(e) => setCaClientId(e.target.value)}
                />
              </div>
              <div className="space-y-1">
                <label htmlFor="ca-client-secret" className="text-xs font-medium text-foreground">
                  Conta Azul Client Secret{" "}
                  {hasSavedWorkspaceSecret ? "(opcional ao atualizar)" : ""}
                </label>
                <SecretInput
                  id="ca-client-secret"
                  value={caClientSecret}
                  onChange={setCaClientSecret}
                  hasSavedSecret={hasSavedWorkspaceSecret}
                  onRevealSavedSecret={async () => {
                    const res = await toolboxApi.revealContaAzulOAuthSecret(workspaceId);
                    return res.client_secret;
                  }}
                  onRevealedSnapshotChange={setCaRevealedSnapshot}
                  placeholder="Client Secret do aplicativo Conta Azul"
                  resetKey={secretResetKey}
                />
              </div>
            </div>

            {/* Bloco direto: Autorizar empresa via OAuth ou conectar com Token manual */}
            <div className="rounded-md border border-border bg-muted/20 p-3.5 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="text-xs font-semibold text-foreground">
                    Conectar Empresa Conta Azul
                  </div>
                  <p className="text-[11px] text-muted-foreground">
                    {savedEffectiveActive
                      ? "Autorize via navegador (OAuth 2.0) ou cole um token Bearer gerado externamente."
                      : "Salve e ative as credenciais acima primeiro para liberar a conexão da empresa."}
                  </p>
                </div>
                <button
                  type="button"
                  data-testid="ca-manual-token-toggle"
                  disabled={!savedEffectiveActive}
                  onClick={() => setShowManualTokenForm((prev) => !prev)}
                  className="inline-flex items-center gap-1 text-[11px] font-medium text-primary hover:underline disabled:opacity-50"
                >
                  {showManualTokenForm ? (
                    <IconChevronDown size={13} />
                  ) : (
                    <IconChevronRight size={13} />
                  )}
                  <IconKey size={13} />
                  <span>Conectar com Token manual</span>
                </button>
              </div>

              <div className="flex flex-col sm:flex-row gap-2">
                <Input
                  value={newCompanyName}
                  onChange={(e) => setNewCompanyName(e.target.value)}
                  placeholder="Apelido da empresa (opcional, ex.: Matriz Conta Azul)"
                  disabled={!savedEffectiveActive}
                  className="flex-1"
                />
                <Button
                  type="button"
                  size="sm"
                  data-testid="ca-authorize-direct-btn"
                  disabled={!savedEffectiveActive || authorizeDirectMutation.isPending}
                  onClick={() => authorizeDirectMutation.mutate(undefined)}
                >
                  <IconExternalLink size={14} className="mr-1.5" />
                  {authorizeDirectMutation.isPending
                    ? "Redirecionando..."
                    : "Autorizar empresa no Conta Azul"}
                </Button>
              </div>

              {showManualTokenForm && savedEffectiveActive && (
                <div
                  data-testid="ca-manual-token-form"
                  className="rounded-md border border-border bg-background p-3 space-y-3"
                >
                  <div className="text-[11px] text-muted-foreground">
                    Cole um <code>access_token</code> válido da API v2. Ele será validado na hora
                    em <code>/v1/conta-financeira</code> antes de ser salvo cifrado.
                  </div>
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                    <div className="space-y-1">
                      <label htmlFor="ca-manual-name" className="text-xs font-medium text-foreground">
                        Nome da empresa
                      </label>
                      <Input
                        id="ca-manual-name"
                        placeholder="Ex.: Matriz Conta Azul"
                        value={manualCompanyName}
                        onChange={(e) => setManualCompanyName(e.target.value)}
                      />
                    </div>
                    <div className="space-y-1">
                      <label htmlFor="ca-manual-access" className="text-xs font-medium text-foreground">
                        Access Token
                      </label>
                      <SecretInput
                        id="ca-manual-access"
                        value={manualAccessToken}
                        onChange={setManualAccessToken}
                        hasSavedSecret={false}
                        placeholder="eyJ..."
                        resetKey={manualTokenResetKey}
                      />
                    </div>
                    <div className="space-y-1">
                      <label htmlFor="ca-manual-refresh" className="text-xs font-medium text-foreground">
                        Refresh Token (opcional)
                      </label>
                      <SecretInput
                        id="ca-manual-refresh"
                        value={manualRefreshToken}
                        onChange={setManualRefreshToken}
                        hasSavedSecret={false}
                        placeholder="Refresh token OAuth"
                        resetKey={manualTokenResetKey}
                      />
                    </div>
                  </div>
                  <div className="flex justify-end gap-2">
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => setShowManualTokenForm(false)}
                    >
                      Cancelar
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      data-testid="ca-manual-token-submit-btn"
                      disabled={
                        manualAccessToken.trim().length < 10 || manualTokenMutation.isPending
                      }
                      onClick={() => manualTokenMutation.mutate()}
                    >
                      <IconCheck size={14} className="mr-1.5" />
                      {manualTokenMutation.isPending ? "Validando..." : "Validar e Conectar"}
                    </Button>
                  </div>
                </div>
              )}
            </div>

            <div className="space-y-2 border-t border-border pt-3">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex flex-wrap items-center gap-2">
                  {caConnections.length > 1 && (
                    <div className="w-60">
                      <SearchableSelect
                        options={testConnectionOptions}
                        value={targetTestConnId}
                        onChange={setSelectedTestConnId}
                        placeholder="Empresa para teste..."
                      />
                    </div>
                  )}
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={!canTestApi}
                    onClick={() => targetTestConnId && testApiMutation.mutate(targetTestConnId)}
                  >
                    <IconPlugConnected size={15} stroke={1.75} className="mr-1.5" />
                    {testApiMutation.isPending ? "Testando API..." : "Testar API"}
                  </Button>
                </div>
                <span className="text-[11px] text-muted-foreground">
                  {!savedEffectiveActive
                    ? "Salve e ative as credenciais acima para testar a API."
                    : caConnections.length === 0
                      ? "Conecte uma empresa acima para testar a API."
                      : "Valida o token OAuth consultando Contas Financeiras na API v2."}
                </span>
              </div>

              {apiTestResult && (
                <div
                  role="status"
                  className={`flex items-center gap-2 rounded-md border px-3 py-2 text-xs ${
                    apiTestResult.ok
                      ? "border-emerald-500/30 bg-emerald-500/10 text-foreground"
                      : "border-destructive/30 bg-destructive/10 text-destructive"
                  }`}
                >
                  {apiTestResult.ok ? (
                    <IconCheck size={15} className="shrink-0 text-emerald-600 dark:text-emerald-400" />
                  ) : (
                    <IconAlertTriangle size={15} className="shrink-0" />
                  )}
                  <span>{apiTestResult.message}</span>
                </div>
              )}
            </div>
          </div>

          {/* Seção 2: Permissões + Botão Salvar Único */}
          <div className="rounded-lg border border-border bg-card p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
              <div className="flex items-center gap-2.5">
                <IconShieldLock size={20} className="text-primary" stroke={1.75} />
                <div>
                  <h2 className="text-sm font-semibold text-foreground">
                    Permissões da Integração Conta Azul
                  </h2>
                  <p className="text-xs text-muted-foreground">
                    Defina quais módulos e operações a integração pode executar neste workspace.
                  </p>
                </div>
              </div>
            </div>

            <div className="space-y-2.5">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                Módulos permitidos
              </h3>
              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                {MODULE_ITEMS.map((item) => (
                  <div
                    key={item.key}
                    className="rounded-md border border-border bg-muted/20 px-3 py-2.5"
                  >
                    <Switch
                      checked={capabilities[item.key]}
                      onCheckedChange={(checked) => toggleCapability(item.key, checked)}
                      label={item.label}
                      description={item.description}
                    />
                  </div>
                ))}
              </div>
            </div>

            <div className="space-y-2.5">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                Operações permitidas
              </h3>
              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                {OPERATION_ITEMS.map((item) => (
                  <div
                    key={item.key}
                    className="rounded-md border border-border bg-muted/20 px-3 py-2.5"
                  >
                    <Switch
                      checked={capabilities[item.key]}
                      onCheckedChange={(checked) => toggleCapability(item.key, checked)}
                      label={item.label}
                      description={item.description}
                    />
                  </div>
                ))}
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-3">
              <span className="text-[11px] text-muted-foreground">
                As alterações de ativação, credenciais e permissões entram em vigor ao salvar.
              </span>
              <Button
                type="button"
                size="sm"
                disabled={!canSaveConfig}
                onClick={() => saveCaOAuthMutation.mutate()}
              >
                {saveCaOAuthMutation.isPending ? "Salvando..." : "Salvar"}
              </Button>
            </div>
          </div>

          {/* Seção 3: Empresas Conectadas */}
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-sm font-semibold text-foreground">Empresas Conectadas</h2>
                <p className="text-xs text-muted-foreground">
                  Contas Conta Azul autorizadas via OAuth 2.0 ou Token manual neste workspace.
                </p>
              </div>
            </div>

            {caConnections.length > 0 && (
              <ListingFilters
                searchValue={search}
                onSearchChange={setSearch}
                searchPlaceholder="Buscar empresa Conta Azul..."
              />
            )}

            {!caConnectionsQuery.isError && filteredConnections.length === 0 ? (
              <EmptyState
                title="Nenhuma empresa Conta Azul conectada"
                description="Autorize uma empresa acima (via OAuth 2.0 ou Token manual) para importar Pessoas e Finanças."
              />
            ) : caConnectionsQuery.isError && filteredConnections.length === 0 ? null : (
              <DataTableCard tableKey="toolbox-conta-azul-connections">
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
                    {filteredConnections.map((conn) => (
                      <tr key={conn.id} className="hover:bg-muted/30">
                        <td className="px-4 py-3">
                          <div className="font-medium text-foreground">{conn.name}</div>
                          <div className="text-[11px] text-muted-foreground">
                            {conn.company_name || "API v2 Conta Azul"}
                          </div>
                        </td>
                        <td className="px-4 py-3 text-muted-foreground">
                          {formatProviderLabel(conn.provider)}
                        </td>
                        <td className="px-4 py-3">
                          <StatusBadge
                            variant={
                              conn.status === "connected"
                                ? "success"
                                : conn.status === "expired"
                                  ? "warning"
                                  : "danger"
                            }
                            dot
                          >
                            {conn.status === "connected"
                              ? "Conectado"
                              : conn.status === "expired"
                                ? "Expirado"
                                : "Erro"}
                          </StatusBadge>
                        </td>
                        <td className="px-4 py-3 text-muted-foreground">
                          <div>ERP Financeiro</div>
                          {conn.status !== "connected" && conn.last_error && (
                            <div
                              className="max-w-[260px] truncate text-[11px] text-destructive"
                              title={conn.last_error}
                            >
                              {conn.last_error}
                            </div>
                          )}
                        </td>
                        <td className="px-4 py-3 text-right">
                          <ActionMenu>
                            {savedEffectiveActive && savedCaps.allow_import && (
                              <ActionMenuItem
                                icon={<IconPlayerPlay size={14} />}
                                label="Nova Importação"
                                onClick={() => onStartContaAzulImportFromConnection?.(conn.id)}
                              />
                            )}
                            {savedEffectiveActive && (
                              <ActionMenuItem
                                icon={<IconPlugConnected size={14} />}
                                label="Reautorizar OAuth"
                                onClick={() =>
                                  authorizeDirectMutation.mutate({
                                    reconnectConnectionId: conn.id,
                                    connectionName: conn.name,
                                  })
                                }
                              />
                            )}
                            {savedEffectiveActive && (
                              <ActionMenuItem
                                icon={<IconRefresh size={14} />}
                                label="Testar Conexão"
                                onClick={() => testApiMutation.mutate(conn.id)}
                              />
                            )}
                            {savedEffectiveActive && <ActionMenuDivider />}
                            <ActionMenuItem
                              icon={<IconTrash size={14} />}
                              label="Excluir Credenciais"
                              variant="danger"
                              onClick={() => deleteCaMutation.mutate(conn.id)}
                            />
                          </ActionMenu>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </DataTableCard>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
