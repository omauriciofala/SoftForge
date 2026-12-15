import React, { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  IconAlertCircle,
  IconArrowLeft,
  IconArrowRight,
  IconBrandGoogle,
  IconCheck,
  IconExternalLink,
  IconFolder,
  IconKey,
  IconMail,
  IconPlayerPlay,
  IconPlugConnected,
  IconRefresh,
} from "@tabler/icons-react";
import { useRouter } from "@/core/router";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { MaskedInput } from "@/components/ui/masked-input";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import {
  formatProviderLabel,
  getToolboxErrorMessage,
  toolboxApi,
  toolboxKeys,
  type ToolboxConnectionTestResponse,
  type ToolboxMailConnection,
  type ToolboxMailImportOptions,
} from "../toolboxApi";

interface MailImportWizardDialogProps {
  open: boolean;
  onClose: () => void;
  workspaceId: string;
  initialConnectionId?: string | null;
  initialStep?: 1 | 2;
  onCreatedJob?: (jobId: string) => void;
}

type ImapPreset = "gmail" | "zoho" | "m365" | "custom";

const IMAP_PRESETS: Record<
  ImapPreset,
  { label: string; host: string; port: number; security: "ssl" | "starttls"; provider: "gmail_imap" | "imap" }
> = {
  gmail: {
    label: "Google Workspace / Gmail",
    host: "imap.gmail.com",
    port: 993,
    security: "ssl",
    provider: "gmail_imap",
  },
  zoho: {
    label: "Zoho Mail",
    host: "imap.zoho.com",
    port: 993,
    security: "ssl",
    provider: "imap",
  },
  m365: {
    label: "Microsoft 365 / Outlook",
    host: "outlook.office365.com",
    port: 993,
    security: "ssl",
    provider: "imap",
  },
  custom: {
    label: "Outro servidor IMAP",
    host: "",
    port: 993,
    security: "ssl",
    provider: "imap",
  },
};

function extractErrorMsg(err: unknown, fallback: string): string {
  const apiMsg = getToolboxErrorMessage(err, "");
  if (apiMsg) return apiMsg;
  const anyErr = err as { response?: unknown; message?: string };
  if (!anyErr?.response && typeof anyErr?.message === "string" && anyErr.message.trim()) {
    return anyErr.message.trim();
  }
  return fallback;
}

export const MailImportWizardDialog: React.FC<MailImportWizardDialogProps> = ({
  open,
  onClose,
  workspaceId,
  initialConnectionId,
  initialStep = 1,
  onCreatedJob,
}) => {
  const queryClient = useQueryClient();
  const { navigate } = useRouter();

  const [step, setStep] = useState<1 | 2 | 3 | 4>(initialStep);
  const [authMode, setAuthMode] = useState<"existing" | "imap" | "oauth">("imap");
  const [selectedConnectionId, setSelectedConnectionId] = useState<string>("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Form IMAP
  const [imapPreset, setImapPreset] = useState<ImapPreset>("gmail");
  const [connName, setConnName] = useState("");
  const [sourceEmail, setSourceEmail] = useState("");
  const [imapPassword, setImapPassword] = useState("");
  const [imapHost, setImapHost] = useState("imap.gmail.com");
  const [imapPort, setImapPort] = useState("993");
  const [imapSecurity, setImapSecurity] = useState<"ssl" | "starttls">("ssl");
  const [oauthConnName, setOauthConnName] = useState("");

  // Teste & Opções
  const [testResult, setTestResult] = useState<ToolboxConnectionTestResponse | null>(null);
  const [includeTrashSpam, setIncludeTrashSpam] = useState(false);
  const [createMissingFolders, setCreateMissingFolders] = useState(true);
  const [sinceDate, setSinceDate] = useState("");
  const [maxMessageMb, setMaxMessageMb] = useState("50");
  const [selectedLabels, setSelectedLabels] = useState<string[]>([]);

  // Destino
  const [targetAccountId, setTargetAccountId] = useState("");

  const connectionsQuery = useQuery({
    queryKey: toolboxKeys.connections(workspaceId),
    queryFn: () => toolboxApi.listConnections(workspaceId),
    enabled: Boolean(workspaceId && open),
  });

  const oauthConfigQuery = useQuery({
    queryKey: toolboxKeys.oauthConfig(workspaceId),
    queryFn: () => toolboxApi.getGoogleOAuthConfig(workspaceId),
    enabled: Boolean(workspaceId && open),
  });

  const targetsQuery = useQuery({
    queryKey: toolboxKeys.targetAccounts(workspaceId),
    queryFn: () => toolboxApi.listTargetAccounts(workspaceId),
    enabled: Boolean(workspaceId && open),
  });

  useEffect(() => {
    if (!open) return;
    setErrorMsg(null);
    setTestResult(null);
    if (initialConnectionId) {
      setAuthMode("existing");
      setSelectedConnectionId(initialConnectionId);
      setStep(initialStep);
    } else {
      setStep(1);
    }
  }, [open, initialConnectionId, initialStep]);

  const connections = useMemo(
    () => (Array.isArray(connectionsQuery.data) ? connectionsQuery.data : []),
    [connectionsQuery.data]
  );
  const targetAccounts = useMemo(
    () => (Array.isArray(targetsQuery.data) ? targetsQuery.data : []),
    [targetsQuery.data]
  );
  const selectedConnection: ToolboxMailConnection | undefined = useMemo(
    () => connections.find((c) => c.id === selectedConnectionId),
    [connections, selectedConnectionId]
  );

  // Preseleciona caixa destino com mesmo e-mail quando disponível
  useEffect(() => {
    if (!selectedConnection || targetAccounts.length === 0 || targetAccountId) return;
    const exact = targetAccounts.find(
      (a) => a.email_address.toLowerCase() === selectedConnection.source_email.toLowerCase()
    );
    if (exact) {
      setTargetAccountId(exact.id);
    }
  }, [selectedConnection, targetAccounts, targetAccountId]);

  const createImapMutation = useMutation({
    mutationFn: () => {
      const presetCfg = IMAP_PRESETS[imapPreset];
      return toolboxApi.createImapConnection(workspaceId, {
        name: connName.trim() || `IMAP (${sourceEmail.trim()})`,
        provider: presetCfg.provider,
        source_email: sourceEmail.trim(),
        password: imapPassword,
        imap_host: imapHost.trim(),
        imap_port: Number(imapPort) || 993,
        imap_security: imapSecurity,
        test_on_create: true,
      });
    },
    onSuccess: (created) => {
      queryClient.invalidateQueries({ queryKey: toolboxKeys.connections(workspaceId) });
      setSelectedConnectionId(created.id);
      setAuthMode("existing");
      setImapPassword("");
      setErrorMsg(null);
      setStep(2);
    },
    onError: (err) => {
      setErrorMsg(extractErrorMsg(err, "Falha ao autenticar via IMAP."));
    },
  });

  const authorizeGoogleMutation = useMutation({
    mutationFn: () =>
      toolboxApi.authorizeGoogleOAuth(workspaceId, {
        connection_name: oauthConnName.trim() || undefined,
        return_path: "/tools/importar-emails",
      }),
    onSuccess: (res) => {
      window.location.assign(res.authorization_url);
    },
    onError: (err) => {
      setErrorMsg(extractErrorMsg(err, "Não foi possível iniciar o fluxo OAuth do Google."));
    },
  });

  const testConnMutation = useMutation({
    mutationFn: (connId: string) => toolboxApi.testConnection(workspaceId, connId),
    onSuccess: (res) => {
      setTestResult(res);
      setErrorMsg(null);
      queryClient.invalidateQueries({ queryKey: toolboxKeys.connections(workspaceId) });
    },
    onError: (err) => {
      setErrorMsg(extractErrorMsg(err, "Falha ao testar a conexão selecionada."));
    },
  });

  const createJobMutation = useMutation({
    mutationFn: () => {
      const parsedMb = Math.max(1, Math.min(150, Number(maxMessageMb) || 50));
      let normalizedSince: string | null = null;
      const trimmedDate = sinceDate.trim();
      if (trimmedDate) {
        const parts = trimmedDate.split("/");
        if (parts.length !== 3 || parts[2].length !== 4) {
          throw new Error("Informe a data inicial no formato DD/MM/AAAA.");
        }
        const [dd, mm, yyyy] = parts;
        normalizedSince = `${yyyy}-${mm}-${dd}`;
      }
      const options: ToolboxMailImportOptions = {
        include_trash_spam: includeTrashSpam,
        selected_labels: selectedLabels.length > 0 ? selectedLabels : null,
        since_date: normalizedSince,
        max_message_mb: parsedMb,
        create_missing_folders: createMissingFolders,
      };
      return toolboxApi.createJob(workspaceId, {
        connection_id: selectedConnectionId,
        target_webmail_account_id: targetAccountId,
        options,
      });
    },
    onSuccess: (job) => {
      queryClient.invalidateQueries({ queryKey: toolboxKeys.jobs(workspaceId) });
      onCreatedJob?.(job.id);
      onClose();
    },
    onError: (err) => {
      setErrorMsg(extractErrorMsg(err, "Falha ao iniciar o job de importação."));
    },
  });

  const handlePresetChange = (preset: ImapPreset) => {
    setImapPreset(preset);
    const cfg = IMAP_PRESETS[preset];
    if (cfg.host) setImapHost(cfg.host);
    setImapPort(String(cfg.port));
    setImapSecurity(cfg.security);
  };

  const folders = Array.isArray(testResult?.folders)
    ? testResult.folders
    : Array.isArray(selectedConnection?.folders)
      ? selectedConnection.folders
      : [];
  const selectedTarget = targetAccounts.find((a) => a.id === targetAccountId);

  const toggleLabelSelection = (labelName: string) => {
    setSelectedLabels((prev) =>
      prev.includes(labelName) ? prev.filter((item) => item !== labelName) : [...prev, labelName]
    );
  };

  const stepLabels = [
    { num: 1, title: "Origem" },
    { num: 2, title: "Pastas & Escopo" },
    { num: 3, title: "Destino Webmail" },
    { num: 4, title: "Confirmar" },
  ] as const;

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="lg"
      title="Importar E-mails para o Webmail"
      subtitle="Conecte sua caixa do Gmail, Google Workspace ou IMAP e acompanhe a migração em segundo plano."
      icon={<IconMail className="h-5 w-5 text-primary" stroke={1.75} />}
      subHeader={
        <div className="flex flex-wrap items-center gap-2 border-b border-border bg-muted/30 px-5 py-2.5">
          {stepLabels.map((item, idx) => {
            const active = step === item.num;
            const done = step > item.num;
            return (
              <React.Fragment key={item.num}>
                <div
                  className={`flex items-center gap-1.5 text-xs font-medium ${
                    active
                      ? "text-primary"
                      : done
                        ? "text-emerald-600 dark:text-emerald-400"
                        : "text-muted-foreground"
                  }`}
                >
                  <span
                    className={`flex h-5 w-5 items-center justify-center rounded-full text-[11px] font-semibold ${
                      active
                        ? "bg-primary text-primary-foreground"
                        : done
                          ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400"
                          : "bg-muted text-muted-foreground"
                    }`}
                  >
                    {done ? <IconCheck size={12} stroke={2.5} /> : item.num}
                  </span>
                  <span>{item.title}</span>
                </div>
                {idx < stepLabels.length - 1 && (
                  <span className="h-px w-5 bg-border" aria-hidden="true" />
                )}
              </React.Fragment>
            );
          })}
        </div>
      }
      footer={
        <div className="flex w-full items-center justify-between gap-3">
          <div>
            {step > 1 && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setStep((s) => (s > 1 ? ((s - 1) as 1 | 2 | 3 | 4) : s))}
              >
                <IconArrowLeft size={15} className="mr-1.5" />
                Voltar
              </Button>
            )}
          </div>
          <div className="flex items-center gap-2">
            <Button type="button" variant="ghost" size="sm" onClick={onClose}>
              Cancelar
            </Button>
            {step === 1 && authMode === "existing" && (
              <Button
                type="button"
                size="sm"
                disabled={!selectedConnectionId}
                onClick={() => setStep(2)}
              >
                Avançar
                <IconArrowRight size={15} className="ml-1.5" />
              </Button>
            )}
            {step === 1 && authMode === "imap" && (
              <Button
                type="button"
                size="sm"
                disabled={createImapMutation.isPending || !sourceEmail.trim() || !imapPassword}
                onClick={() => createImapMutation.mutate()}
              >
                {createImapMutation.isPending ? "Validando conexão..." : "Conectar & Testar"}
              </Button>
            )}
            {step === 1 && authMode === "oauth" && (
              <Button
                type="button"
                size="sm"
                disabled={
                  authorizeGoogleMutation.isPending ||
                  !oauthConfigQuery.data?.effective_configured
                }
                onClick={() => authorizeGoogleMutation.mutate()}
              >
                <IconBrandGoogle size={15} className="mr-1.5" />
                {authorizeGoogleMutation.isPending ? "Redirecionando..." : "Conectar com Google"}
              </Button>
            )}
            {step === 2 && (
              <Button type="button" size="sm" onClick={() => setStep(3)}>
                Avançar
                <IconArrowRight size={15} className="ml-1.5" />
              </Button>
            )}
            {step === 3 && (
              <Button
                type="button"
                size="sm"
                disabled={!targetAccountId}
                onClick={() => setStep(4)}
              >
                Revisar Importação
                <IconArrowRight size={15} className="ml-1.5" />
              </Button>
            )}
            {step === 4 && (
              <Button
                type="button"
                size="sm"
                disabled={createJobMutation.isPending}
                onClick={() => createJobMutation.mutate()}
              >
                <IconPlayerPlay size={15} className="mr-1.5" />
                {createJobMutation.isPending ? "Iniciando..." : "Iniciar Importação"}
              </Button>
            )}
          </div>
        </div>
      }
    >
      <div className="space-y-4">
        {errorMsg && (
          <div className="flex items-start gap-2 rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2.5 text-xs text-destructive">
            <IconAlertCircle size={16} className="mt-0.5 shrink-0" />
            <span>{errorMsg}</span>
          </div>
        )}

        {step === 1 && (
          <div className="space-y-4">
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
              <button
                type="button"
                onClick={() => {
                  setAuthMode("imap");
                  setErrorMsg(null);
                }}
                className={`flex flex-col items-start gap-1 rounded-lg border p-3 text-left transition-colors ${
                  authMode === "imap"
                    ? "border-primary bg-primary/5"
                    : "border-border hover:bg-muted/40"
                }`}
              >
                <IconKey size={18} className="text-primary" stroke={1.75} />
                <span className="text-xs font-semibold text-foreground">IMAP + Senha de App</span>
                <span className="text-[11px] text-muted-foreground">
                  Imediato para Google Workspace, Gmail e qualquer IMAP.
                </span>
              </button>

              <button
                type="button"
                onClick={() => {
                  setAuthMode("oauth");
                  setErrorMsg(null);
                }}
                className={`flex flex-col items-start gap-1 rounded-lg border p-3 text-left transition-colors ${
                  authMode === "oauth"
                    ? "border-primary bg-primary/5"
                    : "border-border hover:bg-muted/40"
                }`}
              >
                <IconBrandGoogle size={18} className="text-primary" stroke={1.75} />
                <span className="text-xs font-semibold text-foreground">Google OAuth 2.0</span>
                <span className="text-[11px] text-muted-foreground">
                  Login direto com Google via Gmail API (somente leitura).
                </span>
              </button>

              <button
                type="button"
                onClick={() => {
                  setAuthMode("existing");
                  setErrorMsg(null);
                }}
                disabled={connections.length === 0}
                className={`flex flex-col items-start gap-1 rounded-lg border p-3 text-left transition-colors disabled:opacity-50 ${
                  authMode === "existing"
                    ? "border-primary bg-primary/5"
                    : "border-border hover:bg-muted/40"
                }`}
              >
                <IconPlugConnected size={18} className="text-primary" stroke={1.75} />
                <span className="text-xs font-semibold text-foreground">
                  Conexão Salva ({connections.length})
                </span>
                <span className="text-[11px] text-muted-foreground">
                  Reutilize uma conta já autenticada neste workspace.
                </span>
              </button>
            </div>

            {authMode === "imap" && (
              <div className="space-y-3 rounded-lg border border-border bg-card p-4">
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div className="space-y-1">
                    <label className="text-xs font-medium text-foreground">Provedor</label>
                    <select
                      value={imapPreset}
                      onChange={(e) => handlePresetChange(e.target.value as ImapPreset)}
                      className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-xs shadow-2xs focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
                    >
                      {Object.entries(IMAP_PRESETS).map(([key, item]) => (
                        <option key={key} value={key}>
                          {item.label}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="space-y-1">
                    <label className="text-xs font-medium text-foreground">
                      Rótulo da Conexão
                    </label>
                    <Input
                      placeholder="Ex.: Comercial Google Workspace"
                      value={connName}
                      onChange={(e) => setConnName(e.target.value)}
                    />
                  </div>
                </div>

                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div className="space-y-1">
                    <label className="text-xs font-medium text-foreground">E-mail de Origem</label>
                    <Input
                      type="email"
                      placeholder="nome@empresa.com.br"
                      value={sourceEmail}
                      onChange={(e) => {
                        setSourceEmail(e.target.value);
                        if (errorMsg) setErrorMsg(null);
                      }}
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="text-xs font-medium text-foreground">
                      Senha de App (16 dígitos) ou Senha IMAP
                    </label>
                    <Input
                      type="password"
                      placeholder="xxxx xxxx xxxx xxxx"
                      value={imapPassword}
                      onChange={(e) => {
                        setImapPassword(e.target.value);
                        if (errorMsg) setErrorMsg(null);
                      }}
                    />
                  </div>
                </div>

                <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                  <div className="space-y-1">
                    <label className="text-xs font-medium text-foreground">Host IMAP</label>
                    <Input value={imapHost} onChange={(e) => setImapHost(e.target.value)} />
                  </div>
                  <div className="space-y-1">
                    <label className="text-xs font-medium text-foreground">Porta</label>
                    <Input
                      type="number"
                      value={imapPort}
                      onChange={(e) => setImapPort(e.target.value)}
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="text-xs font-medium text-foreground">Segurança</label>
                    <select
                      value={imapSecurity}
                      onChange={(e) => setImapSecurity(e.target.value as "ssl" | "starttls")}
                      className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-xs shadow-2xs focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
                    >
                      <option value="ssl">SSL / TLS (993)</option>
                      <option value="starttls">STARTTLS (143)</option>
                    </select>
                  </div>
                </div>

                {imapPreset === "gmail" && (
                  <p className="text-[11px] text-muted-foreground">
                    A senha comum da conta Google não funciona no IMAP. No Google Workspace/Gmail,
                    ative a verificação em 2 etapas (2FA) e o acesso IMAP nas configurações do Gmail,
                    depois gere uma <strong>Senha de App de 16 caracteres</strong> em Segurança da
                    Conta Google (espaços colados são removidos automaticamente).
                  </p>
                )}
              </div>
            )}

            {authMode === "oauth" && (
              <div className="space-y-3 rounded-lg border border-border bg-card p-4">
                {!oauthConfigQuery.data?.effective_configured ? (
                  <div className="space-y-2 text-xs text-muted-foreground">
                    <p className="font-medium text-foreground">
                      Google OAuth 2.0 ainda não configurado neste workspace.
                    </p>
                    <p>
                      Cadastre o Client ID e Client Secret do Google Cloud na aba{" "}
                      <strong>Conexões</strong> ou utilize a opção{" "}
                      <strong>IMAP + Senha de App</strong> ao lado.
                    </p>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      onClick={() => {
                        onClose();
                        navigate("/tools/conexoes");
                      }}
                    >
                      Configurar Google OAuth
                    </Button>
                  </div>
                ) : (
                  <div className="space-y-3">
                    <div className="space-y-1">
                      <label className="text-xs font-medium text-foreground">
                        Nome opcional para esta conexão
                      </label>
                      <Input
                        placeholder="Ex.: Diretoria Workspace"
                        value={oauthConnName}
                        onChange={(e) => setOauthConnName(e.target.value)}
                      />
                    </div>
                    <p className="text-[11px] text-muted-foreground">
                      Ao clicar em <strong>Conectar com Google</strong>, você será redirecionado ao
                      consentimento oficial do Google (escopo somente leitura <code>gmail.readonly</code>)
                      e voltará automaticamente para escolher as pastas e iniciar a importação.
                    </p>
                  </div>
                )}
              </div>
            )}

            {authMode === "existing" && (
              <div className="space-y-2">
                <label className="text-xs font-medium text-foreground">
                  Selecione uma conexão autenticada
                </label>
                <SearchableSelect
                  value={selectedConnectionId}
                  onChange={setSelectedConnectionId}
                  placeholder="Escolha a conta de origem..."
                  options={connections.map((c) => ({
                    value: c.id,
                    label: `${c.name} (${c.source_email})`,
                    subtitle: `${formatProviderLabel(c.provider)} · ${c.folders.length} pastas`,
                  }))}
                />
              </div>
            )}
          </div>
        )}

        {step === 2 && selectedConnection && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-muted/20 px-4 py-3">
              <div className="min-w-0">
                <p className="text-xs font-semibold text-foreground truncate">
                  {selectedConnection.name} — {selectedConnection.source_email}
                </p>
                <p className="text-[11px] text-muted-foreground">
                  {formatProviderLabel(selectedConnection.provider)}
                  {testResult
                    ? ` · Estimativa: ${testResult.estimated_messages.toLocaleString("pt-BR")} mensagens`
                    : ` · ${folders.length} pastas em cache`}
                </p>
              </div>
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={testConnMutation.isPending}
                onClick={() => testConnMutation.mutate(selectedConnection.id)}
              >
                <IconRefresh size={14} className="mr-1.5" />
                {testConnMutation.isPending ? "Testando..." : "Atualizar Pastas"}
              </Button>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="flex items-center justify-between gap-3 rounded-lg border border-border px-3 py-2.5">
                <div>
                  <p className="text-xs font-medium text-foreground">Incluir Spam e Lixeira</p>
                  <p className="text-[11px] text-muted-foreground">
                    Por padrão ignoramos Spam e Lixeira.
                  </p>
                </div>
                <Switch checked={includeTrashSpam} onCheckedChange={setIncludeTrashSpam} />
              </div>

              <div className="flex items-center justify-between gap-3 rounded-lg border border-border px-3 py-2.5">
                <div>
                  <p className="text-xs font-medium text-foreground">Criar marcadores como pastas</p>
                  <p className="text-[11px] text-muted-foreground">
                    Cria pastas ausentes no Webmail automaticamente.
                  </p>
                </div>
                <Switch
                  checked={createMissingFolders}
                  onCheckedChange={setCreateMissingFolders}
                />
              </div>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="space-y-1">
                <label className="text-xs font-medium text-foreground">
                  Importar a partir de (opcional)
                </label>
                <MaskedInput
                  mask="date"
                  placeholder="DD/MM/AAAA"
                  value={sinceDate}
                  onValueChange={(masked) => setSinceDate(masked)}
                />
              </div>
              <div className="space-y-1">
                <label className="text-xs font-medium text-foreground">
                  Limite máximo por mensagem (MB)
                </label>
                <Input
                  type="number"
                  min={1}
                  max={150}
                  value={maxMessageMb}
                  onChange={(e) => setMaxMessageMb(e.target.value)}
                />
              </div>
            </div>

            {folders.length > 0 && (
              <div className="space-y-1.5">
                <div className="flex items-center justify-between">
                  <label className="text-xs font-medium text-foreground">
                    Filtrar pastas/marcadores (vazio = importar tudo)
                  </label>
                  {selectedLabels.length > 0 && (
                    <button
                      type="button"
                      onClick={() => setSelectedLabels([])}
                      className="text-[11px] font-medium text-primary hover:underline"
                    >
                      Limpar seleção ({selectedLabels.length})
                    </button>
                  )}
                </div>
                <div className="max-h-44 overflow-y-auto rounded-lg border border-border divide-y divide-border">
                  {folders
                    .filter((f) => includeTrashSpam || (f.role !== "trash" && f.role !== "junk"))
                    .map((folder) => {
                      const filterKey = folder.role || folder.name;
                      const checked = selectedLabels.includes(filterKey);
                      return (
                        <label
                          key={folder.id}
                          className="flex cursor-pointer items-center justify-between gap-2 px-3 py-2 text-xs hover:bg-muted/40"
                        >
                          <span className="flex items-center gap-2 min-w-0">
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={() => toggleLabelSelection(filterKey)}
                              className="h-3.5 w-3.5 rounded border-input"
                            />
                            <IconFolder size={14} className="shrink-0 text-muted-foreground" />
                            <span className="truncate text-foreground">{folder.name}</span>
                          </span>
                          {typeof folder.messages_total === "number" && (
                            <span className="shrink-0 text-[11px] text-muted-foreground">
                              {folder.messages_total.toLocaleString("pt-BR")} msgs
                            </span>
                          )}
                        </label>
                      );
                    })}
                </div>
              </div>
            )}
          </div>
        )}

        {step === 3 && (
          <div className="space-y-3">
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-foreground">
                Caixa postal de destino no Webmail (Stalwart)
              </label>
              <SearchableSelect
                value={targetAccountId}
                onChange={setTargetAccountId}
                placeholder="Selecione a conta de e-mail destino..."
                emptyMessage="Nenhuma caixa ativa encontrada no Webmail."
                options={targetAccounts.map((acc) => ({
                  value: acc.id,
                  label: `${acc.email_address} — ${acc.display_name}`,
                  subtitle: acc.account_type === "shared" ? "Caixa Compartilhada" : "Caixa Pessoal",
                }))}
              />
            </div>

            {targetAccounts.length === 0 && (
              <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-foreground">
                <p className="font-medium">Nenhuma conta de e-mail encontrada neste workspace.</p>
                <p className="mt-1 text-muted-foreground">
                  Crie o domínio e a caixa postal no Webmail antes de iniciar a importação.
                </p>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  className="mt-2"
                  onClick={() => {
                    onClose();
                    navigate("/mail/config/contas");
                  }}
                >
                  <IconExternalLink size={14} className="mr-1.5" />
                  Abrir Contas do Webmail
                </Button>
              </div>
            )}
          </div>
        )}

        {step === 4 && selectedConnection && selectedTarget && (
          <div className="space-y-3 rounded-lg border border-border bg-muted/20 p-4 text-xs">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <p className="text-[11px] uppercase tracking-wider text-muted-foreground">Origem</p>
                <p className="mt-0.5 font-semibold text-foreground">{selectedConnection.source_email}</p>
                <p className="text-[11px] text-muted-foreground">
                  {formatProviderLabel(selectedConnection.provider)}
                </p>
              </div>
              <div>
                <p className="text-[11px] uppercase tracking-wider text-muted-foreground">
                  Destino no SoftForge Webmail
                </p>
                <p className="mt-0.5 font-semibold text-foreground">
                  {selectedTarget.email_address}
                </p>
                <p className="text-[11px] text-muted-foreground">{selectedTarget.display_name}</p>
              </div>
            </div>

            <div className="border-t border-border pt-3 space-y-1 text-[11px] text-muted-foreground">
              <p>
                <strong>Escopo:</strong>{" "}
                {selectedLabels.length > 0
                  ? `Pastas selecionadas (${selectedLabels.join(", ")})`
                  : "Histórico completo (Entrada, Enviados, Rascunhos, Arquivados e Marcadores)"}
              </p>
              <p>
                <strong>Spam e Lixeira:</strong> {includeTrashSpam ? "Incluir" : "Ignorar"} ·{" "}
                <strong>Desde:</strong> {sinceDate || "Todo o histórico"} ·{" "}
                <strong>Limite/msg:</strong> {maxMessageMb} MB
              </p>
              <p>
                A importação roda em lotes em segundo plano no servidor. Você pode fechar esta janela
                e acompanhar em tempo real no painel do ToolBox.
              </p>
            </div>
          </div>
        )}
      </div>
    </Modal>
  );
};
